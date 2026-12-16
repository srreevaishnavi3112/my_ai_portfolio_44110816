# AI-made slide outline: Demo of my mini-project (AI-42)

1. **Title:** Bug Report Deduplicator & Prioritizer: Sree Vaishnavi G.V.
2. **Problem:** the same bug is reported many times in different words, so developers waste time and cannot see what matters most
3. **Solution:** upload a bug CSV, get duplicates grouped and unique bugs ranked by severity with a developer summary
4. **How it works:** upload and validate, similarity pre-filter in the same module, AI confirms duplicates, group, AI triage, pandas ranking
5. **The critical rule:** bugs from different modules are never duplicates, enforced three times in Python (before, during and after the AI step)
6. **Live demo:** sample CSV of 103 reports, run the analysis, show the three tabs and the downloads
7. **Testing and improvement:** tests run, failures and why, prompt v1 vs v2 result (numbers from `test-log.md`)
8. **Responsible AI:** original severity never overwritten, AI output validated, only needed data sent, 10 decisions checked by hand, no keys in code
9. **What I learned and next steps**

## What I verified
- [ ] Numbers on slide 7 match `test-log.md`
- [ ] Every claim on slide 8 is true for my app
