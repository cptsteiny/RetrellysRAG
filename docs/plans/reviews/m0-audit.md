# M0 review audit

The coordinator's audit of the four M0 reviews (2026-11-21). Each finding was
either checked against the code by the coordinator (marked "checked") or carries a
reviewer probe; every fix starts from a test that reproduces its finding, and a
finding that does not reproduce comes back to the coordinator.

| Review | File | Findings |
|---|---|---|
| R1 storage concurrency | `m0-r1-storage-concurrency.md` | 2 blocker, 3 major, 7 minor |
| R2 API, approval, configuration | `m0-r2-api-approval-config.md` | 3 major, 6 minor (1 unverified) |
| R3 test quality | `m0-r3-test-quality.md` | 8 major, 12 minor |
| R4 supply chain, launcher, CI | `m0-r4-supply-chain-launcher.md` | 1 blocker, 7 major, 6 minor (1 unverified, 1 partly) |

## Owner decisions (2026-11-21)

| Question | Decision |
|---|---|
| Fence for a superseded lease holder (R1-F1, F3, F12) | Store the current lease generation in `corpus.db`; every leased write checks it in its own transaction. Spec 02 revised (back to `in review`) |
| Absent optional field of a derived identifier (R3, D-101) | JSON `null` in its position: D-103 |
| Spec and plan wording | The ten Task 28 notes (spec 02), DAT-003 and STO-255 split into parts (spec 16), the 19 wrong map rows corrected (plan), a path-like unknown parameter name only in `detail` (spec 10 API-012) |

## Outcomes

| Finding | Outcome |
|---|---|
| R1-F1, R1-F3, R1-F12 | Owner decision above; spec 02 revision, then the storage fix unit |
| R1-F2 (checked), R1-F4, R1-F5, R1-F6 to R1-F11 | Fix now: storage fix unit (after spec 02), re-reviewed |
| R3-F1 (same defect as R1-F5), R3-F2, R3-F3, R3-F8, R3-F11, R3-F15 | Fix now: storage fix unit |
| R2-F1 to R2-F3 (checked), R2-F4 to R2-F9 | Fix now: API fix unit, re-reviewed |
| R3-F10, R3-F14, R3-F16, R3-F17 | Fix now: API fix unit |
| R4-F1 (checked), R4-F2 to R4-F4, R4-F6 to R4-F11, R4-F13, R4-F14 | Fix now: tooling fix unit, re-reviewed |
| R3-F4, R3-F9, R3-F12, R3-F13, R3-F18, R3-F19, R3-F20 | Fix now: tooling fix unit |
| R4-F5 (first-party wheel without a hash) | Tooling unit documents the limit; owner decides if uv cannot hash a find-links wheel |
| R4-F12, R3-F7 (register: release histories unreviewed; `cryptography`, `keyring`, `lxml` entries) | Defer: owed before the M1 plan is approved (SEC-302's own text) |
| R3-F5, R3-F6 (DAT-003, STO-255 clauses untestable in M0) | Placed in parts (spec 16); M1 tests them |

## Closing (2026-11-29)

| Unit | Result |
|---|---|
| Storage S2 | Re-review: 3 minor, fixed by the coordinator (ec3f6aa) |
| Storage S1 | Re-review: 2 major, 2 minor, fixed by an implementer (92bdb8a); second re-review: 1 major, 3 minor, fixed by the coordinator (21814c3), each new test checked to fail on the previous code |
| Windows CI | Two test-only failures outside storage (RDM-102 skip in `tests/cli`, licence-scan wording), fixed |

Completion checks on 21814c3: full suite on Python 3.13 and 3.12 (1116 passed each), `pytest -m completion`, ruff, spec check (0 problems, M0: 222), trace check (`untested: 0`), licence scan, register check and lock checks all pass; CI green on all seven jobs. M0 is complete. Still owed before the M1 plan: R4-F12 and R3-F7.
