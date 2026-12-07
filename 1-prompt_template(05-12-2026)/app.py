"""Bug Report Deduplicator & Prioritizer  (Streamlit + Groq API + Pandas)

Run locally:  streamlit run app.py
All logic (module rule, difflib candidates, grouping, validation) is in core.py.
All prompts are in prompts/.  The API key is read from st.secrets or .env - never hardcoded.
"""
import os
import time
from pathlib import Path

import pandas as pd
import streamlit as st

import core

try:  # optional: lets a local .env file work
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

MODEL = "openai/gpt-oss-20b"  # model required by the T.I.M.E. guide, called only through the Groq API
SAMPLE_CSV = Path(__file__).parent / "data" / "bug_reports.csv"
PROMPT_FILES = {"v1 (baseline)": "duplicate_check.txt", "v2 (near-miss rule added)": "duplicate_check_v2.txt"}

st.set_page_config(page_title="Bug Report Deduplicator & Prioritizer", page_icon="🐞", layout="wide")


# --------------------------------------------------------------------------- #
# Groq plumbing
# --------------------------------------------------------------------------- #
def get_api_key():
    """st.secrets (Streamlit Cloud / local secrets.toml) first, then environment / .env."""
    try:
        key = st.secrets.get("GROQ_API_KEY")  # raises if no secrets file exists locally
    except Exception:
        key = None
    return key or os.getenv("GROQ_API_KEY")


def make_call_llm(api_key: str, pause: float = 0.5):
    """Return call(system_prompt, user_payload) -> raw text, with retry on rate limits."""
    import groq

    client = groq.Groq(api_key=api_key)

    def call(system_prompt: str, user_payload: str) -> str:
        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_payload}]
        for attempt in range(4):
            try:
                try:
                    resp = client.chat.completions.create(
                        model=MODEL, messages=messages, temperature=0, max_tokens=4096,
                        response_format={"type": "json_object"},
                        extra_body={"reasoning_effort": "low"},
                    )
                except groq.BadRequestError:  # model/SDK may not accept the extras -> plain request
                    resp = client.chat.completions.create(
                        model=MODEL, messages=messages, temperature=0, max_tokens=4096)
                time.sleep(pause)
                return resp.choices[0].message.content or ""
            except groq.AuthenticationError:
                raise core.FatalAIError("Groq rejected the API key (GROQ_API_KEY). Check the key and try again.")
            except groq.APIConnectionError:
                raise core.FatalAIError("Could not reach the Groq API. Check your internet connection.")
            except groq.RateLimitError:
                if attempt == 3:
                    raise RuntimeError("Groq rate limit reached. Wait a minute, or lower 'Max pairs to verify'.")
                time.sleep(15 * (attempt + 1))
        raise RuntimeError("Groq did not return a response.")

    return call


# --------------------------------------------------------------------------- #
# Data loading
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False)
def cached_candidates(df, title_threshold, steps_threshold, max_pairs):
    return core.find_candidate_pairs(df, title_threshold, steps_threshold, max_pairs)


def read_csv_safely(source):
    """Return (DataFrame, None) or (None, error message)."""
    try:
        return pd.read_csv(source, dtype=str, keep_default_na=False), None
    except pd.errors.EmptyDataError:
        return None, "The file is empty. Please upload a CSV that contains bug reports."
    except (pd.errors.ParserError, UnicodeDecodeError):
        return None, "This does not look like a valid CSV file. Please upload bug_reports.csv."


# --------------------------------------------------------------------------- #
# UI
# --------------------------------------------------------------------------- #
st.title("🐞 Bug Report Deduplicator & Prioritizer")
st.caption("Upload a bug export → find true duplicates (never across modules) → get a prioritised, "
           "developer-ready list. Duplicate checks and severity are done by AI; every count and sort is done by pandas.")

