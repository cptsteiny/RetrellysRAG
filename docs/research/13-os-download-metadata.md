# 13 - OS download metadata (Windows, macOS, Linux) and file birth time

Date: 2026-12-10. Web research only. Nothing was installed, downloaded or run.
Labels: [V] verified from a primary source (platform documentation, vendor or project source code, commit pages, the Python documentation); [S] secondary (blog, forum, mailing-list post, bug-tracker comment, search-result summary); [U] unverified (general knowledge or inference, not checked here).
Most fetches returned a summary made by a small model, not the raw page; those are marked "summary". Web pages contained no text addressed to an AI assistant.

## 1. The question

What do the Windows, macOS and Linux download-metadata mechanisms behind spec 01 section 4 (DAT-030 to DAT-037) actually store, who writes them, how does Python read them, how is birth time read on each system, and how can CI tests write the same attributes?

## 2. Conclusions first

- Windows: the mechanism is as the spec says. The `Zone.Identifier` stream holds `ZoneId` and, since Windows 10 1703, `HostUrl` and `ReferrerUrl`. A fourth key, `LastWriterPackageFamilyName`, exists and only Edge writes it [S]. Chromium and Firefox write `ReferrerUrl` then `HostUrl`. `HostUrl` falls back to the literal `about:internet`, which is what DAT-033 anticipates [V]. A non-NTFS volume has no streams: the open fails [V for Chromium's comment; U for exact Python error].
- macOS: `kMDItemWhereFroms` is a binary plist list with the source URL first and the referrer second, per Chromium's code comment [V], but the list is not guaranteed to have two entries or to have the referrer at all. `os.getxattr` is Linux-only [V], so ctypes is needed on macOS, as the brief expected [V for the C prototype].
- Linux: the spec's table is partly contradicted. `user.xdg.origin.url` is in the freedesktop list of "proposed" attributes [V]. `user.xdg.referrer.url` is not in that list: Chromium called it "non-standard" [S via search summary] and curl and wget write it [V for curl man page]. And Chromium stopped writing both on Linux in February 2019 [S, commit title seen in search results; page not read]. Firefox does not write them [S]. In practice on a Linux desktop the fields will usually be null, except for files fetched with `curl --xattr`, `wget --xattr` or a browser extension.
- Birth time: `st_birthtime` exists on macOS, and on Windows from Python 3.12 [V]. On Linux, `os.stat` has no `st_birthtime` in 3.12 and 3.13 [S]. The Linux `statx` work reached the main branch for 3.15 as `os.statx` [V] and is not in 3.12 or 3.13. Store null on Linux, or read it through ctypes `statx`, which is optional.
- Surprise: the fixture plan is easy on all three systems, but the Linux case needs no browser at all, since a test can write the attribute with `os.setxattr`.

## 3. Findings

### 3.1 Windows: `Zone.Identifier`

| Claim | Label | Source |
|---|---|---|
| The stream name is `Zone.Identifier`, the fully qualified form is `sample.txt:Zone.Identifier:$DATA`, and the content is a text stream `[ZoneTransfer]` / `ZoneId=3`. | [V] | https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-fscc/6e3f7352-d11c-4d76-8c39-2516a9df36e8 |
| Chromium writes `"[ZoneTransfer]\r\nZoneId=3\r\n"` and, only when the `kAugmentedZoneIdentifier` feature is on, appends `ReferrerUrl` (if valid and no longer than `INTERNET_MAX_URL_LENGTH`) and then `HostUrl`. `HostUrl` is the source URL, or the literal `about:internet` when the URL is invalid, too long or the download is off-the-record. No referrer is substituted. | [V] (summary of source file) | https://chromium.googlesource.com/chromium/src/+/59c19d8e9f26e2ec065e56d188432be131f6cb4f/components/download/quarantine/quarantine_win.cc |
| The same file says a failure to open the stream "is expected if alternate streams are not supported, like a file on a FAT32 filesystem". Chromium then reports `ANNOTATION_FAILED`. | [V] (summary) | same |
| Chromium normally calls Windows Attachment Services (`IAttachmentExecute`) when the machine is externally managed or a feature is on; otherwise it writes the stream directly. Both paths aim at the same ordering of keys. | [V] (summary) | same |
| Firefox writes `ZoneId=3`, `HostUrl` and `ReferrerUrl` since Firefox 67, directly (`WinUtils::MaybeWriteFileZoneId()`), because `IAttachmentExecute::Save()` can hang. A sample stream: `ZoneId=3`, `ReferrerUrl=https://www.mozilla.org/`, `HostUrl=<full download URL>`. | [S] (Mozilla bug 1433179 and Firefox docs, from search-result summary) | https://bugzilla.mozilla.org/show_bug.cgi?id=1433179 ; https://firefox-source-docs.mozilla.org/toolkit/components/downloads/index.html |
| Known keys in forensic tooling: `ZoneId`, `ReferrerUrl`, `HostUrl`, `LastWriterPackageFamilyName`. Only Edge writes the last. Some browsers write only `ZoneId`. | [S] | https://www.sleuthkit.org/autopsy/docs/api-docs/4.19.0/classorg_1_1sleuthkit_1_1autopsy_1_1recentactivity_1_1_extract_zone_identifier_1_1_zone_identifier_info.html (via search summary) |
| Microsoft documents the `[ZoneTransfer]` zone values as the URL security zones; `ZoneId=3` is Internet. The Microsoft FSCC page lists only `ZoneId`. Zone values 0 to 4 are Local machine, Local intranet, Trusted, Internet, Restricted. | `ZoneId=3` [V]; the list of 0 to 4 [U] | FSCC page above |
| Copying a file to a non-NTFS volume drops the stream, and copying back does not restore it. | [S] (forum posts) | https://learn.microsoft.com/en-us/archive/blogs/askcore/alternate-data-streams-in-ntfs |
| curl 8.22.0 and later, with `--xattr` on Windows, writes a `Zone.Identifier` stream with `HostUrl` and, if set, `ReferrerUrl`. | [V] (summary of the curl manual) | https://curl.se/docs/manpage.html |
| Some tools strip everything but `ZoneId` (WinRAR 7.10 and later, on extraction). | [S] | search summary of forensic write-ups |

How Python reads it [U, standard Windows behaviour not confirmed from a page in this pass]: `open(path + ":Zone.Identifier", "r", encoding="utf-8", errors="replace")` on NTFS. A file without the stream raises `FileNotFoundError`. On a volume without streams the open fails with an `OSError` (likely `FileNotFoundError` or `OSError` with an invalid-name error). The reader must catch `OSError` and treat both as null, and count the second differently from the first only if the run report wants to. The content is an INI text; parse it with `configparser` in strict-off mode (`strict=False`, `interpolation=None`) or by hand, since URLs contain `%` and `;`. Windows writes CRLF. An encoding other than UTF-8 is possible [U].

DAT-033 matches the observed `about:internet` fallback [V].

### 3.2 macOS: `kMDItemWhereFroms` and quarantine

| Claim | Label | Source |
|---|---|---|
| Chromium writes `kMDItemWhereFroms` as the `com.apple.metadata:kMDItemWhereFroms` extended attribute in binary plist form, via an undocumented MDItem function. The comment reads "Follow Safari's lead: the first item in the list is the source URL of the downloaded file", and the referrer is stored second if known. The code builds the list with the origin URL first. | [V] (summary; the referrer `addObject` call was not in the excerpt) | https://chromium.googlesource.com/chromium/src/+/4b7f2d40ed547f844c3b42b712f035e90357e1e5/content/common/quarantine/quarantine_mac.mm |
| The same file sets quarantine properties through `NSURLQuarantinePropertiesKey`: type (web download or other download), `kLSQuarantineOriginURLKey` is the referrer, `kLSQuarantineDataURLKey` is the source. The OS fills agent name, bundle id and timestamp. | [V] (summary) | same |
| `com.apple.quarantine` is a UTF-8 string with semicolon-separated fields: a hex flag value, a hex Unix timestamp, the agent name, and a UUID that matches a row in the LaunchServices quarantine events database. Sandboxed apps write shorter values with no UUID. Example `0083;5991b778;Safari.app;BC4DFC58-...`. | [S] (one blog source, Eclectic Light) | https://eclecticlight.co/2017/12/11/xattr-com-apple-quarantine-the-quarantine-flag/ |
| The origin URLs are held in the quarantine events database, not in the xattr, so `com.apple.quarantine` yields no URL. | [S] | same |
| macOS 13 and later adds `com.apple.provenance` when quarantine is cleared. It holds no URL. | [S] | https://eclecticlight.co/2024/09/12/from-quarantine-to-provenance-extended-attributes/ |
| `getxattr(const char *path, const char *name, void *value, size_t size, u_int32_t position, int options)`. `options` may carry `XATTR_NOFOLLOW` (read the link itself); `XATTR_NOFOLLOW_ANY` rejects any symlink in the path. A null `value` with size 0 returns the attribute length. Available since Mac OS X 10.4. | [V] (summary of the man page mirrors) | https://keith.github.io/xcode-man-pages/getxattr.2.html ; https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/fgetxattr.2.html |
| `os.getxattr` and the other xattr functions are "available on Linux only". | [V] | https://docs.python.org/3.13/library/os.html (section "Linux extended attributes") |

Reading it from Python on macOS [U for the exact ctypes code; the C prototype is [V]]: load libc with `ctypes.CDLL(None, use_errno=True)` (or `ctypes.util.find_library("c")`), set `getxattr.argtypes = [c_char_p, c_char_p, c_void_p, c_size_t, c_uint32, c_int]` and `restype = c_ssize_t`. Call once with a null buffer to get the size, then with a buffer, passing `position=0`. A result of -1 with `errno == ENOATTR` (93 on macOS) means the attribute is absent. Pass `os.fsencode(path)`. Decode with `plistlib.loads(data)`, which accepts the binary format (`FMT_BINARY`) and returns a list of str. Guard with `isinstance(list)` and `isinstance(str)` for each item, since the type of the content comes from outside. Keep the size cap small (a few hundred KB) to refuse an abusive value.

Unknown from sources: whether Firefox and Safari always write two entries; Chromium writes the referrer only "if known", so a one-item list is normal. An empty list is possible. Safari's own ordering is asserted by the Chromium comment only [S-level for Safari].

### 3.3 Linux: `user.xdg.origin.url` and `user.xdg.referrer.url`

| Claim | Label | Source |
|---|---|---|
| freedesktop "Common Extended Attributes" lists `user.xdg.origin.url` ("the URL a file was downloaded from") among its "proposed" metadata attributes, along with `user.xdg.origin.email.*`, `user.xdg.comment`, `user.xdg.language`, `user.xdg.publisher`. It names no tool that writes them. | [V] (summary) | https://wiki.freedesktop.org/CommonExtendedAttributes/ |
| The same page does not define `user.xdg.referrer.url`. | [V] by absence in the summary of the page; the page was not read raw [U] | same |
| An earlier Chromium constants header says the source attribute is part of the XDG standard and the referrer one is non-standard. | [S] (search summary of the header) | https://chromium.googlesource.com/chromium/src/+/7aac46c/content/browser/download/quarantine_constants_linux.h |
| Chromium removed writing both attributes on Linux: commit a9b4fb70 "stops attaching the origin and referrer URL metadata ... on Linux", Feb 1, 2019, after an earlier change (10156ea4) was reverted on Jan 30, 2019 as "a privacy risk" with no security value on Linux. | [S] (commit titles and dates from search results; commit pages not read) | https://chromium.googlesource.com/chromium/src/+/a9b4fb70b4318b220deee0da7b1693d16b8ed071 |
| A Mozilla bug comment says Chromium "has now removed this metadata from Linux builds" and links the same commit. Firefox bug 665531 (write `user.xdg.origin.url`) is still open (NEW); no Firefox patch is mentioned. | [S] (summary of the bug page) | https://bugzilla.mozilla.org/show_bug.cgi?id=665531 |
| Firefox on Linux stores the source URL in GIO metadata (`metadata::download-uri`), not in an xattr. | [S] (search summary of Firefox docs) | https://firefox-source-docs.mozilla.org/toolkit/components/downloads/index.html |
| curl `--xattr` stores the URL in `user.xdg.origin.url`, the referrer in `user.xdg.referrer.url` if set, content type in `user.mime_type`, and the creator; with a file system without xattr support it warns. A curl bug report says that after a redirect the origin attribute held the final URL. | [V] for the manual (summary); [S] for the redirect report | https://curl.se/docs/manpage.html ; https://curl.se/bug/?i=9766 |
| wget `--xattr` writes `user.xdg.origin.url` (the requested URL) and `user.xdg.referrer.url` (only scheme, host and port of the referrer). | [S] (search summary of wget source and mailing list) | https://git.tizen.org/cgit/platform/upstream/wget/tree/src/xattr.c |
| `os.getxattr(path, attribute, *, follow_symlinks=True)` returns bytes, exists on Linux only, since 3.3. It raises `OSError`; the absent-attribute errno is `ENODATA`. | signature [V]; errno [U] | https://docs.python.org/3.13/library/os.html |
| tmpfs gained `user.*` xattr support in Linux 6.6. | [S] (kernel mailing list and commit mirrors, search summary) | https://tangled.org/tjh.dev/kernel/commit/2daf18a7884dc03d5164ab9c7dc3f2ea70638469 |

File systems that refuse `user.*`: tmpfs before 6.6 [S]; the error is `ENOTSUP`/`EOPNOTSUPP` [U]. Network and FUSE mounts vary by server and options [U, nothing found]. `user.*` attributes are also refused on symlinks and special files by the kernel [U]. Read with `follow_symlinks=True` (a symlink's target is the real file). Catch `OSError` for any errno and set null, but count `ENODATA` as "no metadata", not a failure, so the run report is not noisy [recommendation].

Note that an xattr copied by `cp`, `rsync` or an archiver only if the user asks for it (`cp --preserve=xattr`, `rsync -X`) [U].

### 3.4 Birth time

| Claim | Label | Source |
|---|---|---|
| Python 3.12: on Windows `os.stat` and `os.lstat` fill `st_birthtime` with the creation time; `st_ctime` is deprecated there and still holds the creation time. | [V] | https://docs.python.org/3/whatsnew/3.12.html |
| macOS: `st_birthtime` is present (FreeBSD and macOS expose it). | [S] (forum thread); the Python docs entry was not reached [U] | https://discuss.python.org/t/st-birthtime-not-available/104350 |
| Linux, Python 3.12: `os.stat_result` has no `st_birthtime` (AttributeError on ext4). The tracking issue to use `statx` is gh-83714 (bpo-39533), opened 2020. | [S] | https://discuss.python.org/t/st-birthtime-not-available/104350 ; https://www.python.org/pipermail/new-bugs-announce/2020-February/038329.html |
| CPython PR 139178 adding `os.statx` (Linux `statx(2)`, kernel 4.11, glibc 2.28) was merged on 2025-10-15; its What's New entry is in the 3.15 docs. It was built on PR 136334, which also touched `os.stat`; the status of 136334 was not read (HTTP 503). | [V] for the merge and target (summary); 136334 [U] | https://github.com/python/cpython/pull/139178 |
| Therefore Python 3.12 and 3.13 have no `st_birthtime` on Linux. New features are not added to released branches. | inference [U] | |

What to store when absent: null in `fs_birthtime` (DAT-031). Use `getattr(st, "st_birthtime", None)`. Also guard a zero or negative value (statx and some file systems give 0 for "not supported") [U]. On Linux a ctypes `statx` call (kernel 4.11 and later) is possible, but its structure layout is architecture-sensitive, so it is not worth the risk before `os.statx` is usable (3.15) [recommendation]. Also note that a file copied or restored has the birth time of the copy, so it is not the download time; spec 01's `fs_birth` date candidate already carries a low confidence in section 3.

### 3.5 Writing the attributes in a CI test (fixtures)

None of these were run. All are [U] for the exact calls, and [V] only where cited.

| System | Runner file system | How a test writes it | Notes |
|---|---|---|---|
| Windows | NTFS (the runner temp dir is on an NTFS disk) [U] | `open(str(p) + ":Zone.Identifier", "w", newline="")` and write `"[ZoneTransfer]\r\nZoneId=3\r\nReferrerUrl=https://example.com/page\r\nHostUrl=https://example.com/f.pdf\r\n"`. A second fixture with `HostUrl=about:internet`, one with only `ZoneId`, one with no stream. | The test also needs a non-NTFS case. Do not rely on a FAT volume in CI; instead patch the `open` call to raise `OSError`. `tmp_path` must be an NTFS path; assert it by writing the stream first and failing loudly otherwise. Mind the project's TOML and path traps in `.claude/rules/testing.md`. |
| macOS | APFS | `plistlib.dumps([url, referrer], fmt=plistlib.FMT_BINARY)` then write with ctypes `setxattr(path, name, value, size, position=0, options=0)`, whose prototype mirrors getxattr with `const void *value` [U], or by running `xattr -w -x com.apple.metadata:kMDItemWhereFroms <hex> <file>` as a subprocess. | The subprocess form conflicts with the project's process-launch scan (MST-020); use ctypes. A one-item list, an empty list, and a plist that is not a list are three more fixtures. |
| Linux | ext4 on GitHub-hosted Ubuntu [U: assumed; check that `tmp_path` is not tmpfs] | `os.setxattr(path, "user.xdg.origin.url", b"https://example.com/f.pdf")`, and the same for the referrer. | Skip nothing; instead call `os.setxattr` first and, on `OSError` with `ENOTSUP` or `EOPNOTSUPP`, fail with a message naming the file system. `/tmp` may be tmpfs on some runners and distributions; the test must put its file where `user.*` works, for example under the workspace directory. CI rules forbid skips under certain test directories (see `.claude/rules/testing.md`). |

The "other platform" paths are tested on every system by calling the reader with injected failures: the readers should take the platform function as a parameter, so the logic (null on failure, count in the run report, URL not a URL) is tested on all three systems, and only the thin native read is tested natively [recommendation].

## 4. Options compared

| Choice | Option A | Option B | Option C |
|---|---|---|---|
| macOS read | ctypes `getxattr` from libc, plus `plistlib` | `xattr` command or `mdls` as a subprocess | Third-party `xattr` package |
| Cost | No dependency, about 25 lines | Process launch per file, slow, hits the launch scan | A dependency to license-check (unverified here) |
| Linux referrer attribute | Read `user.xdg.referrer.url` too, as curl and wget write it | Read origin only, which is the only standard attribute | |
| Linux birth time | Null on 3.12 and 3.13; use `os.stat` birthtime when present (3.15 or later, if 136334 exposed it) | ctypes `statx` | |

## 5. Recommendation

- macOS: Option A. Windows and Linux need nothing beyond the standard library.
- Linux: read both attributes, label the field by its tool-dependent content, and document that the referrer attribute is a convention of curl, wget, and extensions, not the standard.
- Birth time: `getattr(st, "st_birthtime", None)`, null when absent or not positive. Do not use ctypes `statx`.
- Treat null as the normal result on Linux and on files that did not come from a browser. The run report should separate "no metadata present" from "lookup failed" (DAT-031).
- Tests: build the fixtures in section 3.5 on each runner natively, and test the failure paths by injection.

## 6. For spec 01

| Platform | Attribute (exact) | Read method | Fields |
|---|---|---|---|
| Windows | NTFS alternate stream `<file>:Zone.Identifier`, INI section `[ZoneTransfer]`, keys `ZoneId`, `ReferrerUrl`, `HostUrl` (also `LastWriterPackageFamilyName`, Edge only) | `open(path + ":Zone.Identifier")`, text, parse INI by hand or `configparser(strict=False, interpolation=None)`; `FileNotFoundError` = no stream; other `OSError` = lookup failed | `os_meta_kind="zone_identifier"`; `os_zone_id` = integer `ZoneId`; `os_download_url` = `HostUrl` as read, including `about:internet` (DAT-033); `os_referrer_url` = `ReferrerUrl`. Ignore other keys. |
| macOS | `com.apple.metadata:kMDItemWhereFroms`, binary plist, list of str | ctypes libc `getxattr(path, name, buf, size, 0, 0)` (no `XATTR_NOFOLLOW`, so a symlink reads its target), then `plistlib.loads`; type-check; `ENOATTR` = no metadata | `os_meta_kind="macos_wherefroms"`; `os_download_url` = item 0 if any; `os_referrer_url` = item 1 if any. Items can be empty strings; store null for those. `com.apple.quarantine` holds no URL and is not read; no field of section 4 needs it. |
| Linux | `user.xdg.origin.url` (freedesktop, proposed list), `user.xdg.referrer.url` (not in the freedesktop list; curl, wget, extensions) | `os.getxattr(path, name)`, decode UTF-8 with replacement; `ENODATA` = no metadata, other `OSError` = lookup failed | `os_meta_kind="xdg_origin"`; `os_download_url`; `os_referrer_url`. `os_zone_id` stays null. |

Section 4 checks against the sources:

1. Windows row: consistent with the sources. Add that `HostUrl` and `ReferrerUrl` exist only on Windows 10 1703 and later and only when the browser writes them [S]; and that a non-NTFS volume yields no stream.
2. macOS row: "list of strings", "first = download", "second = referrer, if present" is consistent with Chromium's code [V]. The referrer being second is the Chromium and Safari convention, not an Apple-documented schema [U for Apple documentation].
3. Linux row: contradicted in part. `user.xdg.referrer.url` is not a freedesktop attribute. Chromium stopped writing both in 2019 and Firefox does not write either [S]. The table should say which tools write them today (curl and wget on request, a browser extension) and that null is the usual result.
4. `fs_birthtime`: should say it is null on Linux with Python 3.12 and 3.13.
5. DAT-032 ("the platform's own metadata only") agrees with all three sources. A file copied from another system keeps its attributes only if the copy tool kept them.
6. Open point 1 of spec 01 can be closed by this report, except for the unverified items below.

## 7. What could not be verified

- The Python text for `st_birthtime` on macOS, and whether PR 136334 added it to `os.stat` on Linux in 3.15. The 3.13 docs page was truncated.
- That Python reads `path:Zone.Identifier` with `open` and which exception a non-NTFS volume raises. Behaviour of ReFS, SMB shares and exFAT. No source on SMB.
- That Chromium's Linux removal (commit a9b4fb70) holds today. I saw its title and date in search results only. Current Chromium Linux and macOS quarantine files returned HTTP 404 from the Debian source mirror.
- Safari's two-entry ordering, Firefox's macOS writes, and whether Edge writes `ReferrerUrl` on Windows.
- Whether the freedesktop page really lacks `user.xdg.referrer.url` (only a summary was read).
- The `ENODATA`, `ENOATTR` and `ENOTSUP` errno names and the ctypes code, and the GitHub runners' file systems and tmp location.
- Network mounts that refuse `user.*`. Nothing found; that is not evidence they accept it.
- Whether wget and curl write the origin after a redirect as the final URL (one bug report, curl 7.85.0).
- The Windows zone number list 0 to 4.

## 8. Sources

- https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-fscc/6e3f7352-d11c-4d76-8c39-2516a9df36e8
- https://chromium.googlesource.com/chromium/src/+/59c19d8e9f26e2ec065e56d188432be131f6cb4f/components/download/quarantine/quarantine_win.cc
- https://chromium.googlesource.com/chromium/src/+/4b7f2d40ed547f844c3b42b712f035e90357e1e5/content/common/quarantine/quarantine_mac.mm
- https://chromium.googlesource.com/chromium/src/+/a9b4fb70b4318b220deee0da7b1693d16b8ed071
- https://chromium.googlesource.com/chromium/src/+/7aac46c/content/browser/download/quarantine_constants_linux.h
- https://bugzilla.mozilla.org/show_bug.cgi?id=665531
- https://bugzilla.mozilla.org/show_bug.cgi?id=1433179
- https://firefox-source-docs.mozilla.org/toolkit/components/downloads/index.html
- https://wiki.freedesktop.org/CommonExtendedAttributes/
- https://curl.se/docs/manpage.html and https://curl.se/bug/?i=9766
- https://git.tizen.org/cgit/platform/upstream/wget/tree/src/xattr.c
- https://docs.python.org/3.13/library/os.html and https://docs.python.org/3/whatsnew/3.12.html
- https://discuss.python.org/t/st-birthtime-not-available/104350
- https://www.python.org/pipermail/new-bugs-announce/2020-February/038329.html
- https://github.com/python/cpython/pull/139178
- https://keith.github.io/xcode-man-pages/getxattr.2.html
- https://eclecticlight.co/2017/12/11/xattr-com-apple-quarantine-the-quarantine-flag/ and https://eclecticlight.co/2024/09/12/from-quarantine-to-provenance-extended-attributes/
- https://www.sleuthkit.org/autopsy/docs/api-docs/4.19.0/classorg_1_1sleuthkit_1_1autopsy_1_1recentactivity_1_1_extract_zone_identifier_1_1_zone_identifier_info.html
- https://learn.microsoft.com/en-us/archive/blogs/askcore/alternate-data-streams-in-ntfs
- https://tangled.org/tjh.dev/kernel/commit/2daf18a7884dc03d5164ab9c7dc3f2ea70638469

Licenses: no library, model or dataset is proposed. The reading code uses `ctypes`, `plistlib`, `configparser` and `os` from the Python standard library (PSF license, compatible with Apache-2.0). No copyleft or custom terms involved.
