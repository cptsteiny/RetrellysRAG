# Spec 15, SEC-083 widened (CH-088): writer report

| | |
|---|---|
| Change | CH-088 |
| Files | `docs/specs/15-security-and-privacy.md` (SEC-083, header "Last changed"); `docs/specs/README.md` (spec 15 status); `docs/changes.md` (CH-088 row) |
| Reason | U7-F6, `docs/plans/reviews/m1-p2-u7-redaction.md`; owner, 2026-12-13 |

## What changed

SEC-083 now reads: `redact_url` masks any user-info and the value of every parameter,
in the query or the fragment, named `token`, `key`, `api_key`, `apikey`, `secret`, `sig`,
`signature`, `password`, `auth`, `access_token`, `client_secret` or `refresh_token`, or
starting `X-Amz-` or `X-Goog-`, comparing parameter names without regard to case
(CH-088). The stored URL keeps the value (ING-011); that sentence is unchanged.

`id_token`, which U7-F6 also suggested, is not added. The owner's approval names only
`client_secret` and `refresh_token`.

Header "Last changed": `2026-12-13 (CH-088)`. Spec 15 status in `docs/specs/README.md`:
`in review`, until the owner approves the text.

## Other quotes of the list (not edited)

| File | What it says |
|---|---|
| `tests/security/test_redact.py`, `test_redact_url_masks_named_parameters_and_userinfo__SEC_083` (line 428) | Lists the original ten names and `X-Amz-`. Still true under the widened row, though it no longer covers the whole list. |
| `tests/security/test_redact.py`, `test_redact_url_masks_fragment_goog_and_oauth_parameters__SEC_083` (line 629, uncommitted) | Already covers the widened list: fragment, `X-Goog-`, `client_secret`, `refresh_token`, any case. |

No other spec quotes the list. DAT-036 and DAT-061 (spec 01) and SEC-290 cite SEC-083
or `redact_url` by name only. `secret.assigned` (spec 15 section 5.2) has its own keyword
list, which is a different rule.

## Checks

| Check | Result |
|---|---|
| `tools/spec_check.py` | exit 0 |
| `tools/doc_check.py decisions` | exit 0 |
| `tools/doc_check.py open-items` | exit 0 |
| `pytest --suite docs --suite config --suite pipeline` | exit 1: 1 failed, 1620 passed. `test_m0_order_of_work__RDM_210` fails because plans exist while spec 15 is `in review` (4 items, one per plan). This follows from the status change and clears when the owner approves spec 15. |