with st.sidebar:
    st.header("Settings")
    st.write(f"**Model:** `{MODEL}` (Groq)")
    prompt_label = st.selectbox("Duplicate-check prompt", list(PROMPT_FILES), help="Used for the one prompt-change experiment.")
    title_threshold = st.slider("Title similarity threshold", 0.30, 0.95, 0.60, 0.05,
                                help="difflib ratio. A pair becomes a candidate if titles are this similar...")
    steps_threshold = st.slider("Steps similarity threshold", 0.50, 1.00, 0.80, 0.05,
                                help="...or if both bugs have steps that are at least this similar.")
    max_pairs = st.slider("Max pairs to verify with AI", 10, 400, 200, 10,
                          help="Caps API calls. Highest-similarity pairs are checked first.")

st.subheader("1. Upload your bug export")
use_sample = st.checkbox("Use the sample dataset (data/bug_reports.csv)", value=True)
uploaded = st.file_uploader("…or upload your own CSV", type=["csv"])

source, source_name = None, None
if uploaded is not None:
    source, source_name = uploaded, uploaded.name
elif use_sample and SAMPLE_CSV.exists():
    source, source_name = SAMPLE_CSV, "data/bug_reports.csv"

if source is None:
    st.info("Upload a CSV, or tick the sample dataset box, to begin.")
    st.stop()

raw, err = read_csv_safely(source)
if err:
    st.error(err)
    st.stop()
try:
    df, data_warnings = core.validate_and_clean(raw)
except ValueError as exc:
    st.error(str(exc))
    st.stop()
for w in data_warnings:
    st.warning(w)

st.success(f"Loaded **{len(df)}** bug reports from `{source_name}`.")
st.dataframe(df[core.REQUIRED_COLUMNS], height=260)

pairs, total_candidates = cached_candidates(df, title_threshold, steps_threshold, max_pairs)
c1, c2, c3 = st.columns(3)
c1.metric("Modules", df["_module_key"].nunique())
c2.metric("Candidate duplicate pairs (same module only)", total_candidates)
c3.metric("Pairs the AI will check", len(pairs))
if total_candidates > len(pairs):
    st.warning(f"{total_candidates - len(pairs)} lower-similarity candidate pair(s) are over the cap and will not be checked.")

st.subheader("2. Run the AI analysis")
api_key = get_api_key()
if not api_key:
    st.error("GROQ_API_KEY not found. Add it to `.streamlit/secrets.toml` (local), a `.env` file, "
             "or the Secrets box on Streamlit Cloud.")

if st.button("▶ Find duplicates and prioritise", type="primary", disabled=not api_key):
    call_llm = make_call_llm(api_key)
    dup_prompt = core.load_prompt(PROMPT_FILES[prompt_label])
    sev_prompt = core.load_prompt("severity_summary.txt")
    issues, blocked_before, blocked_after = [], [], []
    try:
        id_to_module = df.set_index("bug_id")["_module_key"].to_dict()
        pairs_ok, blocked_before = core.apply_module_rule(pairs, id_to_module)  # module rule: BEFORE the AI step

        decisions = {}
        if pairs_ok:
            bar = st.progress(0.0, text="Checking candidate duplicates with AI…")
            decisions, i1 = core.classify_pairs(
                pairs_ok, df, call_llm, dup_prompt,
                progress=lambda n, t: bar.progress(n / t, text=f"Duplicate check: batch {n}/{t}"))
            issues += i1
            bar.empty()
        else:
            st.info("No candidate duplicate pairs found - every report is treated as unique.")

        confirmed, blocked_after = core.confirmed_pairs_after_module_rule(pairs_ok, decisions, df)  # AFTER the AI step
        groups = core.build_groups(df, confirmed)
        unique_df = core.build_unique_bugs(df, groups)

        bar = st.progress(0.0, text="Rating severity and writing summaries…")
        ratings, i2 = core.rate_bugs(
            unique_df, call_llm, sev_prompt,
            progress=lambda n, t: bar.progress(n / t, text=f"Severity & summaries: batch {n}/{t}"))
        issues += i2
        bar.empty()

        priority = core.build_priority_table(unique_df, ratings)
        groups_table = core.build_groups_table(df, groups, confirmed)
        st.session_state["result"] = {
            "priority": priority, "groups": groups_table,
            "decisions": core.build_decisions_table(pairs_ok, decisions, df),
            "metrics": core.summary_metrics(df, priority, groups_table),
            "issues": issues, "blocked_before": blocked_before, "blocked_after": blocked_after,
            "source": source_name, "prompt": prompt_label,
        }
    except core.FatalAIError as exc:
        st.error(str(exc))
    except Exception as exc:  # last-resort guard so the UI never shows a raw traceback
        st.error(f"Something went wrong while analysing the bugs: {exc}")

