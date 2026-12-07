"""Score the AI's duplicate decisions against the answer key (for test-log.md and the prompt re-test).

1. In the app, run the analysis, open the tab "AI decisions & safeguards" and click
   "Download all AI decisions (CSV)"  ->  ai_duplicate_decisions.csv
2. Run:   python evaluate.py ai_duplicate_decisions.csv
The answer key (data/bug_reports_answer_key.csv) is used ONLY here, never by the app.
"""
import sys

import pandas as pd

path = sys.argv[1] if len(sys.argv) > 1 else "ai_duplicate_decisions.csv"
key = pd.read_csv("data/bug_reports_answer_key.csv").set_index("bug_id")["true_group"].to_dict()
dec = pd.read_csv(path)

dec = dec[dec["ai_says_duplicate"].isin(["Yes", "No"])].copy()
dec["truth"] = [key[a] == key[b] for a, b in zip(dec["bug_a"], dec["bug_b"])]
dec["ai"] = dec["ai_says_duplicate"] == "Yes"

tp = int((dec["ai"] & dec["truth"]).sum())
fp = int((dec["ai"] & ~dec["truth"]).sum())
fn = int((~dec["ai"] & dec["truth"]).sum())
tn = int((~dec["ai"] & ~dec["truth"]).sum())
ids = list(key)
all_true = sum(1 for i, a in enumerate(ids) for b in ids[i + 1:] if key[a] == key[b])

print(f"Pairs the AI decided : {len(dec)}")
print(f"True duplicates found (TP): {tp}   Wrong merges (FP): {fp}   Missed in shortlist (FN): {fn}   Correct 'not duplicate' (TN): {tn}")
print(f"Duplicate PRECISION  : {tp / (tp + fp):.1%}" if tp + fp else "Duplicate PRECISION  : n/a (AI confirmed nothing)")
print(f"Recall on shortlist  : {tp / (tp + fn):.1%}" if tp + fn else "Recall on shortlist  : n/a")
print(f"Recall on ALL true duplicate pairs in the dataset: {tp / all_true:.1%} (pairs difflib never shortlisted count as missed)")
if fp:
    print("\nWrong merges (false positives) - read these first:")
    print(dec[dec["ai"] & ~dec["truth"]][["bug_a", "title_a", "bug_b", "title_b", "ai_reason"]].to_string(index=False))
