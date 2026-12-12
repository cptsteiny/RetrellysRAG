"""Limits on zip-based files before a parser opens them (SEC-092).

An Office, EPUB or other zip-based file is refused when its members' total uncompressed size
exceeds ``max_total_bytes`` (`ingest.limits.max_archive_bytes`), when any member expands more
than ``max_ratio`` times (`ingest.limits.max_archive_ratio`), or when a member name could
address a path outside the archive (an absolute name, a drive letter or a `..` part): member
names are never used as file system paths, and a name of that shape marks a hostile file.

The sizes checked are those the archive's central directory declares. `zipfile` stops a
member's output at its declared size, so a member that lies about its size yields no more
than it declares.
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import Literal

Reason = Literal["total_size", "ratio", "member_name"]
_DRIVE = re.compile(r"^[A-Za-z]:")


class ArchiveRefused(Exception):
    """A zip-based file SEC-092 refuses. The message names the reason, never a member name."""

    def __init__(self, reason: Reason) -> None:
        super().__init__(f"archive refused: {reason}")
        self.reason: Reason = reason


def _hostile_name(name: str) -> bool:
    if name.startswith(("/", "\\")) or _DRIVE.match(name):
        return True
    return ".." in re.split(r"[/\\]", name)


def check_zip(data: bytes, *, max_total_bytes: int, max_ratio: float) -> zipfile.ZipFile:
    """Open ``data`` as a zip archive and return it when SEC-092 allows it.

    Raises `ArchiveRefused` with its reason; a file that is not a zip archive `zipfile` can
    read raises `zipfile.BadZipFile`. The errors the open is known to raise besides those are
    mapped (U3-F6): a member name flagged UTF-8 that does not decode (`UnicodeDecodeError`) is
    a hostile member name; an entry needing a later zip version (`NotImplementedError`) is not
    a readable archive. Any other error propagates.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except UnicodeDecodeError:
        raise ArchiveRefused("member_name") from None
    except NotImplementedError as exc:
        raise zipfile.BadZipFile("archive needs a zip feature this reader lacks") from exc
    members = archive.infolist()
    for info in members:
        if _hostile_name(info.filename):
            archive.close()
            raise ArchiveRefused("member_name")
    if sum(info.file_size for info in members) > max_total_bytes:
        archive.close()
        raise ArchiveRefused("total_size")
    for info in members:
        if info.file_size == 0:
            continue
        if info.compress_size == 0 or info.file_size / info.compress_size > max_ratio:
            archive.close()
            raise ArchiveRefused("ratio")
    return archive
