"""Format detection (spec 03 ING-021, ING-022, ING-023, ING-116, ING-117).

The extension chooses a format (ING-117, without regard to case) and the content confirms it;
on disagreement the content wins (ING-021). `detect_format` returns a `format_id` of the format
table (`ingest.formats.FORMATS`) or the `SkipReason` the file is skipped with. Whether a parser
for that format is installed is discovery's question (`ingest.discover`), not this module's.

Content checks, in this order; the first that recognises the head decides, whatever the
extension says:

1. `%PDF-` in the first 1,024 bytes: `pdf`, or `encrypted` when a trailer names `/Encrypt`
   (looked for in the head and in the last 64 KiB `[CAL]`).
2. `{\\rtf` at the start: `rtf`.
3. A compound file (OLE2): under `.doc`, `.xls` or `.ppt`, `legacy_office`. Otherwise by the
   stream names it holds: `EncryptedPackage` (a password-protected Office file) `encrypted`; an
   Outlook message's property stream `msg`; a Word, Excel or PowerPoint stream
   `legacy_office`; none of them `unsupported_format`.
4. A zip archive, by member names (ING-021): `word/document.xml`, `ppt/presentation.xml` or
   `xl/workbook.xml` beside `[Content_Types].xml` give `docx`, `pptx`, `xlsx` (`encrypted` when
   a member is encrypted); `mimetype` with `META-INF/container.xml` gives `epub`; anything else
   is `archive` (not expanded).
5. `puremagic` (MIT), only for a head that is not text: an image of ING-117 gives `image`, a
   compressed file or archive `archive`, any other known signature `unsupported_format`.
6. No signature: the extension's text format when the head is text, `binary` when it is not;
   for an unknown extension, or one the content did not confirm, `text` when the head is text
   and `unknown_text_as_plaintext` is true (ING-023), `binary` otherwise.

"The head is text" (ING-023): the first 8 KiB `[CAL]` hold no NUL byte and decode as text, as
ING-104's decoder decides it: they decode with no replacement, or they are UTF-8 with stray
bytes whose other non-ASCII characters outnumber the replacements (ING-104 step 3). A character
cut at the end of the head needs no care: ING-104 keeps such a head as text. A file whose
extension names a text format (`html`, `json`, `code:python` and the rest) may also open with a
UTF-16 or UTF-32 byte-order mark, which ING-104 decodes, and then holds NUL bytes; for an unknown
extension the NUL rule of ING-023 holds as written.

Zip member names are read from the archive's central directory with `zipfile` (no member is
decompressed, and no name is used as a path). The archive limits of SEC-092
(`security.zipcheck.check_zip`) need the whole file and apply when a parser opens it (ING-103);
detection only names the format. A file that starts like a zip archive but that `zipfile` cannot
read is an `archive`.

Errors: an `OSError` from reading `path` (for a zip directory, a compound file's streams or a
PDF's tail) propagates; discovery maps it. `puremagic`'s own "no match" errors mean no
signature. Any other error propagates.
"""

from __future__ import annotations

import os
import re
import zipfile
from enum import StrEnum

import puremagic

from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import FORMATS

__all__ = [
    "LEGACY_OFFICE_EXTENSIONS",
    "TEXT_SNIFF_BYTES",
    "SkipReason",
    "detect_format",
    "extension_of",
    "format_by_extension",
    "is_text",
]

TEXT_SNIFF_BYTES = 8 * 1024  # ING-023 [CAL]: the head that decides text or binary
_PDF_MARK_WITHIN = 1024  # a PDF's header may follow up to 1 KiB of other bytes
_PDF_TAIL_BYTES = 64 * 1024  # [CAL] where the last trailer's /Encrypt is looked for
_SCAN_CHUNK = 1024 * 1024  # a compound file's streams are looked for in chunks this large

LEGACY_OFFICE_EXTENSIONS = frozenset({".doc", ".xls", ".ppt"})  # ING-022
_OOXML_EXTENSIONS = frozenset({".docx", ".pptx", ".xlsx", ".xlsm"})
_IMAGE_EXTENSIONS = frozenset(FORMATS["image"].extensions)
_ARCHIVE_EXTENSIONS = frozenset(
    {".zip", ".gz", ".tgz", ".bz2", ".tbz2", ".xz", ".txz", ".7z", ".rar", ".tar", ".zst"}
    | {".lz", ".lzma", ".z", ".cab", ".arj", ".lzh", ".cpio", ".ar"}
)

