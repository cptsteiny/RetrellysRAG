# M1 P2 Task 3: spec 01 open point 1 settled (OS download metadata)

Agent: `spec-writer`. Input: `docs/research/13-os-download-metadata.md`. File changed:
`docs/specs/01-data-model-and-provenance.md` only (section 4, DAT-031 to DAT-033, open
points, header "Last changed" `2026-12-10 (CH-048)`). Status left `approved`. Whether it
stays `approved` is the coordinator's call after the `spec-reviewer` pass (`.claude/rules/specs.md`).

## What changed in spec 01

| Item | Change |
|---|---|
| Section 4, "where it is held" table | Gained a "Who writes it" column and the research's facts, marked `[LIT]` (research 13, sections 3 and 6). Windows: `ZoneId`, `HostUrl`, `ReferrerUrl`; other keys ignored; `HostUrl` may be `about:internet`; a volume without streams has none. macOS: binary property list, first item the URL, second (optional) the referrer, which is the browsers' convention; `com.apple.quarantine` not read. Linux: `user.xdg.origin.url` (freedesktop, proposed) and `user.xdg.referrer.url` (curl and wget convention, not freedesktop's); browsers on Linux no longer write them, so null is the usual result. |
| Section 4, new read table | One place for the read method per platform, the "no metadata present" signal and `fs_birthtime`. Windows opens the `:Zone.Identifier` stream (`FileNotFoundError` = none); macOS uses `getxattr` through `ctypes` and `plistlib` (`ENOATTR` = none); Linux uses `os.getxattr` (`ENODATA` on both = none). Birth time is `st_birthtime` on Windows and macOS and null on Linux. |
| Section 4, value rules 1 to 6 | INI value parsing without interpolation or comment stripping; absent or empty fills null; when `os_meta_kind` is set; a 64 KiB `[CAL]` cap; malformed values; zero or negative birth time is null. |
| Section 4, unverified note | The Windows error on a stream-less volume and the Linux errno without `user.*` support are not verified. No open point is needed: any error other than "no metadata present" is a failed lookup. |
| DAT-031 | Clarified into three outcomes: read; no metadata present (null, not counted); failed (null, counted in the run report). A lookup never fails ingestion. |
| DAT-032 | Now names the read table and value rules, and says `fs_birthtime` is read whatever `ingest.origin.read_os_metadata` says. The birth-time rule went into DAT-032 rather than a new DAT-040. A new ID would fail RDM-203 until the M1 phase map placed it. |
| DAT-033 | Covers any download or referrer value that is not a URL, on every platform (Windows `about:internet` is the example), subject only to DAT-036. |
| Open points | Point 1 removed. Now "None. (Numbers 1 and 2 were used; they are not reused.)" |

No requirement ID was added, removed or renumbered.

## Spec 03 agreement (not edited)

- ING-061, last sentence: "A field that cannot be read stays null, is counted in the run
  report and never fails the document (DAT-031)." This counts absent metadata, which
  contradicts clarified DAT-031. Proposed wording: "A field whose metadata is absent stays
  null and is not counted; a lookup that fails leaves its fields null, is counted in the
  run report and never fails the document (DAT-031)."
- ING-061 names the source kinds `file` and `folder` and `git`. DAT-032 uses the `uri_kind`
  values `file` and `git_file`. The substance agrees (local files read OS metadata). This is
  a vocabulary difference only.
- Spec 03 section on date candidates (`fs_birth`: "`st_birthtime` where available") agrees.
- ING-294 ("failed origin lookups") agrees.
- DAT-033 needs nothing from spec 03.

## Living files citing the removed open point

- `docs/plans/2026-12-10-m1-p2-ingestion.md`: the file-structure row ("Spec 01 open point 1")
  and the Task 3 heading ("(spec 01 open point 1)"). They should cite spec 01 section 4 and
  DAT-031 to DAT-033.
- Task 26 of the same plan: its Linux test says "where the file system takes it, else the
  read is asserted null and counted". That matches DAT-031 (an unsupported file system is a
  failed lookup). `test_lookup_failure_null_counted_logged_debug__DAT_031__DAT_280` should
  also assert that absent metadata is not counted.
- Records that keep their old citation: research 13 section 6 item 6, and
  `docs/plans/reviews/m1-p1-open-questions.md` Q-38.

## Checks

| Command | Exit | Note |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | Defined 1893, no duplicates, none undefined |
| `uv run pytest --suite docs -q` | 1 | 616 passed, 1 failed: RDM-210, "2026-12-10-m1-p2-ingestion.md: the plan is not approved". This comes from the plan's draft status, not from spec 01. |
| `uv run pytest -q --suite config --suite pipeline` | 0 | 331 passed |
| `uv run python tools/doc_check.py open-items` / `decisions` | 0 / 0 | |

## Proposed CH row

| CH-048 | 2026-12-10 | `docs/specs/01-data-model-and-provenance.md` (header; section 4; DAT-031, DAT-032, DAT-033; open point 1 removed) | Spec 01 open point 1 settled: are the OS download-metadata mechanisms of section 4 right? Mostly yes; the Linux row was partly wrong. Section 4 now says what each platform holds and who writes it. Windows `Zone.Identifier` holds `ZoneId`, `HostUrl` and `ReferrerUrl`, and `HostUrl` may be `about:internet`. macOS `kMDItemWhereFroms` is a binary property list, URL first and optional referrer second. Linux `user.xdg.origin.url` is freedesktop's; `user.xdg.referrer.url` is a curl and wget convention. Browsers on Linux no longer write either, so null is the usual Linux result. One read table gives the method per platform: the `:Zone.Identifier` stream, `getxattr` through `ctypes` with `plistlib`, `os.getxattr`. It also gives birth time: `st_birthtime` on Windows and macOS, null on Linux. Value rules include a 64 KiB `[CAL]` cap. DAT-031 now separates no metadata present (null, not counted) from a failed lookup (null, counted). DAT-032 names the read table and reads birth time whatever `ingest.origin.read_os_metadata` says. DAT-033 covers every non-URL value. Clarifications inside D-016 | `docs/research/13-os-download-metadata.md`; plan `docs/plans/2026-12-10-m1-p2-ingestion.md` Task 3 |
