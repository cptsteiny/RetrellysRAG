"""Child process for the open-file-limit test (M0 plan Task 20).

    python -m tests.support.maint_limit_proc <soft>

Lowers the soft limit on open files to `<soft>`, calls `raise_open_file_limit`, and prints
a JSON line with the limits before, the pair the call returned and the limits after.
"""

from __future__ import annotations

import json
import resource
import sys

from retrellysrag.storage.limits import raise_open_file_limit


def main(soft: int) -> None:
    _, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
    before = resource.getrlimit(resource.RLIMIT_NOFILE)
    returned = raise_open_file_limit()
    after = resource.getrlimit(resource.RLIMIT_NOFILE)
    print(json.dumps({"before": before, "returned": list(returned), "after": after, "hard": hard}))


if __name__ == "__main__":
    main(int(sys.argv[1]))
