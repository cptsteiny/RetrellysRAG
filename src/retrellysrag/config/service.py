"""The configuration service: snapshots of the layers and writes of the user layer.

``snapshot`` costs one ``stat`` of ``config.toml`` and reads the file again only when its
size, modification time or inode changed (CFG-007, CFG-353). It never touches the network.

``write_user`` and ``unset_user`` follow CFG-045: validate, lock ``config.toml.lock`` (up to
5 s), re-read, apply the one change with ``tomlkit`` (comments, order, unknown keys and line
endings stay as they were, CFG-046), write a temporary file in the same directory, flush and
fsync it, and replace the file by an atomic rename. A failure leaves the old file in place.
A result that would not parse is refused (CFG-047).

Logging follows CFG-354: counts per layer, each ignored key with key, layer and reason, each
write with key, scope, actor and outcome. No log line holds a value or a path.
"""

from __future__ import annotations

import contextlib
import logging
import os
import secrets
import threading
import tomllib
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError

from retrellysrag.config.keys import canonical_key, parse_key
from retrellysrag.config.registry import KeyRegistry, KeySpec, Layer
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.userfile import BOM, EMPTY, LoadedLayer, load_user_file, parse_user_bytes
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.notices import Notice, NoticeLog, make_notice
from retrellysrag.security.files import private_dir
from retrellysrag.storage.durable import fsync_dir, fsync_file, replace_with_retry
from retrellysrag.storage.oslock import lock_for

__all__ = ["ConfigService", "WriteResult"]

_log = logging.getLogger("retrellysrag.config")

LOCK_WAIT_S = 5.0  # CFG-045 [CAL]
_MAX_KEY_IN_MESSAGE = 100

_NOTES = {
    "job": "takes effect at the next job",
    "restart": "takes effect at the next start of the server, worker or command",
}

# Who may write a key of each class through this service (spec 12 section 8). Class L and T
# keys are the CLI's (CFG-203, CFG-261); class P keys are the CLI's to `unset` only; class F
# and V keys have their own writers. Classes A, B and S take any actor here: the `config`
# tool's own rules (approval, scope) belong to the layer above.
_CLI_ONLY = {"L": "cli", "T": "cli"}
_NEVER_HERE = {"F": "corpus_create", "V": "privacy flow", "P": "cli (unset only)"}


@dataclass(frozen=True)
class WriteResult:
    """The result of one write: the user layer's old and new stored values (CFG-257)."""

    key: str
    layer: Layer
    old: object | None
    new: object | None
    notes: tuple[str, ...]


_thread_locks: dict[str, threading.Lock] = {}
_thread_locks_mutex = threading.Lock()


def _thread_lock_for(path: Path) -> threading.Lock:
    # `OsLock` treats a second acquire by the same process as already held, so threads of
    # one process are serialized here.
    key = os.path.normcase(str(Path(path).resolve()))
    with _thread_locks_mutex:
        return _thread_locks.setdefault(key, threading.Lock())


def _short(text: str) -> str:
    return text if len(text) <= _MAX_KEY_IN_MESSAGE else text[:_MAX_KEY_IN_MESSAGE] + "..."


