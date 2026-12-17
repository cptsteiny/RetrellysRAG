"""Builders for discovery and format-detection tests (M1 P2 Task 14).

Every fixture file is built here from bytes, never copied: a minimal PDF (plain or with an
`/Encrypt` trailer), Office and EPUB zips by their member names, a plain zip, compound files
(OLE2) holding named streams and storages, an image signature and other signatures. A compound
file is a real one with an empty body: a header, one FAT sector and a directory whose root's
children are the named streams and storages; `cfb_bytes` can append raw bytes after it that no
directory entry names (an attachment's content, as an Outlook message holds it).

Entries a file system will not hold: `add_entries` makes a folder's listing also yield
`FakeEntry`s, so a test of names that are not valid Unicode, or of two letter cases of one name,
runs on a volume that refuses them (macOS) as on one that keeps them (Linux).

Denial: `shut` denies this account, and the `git` it starts, a folder's listing or a file's
data, by mode on POSIX and by a real deny entry in the ACL on Windows (`icacls`), so git meets
the denial as the walk does (U11-R7). `listing_denied` tells whether a shut folder's listing is
refused now: on Windows an account whose token bypasses the ACL still lists it.

Links: `make_dir_link` makes a symbolic link to a directory where this account may make one
and a junction otherwise (Windows without the symlink privilege); `make_junction` makes a
junction on Windows (`_winapi.CreateJunction`, which needs no privilege and starts no
process).
"""

from __future__ import annotations

import gzip
import io
import os
import stat
import struct
import subprocess
import sys
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from retrellysrag.ingest.discover import plain_path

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


_NOSTREAM = 0xFFFFFFFF
_ENDOFCHAIN = 0xFFFFFFFE
_FATSECT = 0xFFFFFFFD
_FREESECT = 0xFFFFFFFF


def _cfb_entry(name: str, kind: int, left: int, right: int, child: int) -> bytes:
    """One 128-byte directory entry: `kind` 5 root, 1 storage, 2 stream, 0 unused."""
    raw = (name.encode("utf-16-le") + b"\x00\x00") if name else b""
    out = raw.ljust(64, b"\x00")
    out += struct.pack("<HBB", len(raw), kind, 1)  # name length, type, colour black
    out += struct.pack("<III", left, right, child)
    out += b"\x00" * 16 + b"\x00" * 4 + b"\x00" * 16  # CLSID, state bits, times
    out += struct.pack("<IQ", _ENDOFCHAIN, 0)  # start sector, size
    return out


def cfb_bytes(
    *streams: str,
    size: int = 4096,
    storages: dict[str, tuple[str, ...]] | None = None,
    trailing: bytes = b"",
) -> bytes:
    """A compound file (version 3, 512-byte sectors) whose root storage holds the streams
    named `streams` and the storages of `storages` (each with the streams it names), its
    directory chained through the FAT. `trailing` is appended after the directory, named by no
    entry. Padded with NUL bytes to `size`."""
    entries: list[tuple[str, int, list[int]]] = [("Root Entry", 5, [])]
    for name in streams:
        entries[0][2].append(len(entries))
        entries.append((name, 2, []))
    for name, inner in (storages or {}).items():
        at = len(entries)
        entries[0][2].append(at)
        entries.append((name, 1, []))
        for child in inner:
            entries[at][2].append(len(entries))
            entries.append((child, 2, []))
    right: dict[int, int] = {}
    child_of: dict[int, int] = {}
    for index, (_name, _kind, children) in enumerate(entries):
        if children:
            child_of[index] = children[0]
            for one, two in zip(children, children[1:], strict=False):
                right[one] = two
    directory = b"".join(
        _cfb_entry(
            name, kind, _NOSTREAM, right.get(index, _NOSTREAM), child_of.get(index, _NOSTREAM)
        )
        for index, (name, kind, _children) in enumerate(entries)
    )
    per_sector = 512 // 128
    count = -(-len(entries) // per_sector)
    directory = directory.ljust(count * 512, b"\x00")
    unused = _cfb_entry("", 0, _NOSTREAM, _NOSTREAM, _NOSTREAM)
    directory = b"".join(
        unused if directory[i : i + 128] == b"\x00" * 128 else directory[i : i + 128]
        for i in range(0, len(directory), 128)
    )
    # Sector 0 is the FAT; sectors 1 to `count` the directory, chained in order.
    fat = [_FATSECT] + [i + 2 for i in range(count - 1)] + [_ENDOFCHAIN]
    fat_sector = struct.pack(f"<{len(fat)}I", *fat).ljust(512, b"\xff")
    header = CFB_SIGNATURE + b"\x00" * 16
    header += struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + b"\x00" * 6
    header += struct.pack("<IIII", 0, 1, 1, 0)  # directory sectors (v3: 0), FAT sectors, first dir
    header += struct.pack("<IIIII", 4096, _ENDOFCHAIN, 0, _ENDOFCHAIN, 0)
    header += struct.pack("<109I", 0, *([_FREESECT] * 108))
    assert len(header) == 512
    return (header + fat_sector + directory + trailing).ljust(size, b"\x00")


def raw_zip(names: list[bytes], *, flags: int = 0) -> bytes:
    """A zip archive of empty stored members named `names`, written record by record (fast
    for many members): local headers, the central directory, the end record."""
    local, central = bytearray(), bytearray()
    for name in names:
        offset = len(local)
        local += struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, flags, 0, 0, 0, 0, 0, 0, len(name), 0)
        local += name
        central += struct.pack(
            "<IHHHHHHIIIHHHHHII",
            0x02014B50,
            20,
            20,
            flags,
            0,
            0,
            0,
            0,
            0,
            0,
            len(name),
            0,
            0,
            0,
            0,
            0,
            offset,
        )
        central += name
    end = struct.pack(
        "<IHHHHIIH", 0x06054B50, 0, 0, len(names), len(names), len(central), len(local), 0
    )
    return bytes(local + central + end)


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


