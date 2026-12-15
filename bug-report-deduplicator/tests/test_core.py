"""Offline unit tests (no API calls). Run: pytest -v"""
import difflib
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import core  # noqa: E402

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "bug_reports.csv"


def make_df(rows):
    df, _ = core.validate_dataframe(pd.DataFrame(rows))
    return df


def row(bug_id, module, title, steps="1. do x", sev="High", date="2026-10-01"):
    return {"bug_id": bug_id, "module": module, "reported_on": date, "title": title, "steps": steps, "reporter_severity": sev}


class FakeLLM:
    """Pretends to be the AI: duplicate if titles are similar, fixed triage."""

    def __init__(self, always_duplicate=False, bad_output=False):
        self.always_duplicate, self.bad_output, self.calls = always_duplicate, bad_output, []

    def chat_json(self, prompt, payload):
        self.calls.append(payload)
        if self.bad_output:
            return {"nonsense": 1}
        if "bug_a" in payload:
            sim = difflib.SequenceMatcher(None, payload["bug_a"]["title"].lower(), payload["bug_b"]["title"].lower()).ratio()
            return {"is_duplicate": self.always_duplicate or sim > 0.7, "reason": "fake reason"}
        return {"ai_severity": "high", "justification": "fake", "developer_summary": "Problem: x"}


# ---- validation -----------------------------------------------------------
def test_empty_file_rejected():
    with pytest.raises(core.DataError, match="empty"):
        core.validate_dataframe(pd.DataFrame())


def test_wrong_columns_rejected():
    with pytest.raises(core.DataError, match="Missing required column"):
        core.validate_dataframe(pd.DataFrame({"a": [1], "b": [2]}))


def test_duplicate_bug_ids_rejected():
    with pytest.raises(core.DataError, match="unique"):
        core.validate_dataframe(pd.DataFrame([row("B1", "Login", "x"), row("B1", "Cart", "y")]))


def test_invalid_severity_becomes_unknown():
    df, warns = core.validate_dataframe(pd.DataFrame([row("B1", "Login", "x", sev="Urgent")]))
    assert df.loc[0, "reporter_severity"] == "Unknown" and warns


def test_sample_csv_meets_assignment():
    df, warns = core.validate_dataframe(pd.read_csv(SAMPLE))
    assert len(df) >= 100 and not warns
    assert (df["steps"] == "").any()  # edge case: a bug with no steps
    same_title = df.groupby("title")["module"].nunique()
    assert (same_title > 1).any()  # edge case: identical titles in different modules


# ---- module rule ----------------------------------------------------------
def test_candidates_never_cross_modules():
    df = make_df([row("B1", "Login", "Page crashes on submit"), row("B2", "Cart", "Page crashes on submit"),
                  row("B3", "Login", "Page crashes on submit!")])
    pairs = core.candidate_pairs(df, 0.5)
    assert [(p["id_a"], p["id_b"]) for p in pairs] == [("B1", "B3")]


def test_module_rule_before_ai_no_api_call():
    df = make_df([row("B1", "Login", "Same title"), row("B2", "Cart", "Same title")])
    llm = FakeLLM(always_duplicate=True)
    res = core.confirm_pair(llm, "p", df.iloc[0], df.iloc[1])
    assert res["is_duplicate"] is False and res["source"] == "module_rule" and llm.calls == []


def test_module_rule_after_ai_even_if_ai_says_duplicate():
    df = make_df([row("B1", "Login", "Same title"), row("B2", "Cart", "Same title")])
    forged = [{"id_a": "B1", "id_b": "B2", "is_duplicate": True}]
    groups = core.build_groups(df, forged)
    assert groups["group_id"].nunique() == 2 and groups["is_canonical"].all()


def test_module_name_case_and_spacing_normalised():
    df = make_df([row("B1", "Login", "App crashes"), row("B2", " login ", "App crashes")])
    assert len(core.candidate_pairs(df, 0.5)) == 1


