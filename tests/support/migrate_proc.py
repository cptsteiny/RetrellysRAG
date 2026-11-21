"""Child process for the migration tests (M0 plan Task 12).

open <config_home> <kind> <scripts_dir> <db_path> <backup_dir> <delay_s>
    print "ready", wait for a line, open for write (each script takes `delay_s` seconds), print
    "done <scripts applied> <user_version>"
stop-after <config_home> <kind> <scripts_dir> <db_path> <backup_dir> <version>
    open for write; after the script of `version` has committed print "applied <version>" and
    wait on standard input (the test kills the process)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Literal, cast

from retrellysrag.storage import migrate
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.sqlite import DbKind
from tests.support.db_fixtures import snapshot


def _migrator(kind: str, scripts_dir: str) -> Migrator:
    return Migrator(cast(DbKind, kind), Path(scripts_dir))


def main(argv: list[str]) -> None:
    command: Literal["open", "stop-after"] = argv[0]  # type: ignore[assignment]
    cfg = snapshot(Path(argv[1]))
    migrator = _migrator(argv[2], argv[3])
    db_path, backup_dir = Path(argv[4]), Path(argv[5])
    original = migrate.Migrator._apply_script
    if command == "open":
        delay = float(argv[6])

        def slow(self: Migrator, conn, migration) -> None:  # type: ignore[no-untyped-def]
            time.sleep(delay)
            original(self, conn, migration)

        migrate.Migrator._apply_script = slow  # type: ignore[method-assign]
        print("ready", flush=True)
        sys.stdin.readline()
        conn = migrator.open_for_write(db_path, cfg, backup_dir=backup_dir)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        conn.close()
        print(f"done {len(migrator.applied)} {version}", flush=True)
    elif command == "stop-after":
        stop_version = int(argv[6])

        def hooked(self: Migrator, conn, migration) -> None:  # type: ignore[no-untyped-def]
            original(self, conn, migration)
            if migration.version == stop_version:
                print(f"applied {stop_version}", flush=True)
                sys.stdin.read()

        migrate.Migrator._apply_script = hooked  # type: ignore[method-assign]
        migrator.open_for_write(db_path, cfg, backup_dir=backup_dir)
    else:
        raise SystemExit(f"unknown command {command}")


if __name__ == "__main__":
    main(sys.argv[1:])
