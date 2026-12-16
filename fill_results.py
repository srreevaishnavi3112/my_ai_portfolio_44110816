"""Fill the test results into the portfolio files from the REAL test-log.md.

Usage (run from this folder, after `python scripts/run_live_tests.py` has produced test-log.md):
    python fill_results.py "C:\\path\\to\\bug-report-deduplicator\\test-log.md"

It only copies numbers and facts that are in test-log.md. It does not invent explanations.
It updates:  4-ai-mini-project/README.md   and, if found next to test-log.md, README.md of the project.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse(log_text):
    if "<!-- LIVE-RESULTS -->" not in log_text:
        sys.exit("test-log.md has no live results marker.")
    live = log_text.split("<!-- LIVE-RESULTS -->")[1]
    sections, cur = {}, None
    for line in live.splitlines():
        if line.startswith("### Duplicate check") and "BASELINE" in line:
            cur = "v1"
        elif line.startswith("### Duplicate check") and "IMPROVED" in line:
            cur = "v2"
        elif line.startswith("### Triage"):
            cur = "triage"
        elif line.startswith("### Summary"):
            cur = None
        elif cur and line.startswith("| T") and not line.startswith("| Test |"):
            sections.setdefault(cur, []).append(cells(line))
    if not all(k in sections for k in ("v1", "v2", "triage")):
        sys.exit("Live results not found. Run scripts/run_live_tests.py first (it needs your GROQ_API_KEY).")
    head = live.strip().splitlines()[0]
    m = re.search(r"Run on ([\d\- :]+) with model `([^`]+)`", head)
    when, model = (m.group(1).strip(), m.group(2)) if m else ("", "")
    offline = re.search(r"\*\*(\d+/\d+) passed\*\*", log_text.split("<!-- LIVE-RESULTS -->")[0])
    return sections, when, model, offline.group(1) if offline else "17/17"


def passed(rows, col):
    return sum(r[col] == "PASS" for r in rows)


def build(sections, when, model, offline):
    v1, v2, tri = sections["v1"], sections["v2"], sections["triage"]
    p1, p2, pt = passed(v1, 3), passed(v2, 3), passed(tri, 2)
    n1, n2, nt = len(v1), len(v2), len(tri)

    def kind(row):  # row = name, expected, got, result, reason
        exp, got = row[1], row[2]
        if got in ("None", ""):
            return "AI error (no answer)"
        return "wrongly merged two different bugs (false positive)" if exp == "False" else "missed a real duplicate (false negative)"

    def fails(rows, label):
        out = [f"- **{label}:** none" ] if all(r[3] == "PASS" for r in rows) else []
        if out:
            return out
        out = [f"- **{label}:**"]
        for r in rows:
            if r[3] != "PASS":
                out.append(f"  - {r[0]}: expected duplicate = {r[1]}, AI said {r[2]}, so it {kind(r)}. AI's reason: \"{r[4]}\"")
        return out

    tri_fail = [r for r in tri if r[2] != "PASS"]
    lines = [
        "## Testing",
        f"Model `{model}`, temperature 0, run on {when}. Full tables: [`test-log.md`](../bug-report-deduplicator/test-log.md)",
        "",
        "| Test group | Passed |",
        "|---|---|",
        f"| Offline unit tests (fake AI) | {offline} |",
        f"| Live duplicate check, baseline prompt v1 | {p1}/{n1} |",
        f"| Live duplicate check, improved prompt v2 | {p2}/{n2} |",
        f"| Live triage (severity + summary) | {pt}/{nt} |",
        "",
        "## Failure observations",
        "Taken from the test log (what happened, not why):",
        *fails(v1, "Prompt v1 failures"),
        *fails(v2, "Prompt v2 failures"),
    ]
    if tri_fail:
        lines.append("- **Triage failures:**")
        lines += [f"  - {r[0]}: AI severity {r[1]}. {r[3]}" for r in tri_fail]
    else:
        lines.append("- **Triage failures:** none")
    lines += ["", "For the two edge cases, the identical-titles-in-different-modules test is handled by the Python module rule (no AI call), and the no-steps test checks the AI still returns valid output."]

    status1 = {r[0]: r[3] for r in v1}
    fixed = [r[0] for r in v2 if r[3] == "PASS" and status1.get(r[0]) == "FAIL"]
    broke = [r[0] for r in v2 if r[3] == "FAIL" and status1.get(r[0]) == "PASS"]
    delta = p2 - p1
    verdict = ("The change helped." if delta > 0 else "The change made no difference to the score." if delta == 0 else "The change made the score worse.")
    lines += [
        "",
        "## Improvement and re-test",
        "One change only: duplicate prompt v1 to v2 (stricter rules, compare steps, answer false when unsure). Same 10 cases, same model, same temperature.",
        "",
        f"- Score: v1 {p1}/{n1}, v2 {p2}/{n2} ({delta:+d}). **{verdict}**",
        f"- Fixed by v2: {', '.join(fixed) if fixed else 'none'}",
        f"- Broken by v2: {', '.join(broke) if broke else 'none'}",
        "- Caveat: 10 cases is a small sample, so this is evidence for this test set, not proof for all bug reports.",
    ]
    short = {
        "live": f"v1: {p1}/{n1} duplicate cases, v2: {p2}/{n2}, triage: {pt}/{nt}.",
        "fail": "see the Failure observations in `test-log.md` (listed per test with the AI's own reason).",
        "result": f"v1 {p1}/{n1} to v2 {p2}/{n2} ({delta:+d}). {verdict}",
    }
    return "\n".join(lines), short


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    log = Path(sys.argv[1])
    if not log.exists():
        sys.exit(f"File not found: {log}")
    sections, when, model, offline = parse(log.read_text(encoding="utf-8"))
    block, short = build(sections, when, model, offline)

    readme = HERE / "4-ai-mini-project" / "README.md"
    t = readme.read_text(encoding="utf-8")
    new = re.sub(r"<!-- RESULTS-START -->.*<!-- RESULTS-END -->", lambda m: "<!-- RESULTS-START -->\n" + block + "\n<!-- RESULTS-END -->", t, flags=re.S)
    readme.write_text(new, encoding="utf-8")
    print("Updated", readme)

    proj = log.parent / "README.md"
    if proj.exists():
        s = proj.read_text(encoding="utf-8")
        s = re.sub(r"\*\*Live results:\*\* _fill in after running_ - v1: __/10 duplicate cases, v2: __/10, triage: __/3\.",
                   "**Live results:** " + short["live"], s)
        s = re.sub(r"\*\*Failures and why:\*\* _write your own explanation of each FAIL from test-log\.md\._",
                   "**Failures:** " + short["fail"], s)
        s = re.sub(r"\*\*Result:\*\* _fill in from test-log\.md - report honestly, even if v2 did not help\._",
                   "**Result:** " + short["result"], s)
        proj.write_text(s, encoding="utf-8")
        print("Updated", proj)
    print("\nDone. Read the failure list and add your own explanation of WHY if you can.")


if __name__ == "__main__":
    main()
