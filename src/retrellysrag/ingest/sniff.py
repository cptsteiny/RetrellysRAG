"""Format detection (spec 03 ING-021, ING-022, ING-023, ING-116, ING-117).

The extension chooses a format (ING-117, without regard to case) and the content confirms it;
on disagreement the content wins (ING-021). `detect_format` returns a `format_id` of the format
table (`ingest.formats.FORMATS`) or the `SkipReason` the file is skipped with. Whether a parser
for that format is installed is discovery's question (`ingest.discover`), not this module's.

Content checks, in this order; the first that recognises the head decides, whatever the
extension says:

1. `%PDF-` at the start of the file, or later in its first 1,024 bytes under `.pdf`: `pdf`.
   ISO 32000 lets a reader accept a header that follows other bytes; only the extension's
   choice is confirmed that way (ING-021), so a text file that names the header is not a PDF
   (U11-F4). It is `encrypted` instead when its trailer names `/Encrypt`
   (looked for in the head and in the last 64 KiB `[CAL]`) and an empty user password does not
   open it: the standard security handler's check (ISO 32000) is made for revisions 2 to 5
   (MD5, RC4 and SHA-256, in the standard library). A revision 6 file of the standard handler
   is `pdf` whatever its password: its check needs AES, which the standard library does not
   have, so the PDF parser decides, and raises `ING_FILE_ENCRYPTED` when PDFium needs a
   password (U11-F5, CH-116). Another handler, and an encryption dictionary the check cannot
   read, are `encrypted`.
2. `{\\rtf` at the start: `rtf`.
3. A compound file (OLE2): under `.doc`, `.xls` or `.ppt`, `legacy_office`. Otherwise by the
   names of the entries its root storage holds, read from the file's directory (never from a
   stream's content or a sub-storage, so an attachment inside an Outlook message decides
   nothing, U11-F10): `EncryptedPackage` (a password-protected Office file) `encrypted`; an
   Outlook message's property stream `msg`; a Word, Excel or PowerPoint stream
   `legacy_office`; none of them, or a directory that cannot be read, `unsupported_format`.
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

Zip member names and flags are read from the archive's central directory as bytes, found
through its end record (and the ZIP64 end record): no member is decompressed, no name is used
as a path, and no per-member object is built, so memory stays the directory's size. A directory
over `_ZIP_DIR_MAX_BYTES` (4 MiB `[CAL]`) is an `archive` without being read (U11-F14). The
archive limits of SEC-092 (`security.zipcheck.check_zip`) need the whole file and apply when a
parser opens it (ING-103); detection only names the format. A file that starts like a zip
archive but whose directory cannot be found or read is an `archive`.

Reads are bounded: a compound file's directory is followed through its FAT for at most
`_CFB_MAX_DIR_SECTORS` sectors; a PDF's encryption dictionary is looked for in the head and the
tail, then in the file in `_SCAN_CHUNK` pieces.

Errors: an `OSError` from reading `path` (for a zip directory, a compound file's directory or a
PDF's tail) propagates; discovery maps it. `puremagic`'s own "no match" errors mean no
signature. A compound file or a PDF encryption dictionary that cannot be parsed takes the
outcome named above. Any other error propagates.
"""

from __future__ import annotations

import hashlib
import os
import re
import struct
from enum import StrEnum

import puremagic

from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import FORMATS

__all__ = [
    "LEGACY_OFFICE_EXTENSIONS",
    "SNIFF_VERSION",
    "TEXT_SNIFF_BYTES",
    "SkipReason",
    "detect_format",
    "extension_of",
    "format_by_extension",
    "is_text",
]

