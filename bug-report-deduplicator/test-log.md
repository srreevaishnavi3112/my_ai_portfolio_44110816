# Test log

## Part A - Offline unit tests (AI replaced by a fake) - actually run
Command: `pytest -v` -> **17/17 passed**. These cover validation, the module rule (before AI, after AI, case/space
variants), grouping, invalid AI output, the no-steps edge case, identical titles in different modules, and the full pipeline
on the sample CSV.

| # | Test | Result |
|---|---|---|
| 1 | `test_empty_file_rejected` | PASS |
| 2 | `test_wrong_columns_rejected` | PASS |
| 3 | `test_duplicate_bug_ids_rejected` | PASS |
| 4 | `test_invalid_severity_becomes_unknown` | PASS |
| 5 | `test_sample_csv_meets_assignment` | PASS |
| 6 | `test_candidates_never_cross_modules` | PASS |
| 7 | `test_module_rule_before_ai_no_api_call` | PASS |
| 8 | `test_module_rule_after_ai_even_if_ai_says_duplicate` | PASS |
| 9 | `test_module_name_case_and_spacing_normalised` | PASS |
| 10 | `test_transitive_grouping_and_canonical_is_earliest` | PASS |
| 11 | `test_parse_json_handles_fences_and_noise` | PASS |
| 12 | `test_invalid_duplicate_output_raises` | PASS |
| 13 | `test_triage_normalises_severity_and_rejects_bad` | PASS |
| 14 | `test_bug_with_no_steps_is_sent_with_placeholder` | PASS |
| 15 | `test_pipeline_end_to_end_with_fake_ai` | PASS |
| 16 | `test_pipeline_survives_bad_ai_output` | PASS |
| 17 | `test_missing_api_key_is_fatal_clear_error` | PASS |

## Part B - Live tests with the real Groq model
Not yet run. Run `python scripts/run_live_tests.py` (needs `GROQ_API_KEY`). It executes 13 inputs
(10 duplicate-check cases with the baseline prompt v1 AND the improved prompt v2, plus 3 triage cases, including the two
required edge cases) and replaces everything below the marker with the real results.

<!-- LIVE-RESULTS -->
