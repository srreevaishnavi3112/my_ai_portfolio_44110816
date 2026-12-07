"""Core logic for the Bug Report Deduplicator & Prioritizer.

No Streamlit and no Groq imports here, so everything can be unit-tested offline.
The AI is injected as a function:  call_llm(system_prompt, user_payload) -> raw text.

Division of labour (as required by the assignment):
  * Python/pandas : validation, candidate search (difflib), module rule, grouping,
                    counts, sorting, filters, output tables.
  * LLM (Groq)    : confirm duplicates (with a reason), severity + justification,
                    developer summary.
"""
from __future__ import annotations

import difflib
import itertools
import json
import re
from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = ["bug_id", "module", "reported_on", "title", "steps", "reporter_severity"]
SEVERITIES = ["Low", "Medium", "High", "Critical"]
SEVERITY_RANK = {s: i + 1 for i, s in enumerate(SEVERITIES)}  # Low=1 ... Critical=4
NO_STEPS_TEXT = "(no steps provided)"
PROMPT_DIR = Path(__file__).parent / "prompts"


class AIOutputError(Exception):
    """The model returned something that is not the JSON we asked for."""


class FatalAIError(Exception):
    """API problem that makes every further call pointless (bad key, no connection). Stops the run."""


def load_prompt(filename: str) -> str:
    """Prompts live in prompts/ so the folder is the single source of truth."""
    return (PROMPT_DIR / filename).read_text(encoding="utf-8").strip()


