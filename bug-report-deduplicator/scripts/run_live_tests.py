"""Run the 13 live test inputs against the real Groq API and write the results into test-log.md.

Usage (needs GROQ_API_KEY in .env or the environment):
    python scripts/run_live_tests.py

It runs the duplicate-check cases with BOTH prompt versions (v1 = baseline, v2 = the ONE prompt
change) so you can report honestly whether the change helped. Results are real model outputs -
read the failures and write your own explanation in README.md.
"""
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import core  # noqa: E402


def bug(i, module, title, steps, sev="High"):
    return {"bug_id": i, "module": module, "reported_on": "2026-10-01", "title": title, "steps": steps, "reporter_severity": sev}


# (name, bug A, bug B, expected is_duplicate)
DUP_CASES = [
    ("T1 paraphrased title, same steps", bug("A", "Login", "Unable to login with valid credentials", "1. Enter valid email+password 2. Click Login 3. Invalid credentials error"),
     bug("B", "Login", "Cannot log in using valid credentials", "1. Open login 2. Enter correct email and password 3. Click Login 4. Error 'Invalid credentials'"), True),
    ("T2 EDGE identical titles, different modules", bug("A", "Cart", "Coupon code not applied", "1. Enter SAVE10 in cart 2. Apply"),
     bug("B", "Payments", "Coupon code not applied", "1. Enter SAVE10 on payment page 2. Apply"), False),
    ("T3 same module, similar words, different cause", bug("A", "Payments", "Payment fails with valid credit card", "1. Enter valid card 2. Pay 3. Declined"),
     bug("B", "Payments", "Payment fails with valid UPI id", "1. Choose UPI 2. Enter valid UPI id 3. Pay 4. Fails"), False),
    ("T4 EDGE one bug has no steps, same symptom", bug("A", "Orders", "Order status stuck on Processing", "1. Place an order 2. Wait 3 days 3. Still Processing"),
     bug("B", "Orders", "Order status never changes from Processing", ""), True),
    ("T5 add vs remove", bug("A", "Cart", "Cannot add item to cart", "1. Open product 2. Click Add to Cart 3. Counter stays 0"),
     bug("B", "Cart", "Cannot remove item from cart", "1. Open cart 2. Click Remove 3. Nothing happens"), False),
    ("T6 reordered words", bug("A", "Search", "Search returns no results for valid keyword", "1. Search 'laptop' 2. 'No results found'"),
     bug("B", "Search", "No results shown when searching a valid keyword", "1. Type laptop 2. Press Enter 3. No results"), True),
    ("T7 PNG vs JPG", bug("A", "Profile", "Profile photo upload fails for PNG files", "1. Upload a .png 2. Upload failed"),
     bug("B", "Profile", "Profile photo upload fails for JPG files", "1. Upload a .jpg 2. Upload failed"), False),
    ("T8 password reset paraphrase", bug("A", "Login", "Password reset email not received", "1. Forgot password 2. Enter email 3. No email in 15 min"),
     bug("B", "Login", "Reset password email never arrives", "1. Click Forgot password 2. Submit email 3. Nothing arrives"), True),
    ("T9 push vs email notification", bug("A", "Notifications", "Push notification delayed by 10 minutes", "1. Trigger order update 2. Push arrives 10 min late"),
     bug("B", "Notifications", "Email notification not sent for order confirmation", "1. Place order 2. No email arrives"), False),
    ("T10 dark mode paraphrase", bug("A", "Settings", "Dark mode not saved after refresh", "1. Enable dark mode 2. Refresh 3. Light mode again"),
     bug("B", "Settings", "Theme preference not persisted after refresh", "1. Switch theme to dark 2. Reload page 3. Theme reset"), True),
]