_CFB_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_PDF_ENCRYPT = re.compile(rb"/Encrypt\s*(?:\d+\s+\d+\s+R|<<)")
_UTF16_32_BOMS = (b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")


class SkipReason(StrEnum):
    """Why a file is skipped, never failed (ING-022; ING-013's `undecodable_name`)."""

    UNSUPPORTED_FORMAT = "unsupported_format"
    LEGACY_OFFICE = "legacy_office"
    ENCRYPTED = "encrypted"
    ARCHIVE = "archive"
    NEEDS_OCR_EXTRA = "needs_ocr_extra"
    BINARY = "binary"
    TOO_LARGE = "too_large"
    UNDECODABLE_NAME = "undecodable_name"


def _stream(name: str) -> bytes:
    return name.encode("utf-16-le")


_ENCRYPTED_STREAM = _stream("EncryptedPackage")
_MSG_STREAM = _stream("__properties_version1.0")
_LEGACY_STREAMS = tuple(_stream(n) for n in ("WordDocument", "Workbook", "PowerPoint Document"))
_LEGACY_BOOK = _stream("Book\x00")  # Excel 5/95 workbook stream, with its terminator

_BY_EXTENSION: dict[str, str] = {
    ext: entry.format_id for entry in FORMATS.values() for ext in entry.extensions
}


def extension_of(name: str) -> str:
    """The extension of a file name, lower case with its dot (`.pdf`), or `""`. A leading dot
    alone (`.gitignore`) is a name, not an extension."""
    base = os.path.basename(name)
    dot = base.rfind(".")
    if dot <= 0:
        return ""
    return base[dot:].lower()


def format_by_extension(name: str) -> str | None:
    """The `format_id` ING-117 gives a file name's extension, matched without regard to case."""
    return _BY_EXTENSION.get(extension_of(name))


def is_text(head: bytes, *, allow_bom_nul: bool = False) -> bool:
    """Whether `head` reads as text (ING-023): no NUL byte, and ING-104's decoder keeps it
    as text. With `allow_bom_nul`, a head that opens with a UTF-16 or UTF-32 byte-order mark
    may hold NUL bytes (a known text extension: ING-104 decodes it)."""
    bom = allow_bom_nul and head.startswith(_UTF16_32_BOMS)
    if not bom and b"\x00" in head:
        return False
    text, replaced = decode(head)
    if replaced == 0:
        return True
    others = sum(1 for ch in text if ch >= "\x80" and ch != "\ufffd")
    return others > text.count("\ufffd")


def _pdf_encrypted(path: str, head: bytes) -> bool:
    if _PDF_ENCRYPT.search(head):
        return True
    with open(path, "rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        stream.seek(max(0, size - _PDF_TAIL_BYTES))
        return _PDF_ENCRYPT.search(stream.read(_PDF_TAIL_BYTES)) is not None


def _cfb_streams(path: str, wanted: tuple[bytes, ...]) -> set[bytes]:
    """Which of `wanted` (UTF-16 stream names) the compound file at `path` holds anywhere."""
    found: set[bytes] = set()
    overlap = max(len(w) for w in wanted) - 1
    tail = b""
    with open(path, "rb") as stream:
        while len(found) < len(wanted):
            chunk = stream.read(_SCAN_CHUNK)
            if not chunk:
                break
            window = tail + chunk
            found.update(w for w in wanted if w in window)
            tail = window[-overlap:]
    return found


def _compound(path: str, ext: str) -> str:
    if ext in LEGACY_OFFICE_EXTENSIONS:
        return SkipReason.LEGACY_OFFICE
    streams = _cfb_streams(path, (_ENCRYPTED_STREAM, _MSG_STREAM, *_LEGACY_STREAMS, _LEGACY_BOOK))
    if _ENCRYPTED_STREAM in streams:
        return SkipReason.ENCRYPTED
    if _MSG_STREAM in streams and (ext == ".msg" or ext not in _OOXML_EXTENSIONS):
        return "msg"
    if streams & {*_LEGACY_STREAMS, _LEGACY_BOOK}:
        return SkipReason.LEGACY_OFFICE
    return SkipReason.UNSUPPORTED_FORMAT


def _zip(path: str) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
    except (zipfile.BadZipFile, UnicodeDecodeError, NotImplementedError, EOFError):
        return SkipReason.ARCHIVE
    names = {info.filename for info in infos}
    encrypted = any(info.flag_bits & 0x1 for info in infos)
    office: str | None = None
    if "[Content_Types].xml" in names:
        if "word/document.xml" in names:
            office = "docx"
        elif "ppt/presentation.xml" in names:
            office = "pptx"
        elif "xl/workbook.xml" in names:
            office = "xlsx"
    elif "mimetype" in names and "META-INF/container.xml" in names:
        office = "epub"
    if office is None:
        return SkipReason.ARCHIVE
    return SkipReason.ENCRYPTED if encrypted else office


def _magic(head: bytes) -> str | None:
    """`puremagic`'s reading of a binary head: `image`, `archive`, `unsupported_format`, or None
    when it knows no signature."""
    try:
        matches = puremagic.magic_string(head)
    except (puremagic.PureError, ValueError):  # no match; an empty input
        return None
    if not matches:
        return None
    ext = matches[0].extension.lower()
    if ext in _IMAGE_EXTENSIONS:
        return "image"
    if ext in _ARCHIVE_EXTENSIONS:
        return SkipReason.ARCHIVE
    return SkipReason.UNSUPPORTED_FORMAT


def _signature(path: str, head: bytes, ext: str) -> str | None:
    """What the content says on its own, or None when no signature decides."""
    if b"%PDF-" in head[:_PDF_MARK_WITHIN]:
        return SkipReason.ENCRYPTED if _pdf_encrypted(path, head) else "pdf"
    if head.startswith(b"{\\rtf"):
        return "rtf"
    if head.startswith(_CFB_SIGNATURE):
        return _compound(path, ext)
    if head.startswith(_ZIP_SIGNATURES):
        return _zip(path)
    if head and not is_text(head, allow_bom_nul=True):
        return _magic(head)
    return None


def detect_format(path: str, head: bytes, *, unknown_text_as_plaintext: bool = True) -> str:
    """The `format_id` of the file at `path`, whose first bytes are `head` (at least
    `TEXT_SNIFF_BYTES` of them, or the whole file), or the `SkipReason` it is skipped with
    (ING-021 to ING-023, ING-116). `path` is read again only for a zip's member names, a
    compound file's streams and a PDF's tail. A `SkipReason` is a `str` too: test with
    `isinstance(result, SkipReason)`."""
    ext = extension_of(path)
    signed = _signature(path, head, ext)
    if signed is not None:
        return signed
    claimed = _BY_EXTENSION.get(ext)
    if claimed is not None and FORMATS[claimed].sniff == "text":
        return claimed if is_text(head, allow_bom_nul=True) else SkipReason.BINARY
    if unknown_text_as_plaintext and is_text(head):
        return "text"
    return SkipReason.BINARY
