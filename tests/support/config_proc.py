"""Child process for the configuration write tests (M0 plan Task 9, CFG-911).

write <config_path> <key> <json>        write one value and print "done"
hang  <config_path> <key> <json>        write, but stop just before the rename: print "ready"
                                         and wait for standard input (the test kills the process)
many  <config_path> <key> <n>           print "ready", wait for a line, write 1..n, print "done"
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from retrellysrag.config import service
from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.model.notices import NoticeLog


def _service(path: Path) -> ConfigService:
    return ConfigService(path, default_registry(), NoticeLog())


def main(argv: list[str]) -> None:
    command, path, key = argv[0], Path(argv[1]), argv[2]
    svc = _service(path)
    if command == "write":
        svc.write_user(key, json.loads(argv[3]), actor="child")
        print("done", flush=True)
    elif command == "hang":

        def stop_before_rename(src: Path, dst: Path) -> None:
            print("ready", flush=True)
            sys.stdin.read()

        service.replace_with_retry = stop_before_rename  # type: ignore[assignment]
        svc.write_user(key, json.loads(argv[3]), actor="child")
    elif command == "many":
        print("ready", flush=True)
        sys.stdin.readline()
        for i in range(1, int(argv[3]) + 1):
            svc.write_user(key, i, actor="child")
        print("done", flush=True)
    else:
        raise SystemExit(f"unknown command {command}")


if __name__ == "__main__":
    main(sys.argv[1:])
