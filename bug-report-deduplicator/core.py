"""Core logic for the Bug Report Deduplicator & Prioritizer.

No Streamlit imports here so everything can be unit-tested offline.

Design rules (from assignment AI-42):
  * Bugs from different modules are NEVER duplicates. Enforced in Python
    before the AI step (candidate generation), during it (confirm_pair) and
    after it (build_groups).
  * Counts / totals / filters / ranking are computed with pandas, never by the LLM.
  * Only the columns a prompt needs are sent to the LLM.
  * API errors and invalid AI output are caught and reported, never crash the app.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import time
from itertools import combinations
from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = ["bug_id", "module", "reported_on", "title", "steps", "reporter_severity"]
SEVERITIES = ["Low", "Medium", "High", "Critical"]
SEVERITY_RANK = {"Unknown": 0, "Low": 1, "Medium": 2, "High": 3, "Critical": 4}
DEFAULT_MODEL = "openai/gpt-oss-20b"
PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
NO_STEPS_TEXT = "(no steps provided)"
MAX_STEPS_CHARS = 800


class DataError(ValueError):
    """The uploaded CSV is empty or malformed."""


class AIError(RuntimeError):
    """The LLM call failed or returned unusable output."""

    def __init__(self, message: str, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal  # fatal = no point retrying other calls (bad key etc.)


# --------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------
def load_prompt(name: str) -> str:
    path = PROMPT_DIR / f"{name}.txt"
    if not path.exists():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


# --------------------------------------------------------------------------
# Data handling
# --------------------------------------------------------------------------
def validate_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Validate and clean an uploaded bug export. Returns (clean_df, warnings)."""
    if df is None or df.empty:
        raise DataError("The file is empty. Please upload a CSV that contains bug reports.")

    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise DataError(
            f"Missing required column(s): {', '.join(missing)}. "
            f"The CSV must contain: {', '.join(REQUIRED_COLUMNS)}."
        )

    df = df[REQUIRED_COLUMNS].copy()
    warnings: list[str] = []

    for col in ["bug_id", "module", "title", "steps", "reporter_severity"]:
        df[col] = df[col].fillna("").astype(str).str.strip()

    blank = (df["bug_id"] == "") | (df["module"] == "") | (df["title"] == "")
    if blank.any():
        warnings.append(f"Dropped {int(blank.sum())} row(s) with a blank bug_id, module or title.")
        df = df[~blank]
    if df.empty:
        raise DataError("No usable rows found (every row is missing bug_id, module or title).")

    repeated = df.loc[df["bug_id"].duplicated(), "bug_id"].unique()
    if len(repeated):
        raise DataError(f"bug_id must be unique. Repeated: {', '.join(map(str, repeated[:5]))}")

    sev = df["reporter_severity"].str.title()
    invalid = ~sev.isin(SEVERITIES)
    if invalid.any():
        warnings.append(
            f"{int(invalid.sum())} row(s) have a reporter_severity outside Low/Medium/High/Critical; "
            "they are shown as 'Unknown'."
        )
        sev = sev.where(~invalid, "Unknown")
    df["reporter_severity"] = sev

    df["reported_on"] = pd.to_datetime(df["reported_on"], errors="coerce")
    if df["reported_on"].isna().any():
        warnings.append(f"{int(df['reported_on'].isna().sum())} row(s) have an unreadable reported_on date.")

    df["module_key"] = df["module"].str.lower().str.replace(r"\s+", " ", regex=True)
    return df.reset_index(drop=True), warnings


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", str(text).lower())).strip()


def title_similarity(a: str, b: str) -> float:
    """difflib similarity of two titles (0-1). Takes the better of plain and word-order-insensitive."""
    na, nb = _norm(a), _norm(b)
    plain = difflib.SequenceMatcher(None, na, nb).ratio()
    sorted_ = difflib.SequenceMatcher(None, " ".join(sorted(na.split())), " ".join(sorted(nb.split()))).ratio()
    return round(max(plain, sorted_), 3)


