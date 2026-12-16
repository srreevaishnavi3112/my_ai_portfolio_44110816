# AI-made summary: Assignment AI-42 (Bug Report Deduplicator & Prioritizer)

**Source:** the AI-42 assignment PDF from T.I.M.E. (2 pages)

**Summary**
The assignment asks for a Streamlit app that helps QA leads clean up a bug export. The user uploads a CSV (at least 100 rows, with columns bug_id, module, reported_on, title, steps and reporter_severity). The app groups likely duplicates by module and title similarity using difflib, then uses the Groq API to confirm real duplicates, assign a severity with a justification, and write a developer-ready summary for each unique bug. The output is a duplicate-groups view, a prioritised table of unique bugs, and a downloadable cleaned list.

One rule is critical: bugs from different modules can never be duplicates, and it must be enforced in Python before and after the AI step. Other constraints: the API key comes from `st.secrets` or `.env` and is never committed, all counts and filters are computed with pandas, only the needed rows and columns are sent to the AI, and errors must show clear messages.

For testing, at least 10 inputs are recorded in `test-log.md`, including identical titles in different modules and a bug with no steps. One prompt change must be re-tested and reported honestly. Reporter and AI severity are shown side by side, and 10 duplicate decisions are verified manually. Submission needs a GitHub repo (app.py, requirements.txt, data/, prompts/, .env.example, commit history), a live Streamlit Cloud link, and a README with the listed sections.

## What I verified
- [ ] Compared each sentence of the summary with the PDF
- [ ] Checked the dataset columns and the 100-row minimum
- [ ] Checked the submission list against the PDF's section 07
