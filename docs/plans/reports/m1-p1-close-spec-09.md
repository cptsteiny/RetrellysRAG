# M1 P1 close: spec 09 revision (CH-015)

File: `docs/specs/09-models-and-providers.md` (status stays `approved`).

- MOD-252: SDKs marked "(added at M4, when the provider adapters arrive)". The `httpx2` licence sentence is unchanged. Section 19 lists the SDK adapters under M4 only and does not name MOD-252 under M1, so nothing there needed changing. Spec 16's map row `MOD 252` is outside this file's scope (Q-32 carry).
- MOD-198: standing-instruction sentence added after the first sentence. `prompt_sha256` is the spec's own name.
- MOD-183: `check_model_files` sentence added. Checked against spec 15: SEC-116 says SEC-122 does not apply to a `spacy-package` (nothing is cached), so the wording reads "except for a `spacy-package`, the size or hash check of SEC-122".
- Header "Last changed": `2026-12-06 (CH-015)`.

Checks: `spec_check.py` exit 0; `doc_check.py decisions` exit 0.
Proposed CH-015 row: spec 09 (MOD-183, MOD-198, MOD-252, header); Q-30 and Q-32 (D-1 answer A); no open point removed.