def candidate_pairs(df: pd.DataFrame, threshold: float = 0.6) -> list[dict]:
    """Candidate duplicate pairs: SAME module only, title similarity >= threshold."""
    pairs: list[dict] = []
    for _, group in df.groupby("module_key", sort=False):
        for (_, a), (_, b) in combinations(group.iterrows(), 2):
            score = title_similarity(a["title"], b["title"])
            if score >= threshold:
                pairs.append({"id_a": a["bug_id"], "id_b": b["bug_id"], "module": a["module"], "similarity": score})
    pairs.sort(key=lambda p: -p["similarity"])
    return pairs


# --------------------------------------------------------------------------
# Groq client
# --------------------------------------------------------------------------
def parse_json(text: str) -> dict:
    """Parse the model output into a dict, tolerating code fences / stray text."""
    if not text or not text.strip():
        raise AIError("The AI returned an empty response.")
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise AIError(f"The AI did not return JSON: {text[:120]!r}")
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            raise AIError(f"The AI returned malformed JSON: {text[:120]!r}")
    if not isinstance(data, dict):
        raise AIError("The AI returned JSON, but not a JSON object.")
    return data


class GroqLLM:
    """Thin wrapper around the Groq chat API that always returns a parsed JSON dict."""

    def __init__(self, api_key: str | None, model: str = DEFAULT_MODEL, max_retries: int = 4):
        if not api_key:
            raise AIError(
                "GROQ_API_KEY is not set. Add it to Streamlit secrets or a local .env file.", fatal=True
            )
        from groq import Groq  # imported lazily so tests don't need the network client

        self.client = Groq(api_key=api_key)
        self.model = model
        self.max_retries = max_retries

    def chat_json(self, system_prompt: str, payload: dict) -> dict:
        import groq

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ]
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=0,
                    max_tokens=1500,
                    response_format={"type": "json_object"},
                )
                return parse_json(resp.choices[0].message.content)
            except groq.AuthenticationError:
                raise AIError("Groq rejected the API key. Check GROQ_API_KEY.", fatal=True)
            except groq.RateLimitError as e:
                last_err = e
                time.sleep(2 * (2**attempt))
            except groq.APIConnectionError as e:
                last_err = e
                time.sleep(1 + attempt)
            except groq.APIStatusError as e:
                if e.status_code >= 500:
                    last_err = e
                    time.sleep(1 + attempt)
                else:
                    raise AIError(
                        f"Groq API error {e.status_code}: {getattr(e, 'message', e)}",
                        fatal=e.status_code in (400, 404),
                    )
            except AIError as e:  # unparsable output -> retry
                last_err = e
        raise AIError(f"The AI request failed after {self.max_retries} attempts: {last_err}")


# --------------------------------------------------------------------------
# AI steps
# --------------------------------------------------------------------------
def _bug_payload(row) -> dict:
    """Only the columns the prompts need - never the whole CSV."""
    steps = row["steps"] or NO_STEPS_TEXT
    return {
        "bug_id": row["bug_id"],
        "module": row["module"],
        "title": row["title"],
        "steps": steps[:MAX_STEPS_CHARS],
    }


def _as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in {"true", "yes", "false", "no"}:
        return value.strip().lower() in {"true", "yes"}
    return None


def confirm_pair(llm, prompt: str, a, b) -> dict:
    """Ask the AI whether two same-module bugs are duplicates.

    Module rule is enforced here BEFORE any API call.
    """
    if a["module_key"] != b["module_key"]:
        return {
            "is_duplicate": False,
            "reason": "Different modules - bugs from different modules can never be duplicates (enforced in Python).",
            "source": "module_rule",
        }
    data = llm.chat_json(prompt, {"bug_a": _bug_payload(a), "bug_b": _bug_payload(b)})
    dup = _as_bool(data.get("is_duplicate"))
    reason = str(data.get("reason", "")).strip()
    if dup is None or not reason:
        raise AIError(f"Invalid AI output for duplicate check (needs is_duplicate + reason): {str(data)[:150]}")
    return {"is_duplicate": dup, "reason": reason, "source": "ai"}