# --------------------------------------------------------------------------- #
# 1. Validation & cleaning
# --------------------------------------------------------------------------- #
def validate_and_clean(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Validate the uploaded CSV. Raises ValueError (clear message) for fatal problems.

    Returns (clean_df, warnings). Original columns are never modified in meaning;
    two helper columns (_module_key, _reported_dt) are added for internal use.
    """
    if df is None or len(df) == 0:
        raise ValueError("The file is empty - it has no bug rows. Please upload a CSV with data.")

    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(
            f"Wrong file: missing required column(s): {', '.join(missing)}. "
            f"Expected columns: {', '.join(REQUIRED_COLUMNS)}. Found: {', '.join(df.columns)}."
        )

    warnings: list[str] = []
    df = df[REQUIRED_COLUMNS].fillna("").astype(str)
    for c in REQUIRED_COLUMNS:
        df[c] = df[c].str.strip()

    blank = (df["bug_id"] == "") | (df["module"] == "") | (df["title"] == "")
    if blank.any():
        warnings.append(f"Dropped {int(blank.sum())} row(s) with a blank bug_id, module or title.")
        df = df[~blank]

    dup_ids = df["bug_id"].duplicated(keep="first")
    if dup_ids.any():
        warnings.append(f"Dropped {int(dup_ids.sum())} row(s) with a repeated bug_id (kept the first).")
        df = df[~dup_ids]

    if len(df) == 0:
        raise ValueError("No usable rows left after removing rows with blank bug_id/module/title.")

    sev = df["reporter_severity"].str.title()
    bad_sev = ~sev.isin(SEVERITIES)
    if bad_sev.any():
        warnings.append(
            f"{int(bad_sev.sum())} row(s) have a reporter_severity outside Low/Medium/High/Critical; "
            "they are shown as 'Unknown'."
        )
    df["reporter_severity"] = sev.where(~bad_sev, "Unknown")

    df["_module_key"] = df["module"].map(norm_module)
    df["_reported_dt"] = pd.to_datetime(df["reported_on"], errors="coerce")
    n_bad_dates = int(df["_reported_dt"].isna().sum())
    if n_bad_dates:
        warnings.append(f"{n_bad_dates} row(s) have an unreadable reported_on date.")
    return df.reset_index(drop=True), warnings


def norm_module(value: str) -> str:
    """Module names are compared case/space-insensitively ('login ' == 'Login')."""
    return re.sub(r"\s+", " ", str(value)).strip().casefold()


# --------------------------------------------------------------------------- #
# 2. The module rule  (enforced BEFORE and AFTER the AI step)
# --------------------------------------------------------------------------- #
def apply_module_rule(pairs: list[dict], id_to_module: dict[str, str]) -> tuple[list[dict], list[dict]]:
    """Keep only pairs whose two bugs are in the same module. Returns (allowed, blocked)."""
    allowed, blocked = [], []
    for p in pairs:
        ma, mb = id_to_module.get(p["a_id"]), id_to_module.get(p["b_id"])
        if ma is not None and ma == mb:
            allowed.append(p)
        else:
            blocked.append(p)
    return allowed, blocked


# --------------------------------------------------------------------------- #
# 3. Candidate duplicates (difflib, same module only)
# --------------------------------------------------------------------------- #
def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]+", " ", str(text).lower()).split()


def title_similarity(a: str, b: str) -> float:
    """difflib ratio on titles; also tries word-order-insensitive form and keeps the better."""
    wa, wb = _words(a), _words(b)
    plain = difflib.SequenceMatcher(None, " ".join(wa), " ".join(wb)).ratio()
    sorted_ = difflib.SequenceMatcher(None, " ".join(sorted(wa)), " ".join(sorted(wb))).ratio()
    return max(plain, sorted_)


def steps_similarity(a: str, b: str) -> float | None:
    """difflib ratio on steps; None when either bug has no steps."""
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return None
    return difflib.SequenceMatcher(None, " ".join(wa), " ".join(wb)).ratio()


def find_candidate_pairs(
    df: pd.DataFrame,
    title_threshold: float = 0.60,
    steps_threshold: float = 0.80,
    max_pairs: int = 200,
) -> tuple[list[dict], int]:
    """Candidate duplicate pairs: same module AND (similar title OR very similar steps).

    Titles alone miss paraphrases ("cannot sign in" vs "login fails"), so near-identical
    steps are used as a second signal. The AI still decides - this only shortlists.
    Returns (pairs_capped_to_max_pairs, total_candidates_before_cap).
    """
    cands: list[dict] = []
    for _, grp in df.groupby("_module_key", sort=False):  # module rule BEFORE the AI step
        rows = grp.to_dict("records")
        for a, b in itertools.combinations(rows, 2):
            t = title_similarity(a["title"], b["title"])
            s = steps_similarity(a["steps"], b["steps"])
            if t >= title_threshold or (s is not None and s >= steps_threshold):
                cands.append({"a_id": a["bug_id"], "b_id": b["bug_id"], "module": a["module"],
                              "title_score": round(t, 3),
                              "steps_score": None if s is None else round(s, 3),
                              "score": round(max(t, s or 0.0), 3)})
    cands.sort(key=lambda p: (-p["score"], p["a_id"], p["b_id"]))
    total = len(cands)
    cands = cands[:max_pairs]
    for i, p in enumerate(cands, 1):
        p["pair_id"] = f"P{i:03d}"
    return cands, total


# --------------------------------------------------------------------------- #
# 4. Talking to the AI (JSON in, validated JSON out)
# --------------------------------------------------------------------------- #
def parse_json_object(text: str) -> dict:
    """Parse model output into a dict; tolerate ```json fences and surrounding chatter."""
    if not text or not str(text).strip():
        raise AIOutputError("The AI returned an empty response.")
    t = str(text).strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.IGNORECASE).strip()
    try:
        data = json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, flags=re.DOTALL)
        if not m:
            raise AIOutputError("The AI response was not valid JSON.")
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            raise AIOutputError("The AI response was not valid JSON.")
    if isinstance(data, list):
        data = {"results": data}
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise AIOutputError('The AI JSON is missing the "results" list.')
    return data


def _to_bool(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in {"true", "yes"}:
        return True
    if isinstance(value, str) and value.strip().lower() in {"false", "no"}:
        return False
    return None


def _steps_for_prompt(text: str, n: int = 250) -> str:
    text = str(text).strip()
    return NO_STEPS_TEXT if not text else text[:n]


def _batches(items: list, size: int):
    for i in range(0, len(items), size):
        yield i // size + 1, items[i:i + size]


def classify_pairs(pairs, df, call_llm, system_prompt, batch_size=8, progress=None):
    """Ask the AI to confirm candidate pairs. Sends ONLY id/title/steps of the two bugs per pair.

    Returns (decisions, issues): decisions[pair_id] = {"is_duplicate": bool, "reason": str}.
    Pairs the AI skipped or answered badly get NO decision and count as 'not duplicate'.
    """
    by_id = df.set_index("bug_id")
    id_to_module = by_id["_module_key"].to_dict()
    pairs, _ = apply_module_rule(pairs, id_to_module)  # defensive: re-check right before the AI call
    decisions: dict[str, dict] = {}
    issues: list[str] = []
    batches = list(_batches(pairs, batch_size))
    for n, batch in batches:
        payload = [{
            "pair_id": p["pair_id"], "module": p["module"],
            "bug_a": {"bug_id": p["a_id"], "title": by_id.at[p["a_id"], "title"],
                      "steps": _steps_for_prompt(by_id.at[p["a_id"], "steps"])},
            "bug_b": {"bug_id": p["b_id"], "title": by_id.at[p["b_id"], "title"],
                      "steps": _steps_for_prompt(by_id.at[p["b_id"], "steps"])},
        } for p in batch]
        try:
            data = parse_json_object(call_llm(system_prompt, json.dumps({"pairs": payload}, ensure_ascii=False)))
        except FatalAIError:
            raise
        except Exception as exc:  # API error or invalid JSON: report it, keep going
            issues.append(f"Duplicate check, batch {n}/{len(batches)} failed: {exc}")
            if progress:
                progress(n, len(batches))
            continue
        valid_ids = {p["pair_id"] for p in batch}
        bad = 0
        for item in data["results"]:
            pid = item.get("pair_id") if isinstance(item, dict) else None
            flag = _to_bool(item.get("is_duplicate")) if isinstance(item, dict) else None
            if pid not in valid_ids or flag is None:
                bad += 1
                continue
            decisions[pid] = {"is_duplicate": flag, "reason": str(item.get("reason", "")).strip()}
        if bad:
            issues.append(f"Duplicate check, batch {n}: ignored {bad} invalid AI answer(s).")
        if progress:
            progress(n, len(batches))
    skipped = [p["pair_id"] for p in pairs if p["pair_id"] not in decisions]
    if skipped:
        issues.append(f"{len(skipped)} candidate pair(s) got no valid AI decision and were treated as NOT duplicates.")
    return decisions, issues


# --------------------------------------------------------------------------- #
# 5. Grouping
# --------------------------------------------------------------------------- #
def confirmed_pairs_after_module_rule(pairs, decisions, df):
    """Keep AI-confirmed duplicates, then enforce the module rule AGAIN (after the AI step)."""
    id_to_module = df.set_index("bug_id")["_module_key"].to_dict()
    confirmed = [dict(p, reason=decisions[p["pair_id"]]["reason"])
                 for p in pairs if decisions.get(p["pair_id"], {}).get("is_duplicate")]
    return apply_module_rule(confirmed, id_to_module)  # (kept, blocked)


def build_groups(df: pd.DataFrame, confirmed: list[dict]) -> list[list[str]]:
    """Union-find over confirmed pairs. Every bug ends up in exactly one group (singletons included)."""
    parent = {b: b for b in df["bug_id"]}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for p in confirmed:
        ra, rb = find(p["a_id"]), find(p["b_id"])
        if ra != rb:
            parent[rb] = ra
    groups: dict[str, list[str]] = {}
    for b in df["bug_id"]:
        groups.setdefault(find(b), []).append(b)

    # Final safety net: a group may never span two modules.
    id_to_module = df.set_index("bug_id")["_module_key"].to_dict()
    safe: list[list[str]] = []
    for members in groups.values():
        by_mod: dict[str, list[str]] = {}
        for b in members:
            by_mod.setdefault(id_to_module[b], []).append(b)
        safe.extend(by_mod.values())
    return safe


def order_group(df: pd.DataFrame, members: list[str]) -> list[str]:
    """Earliest reported first (that report becomes the canonical bug); ties by bug_id."""
    sub = df[df["bug_id"].isin(members)].sort_values(["_reported_dt", "bug_id"], na_position="last")
    return sub["bug_id"].tolist()


# --------------------------------------------------------------------------- #
# 6. Unique bugs -> AI severity + summary
# --------------------------------------------------------------------------- #
def build_unique_bugs(df: pd.DataFrame, groups: list[list[str]]) -> pd.DataFrame:
    """One row per group (canonical report) with counts computed in pandas."""
    by_id = df.set_index("bug_id")
    rows = []
    for members in groups:
        ordered = order_group(df, members)
        canon = ordered[0]
        steps = by_id.at[canon, "steps"]
        if not steps.strip():  # canonical has no steps -> borrow steps from a duplicate that has them
            steps = next((by_id.at[m, "steps"] for m in ordered if by_id.at[m, "steps"].strip()), "")
        sub = by_id.loc[ordered]
        rows.append({
            "bug_id": canon,
            "module": by_id.at[canon, "module"],
            "title": by_id.at[canon, "title"],
            "steps": steps,
            "reporter_severity": by_id.at[canon, "reporter_severity"],
            "reported_on": sub["_reported_dt"].min().strftime("%Y-%m-%d") if sub["_reported_dt"].notna().any()
            else by_id.at[canon, "reported_on"],
            "reports_merged": len(ordered),
            "duplicate_ids": ", ".join(ordered[1:]),
            "max_reporter_severity": max(sub["reporter_severity"], key=lambda s: SEVERITY_RANK.get(s, 0)),
            "missing_steps": not steps.strip(),
        })
    return pd.DataFrame(rows)


def rate_bugs(unique_df, call_llm, system_prompt, batch_size=6, progress=None):
    """AI severity + justification + developer summary. Sends only the columns the prompt needs.

    Returns (ratings, issues): ratings[bug_id] = {ai_severity, severity_reason, summary}.
    """
    ratings: dict[str, dict] = {}
    issues: list[str] = []
    records = unique_df.to_dict("records")
    batches = list(_batches(records, batch_size))
    for n, batch in batches:
        payload = [{"bug_id": r["bug_id"], "module": r["module"], "title": r["title"],
                    "steps": _steps_for_prompt(r["steps"], 400),
                    "reporter_severity": r["reporter_severity"],
                    "merged_reports": int(r["reports_merged"])} for r in batch]
        try:
            data = parse_json_object(call_llm(system_prompt, json.dumps({"bugs": payload}, ensure_ascii=False)))
        except FatalAIError:
            raise
        except Exception as exc:
            issues.append(f"Severity/summary, batch {n}/{len(batches)} failed: {exc}")
            if progress:
                progress(n, len(batches))
            continue
        valid_ids = {r["bug_id"] for r in batch}
        bad = 0
        for item in data["results"]:
            if not isinstance(item, dict):
                bad += 1
                continue
            sev = str(item.get("ai_severity", "")).strip().title()
            summary = str(item.get("summary", "")).strip()
            if item.get("bug_id") not in valid_ids or sev not in SEVERITIES or not summary:
                bad += 1
                continue
            ratings[item["bug_id"]] = {"ai_severity": sev,
                                       "severity_reason": str(item.get("severity_reason", "")).strip(),
                                       "summary": summary}
        if bad:
            issues.append(f"Severity/summary, batch {n}: ignored {bad} invalid AI answer(s).")
        if progress:
            progress(n, len(batches))
    unrated = [r["bug_id"] for r in records if r["bug_id"] not in ratings]
    if unrated:
        issues.append(f"{len(unrated)} bug(s) have no valid AI severity/summary (shown as 'Not rated').")
    return ratings, issues


# --------------------------------------------------------------------------- #
# 7. Output tables (all counts/sorting by pandas)
# --------------------------------------------------------------------------- #
def build_priority_table(unique_df: pd.DataFrame, ratings: dict) -> pd.DataFrame:
    """Prioritised unique bugs. Reporter and AI severity sit side by side; reporter's is never overwritten."""
    t = unique_df.copy()
    t["ai_severity"] = t["bug_id"].map(lambda b: ratings.get(b, {}).get("ai_severity", "Not rated"))
    t["severity_reason"] = t["bug_id"].map(lambda b: ratings.get(b, {}).get("severity_reason", ""))
    t["summary"] = t["bug_id"].map(lambda b: ratings.get(b, {}).get("summary", ""))

    rep_rank = t["reporter_severity"].map(SEVERITY_RANK)
    ai_rank = t["ai_severity"].map(SEVERITY_RANK)
    t["severity_check"] = "Same"
    t.loc[ai_rank.isna(), "severity_check"] = "Not rated"
    t.loc[(ai_rank > rep_rank), "severity_check"] = "AI higher"
    t.loc[(ai_rank < rep_rank), "severity_check"] = "AI lower"
    t.loc[ai_rank.notna() & rep_rank.isna(), "severity_check"] = "Reporter unknown"

    # Sort key: AI severity when available, else the reporter's; then more reports; then older bug first.
    t["_sort_rank"] = ai_rank.fillna(rep_rank).fillna(0)
    t = t.sort_values(["_sort_rank", "reports_merged", "reported_on"], ascending=[False, False, True],
                      kind="stable").reset_index(drop=True)
    t.insert(0, "priority", range(1, len(t) + 1))
    cols = ["priority", "bug_id", "module", "title", "reporter_severity", "ai_severity", "severity_check",
            "severity_reason", "summary", "reports_merged", "duplicate_ids", "missing_steps", "reported_on"]
    return t[cols]


def build_groups_table(df: pd.DataFrame, groups: list[list[str]], confirmed: list[dict]) -> pd.DataFrame:
    """Only groups with 2+ reports (the duplicate groups), with the AI's reasons as evidence."""
    by_id = df.set_index("bug_id")
    rows = []
    for members in groups:
        if len(members) < 2:
            continue
        ordered = order_group(df, members)
        member_set = set(ordered)
        evidence = [f"{p['a_id']} ~ {p['b_id']}: {p['reason'] or '(no reason given)'}"
                    for p in confirmed if p["a_id"] in member_set]
        rows.append({"module": by_id.at[ordered[0], "module"], "kept_bug_id": ordered[0],
                     "reports": len(ordered), "bug_ids": ", ".join(ordered),
                     "titles": " | ".join(dict.fromkeys(by_id.at[m, "title"] for m in ordered)),
                     "ai_reasons": " ; ".join(evidence)})
    out = pd.DataFrame(rows, columns=["module", "kept_bug_id", "reports", "bug_ids", "titles", "ai_reasons"])
    if len(out):
        out = out.sort_values(["reports", "module"], ascending=[False, True]).reset_index(drop=True)
        out.insert(0, "group", [f"DG-{i:02d}" for i in range(1, len(out) + 1)])
    return out


def build_decisions_table(pairs: list[dict], decisions: dict, df: pd.DataFrame) -> pd.DataFrame:
    """Every candidate pair with the AI's verdict - used to manually verify duplicate decisions."""
    by_id = df.set_index("bug_id")
    rows = []
    for p in pairs:
        d = decisions.get(p["pair_id"])
        rows.append({"pair_id": p["pair_id"], "module": p["module"],
                     "bug_a": p["a_id"], "title_a": by_id.at[p["a_id"], "title"],
                     "bug_b": p["b_id"], "title_b": by_id.at[p["b_id"], "title"],
                     "title_score": p["title_score"], "steps_score": p["steps_score"],
                     "ai_says_duplicate": "No valid answer" if d is None else ("Yes" if d["is_duplicate"] else "No"),
                     "ai_reason": "" if d is None else d["reason"]})
    return pd.DataFrame(rows, columns=["pair_id", "module", "bug_a", "title_a", "bug_b", "title_b",
                                        "title_score", "steps_score", "ai_says_duplicate", "ai_reason"])


def summary_metrics(df: pd.DataFrame, priority: pd.DataFrame, groups_table: pd.DataFrame) -> dict:
    """Headline numbers - computed with pandas only, never by the LLM."""
    return {
        "total_reports": int(len(df)),
        "unique_bugs": int(len(priority)),
        "duplicates_removed": int(len(df) - len(priority)),
        "duplicate_groups": int(len(groups_table)),
        "ai_severity_counts": priority["ai_severity"].value_counts().to_dict(),
        "severity_disagreements": int(priority["severity_check"].isin(["AI higher", "AI lower"]).sum()),
        "missing_steps": int(priority["missing_steps"].sum()),
    }
