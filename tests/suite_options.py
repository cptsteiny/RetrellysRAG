"""The run options of the test suite, registered before pytest parses the command line.

pytest reads the command line once before it loads any conftest. An option it does not know
yet leaves its value behind as a path, so `uv run pytest --suite docs` took `docs` for the
repository's `docs/` directory, loaded the conftests there and never saw `tests/conftest.py`
(U2-F1). `addopts` loads this module with `-p tests.suite_options` (the `pythonpath` setting
puts the rootdir on `sys.path` first), so every option below is known at that first read.
Everything else, the suite table among it, stays in `tests/conftest.py` (RDM-222).
"""

from __future__ import annotations

import pytest

SUITES = ("docs", "config", "storage-core", "storage-process", "interfaces", "pipeline")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-manual",
        action="store_true",
        default=False,
        help="run tests marked manual (checks on a real machine, run after asking the owner)",
    )
    parser.addoption(
        "--suite",
        action="append",
        choices=SUITES,
        default=[],
        help="run only the tests of this suite; repeat for several (RDM-222)",
    )
    parser.addoption(
        "--serial",
        action="store_true",
        default=False,
        help="run only the tests marked serial, in this process (RDM-223)",
    )