def triage_bug(llm, prompt: str, row, duplicate_reports: int) -> dict:
    """AI severity + justification + developer-ready summary for one unique bug."""
    payload = {
        "bug": {**_bug_payload(row), "reporter_severity": row["reporter_severity"]},
        "duplicate_reports": int(duplicate_reports),  # computed with pandas, given as context
    }
    data = llm.chat_json(prompt, payload)
    sev = str(data.get("ai_severity", "")).strip().title()
    just = data.get("justification", "")
    summ = data.get("developer_summary", "")
    if isinstance(summ, dict):
        summ = " | ".join(f"{k}: {v}" for k, v in summ.items())
    just, summ = str(just).strip(), str(summ).strip()
    if sev not in SEVERITIES or not just or not summ:
        raise AIError(f"Invalid AI output for triage (needs ai_severity, justification, developer_summary): {str(data)[:150]}")
    return {"ai_severity": sev, "ai_justification": just, "developer_summary": summ}


# --------------------------------------------------------------------------
# Grouping + prioritising (pure pandas / python)
# --------------------------------------------------------------------------
def build_groups(df: pd.DataFrame, decisions: list[dict]) -> pd.DataFrame:
    """Merge confirmed duplicate pairs into groups (union-find).

    Module rule is re-checked here (post-AI): a confirmed pair across modules is ignored.
    """
    parent = {bid: bid for bid in df["bug_id"]}
    module_of = dict(zip(df["bug_id"], df["module_key"]))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for d in decisions:
        if not d.get("is_duplicate"):
            continue
        a, b = d["id_a"], d["id_b"]
        if a not in parent or b not in parent or module_of[a] != module_of[b]:
            continue  # post-AI module rule
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    out = df.copy()
    out["_root"] = out["bug_id"].map(find)
    out["_pos"] = range(len(out))
    out["_date"] = out["reported_on"].fillna(pd.Timestamp.max)
    out = out.sort_values(["_root", "_date", "_pos"])
    out["is_canonical"] = ~out.duplicated("_root")
    canonical_id = out[out["is_canonical"]].set_index("_root")["bug_id"]
    out["duplicate_of"] = out["_root"].map(canonical_id)
    out.loc[out["is_canonical"], "duplicate_of"] = ""
    out["group_size"] = out.groupby("_root")["bug_id"].transform("count")

    order = out[out["is_canonical"]].sort_values("_pos")["_root"].tolist()
    gid = {root: f"G{i + 1:03d}" for i, root in enumerate(order)}
    out["group_id"] = out["_root"].map(gid)

    # final safety net: every group must be single-module
    bad = out.groupby("group_id")["module_key"].nunique()
    if (bad > 1).any():
        raise RuntimeError("Module rule violated inside a group - this should be impossible.")

    out = out.sort_values("_pos").drop(columns=["_root", "_pos", "_date"])
    return out.reset_index(drop=True)


def prioritize(unique_df: pd.DataFrame) -> pd.DataFrame:
    """Rank unique bugs: AI severity, then #duplicate reports, then reporter severity, then oldest first."""
    u = unique_df.copy()
    u["_ai"] = u["ai_severity"].map(SEVERITY_RANK).fillna(0)
    u["_rep"] = u["reporter_severity"].map(SEVERITY_RANK).fillna(0)
    u = u.sort_values(
        ["_ai", "duplicate_reports", "_rep", "reported_on"],
        ascending=[False, False, False, True],
        na_position="last",
    ).drop(columns=["_ai", "_rep"])
    u.insert(0, "priority", range(1, len(u) + 1))
    return u.reset_index(drop=True)


