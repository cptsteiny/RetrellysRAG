"""Path checks, the plugin cache directory and data-home creation.

STO-012 and STO-013 (D-052): the data home and every corpus directory are checked
at creation, registration and open. STO-019 and PLG-033: the cache directory.
Both path checks are heuristics, and every message says so.
"""

from __future__ import annotations

import dataclasses
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import psutil

from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.security.files import private_dir

KNOWN_LOCAL_FS: frozenset[str] = frozenset(
    {"apfs", "hfs", "ntfs", "refs", "ext4", "xfs", "btrfs", "zfs", "tmpfs"}
)
"""Local file-system type names. Names confirmed by the M0 CI runs are added here."""

NETWORK_FS_MARKERS: tuple[str, ...] = ("nfs", "cifs", "smbfs", "afpfs", "webdav", "sshfs", "9p")
"""A type name containing one of these, or "fuse", is a network file system (STO-013)."""

SYNC_FOLDER_PREFIXES: tuple[str, ...] = ("OneDrive", "Dropbox", "Google Drive")
"""A path component that starts with one of these is a cloud-sync folder (STO-013), so that
`OneDrive - <organisation>` is caught."""

SYNC_FOLDER_NAMES: frozenset[str] = frozenset(
    {"iCloudDrive", "Mobile Documents", "Box", "Box Sync"}
)
"""A path component equal to one of these is a cloud-sync folder (STO-013); `Boxes` is not."""

_SF_DATALESS = 0x40000000
_HEURISTIC = " This check is a heuristic and can be wrong."


@dataclass(frozen=True)
class PathCheck:
    """The result of `check_path`. ``error_code`` is set exactly when ``ok`` is false."""

    ok: bool
    error_code: str | None
    notices: tuple[Notice, ...]
    fs_type: str | None


class CacheSettings(Protocol):
    """What `cache_dir` reads; Task 10's process settings satisfy it."""

    @property
    def plugin_data(self) -> Path | None: ...

    @property
    def data_home(self) -> Path | None: ...


def _partitions() -> list[tuple[Path, str, str]]:
    try:
        return [
            (Path(p.mountpoint), str(p.fstype).lower(), str(p.opts).lower())
            for p in psutil.disk_partitions(all=True)
        ]
    except Exception:  # psutil can fail on a locked-down system; the type is then unknown
        return []


def _partition_of(path: Path) -> tuple[str, str] | None:
    """File-system type and options of the partition with the longest mountpoint prefix."""
    resolved = path.resolve()
    chain = (resolved, *resolved.parents)
    best: tuple[int, str, str] | None = None
    for mountpoint, fstype, opts in _partitions():
        if mountpoint in chain:
            depth = len(mountpoint.parts)
            if best is None or depth > best[0]:
                best = (depth, fstype, opts)
    return None if best is None else (best[1], best[2])


def fs_type(path: Path) -> str | None:
    """Lower-case file-system type name of ``path``, or None when it cannot be found."""
    found = _partition_of(path)
    return None if found is None or not found[0] else found[0]


def _is_remote_drive(path: Path) -> bool:
    """Windows: psutil marks a network drive with ``remote`` in the options."""
    found = _partition_of(path)
    return found is not None and "remote" in found[1].split(",")


def is_dataless(path: Path) -> bool:
    """macOS: the file has been evicted to a placeholder (``SF_DATALESS``). Else False."""
    if sys.platform != "darwin":
        return False
    try:
        flags = getattr(os.stat(path), "st_flags", 0)
    except OSError:
        return False
    return bool(flags & _SF_DATALESS)


def _is_unc(raw: str) -> bool:
    if raw.startswith("\\\\?\\UNC\\") or raw.startswith("//?/UNC/"):
        return True
    if raw.startswith(("\\\\?\\", "//?/", "\\\\.\\", "//./")):
        return False
    return raw.startswith(("\\\\", "//"))


def _is_network_type(name: str) -> bool:
    return "fuse" in name or any(marker in name for marker in NETWORK_FS_MARKERS)


