# Individual AI Mini-Project: Bug Report Deduplicator & Prioritizer (AI-42)

**Live app:** https://bug-report-deduplicator.streamlit.app
**Code:** [bug-report-deduplicator](../bug-report-deduplicator) (full source, README, prompts, data, tests)

## Problem
QA teams get many bug reports describing the same defect in different words, so developers waste time on duplicates and cannot see what matters most.

## Solution (what the AI does, step by step)
1. Python groups candidate duplicates inside each module using `difflib` title similarity.
2. The AI confirms whether each candidate pair is a true duplicate and returns JSON with a reason.
3. Confirmed pairs are merged into groups (module rule enforced again in Python).
4. The AI gives each unique bug a severity with a justification and a developer-ready summary.
5. Pandas ranks the unique bugs and computes all counts.

Prompts: [`duplicate_check_v1.txt`, `duplicate_check_v2.txt`, `triage.txt`](../bug-report-deduplicator/prompts)

## Working demo
Input: `bug_reports.csv` (103 synthetic reports, 8 modules). Output: prioritised unique-bug table, duplicate groups, AI decision audit, and CSV downloads.

<!-- RESULTS-START -->
## Testing
Not filled in yet: run the live tests, then run `python fill_results.py <path to test-log.md>` (see the portfolio instructions).
<!-- RESULTS-END -->

## Responsible AI
Reporter and AI severity are shown side by side and never overwritten; AI output is validated and failures never merge bugs; only needed columns are sent; sample data is synthetic; the API key is stored only in `.env` and Streamlit Secrets.
