"""Builders for discovery and format-detection tests (M1 P2 Task 14).

Every fixture file is built here from bytes, never copied: a minimal PDF (plain or with an
`/Encrypt` trailer), Office and EPUB zips by their member names, a plain zip, compound files
(OLE2) holding a named stream, an image signature and other signatures. The compound files are
only as real as sniffing needs: the signature, then the stream names in UTF-16, as a compound
file's directory holds them.

Entries a file system will not hold: `add_entries` makes a folder's listing also yield
`FakeEntry`s, so a test of names that are not valid Unicode, or of two letter cases of one name,
runs on a volume that refuses them (macOS) as on one that keeps them (Linux).

Links: `make_dir_link` makes a symbolic link to a directory where this account may make one
and a junction otherwise (Windows without the symlink privilege); `make_junction` makes a
junction on Windows (`_winapi.CreateJunction`, which needs no privilege and starts no
process).
"""

from __future__ import annotations

import gzip
import io
import os
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

CFB_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00"
MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\x00" * 64
EXE = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00" + b"\x00" * 64


def pdf_bytes(*, encrypted: bool = False, pad: int = 0) -> bytes:
    """A small PDF. `encrypted` names an `/Encrypt` dictionary in its trailer; `pad` puts that
    many bytes of a binary stream between the header and the trailer, so the trailer lies
    beyond the 8 KiB head."""
    body = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj << /Type /Catalog >> endobj\n"
    if pad:
        body += b"2 0 obj << /Length %d >> stream\n" % pad + b"\x01" * pad + b"\nendstream endobj\n"
    trailer = b"trailer << /Root 1 0 R"
    if encrypted:
        trailer += b" /Encrypt 5 0 R"
    return body + trailer + b" >>\nstartxref\n0\n%%EOF\n"


def zip_bytes(members: dict[str, bytes], *, encrypt_flag: str | None = None) -> bytes:
    """A zip archive of `members`. `encrypt_flag` names a member whose header marks it
    encrypted (the flag bit only: sniffing reads names and flags, never content)."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    raw = bytearray(out.getvalue())
    if encrypt_flag is not None:
        name = encrypt_flag.encode()
        for marker in (b"PK\x03\x04", b"PK\x01\x02"):
            at = raw.find(marker)
            while at != -1:
                # local header: flags at +6, name at +30; central header: flags at +8, name at +46
                flags_at, name_at = (
                    (at + 6, at + 30) if marker == b"PK\x03\x04" else (at + 8, at + 46)
                )
                if raw[name_at : name_at + len(name)] == name:
                    raw[flags_at] |= 0x1
                at = raw.find(marker, at + 4)
    return bytes(raw)


def docx_bytes(**kw: str) -> bytes:
    return zip_bytes({"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<w/>"}, **kw)


def xlsx_bytes() -> bytes:
    return zip_bytes({"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<w/>"})


def pptx_bytes() -> bytes:
    return zip_bytes({"[Content_Types].xml": b"<Types/>", "ppt/presentation.xml": b"<p/>"})


def epub_bytes() -> bytes:
    return zip_bytes(
        {"mimetype": b"application/epub+zip", "META-INF/container.xml": b"<container/>"}
    )


def plain_zip_bytes() -> bytes:
    return zip_bytes({"notes.txt": b"hello", "more/data.csv": b"a,b\n1,2\n"})


def gzip_bytes() -> bytes:
    return gzip.compress(b"hello " * 100, mtime=0)


def cfb_bytes(*streams: str, size: int = 4096) -> bytes:
    """A compound file holding directory entries named `streams` (UTF-16 LE, 128 bytes each,
    as the format stores them) after a 512-byte header."""
    header = CFB_SIGNATURE + b"\x00" * (512 - len(CFB_SIGNATURE))
    entries = b"".join(
        (name.encode("utf-16-le") + b"\x00\x00").ljust(128, b"\x00")
        for name in ("Root Entry", *streams)
    )
    return (header + entries).ljust(size, b"\x00")


def write(path: Path, data: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_bytes(data)
    return path


def make_dir_link(link: Path, target: Path) -> str:
    """A directory link at `link` to `target`: a symbolic link where this account may make one,
    otherwise a junction (Windows without the symlink privilege). Returns which it made."""
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        return make_junction(link, target)
    return "symlink"


def make_junction(link: Path, target: Path) -> str:
    """A Windows junction at `link` to the directory `target` (Windows only)."""
    import _winapi  # type: ignore[import-not-found]  # Windows only

    _winapi.CreateJunction(str(target), str(link))
    return "junction"


def can_symlink(scratch: Path) -> bool:
    """Whether this account may make a symbolic link here (Windows without the privilege may
    not)."""
    probe = scratch / ".symlink-probe"
    try:
        probe.symlink_to(scratch, target_is_directory=True)
    except OSError:
        return False
    probe.unlink()
    return True


class FakeEntry:
    """A directory entry the file system would not hold (a name that is not valid Unicode on
    macOS, a second letter case on a case-folding volume). Its `path` is the listed folder and
    its name; `os.stat` of it reaches whatever file system object answers to that name."""

    def __init__(self, parent: str, name: str, *, is_dir: bool) -> None:
        self.name = name
        self.path = os.path.join(parent, name)
        self._dir = is_dir

    def is_symlink(self) -> bool:
        return False

    def is_junction(self) -> bool:
        return False

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        return self._dir

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        return not self._dir

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        return os.stat(self.path)


class _Listing:
    def __init__(self, inner: Iterator[os.DirEntry[str]], extra: list[FakeEntry]) -> None:
        self._inner = inner
        self._extra = extra

    def __enter__(self) -> _Listing:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __iter__(self) -> Iterator[object]:
        yield from self._inner
        yield from self._extra

    def close(self) -> None:
        close = getattr(self._inner, "close", None)
        if close is not None:
            close()


def add_entries(
    monkeypatch: pytest.MonkeyPatch, folder: Path, names: list[tuple[str, bool]]
) -> None:
    """Make every listing of `folder` (by `os.scandir`) also yield `FakeEntry`s named `names`,
    each `(name, is_dir)`. Wraps whatever `os.scandir` is in place, so a spy stays in force."""
    real = os.scandir
    wanted = os.path.realpath(folder)

    def scandir(path: object = ".") -> object:
        inner = real(path)  # type: ignore[arg-type]
        if isinstance(path, str) and os.path.realpath(path) == wanted:
            extra = [FakeEntry(path, name, is_dir=is_dir) for name, is_dir in names]
            return _Listing(inner, extra)
        return inner

    monkeypatch.setattr(os, "scandir", scandir)