class ConfigService:
    """Snapshots and writes for one process. ``config_path`` is ``None`` when there is no
    user file; ``data_home_known`` is false when the data home could not be determined
    (CFG-113). ``wrong_layer_keys`` lists keys this file may not hold, such as ``data.home``
    in a redirected data home (CFG-053)."""

    def __init__(
        self,
        config_path: Path | None,
        registry: KeyRegistry,
        notices: NoticeLog,
        *,
        data_home_known: bool = True,
        wrong_layer_keys: Collection[str] = (),
    ) -> None:
        self._path = Path(config_path) if config_path is not None else None
        self._registry = registry
        self._notices = notices
        self._known = data_home_known
        self._wrong_layer = frozenset(wrong_layer_keys)
        self._mutex = threading.Lock()
        self._sig: object = None
        self._snapshot: ConfigSnapshot | None = None
        self._kept: ConfigSnapshot | None = None  # last snapshot whose layer parsed
        self._pending: list[Notice] = []

    # --- Reading ----------------------------------------------------------------------------

    def _refuse_unknown_home(self) -> None:
        if not self._known:
            raise make_error("CFG_FILE_INVALID")

    def snapshot(self) -> ConfigSnapshot:
        """The current effective configuration. One ``stat`` when nothing changed (CFG-353)."""
        self._refuse_unknown_home()
        sig: object
        if self._path is None:
            sig = "none"
        else:
            try:
                st = os.stat(self._path)
                sig = (st.st_size, st.st_mtime_ns, st.st_ino)
            except FileNotFoundError:
                sig = None
            except OSError:
                sig = "error"
        with self._mutex:
            if self._snapshot is not None and sig == self._sig:
                return self._snapshot
            return self._reload(sig)

    def _reload(self, sig: object) -> ConfigSnapshot:
        layer = (
            EMPTY
            if self._path is None
            else load_user_file(self._path, self._registry, wrong_layer_keys=self._wrong_layer)
        )
        snap = ConfigSnapshot(self._registry, layer, self._kept)  # CFG-118, D-070 (1)
        if layer.parse_ok:
            self._kept = snap
        self._snapshot, self._sig = snap, sig
        self._log_and_notify(layer)
        return snap

    def _log_and_notify(self, layer: LoadedLayer) -> None:
        _log.info("config layer=default keys=%d", len(self._registry.keys()))
        _log.info("config layer=user keys=%d", len(layer.values))
        candidates: list[Notice] = []
        if not layer.parse_ok:
            _log.warning("config layer=user file unparseable or unreadable")
            candidates.append(make_notice("CFG_FILE_INVALID", key_extra="user"))
        for item in layer.ignored:
            _log.warning(
                "config key ignored key=%s layer=%s reason=%s",
                _short(item.key),
                item.layer,
                item.reason,
            )
            candidates.append(
                make_notice(
                    "CFG_KEY_IGNORED",
                    key=_short(item.key),
                    layer=item.layer,
                    reason=item.reason,
                    key_extra=f"{item.key}|{item.layer}",
                )
            )
        self._pending.extend(self._notices.admit(candidates))

    def pending_notices(self) -> list[Notice]:
        """Notices admitted since the last call: each cause once per session (CFG-355)."""
        with self._mutex:
            out, self._pending = self._pending, []
        return out

    # --- Writing ----------------------------------------------------------------------------

    def write_user(self, key: str, value: object, *, actor: str) -> WriteResult:
        """Set ``key`` in the user layer. Raises ``RagError`` (CFG-121, CFG-047, CFG-045)."""
        return self._write(key, value, actor=actor, unset=False)

    def unset_user(self, key: str, *, actor: str) -> WriteResult:
        """Remove ``key`` from the user layer; the layer below supplies the value (CFG-013)."""
        return self._write(key, None, actor=actor, unset=True)

    def _write(self, key: str, value: object, *, actor: str, unset: bool) -> WriteResult:
        shown = "(unknown key)"
        try:
            spec = self._registry.lookup(key)
            if spec is not None:
                shown = canonical_key(parse_key(key))
            result = self._write_checked(key, value, spec, actor=actor, unset=unset)
        except RagError:
            _log.info("config write key=%s scope=user actor=%s outcome=refused", shown, actor)
            raise
        outcome = "applied" if result.old != result.new else "unchanged"
        _log.info("config write key=%s scope=user actor=%s outcome=%s", result.key, actor, outcome)
        return result

    def _check_writable(self, spec: KeySpec, shown: str, actor: str, unset: bool) -> None:
        owner: str | None = None
        reason = "class"
        if spec.klass in _CLI_ONLY and actor != _CLI_ONLY[spec.klass]:
            owner = _CLI_ONLY[spec.klass]
        elif spec.klass in _NEVER_HERE and not (spec.klass == "P" and unset and actor == "cli"):
            owner = _NEVER_HERE[spec.klass]
        elif "user" not in spec.layers or shown in self._wrong_layer:
            # A key this file may not hold, such as `data.home` in a redirected data home,
            # would be ignored at every load (CFG-053), so it is not written (CFG-251).
            reason = "layer"
            owner = ""
        if owner is None:
            return
        detail: dict[str, object] = {"reason": reason}
        if owner:
            detail["owner"] = owner
        raise make_error("CFG_KEY_NOT_WRITABLE", key=shown, detail=detail)

    def _write_checked(
        self, key: str, value: object, spec: KeySpec | None, *, actor: str, unset: bool
    ) -> WriteResult:
        self._refuse_unknown_home()
        if spec is None:
            # `validate` raises CFG_KEY_UNKNOWN with the suggestions.
            self._registry.validate(key, value, "user")
            raise AssertionError("unreachable: an unknown key is refused by validate")
        canonical = canonical_key(parse_key(key))
        segments = parse_key(key)
        self._check_writable(spec, canonical, actor, unset)
        normalized: object = None
        if not unset:
            # Cross-key rules are checked on the file the write would produce, below (CFG-103).
            normalized = self._registry.validate(
                key, value, "user", view=self.snapshot(), cross_key=False
            )
        if self._path is None:
            raise make_error("CFG_WRITE_FAILED")
        path = self._path
        # A dry run before any lock or approval, so a refused value is never asked about
        # (CFG-124); every writer, unsets included, validates (CFG-120). It runs again under
        # the lock on the file as it is then.
        self._apply_locked(path, canonical, segments, spec, normalized, unset, dry_run=True)
        try:
            private_dir(path.parent)
        except OSError as exc:
            raise make_error("CFG_WRITE_FAILED") from exc
        with _thread_lock_for(path):
            lock = lock_for(path.with_name(path.name + ".lock"))
            try:
                got = lock.acquire(LOCK_WAIT_S)
            except OSError as exc:
                raise make_error("CFG_WRITE_FAILED") from exc
            if not got:
                raise make_error("CFG_WRITE_BUSY")
            try:
                result = self._apply_locked(path, canonical, segments, spec, normalized, unset)
            finally:
                lock.release()
        with self._mutex:
            self._sig = "stale"  # the next snapshot reads the new file
        return result

    def _apply_locked(
        self,
        path: Path,
        canonical: str,
        segments: tuple[str, ...],
        spec: KeySpec,
        normalized: object,
        unset: bool,
        *,
        dry_run: bool = False,
    ) -> WriteResult:
        try:
            raw = path.read_bytes()
            existing_mode: int | None = path.stat().st_mode & 0o777
        except FileNotFoundError:
            raw, existing_mode = b"", None
        except OSError as exc:
            raise make_error("CFG_FILE_INVALID") from exc
        layer = parse_user_bytes(raw, self._registry, wrong_layer_keys=self._wrong_layer)
        if not layer.parse_ok:
            raise make_error("CFG_FILE_INVALID")
        old = layer.values.get(canonical)
        if not unset:
            # The rules of owners are checked again on what is in the file now (CFG-124).
            normalized = self._registry.validate(
                canonical,
                normalized,
                "user",
                view=ConfigSnapshot(self._registry, layer),
                cross_key=False,
            )
        notes = (_NOTES[spec.takes_effect],) if spec.takes_effect in _NOTES else ()
        if not unset and canonical in layer.values and old == normalized:
            return WriteResult(canonical, "user", old, normalized, notes)

        has_bom = raw.startswith(BOM)
        body = raw[len(BOM) :] if has_bom else raw
        text = body.decode("utf-8")
        crlf = text.count("\r\n") > text.count("\n") - text.count("\r\n")
        text = text.replace("\r\n", "\n")
        try:
            doc = tomlkit.parse(text)
            changed = _remove(doc, segments) if unset else _set(doc, segments, normalized)
            if unset and not changed:
                return WriteResult(canonical, "user", old, None, notes)
            out = tomlkit.dumps(doc)
        except (TOMLKitError, ValueError, TypeError) as exc:
            raise make_error("CFG_FILE_INVALID") from exc
        self._check_result(out, canonical, normalized, unset, layer)
        if dry_run:
            return WriteResult(canonical, "user", old, None if unset else normalized, notes)
        data = out.replace("\n", "\r\n") if crlf else out
        payload = (BOM if has_bom else b"") + data.encode("utf-8")
        self._replace_file(path, payload, existing_mode)
        return WriteResult(canonical, "user", old, None if unset else normalized, notes)

    def _check_result(
        self, out: str, canonical: str, normalized: object, unset: bool, before: LoadedLayer
    ) -> None:
        """CFG-047: refuse a result that does not parse or does not hold what was asked.

        CFG-103 and STO-199: a cross-key rule is checked on the file the write would produce. A
        result whose load would drop the written key, or a key the file applies now, as an
        invalid value is refused with ``CFG_VALUE_INVALID``.
        """
        try:
            tomllib.loads(out)
        except tomllib.TOMLDecodeError as exc:
            raise make_error("CFG_FILE_INVALID") from exc
        check = parse_user_bytes(out.encode("utf-8"), self._registry)
        for item in check.ignored:
            if item.reason != "invalid_value":
                continue
            if item.key != canonical and item.key not in before.values:
                continue  # already ignored before this write
            if item.key == canonical and unset:
                continue
            spec = self._registry.lookup(item.key)
            if spec is not None and spec.rules:
                expected = "; ".join(rule.expected for rule in spec.rules)
                raise make_error(
                    "CFG_VALUE_INVALID", key=_short(canonical), detail={"expected": expected}
                )
        if unset:
            ok = canonical not in check.values
        else:
            ok = check.values.get(canonical) == normalized
        if not (check.parse_ok and ok):
            raise make_error("CFG_FILE_INVALID")

    @staticmethod
    def _replace_file(path: Path, payload: bytes, existing_mode: int | None) -> None:
        tmp = path.with_name(f"{path.name}.{secrets.token_hex(8)}.tmp")
        mode = 0o600 if existing_mode is None else existing_mode
        try:
            try:
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    fsync_file(handle.fileno())
                replace_with_retry(tmp, path)
            except BaseException:
                with contextlib.suppress(OSError):
                    tmp.unlink()
                raise
        except OSError as exc:
            raise make_error("CFG_WRITE_FAILED") from exc
        with contextlib.suppress(OSError):
            fsync_dir(path.parent)


def _set(doc: tomlkit.TOMLDocument, segments: tuple[str, ...], value: object) -> bool:
    node: object = doc
    for seg in segments[:-1]:
        child = node.get(seg)  # type: ignore[attr-defined]
        if child is None:
            node[seg] = tomlkit.table(True)  # type: ignore[index]
            child = node[seg]  # type: ignore[index]
        elif not isinstance(child, Mapping):
            raise ValueError("a key on the path holds a value, not a table")
        node = child
    node[segments[-1]] = value  # type: ignore[index]
    return True


def _remove(doc: tomlkit.TOMLDocument, segments: tuple[str, ...]) -> bool:
    node: object = doc
    for seg in segments[:-1]:
        node = node.get(seg) if isinstance(node, Mapping) else None  # type: ignore[attr-defined]
        if node is None:
            return False
    if not isinstance(node, Mapping) or segments[-1] not in node:
        return False
    del node[segments[-1]]  # type: ignore[attr-defined]
    return True
