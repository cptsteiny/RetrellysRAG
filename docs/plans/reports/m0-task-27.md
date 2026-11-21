# M0 task 27: policy, placement and harness checks

## Files

- Created `tests/docs/test_policy.py`, `tests/test_milestone_scope.py`, `tests/test_harness_platforms.py`.
- Changed `NOTICE`: the master section 12 IP summary added after the existing Apache text (`US20250131289A1`, the three switch names, "not legal advice", "legal review"). No personal names.

## Requirements covered

- MST-140: `test_ip_notice_present__MST_140`.
- MST-141: `test_feature_names_descriptive__MST_141`.
- TIR-280: `test_registered_names_avoid_published_method_names__TIR_280`, plus checker tests (normalisation, a planted bad name per scan, the protocol scan, the forbidden list against the TIR-280 row).
- RDM-101: `test_no_capability_of_a_later_milestone__RDM_101`, with a planted-name checker test.
- RDM-102: `test_harness_runs_unskipped_on_this_system__RDM_102`, with a test that the skip detector sees a planted skip.

## Scans (TIR-280, MST-141)

Production and fixture catalog tool names, `model.errors.catalog()` codes, `default_registry()` keys, job kinds (the test-only table of `tests/support/job_kinds.py`; `worker.py` ships none in M0, `main` defaults to `{}`), and the Protocol classes of `storage/protocols.py`. No name matched. Each scan is a function of its input and is tested against a planted bad name.

## RDM-101 details

- Spec 10 section 10 is parsed (44 tools); the production catalog is empty and any tool with a milestone other than M0 (or missing from the table) would fail.
- The registry holds only `data.*` keys (the M0 set of spec 12 section 13).
- No package of the PLG-163 extras is installed: docling, rapidocr, rapidocr-onnxruntime, tree-sitter-language-pack, pysbd, torch, sentence-transformers, spacy, gliner, openvino. (`vlm` names no package; Tesseract is a system binary.)

## Skips under tests/api/conformance and tests/cli (RDM-102)

There is no `skip`, `skipif`, `xfail` or `importorskip` in `tests/api/conformance`, `tests/cli` or `tests/support`. No test there would skip on Linux, macOS or Windows. Checked also: the `manual` marker auto-skip in `tests/conftest.py` applies to no test in those paths.

Platform branches that are not skips: `tests/cli/test_approval.py` lines 67, 140, 160, 170 (`sys.platform == "win32"`) choose `winpty` (dev dependency `pywinpty`, Windows only) or `pty.fork`. Both run; nothing skips. On Windows the test depends on `pywinpty` being installed from the dev group.

One skip exists outside those paths: `tests/api/test_toolspec.py:120` (`pytest.importorskip("jsonschema")`). `jsonschema` is in the dev group, so it does not skip in CI. It is not run by the RDM-102 command.

## Commands and results

- `uv run pytest tests/docs/test_policy.py tests/test_milestone_scope.py tests/test_harness_platforms.py -q`: failed first (only `test_ip_notice_present__MST_140`, NOTICE lacked the summary), then 18 passed after the NOTICE edit.
- `uv run pytest tests/api/conformance tests/cli -q -rs`: 61 passed, 0 skipped.
- `uv run ruff check`: all checks passed.
- `uv run ruff format --check`: 187 files already formatted.
- `uv run python tools/trace_check.py --milestone M0 --report-only`: `untested: 0`, exit 0.
- Full `uv run pytest -q`: 822 passed, 2 deselected (default markers), 135 s.

## Not done

Nothing left over. Nothing committed.