# The version of the detection rules below. Raise it with every change that can give a file
# another outcome: a format stored under another version is detected again (ING-031, U11-R4).
SNIFF_VERSION = 2  # 2: a revision 6 PDF is `pdf`, no longer `encrypted` (CH-116)
TEXT_SNIFF_BYTES = 8 * 1024  # ING-023 [CAL]: the head that decides text or binary
_PDF_MARK_WITHIN = 1024  # a PDF's header may follow up to 1 KiB of other bytes
_PDF_TAIL_BYTES = 64 * 1024  # [CAL] where the last trailer's /Encrypt is looked for
_SCAN_CHUNK = 1024 * 1024  # a PDF's encryption dictionary is looked for in chunks this large
_ZIP_DIR_MAX_BYTES = 4 * 1024 * 1024  # [CAL] a larger central directory is an archive, unread
_CFB_MAX_DIR_SECTORS = 65536  # [CAL] directory sectors followed before a compound file is refused
_PDF_DICT_BYTES = 8 * 1024  # [CAL] the bytes of an encryption dictionary read

LEGACY_OFFICE_EXTENSIONS = frozenset({".doc", ".xls", ".ppt"})  # ING-022
_OOXML_EXTENSIONS = frozenset({".docx", ".pptx", ".xlsx", ".xlsm"})
_IMAGE_EXTENSIONS = frozenset(FORMATS["image"].extensions)
_ARCHIVE_EXTENSIONS = frozenset(
    {".zip", ".gz", ".tgz", ".bz2", ".tbz2", ".xz", ".txz", ".7z", ".rar", ".tar", ".zst"}
    | {".lz", ".lzma", ".z", ".cab", ".arj", ".lzh", ".cpio", ".ar"}
)

_CFB_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_PDF_ENCRYPT = re.compile(rb"/Encrypt\s*(?:(\d+)\s+(\d+)\s+R|<<)")
_PDF_ID = re.compile(rb"/ID\s*\[")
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


_ENCRYPTED_STREAM = "encryptedpackage"
_MSG_STREAM = "__properties_version1.0"
_LEGACY_STREAMS = frozenset({"worddocument", "workbook", "powerpoint document", "book"})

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


# --- PDF encryption (ISO 32000-2, 7.6.4) -------------------------------------------------------

_PDF_PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")
_PDF_WHITE = b"\x00\t\n\x0c\r "
_PDF_DELIMS = b"()<>[]{}/%"


class _Unreadable(Exception):
    """A structure the check cannot read: the file keeps the cautious outcome."""


def _pdf_tail(path: str) -> bytes:
    with open(path, "rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        stream.seek(max(0, size - _PDF_TAIL_BYTES))
        return stream.read(_PDF_TAIL_BYTES)


def _pdf_token(data: bytes, pos: int) -> tuple[bytes, object, int]:
    """The next token at `pos`: its kind (`<<`, `>>`, `[`, `]`, `name`, `str`, `word`) and
    value, and the position after it. Raises `_Unreadable` at the end of `data`."""
    n = len(data)
    while pos < n:
        if data[pos] in _PDF_WHITE:
            pos += 1
        elif data[pos : pos + 1] == b"%":
            while pos < n and data[pos] not in b"\r\n":
                pos += 1
        else:
            break
    if pos >= n:
        raise _Unreadable("end of data")
    two = data[pos : pos + 2]
    if two in (b"<<", b">>"):
        return two, None, pos + 2
    one = data[pos : pos + 1]
    if one in (b"[", b"]"):
        return one, None, pos + 1
    if one == b"/":
        end = pos + 1
        while end < n and data[end] not in _PDF_WHITE and data[end] not in _PDF_DELIMS:
            end += 1
        return b"name", data[pos + 1 : end], end
    if one == b"<":
        end = data.find(b">", pos)
        if end < 0:
            raise _Unreadable("hex string")
        digits = bytes(c for c in data[pos + 1 : end] if c not in _PDF_WHITE)
        try:
            return (
                b"str",
                bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode("ascii")),
                end + 1,
            )
        except ValueError as exc:
            raise _Unreadable("hex string") from exc
    if one == b"(":
        return _pdf_literal(data, pos + 1)
    end = pos
    while end < n and data[end] not in _PDF_WHITE and data[end] not in _PDF_DELIMS:
        end += 1
    if end == pos:
        raise _Unreadable("delimiter")
    return b"word", data[pos:end], end