def _under(path: Path, base: Path) -> bool:
    return path == base or base in path.parents


def _has_dataless_db(path: Path) -> bool:
    if is_dataless(path):
        return True
    try:
        if path.is_dir():
            return any(is_dataless(db) for db in sorted(path.glob("*.db")))
    except OSError:
        return False
    return False


def _notice() -> Notice:
    note = make_notice("STO_PATH_MAYBE_SYNCED")
    text = note.message + _HEURISTIC
    return dataclasses.replace(note, message=text[:300])


def check_path(
    path: Path,
    *,
    allow_unsafe: bool,
    platform: str | None = None,
    home: Path | None = None,
) -> PathCheck:
    """Check a data home or corpus directory (STO-012, STO-013, D-052).

    The path is resolved through symbolic links first. A network file system is
    refused whatever ``allow_unsafe`` says. A cloud-synced path is refused unless
    ``allow_unsafe``. A path that may be synced, or a file-system type not known to
    be local, gives the notice ``STO_PATH_MAYBE_SYNCED`` unless ``allow_unsafe``.
    """
    plat = platform if platform is not None else sys.platform
    raw = str(path)

    if plat == "win32" and _is_unc(raw):
        return PathCheck(False, "STO_PATH_NETWORK", (), None)

    resolved = path.resolve()
    name = fs_type(resolved)

    if name is not None and _is_network_type(name):
        return PathCheck(False, "STO_PATH_NETWORK", (), name)
    if plat == "win32" and _is_remote_drive(resolved):
        return PathCheck(False, "STO_PATH_NETWORK", (), name)

    maybe_synced = False
    if not allow_unsafe:
        folded = {n.casefold() for n in SYNC_FOLDER_NAMES}
        prefixes = tuple(p.casefold() for p in SYNC_FOLDER_PREFIXES)
        for part in (p.casefold() for p in resolved.parts):
            if part in folded or part.startswith(prefixes):
                return PathCheck(False, "STO_PATH_SYNCED", (), name)
        if plat == "darwin":
            home_dir = (home if home is not None else Path.home()).resolve()
            for sub in ("CloudStorage", "Mobile Documents"):
                if _under(resolved, home_dir / "Library" / sub):
                    return PathCheck(False, "STO_PATH_SYNCED", (), name)
            if _has_dataless_db(resolved):
                return PathCheck(False, "STO_PATH_SYNCED", (), name)
            maybe_synced = any(_under(resolved, home_dir / sub) for sub in ("Desktop", "Documents"))
        if name is None or name not in KNOWN_LOCAL_FS:
            maybe_synced = True

    notices = (_notice(),) if maybe_synced else ()
    return PathCheck(True, None, notices, name)


def refusal(code: str) -> RagError:
    """The error for a refusing `PathCheck`; its message says the check is a heuristic."""
    err = make_error(code)
    err.message = (err.message + _HEURISTIC)[:300]
    return err


def ensure_data_home(path: Path, *, allow_unsafe: bool) -> PathCheck:
    """Check ``path`` with `check_path`, then create it with `private_dir`.

    Raises the `STO_PATH_*` error of a refusal before anything is created. Returns
    the `PathCheck`, so the caller can pass its notices on. The registry (Task 14)
    calls this at creation, registration and open of a data home or corpus directory
    (STO-234).
    """
    result = check_path(path, allow_unsafe=allow_unsafe)
    if not result.ok:
        assert result.error_code is not None
        raise refusal(result.error_code)
    private_dir(path)
    return result


def cache_dir(settings: CacheSettings) -> Path:
    """The plugin cache: the host's plugin data directory, else ``<data home>/cache``.

    Holds caches only (STO-019, PLG-033). Nothing is created here.
    """
    if settings.plugin_data is not None:
        return settings.plugin_data
    if settings.data_home is not None:
        return settings.data_home / "cache"
    raise ValueError("no cache directory: neither the plugin data directory nor a data home is set")
