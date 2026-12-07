# Review: Q-30 and Q-32 carries in specs 03, 09, 14, 15 (2026-12-06)

Scope: `git diff` of the four files only. ING-060, EVL-155 and MOD-198 are correct. MOD-183 and MOD-252 have findings, and so does section 21.

## Must fix

1. **MOD-183, "before each load ... the format test of SEC-110 over the files on disk (for a `spacy-package`, over the installed package, SEC-116)".**
   - Only SEC-122 says "at each load", and only for the size or hash check.
   - SEC-110 says the format check is computed "from the actual downloaded files". It names no load-time run.
   - SEC-116 applies SEC-110 to the installed package but also names no run time.
   - `check_model_files(entry, files)` (section 21, line 462) has no stated scope in spec 15. Nothing says it covers the size or hash check, or that it runs at load.
   - So the sentence adds a new obligation: re-run the magic-byte format test at every load. The Q-30 row claims SEC-110, 116 and 122 "put the file checks at each load". That is true of SEC-122 only.
   - Fix, either way:
     - (a) Reword MOD-183 to what is stated: "At each load the loader checks file size or hash (SEC-122), except for a `spacy-package`. The format test of SEC-110 runs over the downloaded files (over the installed package for a `spacy-package`, SEC-116)."
     - (b) Keep the new obligation and put it in spec 15: add "and again at each load" to SEC-110, and state what `check_model_files` covers. This is an edit to an approved requirement, so it needs the owner's note and a test for a file swapped for a pickle after download. The Q-30 text already plans that test, in P3.
   - Option (a) fits "no new obligation".

## Should fix

2. **Spec 15 section 21, "Needed from others and not yet stated there. None."**
   - This is a leftover heading with no content, kept only as a record of the old state. Delete the paragraph and keep "Needed from others and already met".
   - The new sentences read well. "Spec 14: `evals/` and its reports likewise" should say "created through `private_dir` and `private_file`" for a reader who skips the Spec 03 clause.
   - The dropped note that `logs/queries.db` is covered by spec 02 (STO-017) is not repeated in the "already met" paragraph, which holds only the Spec 02 sentence. Restore it in that sentence.
3. **MOD-250 against MOD-252.**
   - MOD-250 says a CI step verifies wheels-only installs for the packages including `anthropic` and `openai`. With the SDKs added at M4, that step cannot cover them before then.
   - Fix: add "(the SDKs from M4)".
   - The "httpx2, not httpx" sentence in MOD-252 is harmless but is not tested before M4.

## Checked, no finding

- **ING-060:** the sentence restates SEC-220 ("every module creates them through `private_dir` and `private_file`"). The temporary copy and the stored original are files the plugin creates.
- **EVL-155:** the sentence restates SEC-220 and names the directory and both files.
- **MOD-198:** matches SEC-017 (instruction in the system part, part of `prompt_sha256`; templates that place document text). It adds nothing new. The existing "envelope" sentence stays.
- **MOD-252 and D-035:** D-035 says the layer sits over the native Anthropic SDK. It does not say when the SDK is installed. Section 19's M4 row delivers the `anthropic` and `openai_compatible` providers, and M1 to M3 have no provider call, so the change agrees.
- **MOD-252 and D-063:** D-063 constrains how the adapters pass endpoints. MOD-046 is unchanged and untouched by the SDK timing.
- **Spec 16 carry:** it already marks the `MOD 252` map row `parts` and lists MOD-252 in the 11.2 list. That is outside this review.
- **Headers:** "Last changed 2026-12-06 (CH-015)" appears in all four files. No dated history was added to the bodies.

Not ready: 1 must-fix finding