res = st.session_state.get("result")
if res:
    st.subheader("3. Results")
    st.caption(f"Data: `{res['source']}` · Duplicate prompt: {res['prompt']} · Model: `{MODEL}`")
    for msg in res["issues"]:
        st.warning(msg)

    m = res["metrics"]
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total reports", m["total_reports"])
    k2.metric("Unique bugs", m["unique_bugs"])
    k3.metric("Duplicates merged", m["duplicates_removed"])
    k4.metric("Duplicate groups", m["duplicate_groups"])
    sev_counts = m["ai_severity_counts"]
    st.write("**AI severity counts:** " + " · ".join(f"{s}: {sev_counts.get(s, 0)}" for s in ["Critical", "High", "Medium", "Low", "Not rated"])
             + f"  |  **Reporter vs AI disagreements:** {m['severity_disagreements']}")

    tab1, tab2, tab3 = st.tabs(["Prioritised unique bugs", "Duplicate groups", "AI decisions & safeguards"])

    with tab1:
        pr = res["priority"]
        f1, f2 = st.columns(2)
        mods = f1.multiselect("Filter by module", sorted(pr["module"].unique()))
        sevs = f2.multiselect("Filter by AI severity", [s for s in ["Critical", "High", "Medium", "Low", "Not rated"] if s in set(pr["ai_severity"])])
        view = pr
        if mods:
            view = view[view["module"].isin(mods)]
        if sevs:
            view = view[view["ai_severity"].isin(sevs)]
        st.dataframe(view, hide_index=True)
        st.caption("Reporter severity is never overwritten - the AI's rating is shown next to it. "
                   "Sorted by AI severity, then number of merged reports, then oldest first.")
        st.download_button("⬇ Download cleaned bug list (CSV)", pr.to_csv(index=False).encode("utf-8"),
                           file_name="cleaned_bug_list.csv", mime="text/csv")

    with tab2:
        gt = res["groups"]
        if gt.empty:
            st.info("No duplicate groups were confirmed.")
        else:
            st.dataframe(gt, hide_index=True)
            st.download_button("⬇ Download duplicate groups (CSV)", gt.to_csv(index=False).encode("utf-8"),
                               file_name="duplicate_groups.csv", mime="text/csv")

    with tab3:
        dec = res["decisions"]
        st.write(f"**Module-rule safeguard:** {len(res['blocked_before'])} pair(s) blocked before the AI step, "
                 f"{len(res['blocked_after'])} AI-confirmed pair(s) blocked after the AI step. "
                 "Bugs from different modules can never be grouped.")
        st.write("**Every AI duplicate decision** (use this to manually verify decisions):")
        st.dataframe(dec, hide_index=True)
        if len(dec) and st.button("🎲 Pick 10 random decisions to verify manually"):
            st.dataframe(dec.sample(min(10, len(dec))), hide_index=True)
        if len(dec):
            st.download_button("⬇ Download all AI decisions (CSV)", dec.to_csv(index=False).encode("utf-8"),
                               file_name="ai_duplicate_decisions.csv", mime="text/csv")

st.divider()
st.caption("⚠️ Responsible AI: AI duplicate and severity decisions can be wrong - a person should review them before "
           "bugs are closed or deprioritised. The reporter's original severity is always kept. Only the fields a "
           "step needs are sent to the model, and no real personal or confidential data should be uploaded.")
