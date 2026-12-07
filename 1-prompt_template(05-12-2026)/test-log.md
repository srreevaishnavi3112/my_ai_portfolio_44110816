# test-log.md — Bug Report Deduplicator & Prioritizer (AI-42)

Model: `openai/gpt-oss-20b` (Groq). Dataset: `data/bug_reports.csv` (110 synthetic reports, 6 modules).

There are two parts, because they test two different things:

* **Part A – Logic tests (offline).** Our Python code (validation, module rule, grouping, handling of bad AI output, sorting) tested with *fake* AI functions. Run with `python tests/test_logic.py`. **These results are real and already recorded.**
* **Part B – Live AI tests (needs your Groq key).** How the *real model* behaves in the running app. **Fill the Pass/Fail column yourself after running the app** — do not copy results you did not see.

---

## Part A – Logic tests (run: 17 / 17 passed)

| # | Test | Type | Result |
|---|------|------|--------|
| t01 | CSV with wrong columns -> clear error naming the missing columns | normal | PASS |
| t02 | Empty file / no rows -> clear "file is empty" error | edge | PASS |
| t03 | Sample dataset has >=100 rows, unique bug_id, all 6 columns, valid severities | normal | PASS |
| t04 | difflib candidate pairs never cross modules (on all 110 rows) | module rule | PASS |
| t05 | **Identical titles in different modules** ("App crashes on submit" x3) never become candidates; a forged cross-module "duplicate" is blocked after the AI step | module rule / edge | PASS |
| t06 | A forged cross-module pair is stripped before the AI call (never sent / accepted) | module rule | PASS |
| t07 | **Bug with no steps**: no crash, and the AI is told `(no steps provided)` | edge | PASS |
| t08 | AI returns non-JSON text -> issue shown, nothing crashes, no duplicates invented | error handling | PASS |
| t09 | AI returns unknown pair_id / invalid true-false / junk items -> ignored and reported | error handling | PASS |
| t10 | AI returns an invalid severity -> "Not rated"; reporter severity untouched | responsible AI | PASS |
| t11 | JSON wrapped in ```json fences, or a bare list, still parses | error handling | PASS |
| t12 | Full pipeline with a perfect fake AI: no group mixes two real bugs, every group is single-module, totals = unique + merged | end-to-end | PASS |
| t13 | difflib shortlist recall vs answer key >= 90% (measured 93.3%: 139/149 true duplicate pairs shortlisted) | candidate search | PASS |
| t14 | No-steps duplicate merges into its group and the merged bug keeps real steps; a standalone no-steps bug is flagged `missing_steps` | edge | PASS |
| t15 | Priority sorting (AI severity, then merged reports) and "AI higher/lower" flag; original reporter severity kept | sorting | PASS |
| t16 | Bad API key / no connection (fatal error) stops the run instead of being swallowed | error handling | PASS |
| t17 | Messy CSV: mixed-case headers, blank ids, repeated ids, bad severity -> cleaned with warnings | edge | PASS |

> What Part A does **not** prove: that the real model judges duplicates well. That is Part B.

---

## Part B – Live tests in the running app (you fill this in)

Run the app (`streamlit run app.py` or the live link), then try each input. Mark **Pass** or **Fail** honestly and add a note.

| # | Input / action | Expected result | Actual result (Pass/Fail) | Notes |
|---|----------------|-----------------|---------------------------|-------|
| 1 | Tick the sample dataset box | 110 rows previewed, no errors | | |
| 2 | Upload a CSV with different columns (e.g. name, price) | Red error listing the missing columns | | |
| 3 | Upload a completely empty CSV file | Red error "file is empty" | | |
| 4 | Run on sample; look for BUG0106 (Login), BUG0107 (Payments), BUG0108 (Cart) — all titled "App crashes on submit" | None of the three is merged with another of the three (each stays inside its own module) | | module rule |
| 5 | Find the group containing BUG0001 ("Login fails with correct password") | BUG0001–BUG0004 and the no-steps BUG0109 are in one group | | no-steps duplicate |
| 6 | Find BUG0110 ("Search page looks weird", no steps) | Stays unique; summary says steps are missing and does **not** invent steps | | no-steps edge |
| 7 | Find BUG0008–BUG0011 (login button misaligned) and BUG0012 (login button disabled) | BUG0008–BUG0011 grouped together; BUG0012 is **not** in that group | | near-miss |
| 8 | Priority table, filter module = Payments, find the "charged twice" bug | AI severity Critical or High; the reporter severity column is shown next to it and is unchanged | | side by side |
| 9 | Remove the API key (or use a wrong one) and click Run | Clear red message; app does not crash | | |
| 10 | Click "Download cleaned bug list" | CSV has one row per unique bug; `reports_merged` adds up to 110 | | counts by pandas |

### Manual verification of 10 duplicate decisions (required)
In the tab **AI decisions & safeguards** click "Pick 10 random decisions", read the two titles/steps yourself, and record whether you agree.

| # | Pair (bug_a ~ bug_b) | AI said | I think | Agree? |
|---|----------------------|---------|---------|--------|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |
| 6 | | | | |
| 7 | | | | |
| 8 | | | | |
| 9 | | | | |
| 10 | | | | |

---

## Prompt improvement and re-test (ONE change)

**Change:** v1 -> v2 adds one rule to `prompts/duplicate_check_v2.txt`: same screen/control but *different observed problem* is NOT a duplicate (e.g. "button misaligned" vs "button disabled").

**How to measure (same data, same settings, only the prompt differs):**
1. Sidebar -> Duplicate-check prompt = **v1** -> Run -> download `ai_duplicate_decisions.csv` -> `python evaluate.py ai_duplicate_decisions.csv`
2. Switch to **v2** -> Run -> download again -> `python evaluate.py ai_duplicate_decisions.csv`

| Prompt | Pairs decided | Wrong merges (FP) | Missed (FN) | Precision | Recall on shortlist |
|--------|---------------|-------------------|-------------|-----------|---------------------|
| v1 (baseline) | | | | | |
| v2 | | | | | |

**Honest conclusion (2 lines — write what you actually saw, even if v2 did not help):**

> _TO FILL after your live run._
