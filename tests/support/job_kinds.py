"""Test-only job kinds for the worker tests (M0 plan Task 19).

`make_kinds(data_home)` returns the handler table. Each unit of `count_units` appends its key
to `<data home>/tmp/<job_id>.exec` before it works, so a test sees which units ran twice, then
checkpoints: the checkpoint writes one `sources` row named `<job_id>:<unit_key>`, so a test can
count the commits of each unit.

`count_units`: parameters `units`, `sleep_s` (per unit) and optionally `hold_s` (a pause at the
start). `crash_after`: the same, plus `crash_at` (a unit number); the process ends with exit 1
before that unit's checkpoint, the first time only.
"""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from pathlib import Path

from retrellysrag.model.ids import source_id
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage.corpus import WriteTxn
from retrellysrag.storage.worker import JobContext, JobHandler, JobOutcome


def exec_file(data_home: Path, job_id: str) -> Path:
    return data_home / "tmp" / f"{job_id}.exec"


def unit_key(number: int) -> str:
    return f"u{number:03d}"


def _run_units(ctx: JobContext, data_home: Path, *, crash_at: int | None) -> JobOutcome:
    params = ctx.job.parameters
    units = int(params["units"])
    sleep_s = float(params.get("sleep_s", 0))
    path = exec_file(data_home, ctx.job.job_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    uid = ctx.job.corpus_uid
    ran = skipped = 0
    for number in range(units):
        key = unit_key(number)
        if ctx.done(key):
            skipped += 1
            continue
        with path.open("a", encoding="utf-8") as handle:
            handle.write(key + "\n")
        time.sleep(sleep_s)
        if crash_at == number:
            marker = path.with_suffix(".crashed")
            if not marker.exists():
                marker.write_text("x", encoding="utf-8")
                os._exit(1)  # a hard end: no cleanup, no release

        def apply(txn: WriteTxn, key: str = key) -> None:
            name = f"{ctx.job.job_id}:{key}"
            txn.execute(
                "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
                " VALUES (?, ?, 'file', 'active', ?)",
                (source_id(uid, name), name, utc_now()),
            )

        ctx.checkpoint(key, {"unit": number + 1, "of": units}, apply, epoch_reason="document")
        ran += 1
    return JobOutcome("succeeded", {"units": units}, {"counts": {"units": ran + skipped}})


def make_kinds(data_home: Path) -> Mapping[str, JobHandler]:
    def count_units(ctx: JobContext) -> JobOutcome:
        hold = float(ctx.job.parameters.get("hold_s", 0))
        if hold:
            time.sleep(hold)
        return _run_units(ctx, data_home, crash_at=None)

    def crash_after(ctx: JobContext) -> JobOutcome:
        return _run_units(ctx, data_home, crash_at=int(ctx.job.parameters["crash_at"]))

    return {"count_units": count_units, "crash_after": crash_after}


__all__ = ["exec_file", "make_kinds", "unit_key"]