_PDF_ESCAPES = {ord("n"): b"\n", ord("r"): b"\r", ord("t"): b"\t", ord("b"): b"\b", ord("f"): b"\f"}


def _pdf_literal(data: bytes, pos: int) -> tuple[bytes, object, int]:
    """A literal string from just after its `(` (ISO 32000-2, 7.3.4.2)."""
    out = bytearray()
    depth = 1
    n = len(data)
    while pos < n:
        c = data[pos]
        if c == 0x5C:  # backslash
            pos += 1
            if pos >= n:
                break
            c = data[pos]
            if c in _PDF_ESCAPES:
                out += _PDF_ESCAPES[c]
                pos += 1
            elif 0x30 <= c <= 0x37:
                end = pos
                while end < n and end < pos + 3 and 0x30 <= data[end] <= 0x37:
                    end += 1
                out.append(int(data[pos:end], 8) & 0xFF)
                pos = end
            elif c == 0x0D:  # a line continued
                pos += 2 if data[pos + 1 : pos + 2] == b"\n" else 1
            elif c == 0x0A:
                pos += 1
            else:
                out.append(c)
                pos += 1
            continue
        if c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if depth == 0:
                return b"str", bytes(out), pos + 1
        elif c == 0x0D:  # an end of line in a string reads as one line feed
            out += b"\n"
            pos += 2 if data[pos + 1 : pos + 2] == b"\n" else 1
            continue
        out.append(c)
        pos += 1
    raise _Unreadable("literal string")


def _pdf_value(data: bytes, pos: int, depth: int = 0) -> tuple[object, int]:
    """One object at `pos`: a dictionary (`dict` of name to value), an array, a string, a name
    (`("name", bytes)`), a number or keyword (`bytes`), or an indirect reference (`("ref",)`)."""
    if depth > 16:
        raise _Unreadable("nesting")
    kind, value, pos = _pdf_token(data, pos)
    if kind == b"<<":
        found: dict[bytes, object] = {}
        while True:
            kind, key, after = _pdf_token(data, pos)
            if kind == b">>":
                return found, after
            if kind != b"name":
                raise _Unreadable("dictionary key")
            found[key], pos = _pdf_value(data, after, depth + 1)  # type: ignore[index]
    if kind == b"[":
        items: list[object] = []
        while True:
            kind, _, after = _pdf_token(data, pos)
            if kind == b"]":
                return items, after
            item, pos = _pdf_value(data, pos, depth + 1)
            items.append(item)
    if kind == b"name":
        return ("name", value), pos
    if kind == b"str":
        return value, pos
    if kind == b"word":
        # `<int> <int> R` is an indirect reference.
        try:
            kind2, word2, after2 = _pdf_token(data, pos)
            kind3, word3, after3 = _pdf_token(data, after2)
        except _Unreadable:
            return value, pos
        if (
            kind2 == b"word"
            and kind3 == b"word"
            and word3 == b"R"
            and bytes(value).isdigit()  # type: ignore[arg-type]
            and bytes(word2).isdigit()  # type: ignore[arg-type]
        ):
            return ("ref",), after3
        return value, pos
    raise _Unreadable("unexpected token")


def _last(pattern: re.Pattern[bytes], text: bytes) -> re.Match[bytes] | None:
    found = None
    for found in pattern.finditer(text):  # noqa: B007  # the last one is wanted
        pass
    return found


