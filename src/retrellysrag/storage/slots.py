"""The machine-wide limit on `cpu-heavy` jobs (spec 02 STO-163, D-050).

The data home holds `data.worker.max_cpu_heavy_jobs` slot files, `locks/cpu-heavy-<n>.lock`.
A process takes a slot with an OS lock, without waiting, through `OsLock` and so under the same
rules as the worker lease (STO-193): the lock file is only locked, never read or written, and
the operating system frees the lock when the holder dies, so a crash leaves nothing stale.

The slots of one data home are shared by every corpus and every `CpuHeavySlots` object. Inside
one process `OsLock` is one object per path and is not reentrant, so this module also records
which slots the process holds: a second object of the same process finds a held slot taken.

`available()` tells whether a slot is free without keeping it (a queued job's wait notice).
The value of `data.worker.max_cpu_heavy_jobs` is read once (`takes_effect` is `restart`).
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from retrellysrag.config.service import ConfigService
from retrellysrag.security.files import private_dir
from retrellysrag.storage.oslock import OsLock, lock_for

log = logging.getLogger("retrellysrag.storage.slots")

__all__ = ["CpuHeavySlots"]

_mutex = threading.Lock()
_held: set[str] = set()  # slot files this process holds, as resolved path strings


class CpuHeavySlots:
    """The slots of one data home (`CpuHeavySlots` of spec 02 section 12)."""

    def __init__(self, data_home: Path, cfg: ConfigService) -> None:
        self._dir = Path(data_home) / "locks"
        count = int(cfg.snapshot().get("data.worker.max_cpu_heavy_jobs"))  # type: ignore[arg-type]
        self._count = max(count, 1)

    @property
    def slot_count(self) -> int:
        return self._count

    def _path(self, slot: int) -> Path:
        return self._dir / f"cpu-heavy-{slot}.lock"

    def _lock(self, slot: int) -> tuple[OsLock, str]:
        private_dir(self._dir)
        path = self._path(slot)
        lock = lock_for(path)
        return lock, str(path.resolve())

    def try_take(self) -> int | None:
        """The number of the first free slot, now held by this process, or None. Never waits."""
        for slot in range(self._count):
            lock, key = self._lock(slot)
            with _mutex:
                if key in _held:
                    continue
                if lock.try_acquire():
                    _held.add(key)
                    log.info("cpu-heavy slot taken: slot=%d", slot)
                    return slot
        return None

    def release(self, slot: int) -> None:
        """Give a slot of this process back. A slot this process does not hold is ignored."""
        lock, key = self._lock(slot)
        with _mutex:
            if key not in _held:
                return
            lock.release()
            _held.discard(key)
        log.info("cpu-heavy slot released: slot=%d", slot)

    def available(self) -> bool:
        """True if a slot is free now. A free slot is taken and given back at once; nothing is
        kept. Slots this process holds count as busy."""
        for slot in range(self._count):
            lock, key = self._lock(slot)
            with _mutex:
                if key in _held:
                    continue
                if lock.try_acquire():
                    lock.release()
                    return True
        return False
