"""Path checks, cache directory and private creation (M0 plan Task 11).

Covers STO-012, STO-013, STO-019, STO-234 (the check seam), the SEC-220 seam
(`private_dir`, `private_file`) and spec 02 open point 10 (a).
"""

from __future__ import annotations

import ast
import os
import stat
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.security.files import private_dir, private_file
from retrellysrag.storage import paths
from retrellysrag.storage.paths import (
    KNOWN_LOCAL_FS,
    PathCheck,
    cache_dir,
    check_path,
    ensure_data_home,
    fs_type,
    is_dataless,
)

SRC = Path(__file__).resolve().parents[2] / "src" / "retrellysrag"


def _force_fs(monkeypatch: pytest.MonkeyPatch, name: str | None) -> None:
    monkeypatch.setattr(paths, "fs_type", lambda path: name)


@pytest.fixture
def local_fs(monkeypatch: pytest.MonkeyPatch) -> None:
    _force_fs(monkeypatch, "apfs")


@pytest.fixture
def fake_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    return home.resolve()


def _notice_codes(result: PathCheck) -> list[str]:
    return [n.code for n in result.notices]


# --- STO-013 ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    ["nfs", "nfs4", "cifs", "smbfs", "afpfs", "webdav", "sshfs", "fuse.sshfs", "fuseblk", "9p"],
)
def test_network_fs_types_refused__STO_013(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_fs(monkeypatch, name)
    result = check_path(tmp_path / "x", allow_unsafe=False)
    assert not result.ok
    assert result.error_code == "STO_PATH_NETWORK"
    assert result.fs_type == name


def test_network_refusal_not_lifted_by_allow_unsafe__STO_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_fs(monkeypatch, "nfs")
    assert check_path(tmp_path, allow_unsafe=True).error_code == "STO_PATH_NETWORK"


def test_unc_path_refused_on_windows__STO_013(local_fs: None) -> None:
    result = check_path(Path("\\\\server\\share\\x"), allow_unsafe=False, platform="win32")
    assert result.error_code == "STO_PATH_NETWORK"
    extended = check_path(
        Path("\\\\?\\UNC\\server\\share\\x"), allow_unsafe=False, platform="win32"
    )
    assert extended.error_code == "STO_PATH_NETWORK"
    local_extended = check_path(Path("\\\\?\\C:\\x"), allow_unsafe=False, platform="win32")
    assert local_extended.error_code != "STO_PATH_NETWORK"


def test_remote_drive_refused_on_windows__STO_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_fs(monkeypatch, "ntfs")
    monkeypatch.setattr(paths, "_is_remote_drive", lambda path: True)
    result = check_path(tmp_path, allow_unsafe=False, platform="win32")
    assert result.error_code == "STO_PATH_NETWORK"
    # Only Windows asks the question.
    assert check_path(tmp_path, allow_unsafe=False, platform="linux").ok


# The names STO-013 lists, written out: a name dropped from the module's constants fails here.
@pytest.mark.parametrize(
    "folder",
    ["OneDrive", "Dropbox", "Google Drive", "iCloudDrive", "Mobile Documents", "Box", "Box Sync"],
)
def test_sync_folder_component_refused__STO_013(
    folder: str, tmp_path: Path, local_fs: None
) -> None:
    target = tmp_path / folder / "corpus"
    result = check_path(target, allow_unsafe=False)
    assert result.error_code == "STO_PATH_SYNCED"
    assert not result.ok
    assert check_path(target, allow_unsafe=True).ok


@pytest.mark.parametrize(
    ("component", "refused"),
    [
        ("OneDrive - Example Org", True),  # business OneDrive folders carry a suffix
        ("onedrive", True),  # compared without regard to case
        ("Dropbox (Personal)", True),
        ("Google Drive Stream", True),
        ("Box Sync", True),
        ("box", True),
        ("Boxes", False),  # equality, not prefix, for Box
        ("MyDropbox", False),  # a prefix rule, not a substring rule
    ],
)
def test_sync_folder_prefix_and_equality_rules__STO_013(
    component: str, refused: bool, tmp_path: Path, local_fs: None
) -> None:
    result = check_path(tmp_path / component / "corpus", allow_unsafe=False)
    assert (result.error_code == "STO_PATH_SYNCED") is refused, component


def test_symlink_into_sync_folder_is_resolved_first__STO_013(
    tmp_path: Path, local_fs: None
) -> None:
    real = tmp_path / "Dropbox" / "data"
    real.mkdir(parents=True)
    link = tmp_path / "innocent"
    try:
        link.symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):  # Windows without the symlink privilege
        pytest.skip("symbolic links are not available here")
    result = check_path(link, allow_unsafe=False)
    assert result.error_code == "STO_PATH_SYNCED"