def can_shut() -> bool:
    """Whether `shut` can deny anything to this account: not as root on POSIX, which reads a
    folder or file whatever its mode."""
    return sys.platform == "win32" or os.geteuid() != 0


def _icacls(*args: str) -> None:
    system = os.environ.get("SystemRoot", "C:\\Windows")  # the tests may clear `PATH`
    tool = os.path.join(system, "System32", "icacls.exe")
    subprocess.run([tool, *args], check=True, capture_output=True, timeout=60)


@contextmanager
def shut(*paths: Path) -> Iterator[None]:
    """Deny this account, and every process it starts (`git`), the listing of each folder and
    the data of each file in `paths`, restored on exit. POSIX: mode 0, then owner read and
    write (and search, for a folder). Windows: a deny entry for Everyone on reading data or
    listing (`icacls <path> /deny *S-1-1-0:(RD)`), removed on exit; the folder's attributes and
    the files inside it stay reachable by name, as Windows' bypass of traverse checking allows.
    Check `can_shut` first."""
    done: list[Path] = []
    try:
        for path in paths:
            if sys.platform == "win32":
                _icacls(str(path), "/deny", "*S-1-1-0:(RD)")
            else:
                path.chmod(0)
            done.append(path)
        yield
    finally:
        for path in reversed(done):
            if sys.platform == "win32":
                _icacls(str(path), "/remove:d", "*S-1-1-0")
            else:
                path.chmod(stat.S_IRWXU if path.is_dir() else stat.S_IRUSR | stat.S_IWUSR)


def listing_denied(path: Path) -> bool:
    """Whether this account is refused the listing of the folder `path` now (call it inside
    `shut`). On POSIX a mode of 0 always refuses it. On Windows a deny entry refuses it unless
    the account's token bypasses the ACL (a backup privilege in force), which a hosted runner
    may hold, so a test checks what the system did (FB-U11d)."""
    try:
        os.listdir(path)
    except PermissionError:
        return True
    return False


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


def _same_folder_key(path: str) -> str:
    """A folder's resolved path, compared without the Windows extended-length prefix and
    without regard to case where the system ignores it: discovery lists the `\\\\?\\` form on
    Windows, and `ntpath.realpath` keeps a prefix it was given and adds none (U11-F2)."""
    return os.path.normcase(plain_path(os.path.realpath(path)))


def add_entries(
    monkeypatch: pytest.MonkeyPatch, folder: Path, names: list[tuple[str, bool]]
) -> None:
    """Make every listing of `folder` (by `os.scandir`) also yield `FakeEntry`s named `names`,
    each `(name, is_dir)`. Wraps whatever `os.scandir` is in place, so a spy stays in force."""
    real = os.scandir
    wanted = _same_folder_key(os.fspath(folder))

    def scandir(path: object = ".") -> object:
        inner = real(path)  # type: ignore[arg-type]
        if isinstance(path, str) and _same_folder_key(path) == wanted:
            extra = [FakeEntry(path, name, is_dir=is_dir) for name, is_dir in names]
            return _Listing(inner, extra)
        return inner

    monkeypatch.setattr(os, "scandir", scandir)
