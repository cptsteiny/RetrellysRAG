# lxml and libiconv: which wheels bundle it, and what to use instead

Date of research: 2026-11-29. Web only; no package or wheel was downloaded or installed, and no wheel was opened.

Claim labels: **[P]** verified from a primary source (the lxml repository, PyPI JSON, the library's own docs or source, the FSF licence text); **[S]** taken from a secondary source (an issue or pull request in someone else's repository, a search summary); **[U]** unverified. Inferences are marked "Inference".

Method note. Pages were read through a fetch tool that summarises long pages and cannot quote more than a short line. Statements about file contents are therefore the tool's reading of the file, not a byte-exact copy. A search that found nothing is not proof that nothing exists.

## 1. The question

Which binary wheels of the current lxml release statically bundle libiconv (LGPL-2.1) on each supported platform, what would that mean for an Apache-2.0 project that only depends on lxml, and how could HTML, XML, .docx and .pptx be parsed without lxml?

## 2. Conclusion

- **Every lxml wheel that matters to us bundles libiconv, statically, by build design.** That covers Windows win_amd64, manylinux x86_64, manylinux aarch64 and musllinux, and on macOS the universal2 wheel, which is the only wheel an arm64 Mac can install. lxml's build script always builds libiconv from source (non-Windows) or takes a prebuilt static libiconv (Windows) and links it statically; no build flag or platform branch uses the system iconv, `--without-iconv` or ICU. **[P]** for the build scripts and CI configuration. **[U]** for the wheel contents: no wheel was opened, so this is an inference from the scripts (section 3.2).
- **The 5.x and 6.x builds have the same structure.** The libiconv version differs by release, the licence does not (section 3.4).
- **libxml2 still needs an iconv for many legacy encodings.** Its own code handles UTF-8, UTF-16, ISO-8859-1, ASCII and windows-1252 without iconv or ICU. Other encodings (for example Shift_JIS, EUC-JP, UCS-4) need iconv or ICU. **[P]** (section 4)
- **The licence obligations fall mainly on whoever distributes the combined binary.** Under LGPL-2.1 section 5 a program that only uses a library is not itself covered; section 6 sets the terms for the combined work (notice, licence text, source or relink materials). Here the combined work is lxml's own wheel. A project that only declares `lxml` as a dependency and does not redistribute the wheel is not the distributor. It becomes one if it ships a bundle, installer, container image or plugin archive that contains the wheel. No statement from an lxml maintainer on this was found. **[P]** for the FSF text; the application to our case is my reading, not legal advice (section 5).
- **python-docx and python-pptx cannot run without lxml.** They subclass lxml's element class and use its class-lookup and XPath features. There is no lxml-free build of either. **[P]** (section 6.3)
- **A lxml-free path exists for HTML and XML (cheap) and for .docx and .pptx (costly).** HTML: `beautifulsoup4` with the stdlib `html.parser`. XML: stdlib expat or ElementTree, with entity declarations rejected. .docx: `mammoth` (pure Python, BSD-2-Clause) or our own reader over `zipfile`. .pptx: our own reader; no maintained lxml-free library was found.
- **No other candidate dependency in spec 03 section 8.3 pulls lxml in**, except the optional `trafilatura` named in research 04, which requires it. `openpyxl` uses lxml if it happens to be installed. (section 7)
- **Surprise: lxml 6.2.1 was uploaded today, 2026-11-29**, and lxml shipped security fixes in 6.1.0, 6.1.3, 6.2.0 and 6.2.1 (section 3.5). A 7-day cutoff (SEC-303) would exclude 6.2.1 and 6.2.0 (2026-11-27) and select 6.1.3 (2026-09-02).

## 3. Which wheels contain libiconv

### 3.1 The wheels on PyPI for 6.2.1

