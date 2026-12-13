"""Tests for reading and writing the user file (M0 plan Task 9; spec 12 sections 3.1, 3.5, 6.2)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from retrellysrag.config import service as service_module
from retrellysrag.config.service import ConfigService
from retrellysrag.config.userfile import IgnoredKey, load_user_file
from retrellysrag.model.errors import RagError
from retrellysrag.model.notices import NoticeLog
from tests.support.config_fixtures import config_test_registry, write_config
from tests.support.procs import finish, read_line, run_py, send_line, stop
from tests.support.spec_tables import P2_INGEST_KEYS

_SECRET_NAME = re.compile(r"token|secret|password|passphrase|api_?key|credential", re.IGNORECASE)


def _svc(data_home: Path, **kw: object) -> ConfigService:
    return ConfigService(data_home / "config.toml", config_test_registry(), NoticeLog(), **kw)  # type: ignore[arg-type]


def test_file_read_never_executed__CFG_030(data_home: Path) -> None:
    """Reading the user file is only reading: a missing file and its directory are not created,
    and an existing file is left as it was (bytes and modification time), with no sibling file (a
    lock, a temporary or a backup) beside it. TOML is data, so a value that looks like code comes
    back as text."""
    registry = config_test_registry()
    path = data_home / "config.toml"
    layer = load_user_file(path, registry)
    assert layer.parse_ok and layer.values == {} and layer.unknown == {}
    assert not path.exists() and not data_home.exists()  # reading creates nothing

    code = "__import__('os').system('echo pwned')"
    write_config(data_home, f'[test]\nlist = ["{code}"]\n')
    before = (
        path.read_bytes(),
        path.stat().st_mtime_ns,
        sorted(p.name for p in data_home.iterdir()),
    )
    layer = load_user_file(path, registry)
    assert layer.values == {"test.list": [code]}
    after = (
        path.read_bytes(),
        path.stat().st_mtime_ns,
        sorted(p.name for p in data_home.iterdir()),
    )
    assert after == before


def test_server_rewrites_only_on_write__CFG_031(data_home: Path) -> None:
    path = write_config(data_home, "[data.tmp]\nmax_age_hours = 3\n")
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    svc = _svc(data_home)
    for _ in range(100):
        assert svc.snapshot().get("data.tmp.max_age_hours") == 3
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_no_credential_written__CFG_032(data_home: Path) -> None:
    from retrellysrag.config.registry import default_registry

    # M0 has no reference type for a credential (`credential_ref` arrives with MOD-040), so no
    # key whose name says it holds a credential may exist in either registry.
    registry = config_test_registry()
    for checked in (default_registry(), registry):
        named = [s.key for s in checked.keys() if _SECRET_NAME.search(s.key)]
        # The keys of `ingest.secrets.*` and `ingest.chunk.*_tokens` have such words in their
        # names and hold patterns, hashes and counts (spec 15 section 20: the allow-list holds
        # `value_sha256`, never the secret); only those keys, listed in `P2_INGEST_KEYS`.
        assert [k for k in named if k not in P2_INGEST_KEYS] == []
    svc = _svc(data_home)
    secret = "sk-ant-api03-abcdefghijklmnop"
    with pytest.raises(RagError) as exc:
        svc.write_user("providers.claude.api_key", secret, actor="t")
    assert exc.value.code == "CFG_KEY_UNKNOWN"
    assert "sk-ant" not in exc.value.message and "abcdefgh" not in json.dumps(exc.value.to_wire())
    assert not (data_home / "config.toml").exists()


def test_write_locks_and_replaces_atomically__CFG_045(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_config(data_home, "# old\n[data.tmp]\nmax_age_hours = 3\n")
    old = path.read_bytes()
    used: list[Path] = []
    real_lock_for = service_module.lock_for

    def spy(p: Path):  # type: ignore[no-untyped-def]
        used.append(Path(p))
        return real_lock_for(p)

    monkeypatch.setattr(service_module, "lock_for", spy)
    svc = _svc(data_home)
    svc.write_user("data.tmp.max_age_hours", 5, actor="t")
    assert used and used[0].name == "config.toml.lock" and used[0].parent == data_home

    after_good = path.read_bytes()
    assert after_good != old

    def boom(src: Path, dst: Path) -> None:
        raise OSError("injected after the temporary write")

    monkeypatch.setattr(service_module, "replace_with_retry", boom)
    with pytest.raises(RagError) as exc:
        svc.write_user("data.tmp.max_age_hours", 9, actor="t")
    assert exc.value.code == "CFG_WRITE_FAILED"
    assert path.read_bytes() == after_good
    assert sorted(p.name for p in data_home.iterdir() if p.name.endswith(".tmp")) == []


def test_write_preserves_comments_order_unknown__CFG_046(data_home: Path) -> None:
    original = (
        "# my own notes\n"
        "[future]\n"
        "key = 1\n"
        "\n"
        "[data.tmp]\n"
        "max_age_hours = 3  # three hours\n"
        "\n"
        "[data.jobs]\n"
        "# keep for a month\n"
        "retention_days = 9\n"
    )
    path = write_config(data_home, original)
    svc = _svc(data_home)
    result = svc.write_user("data.tmp.max_age_hours", 5, actor="t")
    assert (result.old, result.new) == (3, 5)
    assert path.read_text(encoding="utf-8") == original.replace(
        "max_age_hours = 3", "max_age_hours = 5"
    )
    # A key the file does not hold yet is added, the rest stays as it was.
    svc.write_user("data.allow_unsafe_paths", True, actor="t")
    text = path.read_text(encoding="utf-8")
    assert "allow_unsafe_paths = true" in text
    for kept in (
        "# my own notes",
        "[future]",
        "max_age_hours = 5  # three hours",
        "# keep for a month",
    ):
        assert kept in text
    assert text.index("[future]") < text.index("[data.tmp]") < text.index("[data.jobs]")


def test_crlf_and_bom_file_round_trips__CFG_046(data_home: Path) -> None:
    text = "# note\n[data.tmp]\nmax_age_hours = 3\n[data.jobs]\nretention_days = 9\n"
    raw = b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8")
    path = write_config(data_home, raw)
    svc = _svc(data_home)
    assert svc.snapshot().get("data.tmp.max_age_hours") == 3
    svc.write_user("data.tmp.max_age_hours", 5, actor="t")
    svc.write_user("data.worker.max_crash_resumes", 7, actor="t")
    out = path.read_bytes()
    assert out.startswith(b"\xef\xbb\xbf")
    assert re.search(rb"(?<!\r)\n", out) is None
    fresh = _svc(data_home).snapshot()
    assert fresh.get("data.tmp.max_age_hours") == 5
    assert fresh.get("data.jobs.retention_days") == 9
    assert fresh.get("data.worker.max_crash_resumes") == 7


def test_unparseable_result_refused__CFG_047(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_config(data_home, "[data.tmp\nmax_age_hours = 3\n")
    broken = path.read_bytes()
    svc = _svc(data_home)
    with pytest.raises(RagError) as exc:
        svc.write_user("data.jobs.retention_days", 5, actor="t")
    assert exc.value.code == "CFG_FILE_INVALID"
    assert path.read_bytes() == broken

    good = write_config(data_home, "[data.tmp]\nmax_age_hours = 3\n")
    before = good.read_bytes()
    monkeypatch.setattr(service_module.tomlkit, "dumps", lambda doc: "[broken\n")
    with pytest.raises(RagError) as exc2:
        svc.write_user("data.jobs.retention_days", 5, actor="t")
    assert exc2.value.code == "CFG_FILE_INVALID"
    assert good.read_bytes() == before


def test_unknown_keys_retained__CFG_111(data_home: Path) -> None:
    path = write_config(data_home, "[future]\nkey = 1\n[data.tmp]\nmax_age_hours = 3\n")
    layer = load_user_file(path, config_test_registry())
    assert layer.unknown == {"future.key": 1}
    assert IgnoredKey("future.key", "user", "unknown") in layer.ignored
    _svc(data_home).write_user("data.tmp.max_age_hours", 4, actor="t")
    again = load_user_file(path, config_test_registry())
    assert again.unknown == {"future.key": 1}
    assert again.values["data.tmp.max_age_hours"] == 4


def test_every_writer_validates__CFG_120(data_home: Path) -> None:
    path = write_config(data_home, "# c\n[data.tmp]\nmax_age_hours = 3\n")
    before = path.read_bytes()
    svc = _svc(data_home)
    for key, value in [
        ("data.tmp.max_age_hours", "five"),
        ("data.tmp.max_age_hours", -1),
        ("data.text.compression_level", 10),
        ("data.sqlite.synchronous", "OFF"),
        ("nope.nothing", 1),
        ("data.home", "/x"),
    ]:
        with pytest.raises(RagError):
            svc.write_user(key, value, actor="t")
        assert path.read_bytes() == before
    with pytest.raises(RagError):
        svc.unset_user("nope.nothing", actor="t")
    assert path.read_bytes() == before
    # An invalid write to a data home that does not exist yet creates nothing.
    missing = data_home.parent / "other home"
    with pytest.raises(RagError):
        _svc(missing).write_user("data.tmp.max_age_hours", "x", actor="t")
    assert not missing.exists()


def test_write_error_codes__CFG_121(data_home: Path) -> None:
    svc = _svc(data_home)
    with pytest.raises(RagError) as unknown:
        svc.write_user("data.tmp.max_age_hour", 5, actor="t")
    assert unknown.value.code == "CFG_KEY_UNKNOWN"
    suggestions = unknown.value.detail["suggestions"]
    assert isinstance(suggestions, list) and len(suggestions) <= 3
    assert "data.tmp.max_age_hours" in suggestions

    with pytest.raises(RagError) as invalid:
        svc.write_user("data.sqlite.synchronous", "OFF", actor="t")
    assert invalid.value.code == "CFG_VALUE_INVALID"
    assert "expected" in invalid.value.detail

    with pytest.raises(RagError) as home:
        svc.write_user("data.home", "somewhere", actor="config")
    assert home.value.code == "CFG_KEY_NOT_WRITABLE"
    with pytest.raises(RagError) as other_layer:
        svc.write_user("test.corpus_only", 3, actor="t")
    assert other_layer.value.code == "CFG_KEY_NOT_WRITABLE"
    for err in (unknown, invalid, home, other_layer):
        assert err.value.retryable is False


def test_write_notes_take_effect__CFG_008(data_home: Path) -> None:
    svc = _svc(data_home)
    assert svc.write_user("data.text.compression_level", 3, actor="t").notes == (
        "takes effect at the next job",
    )
    assert svc.write_user("data.worker.max_crash_resumes", 5, actor="t").notes == (
        "takes effect at the next start of the server, worker or command",
    )
    assert svc.write_user("data.allow_unsafe_paths", True, actor="t").notes == ()
    assert svc.write_user("data.sqlite.busy_timeout_ms", 100, actor="t").notes == ()


def test_unset_removes_only_that_key__CFG_013(data_home: Path) -> None:
    path = write_config(
        data_home, "[data.tmp]\nmax_age_hours = 3\n[data.jobs]\nretention_days = 9\n"
    )
    svc = _svc(data_home)
    result = svc.unset_user("data.tmp.max_age_hours", actor="t")
    assert (result.old, result.new) == (3, None)
    text = path.read_text(encoding="utf-8")
    assert "max_age_hours" not in text and "retention_days = 9" in text
    again = svc.unset_user("data.tmp.max_age_hours", actor="t")
    assert (again.old, again.new) == (None, None)
    assert path.read_text(encoding="utf-8") == text


def test_file_writes_conformance__CFG_911(data_home: Path) -> None:
    original = "# keep me\n[future]\nkey = 1\n\n[data.tmp]\nmax_age_hours = 3\n"
    path = write_config(data_home, original)

    # (a) comments, order and unknown keys survive a write by another process.
    out, _ = finish(run_py("config_proc", "write", str(path), "data.jobs.retention_days", "9"))
    assert out.strip() == "done"
    text = path.read_text(encoding="utf-8")
    assert text.startswith(original) and "retention_days = 9" in text

    # (b) a process killed between the temporary file and the rename leaves the old file.
    before = path.read_bytes()
    child = run_py("config_proc", "hang", str(path), "data.tmp.max_age_hours", "50")
    try:
        assert read_line(child) == "ready"
        child.kill()
    finally:
        stop(child)
    assert path.read_bytes() == before
    # The killed process held the lock; the system released it, so a later writer is not stuck.
    finish(run_py("config_proc", "write", str(path), "data.tmp.max_age_hours", "6"))
    assert "max_age_hours = 6" in path.read_text(encoding="utf-8")

    # (c) two processes writing different keys at once both land.
    n = 15
    # `election_poll_s`: no cross-key rule (writing `lapse_s` 1..n would break STO-199).
    a = run_py("config_proc", "many", str(path), "data.worker.election_poll_s", str(n))
    b = run_py("config_proc", "many", str(path), "data.jobs.retention_days", str(n))
    try:
        assert read_line(a) == "ready" and read_line(b) == "ready"
        send_line(a)
        send_line(b)
        finish(a, timeout=100)
        finish(b, timeout=100)
    finally:
        stop(a, b)
    fresh = _svc(data_home).snapshot()
    assert fresh.get("data.worker.election_poll_s") == n
    assert fresh.get("data.jobs.retention_days") == n
    assert fresh.get("data.tmp.max_age_hours") == 6
    assert "# keep me" in path.read_text(encoding="utf-8")
    assert os.path.exists(data_home / "config.toml.lock")


# --- Review fixes (M0 review R2-F6, R3-F17) ------------------------------------------------------


def test_data_home_not_writable_in_redirected_home__CFG_053__CFG_251(data_home: Path) -> None:
    svc = _svc(data_home, wrong_layer_keys={"data.home"})
    for write in (
        lambda: svc.write_user("data.home", "elsewhere", actor="cli"),
        lambda: svc.unset_user("data.home", actor="cli"),
    ):
        with pytest.raises(RagError) as exc:
            write()
        assert exc.value.code == "CFG_KEY_NOT_WRITABLE"
        assert exc.value.detail == {"reason": "layer"}
    assert not (data_home / "config.toml").exists()
    # At the default location (no wrong-layer keys) the CLI may write it.
    assert _svc(data_home).write_user("data.home", "elsewhere", actor="cli").new == "elsewhere"
