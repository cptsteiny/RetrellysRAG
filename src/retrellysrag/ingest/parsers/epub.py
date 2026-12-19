"""The EPUB parser (spec 03 section 8.3 "EPUB"; ING-095, ING-103; spec 01 DAT-003, DAT-121,
section 7.2; spec 15 SEC-091, SEC-092; M1 P2 Task 19).

`zipfile` and `lxml` only (never `ebooklib`): `lxml` is imported inside functions, never at module
level (`ingest.parsers.safe_lxml` builds every parser with the options of SEC-091).

**Safety.** The archive goes through `security.zipcheck.check_zip` first (SEC-092: total size,
expansion ratio, member names; the limits are `ingest.limits.max_archive_bytes` and
`.max_archive_ratio` in `ParseOptions`). Member names are looked up in the archive, never used as
file system paths. Nothing is executed and nothing is fetched: a stylesheet, an image or a script
the XHTML names is never opened.

**Reading.** `META-INF/container.xml` names the package document (OPF); its spine lists the content
items, and each XHTML item (`application/xhtml+xml`, `text/html`) is read in spine order,
`linear="no"` items included, through the HTML parser's block reader (`parsers.html.read_page`): the
same blocks, the same `native.dom_path`, the same hidden-content rule (ING-095, counted in
`hidden_dropped=<n>`, flagged `native.flags`), the same tables (with `ingest.special.tables` off
they read as paragraphs and `has_tables` is not among the capabilities used, ING-131, U17-F7), and
one document budget for the whole book (`html.MAX_DOCUMENT_CHARS` and `.MAX_DOCUMENT_POSITIONS`:
over it the book fails `document_too_large`, U17-F2). The XHTML is parsed as XML with the safe
options, so a member that is not well-formed is a parse failure; an entity reference the document
type declares (`&nbsp;`) reads as its character, any other is left out. Each item is its own
document: the heading path starts over, and `native.spine_item` is the item's archive path (DAT-121:
no page). `table_id` runs on across the book (ING-112). An item that is not XHTML (an image, a
stylesheet), a spine entry the manifest does not list, an item whose member is missing, and a spine
entry or manifest item naming a member already read (each member is read at most once: a few
kilobytes of spine could otherwise name one chapter thousands of times, U17-F1) are not read; their
number is the warning `spine_items_skipped=<n>`.

**Metadata** (DAT-003) from the package document: `title` is the first `dc:title`; `author` the
`dc:creator`s joined with `, `; each `dc:date` is `embedded_created` (`embedded_modified` when its
`opf:event` is `modification`), `found_in` `dc:date`; `<meta property="dcterms:modified">` is
`embedded_modified`, `found_in` `dcterms:modified`; `properties["keywords"]` is the list of
`dc:subject`s.

**Errors.** `ING_PARSE_FAILED` with `detail.cause` from an allow-list: `archive_total_size`,
`archive_ratio`, `archive_member_name` (SEC-092), `not_a_zip` (`zipfile.BadZipFile`, and a member
whose compressed data is damaged: `zlib.error`), `malformed_xml` (the container, the package or
an item), `missing_part` (no container, no package named by it, or no rootfile) and the causes of
`html` for an item's tables and for the document budget (`table_too_large`,
`document_too_large`). Any other exception keeps its own type, and the parse child then
answers `ING_PARSE_FAILED` without its text (ING-103).
"""

from __future__ import annotations

import posixpath
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import unquote

from retrellysrag.ingest.blocks import ParseResult, RawDate
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parsers import html, safe_lxml
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.security.zipcheck import ArchiveRefused, check_zip

__all__ = ["EpubParser", "create_parser"]

PARSER_REVISION = f"{html.PARSER_REVISION}.1"  # this module's, after the HTML reader's
MAX_ARCHIVE_BYTES = 1024**3  # [CAL] SEC-092: `ingest.limits.max_archive_bytes` when not set
MAX_ARCHIVE_RATIO = 100  # [CAL] SEC-092: `ingest.limits.max_archive_ratio` when not set
_DC = "http://purl.org/dc/elements/1.1/"
_OPF = "http://www.idpf.org/2007/opf"
_CONTENT_TYPES = frozenset({"application/xhtml+xml", "text/html"})


def _failed(cause: str) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": cause})


def _limit(options: ParseOptions, key: str, default: int) -> int:
    value = options.get(key, default)
    return value if isinstance(value, int) and not isinstance(value, bool) else default