PyPI JSON for 6.2.1 lists, for each of cp312 and cp313, these wheels: `macosx_10_13_universal2`, `macosx_10_13_x86_64`, `manylinux2014_x86_64`/`manylinux_2_17_x86_64`, `manylinux_2_26_x86_64`/`manylinux_2_28_x86_64`, the same two for aarch64, `musllinux_1_2_x86_64`, `musllinux_1_2_aarch64`, `win_amd64`, and more (win32, win_arm64, i686, armv7l, ppc64le, riscv64). **[P]** ([PyPI JSON](https://pypi.org/pypi/lxml/6.2.1/json)). The source distribution is separate. There is no macOS arm64-only wheel: an arm64 Mac gets `universal2`. No wheel variant without libiconv is listed.

### 3.2 Per-platform evidence

| Platform (wheel) | libiconv in the wheel? | How libxml2 gets its iconv | Evidence | Label |
|---|---|---|---|---|
| Windows win_amd64 | Yes, static, as an LGPL-2.1 library | No source build in lxml. `buildlibxml.py` returns early on Windows and downloads prebuilt libraries from the `lxml/libxml2-win-binaries` releases. That repository's README says it "builds static libiconv, zlib, libxml2, and libxslt" with Visual Studio and carries a `libiconv` submodule and patch. `setupinfo.py` links `libxslt`, `libexslt`, `libxml2`, `iconv`, with an `_a` suffix for static (`iconv_a`, `libxml2_a`), then `zlib` and `WS2_32`. | lxml `buildlibxml.py` and `setupinfo.py` at tag `lxml-6.2.1`; the win-binaries README; lxml `CHANGES.txt` (6.0.0: "Windows binary wheels use ... libiconv 1.17") | **[P]** for the build; **[S]** that it ends up in `etree.pyd` (a downstream project's pull request says so); wheel not opened |
| manylinux x86_64 and aarch64 (both the `2014` and `2_28` tags) | Yes, static | Always built from `libiconv-<version>.tar.gz` fetched from `ftp.gnu.org/pub/gnu/libiconv/`, then libxml2 is configured with `--disable-shared` and `--with-iconv=<our prefix>`. glibc's iconv is not used. | `buildlibxml.py` (`download_libs` downloads libiconv unconditionally; `build_libs` builds it; `lib_names` includes `'iconv'`); `pyproject.toml` sets `STATIC_DEPS="true"` for `*linux_*`; `repair-wheel-command = auditwheel repair`. No glibc or platform branch for iconv. | **[P]** for the scripts. Inference: the resulting `etree*.so` contains libiconv code. |
| musllinux x86_64 and aarch64 | Yes, static | Same path as manylinux (the build script has no musl branch). | Same files as above | **[P]** scripts; inference for the binary |
| macOS arm64 (the `macosx_10_13_universal2` wheel) | Yes, static | Same source build of libiconv, with `configure_darwin_env` adding `-arch` flags for x86_64 and arm64. The system `libiconv.2.dylib` is not used. | `buildlibxml.py`; `pyproject.toml`: macOS `archs = ["x86_64", "universal2"]`. A 2022 bug-tracker comment on an earlier lxml 4.9.x universal2 wheel says `otool` shows `etree.so` links only against `libSystem.B.dylib`. | **[P]** scripts; **[S]** otool comment (older release); inference for 6.2.1 |

Notes on the evidence.

- `buildlibxml.py` has no `--without-iconv`, no `--with-icu`, and no use of the system iconv in any branch. The libxml2 configure flags it passes include `--disable-shared`, `--without-python`, `--with-iconv=<prefix>`, `--with-schematron`, zlib and `--without-lzma`. **[P]** ([6.2.1 `buildlibxml.py`](https://raw.githubusercontent.com/lxml/lxml/lxml-6.2.1/buildlibxml.py), [master `buildlibxml.py`](https://raw.githubusercontent.com/lxml/lxml/master/buildlibxml.py)).
- lxml's own `LICENSES.txt` lists, under "bundled in the binary wheels": zlib (zlib licence), iconv (LGPL 2.1), libxml2 (MIT), libxslt (MIT) and libexslt (MIT). It says these are "linked, used and distributed under their following respective licenses". **[P]** ([LICENSES.txt](https://raw.githubusercontent.com/lxml/lxml/master/LICENSES.txt)). The PyPI JSON lists `LICENSE.txt` and `LICENSES.txt` as licence files of the project (the earlier research read the same JSON; I did not open a wheel to confirm the file is inside it).
- lxml's `CHANGES.txt` says `etree.ICONV_COMPILED_VERSION` is available "when libxml2 uses iconv" (5.2.2 entry). **[P]** (summary of the file). A user can therefore check a wheel at run time; this was not done here (no installation allowed).
- The installation page says macOS wheels are universal2 and that Windows wheels may carry older libraries than Linux and macOS. **[P]** ([lxml.de installation](https://lxml.de/installation.html)).
- The lxml documentation says a static wheel is built with `--static-deps`, "with all of libxml2, libxslt and friends compiled in". **[P]** ([doc/build.txt](https://raw.githubusercontent.com/lxml/lxml/master/doc/build.txt)).
- Download of libiconv uses the GNU FTP site; checksums for 1.18 and 1.19 are pinned in the script. **[P]**

### 3.3 Licence of the bundled libiconv

The GNU libiconv page says the `libiconv` and `libcharset` libraries and their headers are under the LGPL (it does not give a version on that page) and the `iconv` program is under the GPL. **[P]** ([GNU libiconv](https://www.gnu.org/software/libiconv/)). lxml's `LICENSES.txt` gives LGPL 2.1 and links to the 2.1 text. **[P]** A downstream project writes the licence of the 1.17 Windows build as "LGPL-2.1-or-later" **[S]**; I could not read libiconv's source header (the Savannah server returned an error). The program part (GPL) is not linked into lxml: the build script builds the library for linking.

### 3.4 5.x compared with 6.x

| Item | lxml 5.4.0 | lxml 6.2.1 (tag) | Label |
|---|---|---|---|
| Non-Windows libiconv | Always downloaded and built; version not pinned in `pyproject.toml` (newest on the GNU FTP site at build time) | Always built; `pyproject.toml` pins 1.18 globally (the repository's current `master` pins 1.19) | **[P]** |
| Windows libiconv | Prebuilt from `lxml/libxml2-win-binaries` | Same route; `pyproject.toml` sets `LIBICONV_VERSION = "1.19"` for Windows; 6.0.0 release notes say 1.17 for Windows wheels | **[P]**; the version in a given Windows wheel is **[U]** |
| libxml2 | 2.13.8 (pyproject) | 2.14.6 with a backport patch on Linux and macOS; 2.11.9 (security-patched) on Windows (`CHANGES`: 6.0.0, 6.0.1, 6.0.2) | **[P]** |
| macOS wheels | `x86_64`, `universal2` | `x86_64`, `universal2` | **[P]** |
| Any `--without-iconv` or ICU | No | No | **[P]** |

Sources: [5.4.0 `buildlibxml.py`](https://raw.githubusercontent.com/lxml/lxml/lxml-5.4.0/buildlibxml.py), [5.4.0 `pyproject.toml`](https://raw.githubusercontent.com/lxml/lxml/lxml-5.4.0/pyproject.toml), [6.2.1 `pyproject.toml`](https://raw.githubusercontent.com/lxml/lxml/lxml-6.2.1/pyproject.toml), [`CHANGES.txt`](https://raw.githubusercontent.com/lxml/lxml/master/CHANGES.txt). The `master` branch `pyproject.toml` already shows libxml2 2.15.4 and libxslt 1.1.45, which is newer than the 6.2.1 tag; the next release may differ. The `cp39` to `cp311` manylinux builds are pinned to libiconv 1.18 because 1.19 needs GNU make 4 (the `wheels.yml` file); this does not touch cp312 or cp313.

### 3.5 Release facts that bear on the lock

| Release | Date (from `CHANGES.txt`) | Notes |
|---|---|---|
| 6.1.0 | 2026-04-17 | XXE fix in `iterparse()`; `resolve_entities` default changed to `'internal'` |
| 6.1.3 | 2026-09-02 | External parameter entity parsing was allowed by default (fixed) |
| 6.2.0 | 2026-11-27 | Several security fixes; wheels carry libxml2 security fixes |
| 6.2.1 | 2026-11-29 | Fixes regressions of 6.2.0, including an entity crash in `iterparse()`/`XMLPullParser` |

**[P]** (summaries of the changelog; the last 45,000 characters of `CHANGES.txt` were not read, which hold the older entries). The wheels workflow publishes wheels as GitHub release assets; I did not find Trusted Publishing or attestations in `wheels.yml` (the earlier research also found none on the sdist). **[P]** for the workflow reading.

## 4. Does libxml2 still need iconv?

- libxml2's `configure.ac` (master) has `--with-iconv` defaulting to on (`--without-iconv` prints "Disabling ICONV support") and `--with-icu` defaulting to off. **[P]** ([configure.ac](https://raw.githubusercontent.com/GNOME/libxml2/master/configure.ac)).
- `encoding.c` (master): built in, with no iconv or ICU needed, are UTF-8, UTF-16 (LE, BE and plain), ISO-8859-1, US-ASCII and windows-1252. ISO-8859-2 to -16 are built in only when neither iconv nor ICU is compiled in. UCS-4, IBM037, UCS-2, ISO-2022-JP, Shift_JIS and EUC-JP are not built in and need iconv or ICU. **[P]** ([encoding.c](https://raw.githubusercontent.com/GNOME/libxml2/master/encoding.c)).
- libxml2 NEWS: 2.14.0 added an API to install a custom character-encoding converter, so a host could supply its own (ICU in the NEWS example). **[P]** ([NEWS](https://raw.githubusercontent.com/GNOME/libxml2/master/NEWS), first 100,000 characters). Whether lxml uses that API is **[U]**.
- Consequence: a libxml2 built with neither iconv nor ICU would lose legacy encodings (common in older HTML pages and some XML). That is why lxml links one. This is my inference from the two items above.
- libxml2 2.15 specific iconv changes are **[U]** (only the first 100,000 characters of the NEWS file were read; the one 2.15 encoding entry read concerns HTML5 serialization).

## 5. LGPL-2.1 obligations for a project that depends on, but does not vendor or modify, an lxml wheel

What the sources say. This is a report of sources, not legal advice.

| Point | What the source says | Label |
|---|---|---|
| A work that only uses the library | A program that contains no part of the Library but is designed to work with it by linking is a "work that uses the Library". Alone it is not a derivative work and is outside the licence. (Section 5) | **[P]** ([LGPL-2.1](https://www.gnu.org/licenses/old-licenses/lgpl-2.1.en.html)) |
| The combined executable | Linking the two creates an executable that is a derivative of the Library, covered by section 6. (Section 5) | **[P]** |
| Terms for the combined work | Section 6 allows distributing the combined work on terms of your choice, if they let customers modify it for their own use and reverse-engineer it to debug such modifications. | **[P]** |
| Notice | Prominent notice with each copy that the Library is used in it, and a copy of the licence. | **[P]** |
| Source and relinking, option (a) | Provide the Library's complete corresponding source (with changes), and for an executable the "work that uses the Library" as object code or source, so the user can modify the Library and relink. | **[P]** |
| Shared library, option (b) | Alternatively use a suitable shared-library mechanism that loads a copy already on the user's system and works with a modified, interface-compatible version. A static link does not meet (b). | **[P]** |
| Other ways, (c) to (e) | A written offer valid for at least three years; equivalent access from the same place; or confirmation that the user already has the materials. | **[P]** |
| A maintainer statement | None found in lxml's repository files read, its changelog, or the searches run. `LICENSES.txt` is the only statement: it lists iconv as LGPL 2.1 and says the libraries are "linked, used and distributed under their following respective licenses". | **[P]** for the file; absence is not proof |
| How others treat it | A downstream project's pull request says libiconv is statically linked into lxml's `etree.pyd` and that section 6 asks for source, a way to relink, and terms allowing modification and debugging. Another project dropped lxml, reasoning that a licence notice cannot satisfy the LGPL for a one-file binary that cannot be relinked. An issue on a fork of the Windows build scripts says redistributors must pass on the build scripts, and notes the fork has no licence file. | **[S]**, opinions of third parties |

What this means for the project, in my reading (not legal advice).

1. The project's own code is a "work that uses" lxml, which in turn contains libiconv. Apache-2.0 permits modification and reverse engineering for the project's own code, so the section 6 term on the combined work is compatible. **Inference.**
2. If the installer only fetches lxml from PyPI by hash and the project never ships the wheel, the party handing the combined binary to the user is the lxml project and PyPI. **Inference**, not tested against any lxml statement.
3. If the project ever ships a bundle containing the wheel (a frozen app, an offline installer, a container image, a plugin archive with a vendored environment), it becomes a distributor of the combined work, and the section 6 steps (notice, licence text, source or a written offer, relink path) apply to it. **Inference.**
4. The relink path is real for Linux and macOS (the lxml sdist plus `buildlibxml.py` rebuild with any libiconv), and exists for Windows through the `libxml2-win-binaries` scripts. A user can also install lxml from source against a system libxml2 and libiconv. **[P]** for the scripts, **Inference** for the sufficiency.
5. MST-022 (spec 00) says "anything bundled is MIT, Apache-2.0, BSD or similarly permissive" and that copyleft tools are optional extras the user installs. `lxml`'s metadata says BSD-3-Clause, so the SEC-301 scan (which reads package metadata) would pass it. The LGPL part is a nested component the scan cannot see. Accepting lxml is therefore a policy exception to the intent of MST-022, and needs a decision-log entry in the style of D-045. The same pattern appears for `numpy` (GCC runtime library in the wheel), as noted in `docs/research/supply-chain/2026-11-numpy-register.md`.

## 6. Alternatives without lxml

### 6.1 HTML

| Option | Licence | Status | Pure Python or binary | Notes |
|---|---|---|---|---|
| `beautifulsoup4` 4.15.0 with stdlib `html.parser` | MIT (bs4); PSF (stdlib); `soupsieve` MIT | bs4 4.15.0 uploaded 2026-06-07 **[P]** ([PyPI](https://pypi.org/pypi/beautifulsoup4/json)); lxml is only an extra, so bs4 does not pull lxml | Pure Python (`py3-none-any`) | bs4's own docs call `html.parser` "decent" speed and "less lenient than html5lib" and need no dependency. Whether `html.parser` gives `sourceline`/`sourcepos` is **[U]** (research 04 also left it open). The stdlib parser is not a full HTML5 tree builder. |
| `html5lib` 1.1 | MIT | Last release 2020-06-22 **[P]** ([PyPI](https://pypi.org/pypi/html5lib/json)); GitHub shows 86 open issues, no maintenance notice **[P]**; a competitor's table calls it "deprecated and unmaintained" **[S]** | Pure Python; depends on `six` and `webencodings` | bs4 docs: "very slow", "extremely lenient". Not recommended as a new base dependency. |
| `justhtml` | MIT | First release 2025-11-30; many releases since; the latest version number could not be read cleanly with the read limit ([PyPI](https://pypi.org/pypi/justhtml/json)); zero runtime dependencies, Python 3.10+, `py3-none-any` | Pure Python | Claims 100% on the html5lib-tests suite and is slower than C parsers (own README, via a search summary) **[S]**. A young one-project dependency. |
| `selectolax` 1.0.2 | MIT (`license_expression`) | Current **[P]** ([PyPI](https://pypi.org/pypi/selectolax/json)) | Binary (Cython over Lexbor) | Its wheels bundle Lexbor; Lexbor's licence and the wheel platforms were not read **[U]**. Adds a binary wheel per platform, so it moves the problem, not removes it. |

### 6.2 XML

| Option | Licence | Status | Pure Python or binary | Notes |
|---|---|---|---|---|
| stdlib `xml.etree.ElementTree`, `xml.sax`, `xml.parsers.expat` | PSF | Part of Python 3.12 and 3.13; the interpreter loads its Expat (`pyexpat.EXPAT_VERSION`) | Binary inside the interpreter (Expat); no extra wheel | Python docs: Expat does not access local files or the network by default; Expat older than 2.7.2 "may be vulnerable" to billion laughs, quadratic blowup and large tokens. Whether a given interpreter has a newer Expat is checkable at run time. **[P]** ([xml docs](https://docs.python.org/3/library/xml.html)). Line numbers: `xmlparser.CurrentLineNumber` (pyexpat) and `Locator.getLineNumber()` (sax) exist **[P]** ([pyexpat](https://docs.python.org/3/library/pyexpat.html), [sax.reader](https://docs.python.org/3/library/xml.sax.reader.html)). That ElementTree elements carry no line number is **[U]** (not found in the docs read). |
| `defusedxml` 0.7.1 | PSF (PyPI classifier "PSFL"; repo says "licensed to PSF under a Contributor Agreement"; the licence file itself was not read) | Latest stable seen: 0.7.1 (2021-03-08); 0.8.0rc1 and rc2 (2023-09) on PyPI; the repository changelog lists 0.8.0 **[P]** ([PyPI](https://pypi.org/pypi/defusedxml/json), [repo](https://github.com/tiran/defusedxml)). Whether a final 0.8.0 was published is **[U]**. `defusedxml.lxml` is deprecated; the rest needs no lxml | Pure Python | PSF is on the SEC-301 allow-list. It wraps the stdlib parsers and adds refusal of entity declarations and external references. A small own check (reject any entity declaration or DTD through expat's declaration handlers) would achieve the same for SEC-091 with no dependency. **Inference.** |
| `lxml` | BSD-3-Clause, with LGPL-2.1 libiconv in wheels | Active | Binary | Current spec choice. Offers `sourceline` and the SEC-091 option set. |

Standard library caveat for SEC-091: the test the spec asks for (a billion-laughs file and an external-entity file give a failure or inert output) can be written against stdlib expat; whether the Expat in each of the CI interpreters is recent enough is **[U]**.

### 6.3 .docx and .pptx

What the two libraries need lxml for. **[P]**

- `python-docx` 1.2.0 (MIT, uploaded 2025-06-16, `py3-none-any`) requires `lxml>=3.1.0` and `typing_extensions>=4.9.0` ([PyPI](https://pypi.org/pypi/python-docx/json)). Its `oxml/parser.py` builds an `etree.XMLParser`, an `etree.ElementNamespaceClassLookup` mapping tags to Python classes, and parses with `etree.fromstring`. Its `oxml/xmlchemy.py` defines `class BaseOxmlElement(etree.ElementBase, ...)`, overrides `xpath` with a namespace map, and uses `find`, `addprevious` and `etree.tostring` ([parser.py](https://raw.githubusercontent.com/python-openxml/python-docx/master/src/docx/oxml/parser.py), [xmlchemy.py](https://raw.githubusercontent.com/python-openxml/python-docx/master/src/docx/oxml/xmlchemy.py)). The whole object model sits on lxml custom element classes, so it cannot be moved to ElementTree by configuration.
- `python-pptx` 1.0.2 (MIT, uploaded 2024-08-07, `py3-none-any`) requires `Pillow>=3.3.2`, `XlsxWriter>=0.5.7`, `lxml>=3.1.0` and `typing-extensions>=4.9.0` ([PyPI](https://pypi.org/pypi/python-pptx/json)). Its `oxml/__init__.py` uses the same `ElementNamespaceClassLookup` design and registers many tags (`register_element_cls("p:sp", CT_Shape)`) ([source](https://raw.githubusercontent.com/scanny/python-pptx/master/src/pptx/oxml/__init__.py)).
- Both repositories show no archive notice; neither README states a maintenance policy. python-docx's last release (2025-06-16) is about 5 months old and python-pptx's (2024-08-07) about 16 months old as of this date. **[P]** for dates; nothing else was found about their maintenance.
- python-pptx also pulls `Pillow` and `XlsxWriter`. The licences of the libraries bundled in Pillow's binary wheels were not examined **[U]**.

Alternatives.

| Option | Formats | Licence of everything bundled | Pure Python or binary | Status | Fit |
|---|---|---|---|---|---|
| `docx2python` 3.7.2 | .docx | MIT | Pure | 2026-10-28; **requires `lxml>=6.1.1`** ([PyPI](https://pypi.org/pypi/docx2python/json)) | Does not remove lxml |
| `mammoth` 1.13.0 | .docx only | BSD-2-Clause; its only dependency `cobble` 0.1.4 is BSD-2-Clause (classifier and description) | Pure (`py2.py3-none-any`) | 2026-09-26 **[P]** ([mammoth](https://pypi.org/pypi/mammoth/json), [cobble](https://pypi.org/pypi/cobble/json)) | Reads with `xml.dom.minidom` (no lxml, no hardening against entities) ([xmlparser.py](https://raw.githubusercontent.com/mwilliamson/python-mammoth/master/mammoth/docx/xmlparser.py)). Output is HTML or text; the README lists headings, lists, tables, footnotes, endnotes, text boxes, and ignores comments by default; says it "performs no sanitisation of the source document" and calls Markdown output deprecated. Table cell spans and the cell-grid output ING-140 asks for were not checked **[U]**. It is not a .pptx library. |
| `docx2txt` 0.9 | .docx text | Licence field unset (a `LICENSE.txt` is listed; its terms were not read) | Pure, no dependencies | 2025-03-24 | Plain text only; no headings or tables. Not suitable. |
| Own reader over `zipfile` and expat/ElementTree | .docx, .pptx | Stdlib (PSF) | Pure | Our code | Needs: part discovery through relationships, `styles.xml` and style inheritance (heading levels), numbering for lists, `w:tbl` with `gridSpan` and `vMerge` for the cell grid, `docProps/core.xml`; for .pptx, slide order from `presentation.xml`, shapes, tables, notes. A search found the method described for .pptx (read `ppt/slides/slideN.xml`, collect `a:t`) but no maintained lxml-free Python library; `pptx2txt2` was seen only as a name and not read **[U]**. Also needs ZIP-bomb limits. My estimate: roughly 600 to 1,000 lines plus fixtures for the two formats (judgement, not measured). |
| `python-docx` and `python-pptx` as an optional extra | .docx, .pptx | MIT plus lxml | Pure plus binary | Active enough | Keeps full structure; moves lxml out of the base. |

## 7. Other base-install candidates and lxml

From PyPI JSON `requires_dist`, read 2026-11-29. **[P]** each, subject to the 100,000-character read limit noted on the long pages.

| Package (version) | Licence | Requires lxml? |
|---|---|---|
| `beautifulsoup4` 4.15.0 | MIT | No; `lxml` is an optional extra only. Requires `soupsieve`, `typing-extensions` |
| `python-oxmsg` 0.0.2 | MIT | No (`click`, `olefile`, `typing_extensions`) |
| `nbformat` 5.11.1 | BSD-3-Clause | No (`fastjsonschema`, `jsonschema`, `jupyter-core`, `traitlets`; those four were not followed further **[U]**) |
| `openpyxl` 3.1.5 | MIT | Not required (`et-xmlfile` only; `et-xmlfile` 2.0.0, MIT, has no dependencies). **Uses lxml when it is installed** and `defusedxml` when installed, switchable by `OPENPYXL_LXML` and `OPENPYXL_DEFUSEDXML` **[S]** (a search summary of its docs and source; the install page returned 404 and the source mirror an access-denied page) |
| `pypdf` 7.2.0 | BSD-3-Clause | No (extras only) |
| `pypdfium2` 5.15.2 | `BSD-3-Clause, Apache-2.0, dependency licenses` | No mandatory dependencies. Bundles PDFium (not examined here) |
| `markdown-it-py` 4.3.0 | MIT | No (`mdurl`) |
| `python-frontmatter` 1.3.0 | MIT | No (`pyyaml`) |
| `ruamel.yaml` 0.19.1 | MIT | No (all dependencies are extras) |
| `striprtf` 0.0.35 | BSD-3-Clause | No |
| `python-docx`, `python-pptx` | MIT | **Yes**, required |
| `trafilatura` 2.4.0 (optional, research 04) | Apache-2.0 | **Yes**, `lxml>=6.1.3` is a core requirement |
| `tree-sitter` and grammar wheels | not checked | **[U]** |

Not checked: `mcp`'s own tree and the existing lock's other entries. A lock-wide search for `lxml` is the reliable test (for example `uv tree --invert --package lxml` after adding it, which resolves packages and so needs the owner's go-ahead).

## 8. Options compared

| Option | Formats affected | Licence of everything bundled | Pure Python or binary | Effort and risk |
|---|---|---|---|---|
| (a) Keep lxml in the base install, record a decision and a notice | None; spec 03 section 8.3 stays as written | lxml BSD-3-Clause; libxml2, libxslt, libexslt MIT; zlib; **libiconv LGPL-2.1 static** | Binary wheels (lxml); python-docx and python-pptx pure | Lowest effort. Needs a decision-log entry and a third-party notice. Risk: policy exception to MST-022; if the project ever redistributes the wheel it takes on section 6 duties. lxml had four security releases in 7 months, so pin and track it |
| (b) Put lxml-needing formats (.docx, .pptx, and any HTML or XML still using lxml) in an optional extra `[office]` | .docx, .pptx absent in the base install; HTML and XML move to stdlib | Base: permissive only. Extra: adds lxml and the LGPL component, installed by the user | Base pure Python plus stdlib; extra binary | Moderate effort: HTML and XML parsers on `html.parser` and expat; guard for missing extra with a notice. Risk: users lose Word and PowerPoint in the base install, a gap against spec 03 section 8.3 |
| (c) No lxml anywhere in the base install | All five formats on other code | stdlib (PSF), bs4 (MIT), `mammoth` (BSD-2-Clause) or own code | Pure Python plus the interpreter's Expat | Highest effort: HTML and XML are small; .docx via `mammoth` or own reader, .pptx own reader; fidelity and edge-case risk, test and maintenance load; XML lines only through expat. Several parsers to harden against ZIP and XML attacks |
| (c1) Hybrid: stdlib text readers for .docx and .pptx in the base, with `python-docx` and `python-pptx` in an extra for full structure | .docx, .pptx | As (b) | As (b) | Two code paths per format; double testing; a visible quality difference between base and extra |

## 9. Recommendation

Choose **(a): accept lxml with a recorded note**, with a documented exit to (b).

Reasoning.

1. The libiconv question is settled for every platform we support: all of them carry it, so no choice of wheel avoids it, and a lock file cannot pick a clean variant. (Section 3.)
2. The obligations the FSF text puts on a distributor are met by lxml's own distribution (it ships `LICENSES.txt` and its build scripts are public). A project that installs by hash from PyPI and does not redistribute the wheel is outside section 6 on my reading. (Section 5.) This changes if a bundled app, installer or container is planned, so the note should say so.
3. The alternatives cost a lot for little legal gain. No .pptx library without lxml exists in what I found, and a .docx path means giving up python-docx's style, numbering and table handling or rebuilding them. (Section 6.3.)
4. The spec uses lxml in three places (HTML, XML, and via python-docx and python-pptx). Dropping lxml from the HTML and XML paths alone achieves nothing for the licence question while python-docx stays. If the owner wants a smaller lxml surface for security reasons, doing HTML on bs4 `html.parser` is cheap, but that is a separate decision.

What the decision entry should record: lxml 6.x binary wheels statically include libiconv (LGPL-2.1) on all supported platforms; the project depends on lxml and does not modify or redistribute it; the wheel carries its own `LICENSES.txt`; the third-party notices list libiconv; any packaged bundle must be reviewed under LGPL-2.1 section 6 first; and the fallback is (b).

If the owner reads MST-022 strictly (no LGPL code inside any base-install wheel), the next best choice is **(b)** rather than (c): keep python-docx and python-pptx, move them with lxml to an `[office]` extra, and use bs4 `html.parser` and stdlib expat for HTML and XML in the base. Choose (c) only when "no lxml and full Office support in the base" is required, and budget it as a new parser project.

Two practical items either way.

- **Lock pin.** 6.2.1 was uploaded 2026-11-29; with a 7-day cutoff the lock would select 6.1.3 or wait. 6.2.0 and 6.2.1 contain security fixes, so decide whether the cutoff has an exception. (Section 3.5.)
- **Run-time check.** After lxml enters the lock, `lxml.etree.ICONV_COMPILED_VERSION` on each CI platform would turn the inference in section 3.2 into a measurement. That needs an install, so it needs the owner's approval first.

## 10. What I could not verify

1. **The contents of any lxml wheel.** No wheel was opened. That libiconv code is inside each wheel's `etree` library is inferred from the build scripts (and, for Windows, a third party's statement and the win-binaries README). The PyPI file inspector was not reachable (a client-side error page). **[U]**
2. **Which libiconv version is in each 6.2.1 wheel.** The tag's `pyproject.toml` says 1.18 (Linux, macOS) and 1.19 (Windows); 6.0.0 release notes said 1.17 for Windows; the Windows archives come from a separate repository's releases whose list I could not read (the releases section was empty on the page I fetched). **[U]**
3. **That lxml's `LICENSES.txt` is inside each wheel.** The PyPI JSON lists it among the project's licence files; the wheel archive was not read.
4. **The licence of the `libxml2-win-binaries` build scripts**; the page showed a `LICENSE` file whose type was not visible. A fork's issue says the fork has none. **[U]**
5. **Any lxml maintainer statement on the LGPL.** Searched in the repository files read and in several web searches; nothing found. Absence is not proof.
6. **The libiconv source licence header** (Savannah returned a 502); I rely on the GNU page ("under the LGPL") and lxml's "LGPL 2.1".
7. **Whether lxml registers a custom encoding handler with libxml2 2.14+**, and what libxml2 2.15 changed about iconv.
8. **Whether the interpreters in CI (Windows, macOS, Linux; 3.12 and 3.13, uv-managed) have an Expat new enough** for the billion-laughs protections; `pyexpat.EXPAT_VERSION` would show it.
9. **Whether `html.parser` provides `sourceline`/`sourcepos` in bs4**, and whether ElementTree exposes line numbers (the spec wants an XML line in `native`).
10. **Full fidelity of `mammoth`** against spec 03's needs (cell spans, list levels), and the existence of a maintained lxml-free .pptx library (a search found none; this is not proof).
11. **Lexbor's licence and `selectolax`'s wheel platforms**; **`justhtml`'s current version and release dates** (the JSON was truncated); **`soupsieve`'s current version** (the summary was inconsistent).
12. **Licences of the libraries bundled in `Pillow` and `pypdfium2` wheels**, and the transitive dependencies of `nbformat` and `mcp`.
13. **Whether `defusedxml` 0.8.0 final exists on PyPI**, and the text of its licence file.
14. **lxml wheel attestations and Trusted Publishing** (not in the workflow I read; PyPI's project page was not readable).

Two fetch results returned unrelated automated-access notices (an Anubis access-denied page from a Mercurial mirror and a PyPI inspector error page). No page contained text addressed to an AI assistant.

## 11. Sources

lxml (primary)
- https://pypi.org/pypi/lxml/6.2.1/json
- https://raw.githubusercontent.com/lxml/lxml/master/LICENSES.txt
- https://raw.githubusercontent.com/lxml/lxml/master/buildlibxml.py
- https://raw.githubusercontent.com/lxml/lxml/lxml-6.2.1/buildlibxml.py
- https://raw.githubusercontent.com/lxml/lxml/lxml-6.2.1/setupinfo.py
- https://raw.githubusercontent.com/lxml/lxml/lxml-6.2.1/pyproject.toml
- https://raw.githubusercontent.com/lxml/lxml/master/pyproject.toml
- https://raw.githubusercontent.com/lxml/lxml/master/.github/workflows/wheels.yml
- https://raw.githubusercontent.com/lxml/lxml/master/.github/workflows/cache_libs.yml
- https://raw.githubusercontent.com/lxml/lxml/lxml-5.4.0/buildlibxml.py
- https://raw.githubusercontent.com/lxml/lxml/lxml-5.4.0/pyproject.toml
- https://raw.githubusercontent.com/lxml/lxml/master/CHANGES.txt and https://raw.githubusercontent.com/lxml/lxml/lxml-6.2.1/CHANGES.txt
- https://raw.githubusercontent.com/lxml/lxml/master/doc/build.txt
- https://lxml.de/installation.html
- https://api.github.com/repos/lxml/lxml/contents/?ref=lxml-6.2.1
- https://github.com/lxml/libxml2-win-binaries

libxml2, libiconv, LGPL, Python
- https://raw.githubusercontent.com/GNOME/libxml2/master/configure.ac
- https://raw.githubusercontent.com/GNOME/libxml2/master/encoding.c
- https://raw.githubusercontent.com/GNOME/libxml2/master/NEWS
- https://www.gnu.org/software/libiconv/
- https://www.gnu.org/licenses/old-licenses/lgpl-2.1.en.html
- https://docs.python.org/3/library/xml.html
- https://docs.python.org/3/library/pyexpat.html
- https://docs.python.org/3/library/xml.sax.reader.html

Secondary (issues, pull requests, search results)
- https://bugs.launchpad.net/lxml/+bug/1913032 (otool comment on an earlier macOS wheel)
- https://github.com/mhils/libxml2-win-binaries/issues/22
- https://github.com/DavidSiegl/hyprmuse/pull/39
- https://github.com/Abe-Borg/Spec_Cleanse/pull/39 (read only through a search summary; the page itself returned 404)
- Web searches on lxml/libiconv/LGPL, openpyxl optional dependencies, a pure-Python HTML5 parser, and lxml-free .pptx extraction

Alternatives and dependency metadata (PyPI JSON, primary)
- https://pypi.org/pypi/python-docx/json, https://pypi.org/pypi/python-pptx/json
- https://pypi.org/pypi/docx2python/json, https://pypi.org/pypi/mammoth/json, https://pypi.org/pypi/cobble/json, https://pypi.org/pypi/docx2txt/json
- https://pypi.org/pypi/beautifulsoup4/json, https://pypi.org/pypi/html5lib/json, https://pypi.org/pypi/justhtml/json, https://pypi.org/pypi/selectolax/json, https://pypi.org/pypi/soupsieve/json
- https://pypi.org/pypi/defusedxml/json, https://github.com/tiran/defusedxml
- https://pypi.org/pypi/python-oxmsg/json, https://pypi.org/pypi/nbformat/json, https://pypi.org/pypi/openpyxl/json, https://pypi.org/pypi/et-xmlfile/json, https://pypi.org/pypi/pypdf/json, https://pypi.org/pypi/pypdfium2/json, https://pypi.org/pypi/markdown-it-py/json, https://pypi.org/pypi/python-frontmatter/json, https://pypi.org/pypi/ruamel.yaml/json, https://pypi.org/pypi/striprtf/json, https://pypi.org/pypi/trafilatura/json
- https://raw.githubusercontent.com/python-openxml/python-docx/master/src/docx/oxml/parser.py
- https://raw.githubusercontent.com/python-openxml/python-docx/master/src/docx/oxml/xmlchemy.py
- https://raw.githubusercontent.com/python-openxml/python-docx/master/pyproject.toml
- https://raw.githubusercontent.com/scanny/python-pptx/master/src/pptx/oxml/__init__.py
- https://raw.githubusercontent.com/mwilliamson/python-mammoth/master/mammoth/docx/xmlparser.py, https://github.com/mwilliamson/python-mammoth
- https://github.com/html5lib/html5lib-python
- https://www.crummy.com/software/BeautifulSoup/bs4/doc/

Repository files read
- `docs/research/supply-chain/2026-11-register-release-history.md`, `docs/specs/03-ingestion.md` (section 8.3), `docs/specs/00-master-spec.md` (MST-022), `docs/specs/15-security-and-privacy.md` (SEC-091, SEC-301), `docs/research/supply-chain/2026-11-numpy-register.md`
