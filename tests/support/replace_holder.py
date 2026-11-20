"""Child process that keeps a file open until told to close it (M0 plan Task 7).

On Windows, `open()` shares read and write but not delete, so `os.replace` over the file fails
with a sharing error while this process holds it. Lines: prints "open", waits for one line on
standard input, closes the file, prints "closed".
"""

from __future__ import annotations

import sys

if __name__ == "__main__":
    with open(sys.argv[1], "rb"):
        print("open", flush=True)
        sys.stdin.readline()
    print("closed", flush=True)