class _Archive:
    """The members of a checked archive, found by name without regard to case."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self.zip = archive
        self._names = archive.namelist()
        self._folded: dict[str, str] | None = None

    def find(self, name: str) -> str | None:
        if name in self._names:
            return name
        if self._folded is None:
            self._folded = {n.casefold(): n for n in self._names}
        return self._folded.get(name.casefold())

    def read(self, member: str) -> bytes:
        try:
            return self.zip.read(member)
        except (zipfile.BadZipFile, zlib.error):
            raise _failed("not_a_zip") from None


def _open(data: bytes, options: ParseOptions) -> zipfile.ZipFile:
    try:
        return check_zip(
            data,
            max_total_bytes=_limit(options, "ingest.limits.max_archive_bytes", MAX_ARCHIVE_BYTES),
            max_ratio=_limit(options, "ingest.limits.max_archive_ratio", MAX_ARCHIVE_RATIO),
        )
    except ArchiveRefused as exc:
        raise _failed(f"archive_{exc.reason}") from None
    except zipfile.BadZipFile:
        raise _failed("not_a_zip") from None


def _local(element: object) -> str:
    tag = element.tag  # type: ignore[attr-defined]
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _text(element: object) -> str | None:
    value = " ".join("".join(element.itertext()).split())  # type: ignore[attr-defined]
    return value or None


def _children(element: object, name: str) -> Iterator[object]:
    for child in element:  # type: ignore[attr-defined]
        if _local(child) == name:
            yield child


@dataclass
class _Package:
    directory: str
    title: str | None
    creators: list[str]
    dates: list[RawDate]
    subjects: list[str]
    manifest: dict[str, tuple[str, str]]  # id -> (href, media type)
    spine: list[str]  # idrefs


def _package(archive: _Archive) -> _Package:
    container_name = archive.find("META-INF/container.xml")
    if container_name is None:
        raise _failed("missing_part")
    container = safe_lxml.parse_xml(archive.read(container_name))
    full_path = next(
        (
            path
            for rootfile in container.iter()
            if _local(rootfile) == "rootfile"
            and (path := (rootfile.get("full-path") or "").strip())
        ),
        None,
    )
    opf_name = archive.find(posixpath.normpath(full_path.lstrip("/"))) if full_path else None
    if opf_name is None:
        raise _failed("missing_part")
    opf = safe_lxml.parse_xml(archive.read(opf_name))
    package = _Package(posixpath.dirname(opf_name), None, [], [], [], {}, [])
    for section in opf:
        match _local(section):
            case "metadata":
                for item in section:
                    _metadata_item(package, item)
            case "manifest":
                for item in _children(section, "item"):
                    ident, href = item.get("id"), item.get("href")  # type: ignore[attr-defined]
                    if ident and href:
                        media = (item.get("media-type") or "").strip().lower()  # type: ignore[attr-defined]
                        package.manifest.setdefault(ident, (href, media))
            case "spine":
                package.spine = [
                    ref.get("idref") or ""
                    for ref in _children(section, "itemref")  # type: ignore[attr-defined]
                ]
    return package


def _metadata_item(package: _Package, item: object) -> None:
    tag = item.tag  # type: ignore[attr-defined]
    if not isinstance(tag, str):
        return
    value = _text(item)
    if value is None:
        return
    if tag == f"{{{_DC}}}title" and package.title is None:
        package.title = value
    elif tag == f"{{{_DC}}}creator":
        package.creators.append(value)
    elif tag == f"{{{_DC}}}subject":
        package.subjects.append(value)
    elif tag == f"{{{_DC}}}date":
        event = item.get(f"{{{_OPF}}}event")  # type: ignore[attr-defined]
        kind = "embedded_modified" if event == "modification" else "embedded_created"
        package.dates.append(RawDate(kind, value, "dc:date"))
    elif _local(item) == "meta" and item.get("property") == "dcterms:modified":  # type: ignore[attr-defined]
        package.dates.append(RawDate("embedded_modified", value, "dcterms:modified"))


def _member_of(archive: _Archive, package: _Package, href: str) -> str | None:
    """The archive member an item's `href` names (percent-decoded, relative to the package
    document, a fragment cut off), or None when the archive has none."""
    path = unquote(href.split("#", 1)[0]).replace("\\", "/")
    if not path:
        return None
    joined = posixpath.normpath(posixpath.join(package.directory, path.lstrip("/")))
    if joined.startswith("../") or joined in {"..", "."}:
        return None
    return archive.find(joined)


@dataclass(frozen=True)
class EpubParser:
    name: str
    version: str

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        archive = _Archive(_open(data, options))
        try:
            return self._read(archive, options)
        finally:
            archive.zip.close()

    def _read(self, archive: _Archive, options: ParseOptions) -> ParseResult:
        package = _package(archive)
        builder = html.Builder(options)
        skipped = 0
        read: set[str] = set()  # each member is read at most once (U17-F1)
        try:
            for idref in package.spine:
                href, media = package.manifest.get(idref, ("", ""))
                member = _member_of(archive, package, href) if media in _CONTENT_TYPES else None
                if member is None or member in read:
                    skipped += 1
                    continue
                read.add(member)
                page = safe_lxml.parse_xml(archive.read(member))
                builder.reset_path()
                builder.extra = {"spine_item": member}
                html.read_page(page, builder)
        except RecursionError:
            raise _failed("too_deep") from None
        warnings: list[str] = []
        if skipped:
            warnings.append(f"spine_items_skipped={skipped}")
        if builder.dropped:
            warnings.append(f"hidden_dropped={builder.dropped}")
        return ParseResult(
            blocks=tuple(builder.blocks),
            title=package.title,
            author=", ".join(package.creators) or None,
            date_candidates=tuple(package.dates),
            properties={"keywords": package.subjects} if package.subjects else {},
            capabilities=FORMATS["epub"].capabilities
            - (frozenset() if builder.tables_on else {"has_tables"}),
            warnings=tuple(warnings),
        )


def create_parser(format_id: str) -> EpubParser:
    if format_id != "epub":
        raise LookupError(f"the epub module has no parser for {format_id!r}")
    return EpubParser("lxml", f"{PARSER_REVISION}+{safe_lxml.lxml_version()}")
