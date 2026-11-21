"""A stand-in for ``uv``, used by the launcher tests (PLG-032, PLG-033).

The launcher test installs a tiny shell script named ``uv`` that runs this file with the
Python of the test. It appends one JSON line per call to the file named by
``FAKE_UV_RECORD``: the arguments and the value of ``UV_PROJECT_ENVIRONMENT``.

Like the real uv, the fake refuses ``--managed-python`` when ``UV_PYTHON_PREFERENCE`` is set in
its environment (exit 2, one line on stderr). It also records every ``UV_*`` variable that can
change which interpreter runs or whether the lock is enforced.

A call with ``--no-project`` is the launcher asking for the data home: the fake runs the
command after the word ``python`` with the Python of the test and passes its output and exit
code on. Any other call is the final ``uv run``: the fake records it and exits 0.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys


def main(argv: list[str]) -> int:
    record = os.environ["FAKE_UV_RECORD"]
    line = {
        "argv": argv,
        "env": os.environ.get("UV_PROJECT_ENVIRONMENT"),
        "preference": os.environ.get("UV_PYTHON_PREFERENCE"),
        "uv_env": {k: v for k, v in os.environ.items() if k.startswith("UV_")},
    }
    with open(record, "a", encoding="utf-8") as out:
        out.write(json.dumps(line, ensure_ascii=False) + "\n")
    if "--managed-python" in argv and "UV_PYTHON_PREFERENCE" in os.environ:
        print(
            "error: the argument '--managed-python' cannot be used with '--python-preference'",
            file=sys.stderr,
        )
        return 2
    if "--no-project" in argv:
        rest = argv[argv.index("python") + 1 :]
        return subprocess.run([sys.executable, *rest], check=False).returncode
    return int(os.environ.get("FAKE_UV_EXIT", "0"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