def test_refusals_say_the_check_is_a_heuristic__STO_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_fs(monkeypatch, "nfs")
    with pytest.raises(RagError) as net:
        ensure_data_home(tmp_path / "net", allow_unsafe=False)
    _force_fs(monkeypatch, "apfs")
    with pytest.raises(RagError) as synced:
        ensure_data_home(tmp_path / "OneDrive" / "x", allow_unsafe=False)
    for err in (net.value, synced.value):
        assert "heuristic" in err.message.lower()
        assert len(err.message) <= 300
        assert not err.retryable
    assert net.value.code == "STO_PATH_NETWORK"
    assert synced.value.code == "STO_PATH_SYNCED"
    # Nothing was created by a refused check.
    assert not (tmp_path / "net").exists()
    assert not (tmp_path / "OneDrive").exists()


def test_notice_says_the_check_is_a_heuristic__STO_013(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_fs(monkeypatch, "exfat")
    result = check_path(tmp_path, allow_unsafe=False)
    assert "heuristic" in result.notices[0].message.lower()


# --- STO-012 ---------------------------------------------------------------------------


def test_macos_sync_rules__STO_012(
    fake_home: Path, local_fs: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def run(rel: str, *, allow_unsafe: bool = False) -> PathCheck:
        return check_path(
            fake_home / rel, allow_unsafe=allow_unsafe, platform="darwin", home=fake_home
        )

    for rel in (
        "Library/CloudStorage/OneDrive-X/corpus",
        "Library/CloudStorage",
        "Library/Mobile Documents/com~apple~CloudDocs/corpus",
    ):
        refused = run(rel)
        assert refused.error_code == "STO_PATH_SYNCED", rel
        assert run(rel, allow_unsafe=True).ok, rel

    for rel in ("Desktop/corpus", "Documents", "Documents/a/b"):
        maybe = run(rel)
        assert maybe.ok
        assert _notice_codes(maybe) == ["STO_PATH_MAYBE_SYNCED"], rel
        assert run(rel, allow_unsafe=True).notices == ()

    plain = run("Projects/corpus")
    assert plain.ok
    assert plain.notices == ()

    # The rules are macOS rules: the same path on Linux is plain.
    on_linux = check_path(
        fake_home / "Desktop" / "corpus", allow_unsafe=False, platform="linux", home=fake_home
    )
    assert on_linux.notices == ()


def test_dataless_database_file_refused__STO_012(
    fake_home: Path, local_fs: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    corpus = fake_home / "Projects" / "corpus"
    corpus.mkdir(parents=True)
    db = corpus / "corpus.db"
    db.write_bytes(b"x")
    evicted = {db}
    monkeypatch.setattr(paths, "is_dataless", lambda p: p in evicted)
    result = check_path(corpus, allow_unsafe=False, platform="darwin", home=fake_home)
    assert result.error_code == "STO_PATH_SYNCED"
    assert check_path(corpus, allow_unsafe=True, platform="darwin", home=fake_home).ok
    # Not asked on other systems.
    assert check_path(corpus, allow_unsafe=False, platform="linux", home=fake_home).ok


def test_is_dataless_reads_the_flag__STO_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "f"
    target.write_bytes(b"x")
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(os, "stat", lambda p: SimpleNamespace(st_flags=0x40000000 | 0x20))
    assert is_dataless(target) is True
    monkeypatch.setattr(os, "stat", lambda p: SimpleNamespace(st_flags=0x20))
    assert is_dataless(target) is False
    monkeypatch.setattr(os, "stat", lambda p: SimpleNamespace())  # no st_flags at all
    assert is_dataless(target) is False
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "stat", lambda p: SimpleNamespace(st_flags=0x40000000))
    assert is_dataless(target) is False


def test_is_dataless_missing_file_is_false__STO_012(tmp_path: Path) -> None:
    assert is_dataless(tmp_path / "absent") is False


@pytest.mark.parametrize("name", ["exfat", "vfat", "overlay", "somefs", None])
def test_unknown_fs_type_gives_notice_everywhere__STO_012(
    name: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_fs(monkeypatch, name)
    for platform in ("linux", "darwin", "win32"):
        result = check_path(tmp_path, allow_unsafe=False, platform=platform, home=tmp_path / "h")
        assert result.ok
        assert _notice_codes(result) == ["STO_PATH_MAYBE_SYNCED"], platform
        silent = check_path(tmp_path, allow_unsafe=True, platform=platform, home=tmp_path / "h")
        assert silent.notices == ()


@pytest.mark.parametrize(
    "name", ["apfs", "hfs", "ntfs", "refs", "ext4", "xfs", "btrfs", "zfs", "tmpfs"]
)
def test_known_local_fs_types_pass_without_a_notice__STO_012(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _force_fs(monkeypatch, name)
    result = check_path(tmp_path, allow_unsafe=False)
    assert result.ok and result.notices == ()


@pytest.mark.probe
def test_this_system_temp_is_known_local__STO_012(tmp_path: Path) -> None:
    name = fs_type(tmp_path)
    print(f"fs_type of this system's temp directory: {name!r} (platform {sys.platform})")
    # Every CI runner's temp directory is on a file system psutil can name; None means the
    # detection is broken, which the branches below would accept (U2-F7).
    assert name is not None, "fs_type found no file system for this system's temp directory"
    result = check_path(tmp_path, allow_unsafe=False)
    assert result.fs_type == name
    # Relative to the probe's result, so a runner's file system does not decide the outcome:
    # a known local type passes silently; any other type is refused or carries the notice.
    if name in KNOWN_LOCAL_FS:
        assert result.ok and result.notices == ()
    else:
        assert not result.ok or len(result.notices) == 1, result


def test_fs_type_picks_the_longest_mountpoint__STO_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Path(tmp_path.anchor)
    fake = [
        SimpleNamespace(mountpoint=str(root), fstype="ext4", opts=""),
        SimpleNamespace(mountpoint=str(tmp_path), fstype="NFS4", opts=""),
        SimpleNamespace(mountpoint=str(tmp_path / "other"), fstype="xfs", opts=""),
    ]
    monkeypatch.setattr(paths.psutil, "disk_partitions", lambda all=False: fake)
    assert fs_type(tmp_path / "a" / "b") == "nfs4"
    assert fs_type(tmp_path / "other" / "c") == "xfs"


def test_fs_type_unknown_when_psutil_fails__STO_012(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(all: bool = False) -> list[object]:
        raise OSError("no mounts")

    monkeypatch.setattr(paths.psutil, "disk_partitions", boom)
    assert fs_type(tmp_path) is None


@pytest.mark.manual
def test_real_macos_cloud_folders__STO_012() -> None:
    if sys.platform != "darwin":
        pytest.skip("macOS only")
    home = Path.home()
    roots = [home / "Library" / "CloudStorage", home / "Library" / "Mobile Documents"]
    checked = 0
    for root in roots:
        if not root.is_dir():
            print(f"{root.name}: absent")
            continue
        for entry in sorted(root.iterdir()):  # directory names only; nothing is read inside
            if not entry.is_dir():
                continue
            result = check_path(entry, allow_unsafe=False)
            print(f"{root.name}/<entry {checked}>: fs_type={result.fs_type!r} ok={result.ok}")
            assert result.error_code == "STO_PATH_SYNCED"
            checked += 1
    print(f"directories checked: {checked}")
    if checked == 0:
        pytest.skip("no cloud-synced folder on this Mac")


# --- STO-234 (the check seam; the registry calls ensure_data_home in Task 14) -----------


def test_unsupported_folders_refused_or_warned__STO_234(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Path] = []
    real = paths.check_path

    def spy(path: Path, **kwargs: object) -> PathCheck:
        seen.append(path)
        return real(path, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(paths, "check_path", spy)
    _force_fs(monkeypatch, "apfs")
    data_home = tmp_path / "data home é"
    corpus = tmp_path / "corpus é"
    ensure_data_home(data_home, allow_unsafe=False)
    ensure_data_home(corpus, allow_unsafe=False)
    assert seen == [data_home, corpus]
    assert data_home.is_dir()
    assert corpus.is_dir()

    # Refused before anything is created.
    synced = tmp_path / "Dropbox" / "corpus"
    with pytest.raises(RagError) as err:
        ensure_data_home(synced, allow_unsafe=False)
    assert err.value.code == "STO_PATH_SYNCED"
    assert not synced.exists()
    assert seen[-1] == synced

    # A warning does not refuse; the notice comes back to the caller.
    _force_fs(monkeypatch, "exfat")
    warned = ensure_data_home(tmp_path / "w", allow_unsafe=False)
    assert warned.ok
    assert _notice_codes(warned) == ["STO_PATH_MAYBE_SYNCED"]
    assert (tmp_path / "w").is_dir()


# --- Review Focus 1 --------------------------------------------------------------------


def test_nfd_path_on_macos__STO_013(tmp_path: Path) -> None:
    """A decomposed name is checked and created as given: the stored name is not normalised."""
    name = unicodedata.normalize("NFD", "caf\u00e9 data \u00fc")
    sub = unicodedata.normalize("NFD", "sub \u00e9")
    assert name != unicodedata.normalize("NFC", name) and sub != unicodedata.normalize("NFC", sub)
    target = tmp_path / name
    target.mkdir()
    result = check_path(target, allow_unsafe=False)
    assert result.ok
    assert result.error_code is None
    assert ensure_data_home(target / sub, allow_unsafe=False).ok
    assert [p.name for p in tmp_path.iterdir()] == [name]
    assert [p.name for p in target.iterdir()] == [sub]
    assert (target / sub).is_dir()


# --- STO-019 ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Settings:
    plugin_data: Path | None
    data_home: Path | None


def test_cache_dir_is_plugin_data_or_data_home_cache__STO_019(tmp_path: Path) -> None:
    plugin = tmp_path / "plugin data"
    home = tmp_path / "data home é"
    assert cache_dir(_Settings(plugin, home)) == plugin
    assert cache_dir(_Settings(plugin, None)) == plugin
    assert cache_dir(_Settings(None, home)) == home / "cache"
    with pytest.raises(ValueError):
        cache_dir(_Settings(None, None))
    # Nothing is created by asking.
    assert not plugin.exists()
    assert not (home / "cache").exists()


_WRITE_CALLS = {
    "write_text", "write_bytes", "open", "mkdir", "touch", "replace", "rename", "unlink",
    "rmdir", "copy", "copy2", "copyfile", "copytree", "move", "rmtree", "makedirs",
    "private_dir", "private_file", "connect",
}  # fmt: skip
_CACHE_WRITERS_ALLOWED: frozenset[str] = frozenset()  # none in M0 (spec 02 STO-019)


def _cache_writers(source: str, label: str) -> tuple[int, list[str]]:
    """The functions of `source` that call `cache_dir`, and those that also write (STO-019)."""
    callers = 0
    offenders: list[str] = []
    for func in ast.walk(ast.parse(source)):
        if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        if func.name == "cache_dir":
            continue
        calls = [n for n in ast.walk(func) if isinstance(n, ast.Call)]
        names = {
            c.func.id if isinstance(c.func, ast.Name) else getattr(c.func, "attr", "")
            for c in calls
        }
        if "cache_dir" not in names:
            continue
        callers += 1
        if names & _WRITE_CALLS and func.name not in _CACHE_WRITERS_ALLOWED:
            offenders.append(f"{label}:{func.name}")
    return callers, offenders


def test_cache_dir_holds_caches_only__STO_019() -> None:
    offenders: list[str] = []
    callers = 0
    for package in ("storage", "config"):
        for source in sorted((SRC / package).rglob("*.py")):
            found, bad = _cache_writers(source.read_text(encoding="utf-8"), source.name)
            callers += found
            offenders += bad
    assert offenders == []
    print(f"functions calling cache_dir in storage/ and config/: {callers}")


def test_cache_scan_detects_a_writer__STO_019() -> None:
    """The scan that `test_cache_dir_holds_caches_only` runs, on planted sources."""
    writer = "def bad(s):\n    d = cache_dir(s)\n    (d / 'x').mkdir()\n"
    assert _cache_writers(writer, "planted.py") == (1, ["planted.py:bad"])
    assert _cache_writers("def ok(s):\n    return cache_dir(s) / 'x'\n", "planted.py") == (1, [])
    assert _cache_writers("def other(s):\n    s.mkdir()\n", "planted.py") == (0, [])


# --- SEC-220 seam ----------------------------------------------------------------------


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode bits")
def test_private_dir_creates_parents_with_mode_0700__SEC_220(tmp_path: Path) -> None:
    old = os.umask(0)  # a permissive umask must not widen the mode
    try:
        target = tmp_path / "data home é" / "a" / "b"
        assert private_dir(target) == target
    finally:
        os.umask(old)
    for created in (target, target.parent, target.parent.parent):
        assert _mode(created) == 0o700, created
    assert private_dir(target) == target  # exist_ok
    existing = tmp_path / "shared"
    existing.mkdir()
    existing.chmod(0o755)
    assert private_dir(existing) == existing
    assert _mode(existing) == 0o755  # an existing directory keeps its mode


def test_private_dir_creates_parents_and_is_idempotent__SEC_220(tmp_path: Path) -> None:
    target = tmp_path / "data home é" / "a" / "b"
    assert private_dir(target) == target
    assert target.is_dir()
    assert private_dir(target) == target  # exist_ok
    (tmp_path / "file").write_bytes(b"x")
    with pytest.raises(FileExistsError):
        private_dir(tmp_path / "file")


def test_private_file_creates_empty_once_and_keeps_content__SEC_220(tmp_path: Path) -> None:
    target = tmp_path / "data home é" / "x.lock"
    target.parent.mkdir()
    assert private_file(target) == target
    assert target.read_bytes() == b""
    if os.name == "posix":
        assert _mode(target) == 0o600
    target.write_bytes(b"keep")
    if os.name == "posix":
        target.chmod(0o644)
    assert private_file(target) == target  # present: left alone
    assert target.read_bytes() == b"keep"
    if os.name == "posix":
        assert _mode(target) == 0o644


def test_private_file_needs_its_parent__SEC_220(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        private_file(tmp_path / "missing" / "x")