UNIQUE_COLUMNS = [
    "priority", "bug_id", "module", "title", "reporter_severity", "ai_severity", "severity_differs",
    "duplicate_reports", "duplicate_ids", "ai_justification", "developer_summary", "reported_on", "steps",
]


def make_unique_table(groups: pd.DataFrame, triage: dict[str, dict]) -> pd.DataFrame:
    canon = groups[groups["is_canonical"]].copy()
    dup_ids = (
        groups[~groups["is_canonical"]].groupby("duplicate_of")["bug_id"].apply(lambda s: ", ".join(s)).to_dict()
    )
    canon["duplicate_reports"] = canon["group_size"] - 1
    canon["duplicate_ids"] = canon["bug_id"].map(dup_ids).fillna("")
    for col in ["ai_severity", "ai_justification", "developer_summary"]:
        canon[col] = canon["bug_id"].map(lambda b, c=col: triage.get(b, {}).get(c, ""))
    canon["severity_differs"] = canon["ai_severity"] != canon["reporter_severity"]
    canon = prioritize(canon)
    return canon[UNIQUE_COLUMNS]


# --------------------------------------------------------------------------
# Full pipeline
# --------------------------------------------------------------------------
def run_pipeline(df, llm, dup_prompt, triage_prompt, threshold=0.6, max_pairs=100, progress=None):
    """Candidates -> AI confirmation -> groups -> AI triage -> prioritised table."""
    progress = progress or (lambda frac, msg: None)
    by_id = {r["bug_id"]: r for _, r in df.iterrows()}
    errors: list[str] = []

    cands = candidate_pairs(df, threshold)
    skipped = max(0, len(cands) - max_pairs)
    cands = cands[:max_pairs]

    decisions: list[dict] = []
    for i, c in enumerate(cands):
        progress(0.5 * i / max(1, len(cands)), f"Checking candidate duplicates ({i + 1}/{len(cands)})")
        try:
            res = confirm_pair(llm, dup_prompt, by_id[c["id_a"]], by_id[c["id_b"]])
        except AIError as e:
            if e.fatal:
                raise
            errors.append(f"{c['id_a']} vs {c['id_b']}: {e}")
            res = {"is_duplicate": False, "reason": f"AI check failed, treated as not duplicate: {e}", "source": "error"}
        decisions.append({**c, **res})

    groups = build_groups(df, decisions)

    canon = groups[groups["is_canonical"]]
    triage: dict[str, dict] = {}
    for j, (_, row) in enumerate(canon.iterrows()):
        progress(0.5 + 0.5 * j / max(1, len(canon)), f"Triaging unique bugs ({j + 1}/{len(canon)})")
        try:
            triage[row["bug_id"]] = triage_bug(llm, triage_prompt, row, row["group_size"] - 1)
        except AIError as e:
            if e.fatal:
                raise
            errors.append(f"{row['bug_id']} triage: {e}")
            triage[row["bug_id"]] = {
                "ai_severity": "Unknown",
                "ai_justification": f"AI triage failed: {e}",
                "developer_summary": "Not generated (AI error).",
            }
    progress(1.0, "Done")

    decisions_df = pd.DataFrame(
        decisions, columns=["id_a", "id_b", "module", "similarity", "is_duplicate", "reason", "source"]
    )
    return {
        "groups": groups,
        "unique": make_unique_table(groups, triage),
        "decisions": decisions_df,
        "errors": errors,
        "skipped_pairs": skipped,
    }


def get_api_key(secrets=None) -> str | None:
    """Streamlit secrets first, then environment / .env. Never hardcoded."""
    try:
        if secrets is not None and secrets.get("GROQ_API_KEY"):
            return secrets["GROQ_API_KEY"]
    except Exception:
        pass
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    return os.getenv("GROQ_API_KEY")