def _pdf_object(path: str, head: bytes, tail: bytes, number: int, generation: int) -> bytes:
    """The bytes from the start of the last definition of object `number generation` on, from
    the head, the tail, or a scan of the file."""
    pattern = re.compile(rb"(?<![0-9])%d\s+%d\s+obj\b" % (number, generation))
    for text in (tail, head):
        found = _last(pattern, text)
        if found is not None:
            return text[found.end() : found.end() + _PDF_DICT_BYTES]
    best: tuple[int, bytes] | None = None
    with open(path, "rb") as stream:
        offset, carry = 0, b""
        while True:
            chunk = stream.read(_SCAN_CHUNK)
            if not chunk:
                break
            window = carry + chunk
            start = offset - len(carry)
            for found in pattern.finditer(window):
                best = (start + found.end(), b"")
            carry = window[-64:]
            offset += len(chunk)
        if best is None:
            raise _Unreadable("encryption dictionary not found")
        stream.seek(best[0])
        return stream.read(_PDF_DICT_BYTES)


def _rc4(key: bytes, data: bytes) -> bytes:
    box = list(range(256))
    j = 0
    for i in range(256):
        j = (j + box[i] + key[i % len(key)]) & 0xFF
        box[i], box[j] = box[j], box[i]
    out = bytearray()
    i = j = 0
    for byte in data:
        i = (i + 1) & 0xFF
        j = (j + box[i]) & 0xFF
        box[i], box[j] = box[j], box[i]
        out.append(byte ^ box[(box[i] + box[j]) & 0xFF])
    return bytes(out)


def _number(value: object, default: int | None = None) -> int:
    if value is None and default is not None:
        return default
    try:
        return int(bytes(value))  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise _Unreadable("number") from exc


def _empty_password_opens(encrypt: dict[bytes, object], id0: bytes) -> bool:
    """Whether the standard security handler accepts an empty user password (ISO 32000-2,
    algorithms 2, 4, 5 and 11). Raises `_Unreadable` for what the check cannot decide."""
    if encrypt.get(b"Filter") != ("name", b"Standard"):
        raise _Unreadable("not the standard handler")
    revision = _number(encrypt.get(b"R"))
    owner, user = encrypt.get(b"O"), encrypt.get(b"U")
    if not isinstance(owner, bytes) or not isinstance(user, bytes):
        raise _Unreadable("O or U")
    if revision == 5:
        return len(user) >= 40 and hashlib.sha256(user[32:40]).digest() == user[:32]
    if revision not in (2, 3, 4):
        raise _Unreadable("revision")
    length = 5 if revision == 2 else _number(encrypt.get(b"Length"), 40) // 8
    if not 5 <= length <= 16:
        raise _Unreadable("key length")
    permissions = (_number(encrypt.get(b"P")) & 0xFFFFFFFF).to_bytes(4, "little")
    material = _PDF_PAD + owner[:32] + permissions + id0
    if revision == 4 and encrypt.get(b"EncryptMetadata") == b"false":
        material += b"\xff\xff\xff\xff"
    digest = hashlib.md5(material, usedforsecurity=False).digest()
    if revision >= 3:
        for _ in range(50):
            digest = hashlib.md5(digest[:length], usedforsecurity=False).digest()
    key = digest[:length]
    if revision == 2:
        return _rc4(key, _PDF_PAD) == user[:32]
    check = _rc4(key, hashlib.md5(_PDF_PAD + id0, usedforsecurity=False).digest())
    for i in range(1, 20):
        check = _rc4(bytes(b ^ i for b in key), check)
    return check == user[:16]


def _pdf_encrypted(path: str, head: bytes) -> bool:
    """Whether the PDF names an encryption dictionary that an empty user password does not
    open, or that the check cannot read (module docstring, check 1)."""
    tail = _pdf_tail(path)
    for text in (tail, head):
        found = _last(_PDF_ENCRYPT, text)
        if found is not None:
            break
    else:
        return False
    try:
        if found.group(1) is None:  # an inline dictionary
            data = text[found.end() - 2 : found.end() - 2 + _PDF_DICT_BYTES]
        else:
            data = _pdf_object(path, head, tail, int(found.group(1)), int(found.group(2)))
        encrypt, _ = _pdf_value(data, 0)
        if not isinstance(encrypt, dict):
            raise _Unreadable("encryption dictionary")
        if encrypt.get(b"Filter") == ("name", b"Standard") and _number(encrypt.get(b"R"), 0) == 6:
            return False  # the PDF parser decides (module docstring, check 1)
        id0 = b""
        for source in (tail, head):
            marks = list(_PDF_ID.finditer(source))
            if marks:
                ids, _ = _pdf_value(source, marks[-1].end() - 1)
                if isinstance(ids, list) and ids and isinstance(ids[0], bytes):
                    id0 = ids[0]
                break
        return not _empty_password_opens(encrypt, id0)
    except _Unreadable:
        return True


