"""Bug Report Deduplicator & Prioritizer - Streamlit app (T.I.M.E. Generative AI, AI-42)."""
from pathlib import Path

import pandas as pd
import streamlit as st

import core

SAMPLE_PATH = Path(__file__).parent / "data" / "bug_reports.csv"

st.set_page_config(page_title="Bug Report Deduplicator & Prioritizer", page_icon="🐞", layout="wide")
st.title("🐞 Bug Report Deduplicator & Prioritizer")
st.caption("Upload a bug export → duplicates are grouped (same module only) → unique bugs are ranked by severity.")

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.header("Settings")
    model = st.text_input("Groq model", value=core.DEFAULT_MODEL)
    prompt_version = st.selectbox("Duplicate-check prompt", ["v1", "v2"], index=0,
                                  help="v2 is the improved prompt - see README / test-log.md")
    threshold = st.slider("Title similarity threshold", 0.30, 0.95, 0.50, 0.05,
                          help="Lower = more candidate pairs sent to the AI (higher recall, more API calls).")
    max_pairs = st.slider("Max pairs sent to AI", 10, 300, 150, 10)
    st.info("Bugs from **different modules** are never marked as duplicates.")

# ------------------------------------------------------------------ upload
uploaded = st.file_uploader("Upload bug_reports.csv", type=["csv"])
use_sample = st.checkbox("Use the bundled sample CSV (data/bug_reports.csv)", value=False)

raw = None
if uploaded is not None:
    try:
        raw = pd.read_csv(uploaded)
    except pd.errors.EmptyDataError:
        st.error("The uploaded file is empty. Please upload a CSV with bug reports.")
    except Exception as e:  # malformed CSV, wrong encoding, ...
        st.error(f"Could not read this file as a CSV: {e}")
elif use_sample:
    raw = pd.read_csv(SAMPLE_PATH)

if raw is None:
    st.info("Upload a CSV with columns: " + ", ".join(core.REQUIRED_COLUMNS))
    st.stop()

try:
    df, warnings = core.validate_dataframe(raw)
except core.DataError as e:
    st.error(str(e))
    st.stop()
for w in warnings:
    st.warning(w)

st.subheader("1. Data preview")
st.dataframe(df.drop(columns=["module_key"]))
cands_preview = core.candidate_pairs(df, threshold)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Bug reports", len(df))
c2.metric("Modules", df["module"].nunique())
c3.metric("Reports without steps", int((df["steps"] == "").sum()))
c4.metric("Candidate duplicate pairs", len(cands_preview))
if len(cands_preview) > max_pairs:
    st.warning(f"{len(cands_preview) - max_pairs} lowest-similarity pair(s) will not be sent to the AI (limit: {max_pairs}).")

# ------------------------------------------------------------------ run
st.subheader("2. Analyse")
if st.button("Run duplicate detection and prioritisation", type="primary"):
    api_key = core.get_api_key(st.secrets)
    try:
        llm = core.GroqLLM(api_key, model=model)
        dup_prompt = core.load_prompt(f"duplicate_check_{prompt_version}")
        triage_prompt = core.load_prompt("triage")
        bar = st.progress(0.0, text="Starting...")
        result = core.run_pipeline(
            df, llm, dup_prompt, triage_prompt, threshold, max_pairs,
            progress=lambda f, m: bar.progress(min(1.0, f), text=m),
        )
        bar.empty()
        st.session_state["result"] = result
    except core.AIError as e:
        st.error(f"AI error: {e}")
    except FileNotFoundError as e:
        st.error(str(e))

result = st.session_state.get("result")
if not result:
    st.stop()

groups, unique, decisions = result["groups"], result["unique"], result["decisions"]
if result["errors"]:
    with st.expander(f"⚠️ {len(result['errors'])} AI call(s) failed or returned invalid output"):
        for err in result["errors"]:
            st.write("•", err)
if result["skipped_pairs"]:
    st.warning(f"{result['skipped_pairs']} candidate pair(s) were not checked because of the max-pairs limit.")
if decisions.empty:
    st.info("No candidate duplicate pairs were found, so every bug is unique.")

# all numbers below are computed with pandas
st.subheader("3. Results")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Total reports", len(groups))
m2.metric("Unique bugs", len(unique))
m3.metric("Duplicate reports removed", int((~groups["is_canonical"]).sum()))
m4.metric("Severity changed by AI", int(unique["severity_differs"].sum()))

tab_unique, tab_groups, tab_audit = st.tabs(["Prioritised unique bugs", "Duplicate groups", "AI decisions (audit)"])

with tab_unique:
    f1, f2 = st.columns(2)
    mods = f1.multiselect("Filter by module", sorted(unique["module"].unique()))
    sevs = f2.multiselect("Filter by AI severity", core.SEVERITIES + ["Unknown"])
    view = unique
    if mods:
        view = view[view["module"].isin(mods)]
    if sevs:
        view = view[view["ai_severity"].isin(sevs)]
    st.caption("Reporter severity and AI severity are shown side by side; the original is never overwritten.")
    st.dataframe(view.drop(columns=["steps"]))
    for _, r in view.head(10).iterrows():
        with st.expander(f"#{r['priority']} {r['bug_id']} · {r['module']} · {r['title']}  →  AI: {r['ai_severity']} (reporter: {r['reporter_severity']})"):
            st.markdown(f"**Developer summary:** {r['developer_summary']}")
            st.markdown(f"**Why this severity:** {r['ai_justification']}")
            if r["duplicate_ids"]:
                st.markdown(f"**Duplicate reports:** {r['duplicate_ids']}")
    export = unique.copy()
    export["reported_on"] = export["reported_on"].dt.strftime("%Y-%m-%d")
    st.download_button("⬇️ Download cleaned bug list (CSV)", export.to_csv(index=False).encode("utf-8"),
                       file_name="cleaned_bug_list.csv", mime="text/csv")

with tab_groups:
    multi = groups[groups["group_size"] > 1]
    if multi.empty:
        st.info("No duplicates were confirmed.")
    for gid, g in multi.groupby("group_id"):
        canon = g[g["is_canonical"]].iloc[0]
        with st.expander(f"{gid} · {canon['module']} · {len(g)} reports · {canon['title']}"):
            st.dataframe(g[["bug_id", "title", "reported_on", "reporter_severity", "is_canonical"]])
            ids = set(g["bug_id"])
            why = decisions[decisions["id_a"].isin(ids) & decisions["id_b"].isin(ids) & decisions["is_duplicate"]]
            for _, d in why.iterrows():
                st.write(f"• {d['id_a']} ↔ {d['id_b']} (similarity {d['similarity']}): {d['reason']}")
    dup_export = groups.copy()
    dup_export["reported_on"] = dup_export["reported_on"].dt.strftime("%Y-%m-%d")
    st.download_button("⬇️ Download all reports with group ids (CSV)",
                       dup_export.drop(columns=["module_key"]).to_csv(index=False).encode("utf-8"),
                       file_name="bug_groups.csv", mime="text/csv")

with tab_audit:
    st.caption("Every candidate pair, the AI decision and its reason - use this to manually verify 10 decisions.")
    st.dataframe(decisions)
    st.download_button("⬇️ Download AI decisions (CSV)", decisions.to_csv(index=False).encode("utf-8"),
                       file_name="ai_decisions.csv", mime="text/csv")