TRIAGE_CASES = [
    ("T11 triage: normal bug -> valid JSON", bug("A", "Search", "Search is case sensitive", "1. Search 'Phone' 2. Search 'phone' 3. Results differ", "Low"), None),
    ("T12 EDGE triage: bug with no steps -> valid JSON, mentions missing steps", bug("A", "Orders", "Delivery date shows in wrong format", "", "Low"), None),
    ("T13 triage: customer charged twice -> High or Critical", bug("A", "Payments", "Customer charged twice for single order", "1. Pay by card 2. Bank shows two debits", "Medium"), {"High", "Critical"}),
]


def frame(rows):
    df, _ = core.validate_dataframe(pd.DataFrame(rows))
    return df


def run_dup(llm, version):
    prompt = core.load_prompt(f"duplicate_check_{version}")
    out = []
    for name, a, b, expected in DUP_CASES:
        df = frame([a, b])
        try:
            r = core.confirm_pair(llm, prompt, df.iloc[0], df.iloc[1])
            got, reason, status = r["is_duplicate"], r["reason"], "PASS" if r["is_duplicate"] == expected else "FAIL"
            if r["source"] == "module_rule":
                reason = "(module rule, no API call) " + reason
        except core.AIError as e:
            got, reason, status = None, f"AI ERROR: {e}", "FAIL"
        out.append((name, expected, got, status, reason))
        time.sleep(0.5)
    return out


def run_triage(llm):
    prompt = core.load_prompt("triage")
    out = []
    for name, b, allowed in TRIAGE_CASES:
        df = frame([b])
        try:
            r = core.triage_bug(llm, prompt, df.iloc[0], 0)
            ok = allowed is None or r["ai_severity"] in allowed
            if "no steps" in name:
                ok = ok and "step" in r["developer_summary"].lower()
            out.append((name, r["ai_severity"], "PASS" if ok else "FAIL", r["developer_summary"][:140]))
        except core.AIError as e:
            out.append((name, "-", "FAIL", f"AI ERROR: {e}"))
        time.sleep(0.5)
    return out


def table(rows, header):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        lines.append("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ") for x in r) + " |")
    return "\n".join(lines)


def main():
    llm = core.GroqLLM(core.get_api_key(), model=core.DEFAULT_MODEL)
    res = {v: run_dup(llm, v) for v in ("v1", "v2")}
    tri = run_triage(llm)
    p1, p2 = (sum(r[3] == "PASS" for r in res[v]) for v in ("v1", "v2"))
    pt = sum(r[2] == "PASS" for r in tri)

    md = [f"_Run on {time.strftime('%Y-%m-%d %H:%M')} with model `{core.DEFAULT_MODEL}`, temperature 0._", ""]
    for v, label in (("v1", "BASELINE prompt (duplicate_check_v1)"), ("v2", "IMPROVED prompt (duplicate_check_v2)")):
        md += [f"### Duplicate check - {label}", "",
               table([(n, e, g, s, rsn) for n, e, g, s, rsn in res[v]], ["Test", "Expected dup?", "AI said", "Result", "AI reason"]), ""]
    md += ["### Triage (severity + summary)", "", table(tri, ["Test", "AI severity", "Result", "Summary (first 140 chars)"]), "",
           "### Summary", "",
           f"- Duplicate check v1: **{p1}/10** passed", f"- Duplicate check v2: **{p2}/10** passed",
           f"- Triage: **{pt}/3** passed", "",
           f"- Change v1 -> v2: **{p2 - p1:+d}** test(s). " + ("The change helped." if p2 > p1 else "The change did NOT improve the score." if p2 <= p1 else ""),
           "", "_Now copy these numbers into README.md and write your own explanation of each FAIL._"]

    log = ROOT / "test-log.md"
    marker = "<!-- LIVE-RESULTS -->"
    text = log.read_text(encoding="utf-8")
    head = text.split(marker)[0]
    log.write_text(head + marker + "\n" + "\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\nWritten to {log}")


if __name__ == "__main__":
    try:
        main()
    except core.AIError as e:
        sys.exit(f"Error: {e}")