# --- compound files (MS-CFB) -------------------------------------------------------------------

_CFB_FREE = 0xFFFFFFFA  # sector numbers from here up are markers, not sectors


def _cfb_root_names(path: str) -> frozenset[str] | None:
    """The names (case-folded) of the entries the root storage of the compound file at `path`
    holds directly, read from its directory, or None when that cannot be read."""
    try:
        with open(path, "rb") as stream:
            return _cfb_read_names(stream)
    except (_Unreadable, struct.error):
        return None


def _cfb_read_names(stream: object) -> frozenset[str]:
    read = stream.read  # type: ignore[attr-defined]
    seek = stream.seek  # type: ignore[attr-defined]
    size_total = seek(0, os.SEEK_END)
    seek(0)
    header = read(512)
    if len(header) < 512:
        raise _Unreadable("header")
    (shift,) = struct.unpack_from("<H", header, 0x1E)
    if shift not in (9, 12):
        raise _Unreadable("sector size")
    size = 1 << shift
    per_fat = size // 4
    (first_dir,) = struct.unpack_from("<I", header, 0x30)
    difat_next, difat_left = struct.unpack_from("<II", header, 0x44)
    difat = list(struct.unpack_from("<109I", header, 0x4C))
    limit = min(_CFB_MAX_DIR_SECTORS, size_total // size + 1)
    cache: dict[int, bytes] = {}

    def sector(number: int) -> bytes:
        if number >= _CFB_FREE:
            raise _Unreadable("sector")
        if number not in cache:
            if len(cache) > limit:
                raise _Unreadable("too many sectors")
            seek((number + 1) * size)
            data = read(size)
            if len(data) < size:
                raise _Unreadable("short sector")
            cache[number] = data
        return cache[number]

    def following(number: int) -> int:
        nonlocal difat_next, difat_left
        index = number // per_fat
        while index >= len(difat):
            if difat_left == 0 or difat_next >= _CFB_FREE:
                raise _Unreadable("DIFAT")
            data = sector(difat_next)
            difat.extend(struct.unpack_from(f"<{per_fat - 1}I", data))
            (difat_next,) = struct.unpack_from("<I", data, size - 4)
            difat_left -= 1
        (value,) = struct.unpack_from("<I", sector(difat[index]), (number % per_fat) * 4)
        return int(value)

    chain = [first_dir]

    def entry(index: int) -> bytes:
        k, offset = divmod(index * 128, size)
        while len(chain) <= k:
            if len(chain) >= limit:
                raise _Unreadable("directory chain")
            chain.append(following(chain[-1]))
        return sector(chain[k])[offset : offset + 128]

    root = entry(0)
    if root[0x42] != 5:
        raise _Unreadable("root entry")
    names: set[str] = set()
    seen: set[int] = set()
    pending = [struct.unpack_from("<I", root, 0x4C)[0]]
    while pending:
        index = pending.pop()
        if index >= _CFB_FREE or index in seen:
            continue
        if len(seen) >= limit * (size // 128):
            raise _Unreadable("directory tree")
        seen.add(index)
        item = entry(index)
        (length,) = struct.unpack_from("<H", item, 0x40)
        if 2 <= length <= 64:
            names.add(item[: length - 2].decode("utf-16-le", "replace").casefold())
        pending.extend(struct.unpack_from("<II", item, 0x44))
    return frozenset(names)


def _compound(path: str, ext: str) -> str:
    if ext in LEGACY_OFFICE_EXTENSIONS:
        return SkipReason.LEGACY_OFFICE
    names = _cfb_root_names(path)
    if names is None:
        return SkipReason.UNSUPPORTED_FORMAT
    if _ENCRYPTED_STREAM in names:
        return SkipReason.ENCRYPTED
    if _MSG_STREAM in names and (ext == ".msg" or ext not in _OOXML_EXTENSIONS):
        return "msg"
    if names & _LEGACY_STREAMS:
        return SkipReason.LEGACY_OFFICE
    return SkipReason.UNSUPPORTED_FORMAT


# --- zip archives (APPNOTE 4.3.12 to 4.3.16) ---------------------------------------------------

_ZIP_END = b"PK\x05\x06"
_ZIP64_LOCATOR = b"PK\x06\x07"
_ZIP64_END = b"PK\x06\x06"
_ZIP_CENTRAL = b"PK\x01\x02"


def _zip_directory(path: str) -> tuple[frozenset[bytes], bool] | None:
    """The member names (raw bytes) and whether any member is encrypted, from the central
    directory of the zip archive at `path`, or None when it cannot be found or is over
    `_ZIP_DIR_MAX_BYTES`."""
    with open(path, "rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        for want in (22, 22 + 0xFFFF):  # the end record, then one with a comment after it
            span = min(size, want)
            stream.seek(size - span)
            tail = stream.read(span)
            at = tail.rfind(_ZIP_END)
            if at >= 0 and span - at >= 22:
                break
        else:
            return None
        end = size - span + at
        entries, dir_size, dir_offset = struct.unpack_from("<HII", tail, at + 10)
        dir_end = end
        if entries == 0xFFFF or 0xFFFFFFFF in (dir_size, dir_offset):
            if end < 20 + 56:
                return None
            stream.seek(end - 20)
            locator = stream.read(20)
            if not locator.startswith(_ZIP64_LOCATOR):
                return None
            (record_at,) = struct.unpack_from("<Q", locator, 8)
            record_at = record_at if record_at <= end - 20 - 56 else end - 20 - 56
            stream.seek(record_at)
            record = stream.read(56)
            if not record.startswith(_ZIP64_END):
                return None
            (dir_size,) = struct.unpack_from("<Q", record, 40)
            dir_end = record_at
        if dir_size > _ZIP_DIR_MAX_BYTES or dir_size > dir_end:
            return None
        stream.seek(dir_end - dir_size)
        directory = stream.read(dir_size)
    names: set[bytes] = set()
    encrypted = False
    at = 0
    while at + 46 <= len(directory) and directory.startswith(_ZIP_CENTRAL, at):
        (flags,) = struct.unpack_from("<H", directory, at + 8)
        name_len, extra_len, comment_len = struct.unpack_from("<HHH", directory, at + 28)
        names.add(directory[at + 46 : at + 46 + name_len])
        encrypted = encrypted or bool(flags & 0x1)
        at += 46 + name_len + extra_len + comment_len
    return frozenset(names), encrypted


def _zip(path: str) -> str:
    read = _zip_directory(path)
    if read is None:
        return SkipReason.ARCHIVE
    names, encrypted = read
    office: str | None = None
    if b"[Content_Types].xml" in names:
        if b"word/document.xml" in names:
            office = "docx"
        elif b"ppt/presentation.xml" in names:
            office = "pptx"
        elif b"xl/workbook.xml" in names:
            office = "xlsx"
    elif b"mimetype" in names and b"META-INF/container.xml" in names:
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
    mark = head.find(b"%PDF-", 0, _PDF_MARK_WITHIN)
    if mark == 0 or (mark > 0 and ext == ".pdf"):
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
    (ING-021 to ING-023, ING-116). `path` is read again only for a zip's central directory, a
    compound file's directory and a PDF's tail and encryption dictionary. A `SkipReason` is a
    `str` too: test with `isinstance(result, SkipReason)`."""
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