# ---- grouping -------------------------------------------------------------
def test_transitive_grouping_and_canonical_is_earliest():
    df = make_df([row("B1", "Cart", "a", date="2026-10-05"), row("B2", "Cart", "b", date="2026-10-01"),
                  row("B3", "Cart", "c", date="2026-10-09"), row("B4", "Cart", "d")])
    dec = [{"id_a": "B1", "id_b": "B2", "is_duplicate": True}, {"id_a": "B2", "id_b": "B3", "is_duplicate": True}]
    g = core.build_groups(df, dec).set_index("bug_id")
    assert g.loc["B2", "is_canonical"] and not g.loc["B1", "is_canonical"] and not g.loc["B3", "is_canonical"]
    assert g.loc["B1", "duplicate_of"] == "B2" and g.loc["B2", "group_size"] == 3 and g.loc["B4", "group_size"] == 1


# ---- AI output handling ----------------------------------------------------
def test_parse_json_handles_fences_and_noise():
    assert core.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert core.parse_json('Sure! {"a": 2} done') == {"a": 2}
    with pytest.raises(core.AIError):
        core.parse_json("not json at all")
    with pytest.raises(core.AIError):
        core.parse_json("")


def test_invalid_duplicate_output_raises():
    df = make_df([row("B1", "Cart", "a"), row("B2", "Cart", "a")])
    with pytest.raises(core.AIError):
        core.confirm_pair(FakeLLM(bad_output=True), "p", df.iloc[0], df.iloc[1])


def test_triage_normalises_severity_and_rejects_bad():
    df = make_df([row("B1", "Cart", "a")])
    assert core.triage_bug(FakeLLM(), "p", df.iloc[0], 0)["ai_severity"] == "High"
    with pytest.raises(core.AIError):
        core.triage_bug(FakeLLM(bad_output=True), "p", df.iloc[0], 0)


def test_bug_with_no_steps_is_sent_with_placeholder():
    df = make_df([row("B1", "Cart", "a", steps=""), row("B2", "Cart", "a", steps="1. x")])
    llm = FakeLLM()
    core.confirm_pair(llm, "p", df.iloc[0], df.iloc[1])
    assert llm.calls[0]["bug_a"]["steps"] == core.NO_STEPS_TEXT
    assert set(llm.calls[0]["bug_a"]) == {"bug_id", "module", "title", "steps"}  # only needed columns


# ---- end to end on the sample CSV with a fake AI ---------------------------
def test_pipeline_end_to_end_with_fake_ai():
    df, _ = core.validate_dataframe(pd.read_csv(SAMPLE))
    res = core.run_pipeline(df, FakeLLM(), "p", "t", threshold=0.5, max_pairs=200)
    groups, unique = res["groups"], res["unique"]
    assert len(groups) == len(df)
    assert len(unique) == groups["group_id"].nunique() == int(groups["is_canonical"].sum())
    assert (groups.groupby("group_id")["module_key"].nunique() == 1).all()
    assert unique["priority"].tolist() == list(range(1, len(unique) + 1))
    assert {"reporter_severity", "ai_severity"} <= set(unique.columns)
    # original reporter severity is preserved
    orig = df.set_index("bug_id")["reporter_severity"]
    assert (unique.set_index("bug_id")["reporter_severity"] == orig.loc[unique["bug_id"]].values).all()


def test_pipeline_survives_bad_ai_output():
    df, _ = core.validate_dataframe(pd.read_csv(SAMPLE))
    res = core.run_pipeline(df, FakeLLM(bad_output=True), "p", "t", threshold=0.7, max_pairs=5)
    assert res["errors"] and (res["unique"]["ai_severity"] == "Unknown").all()


def test_missing_api_key_is_fatal_clear_error():
    with pytest.raises(core.AIError, match="GROQ_API_KEY"):
        core.GroqLLM(None)
