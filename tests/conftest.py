"""Shared pytest configuration for the RetrellysRAG test suite."""

from pathlib import Path

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-manual",
        action="store_true",
        default=False,
        help="run tests marked manual (checks on a real machine, run after asking the owner)",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", 'req(*ids): requirement IDs the test verifies, for example req("STO-166")'
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-manual"):
        return
    skip_manual = pytest.mark.skip(reason="manual test; pass --run-manual to run it")
    for item in items:
        if "manual" in item.keywords:
            item.add_marker(skip_manual)


@pytest.fixture
def data_home(tmp_path: Path) -> Path:
    """A data home path holding a space and a non-ASCII character (macOS audit T5).

    Nothing is created inside it; the directory itself does not exist yet.
    """
    return tmp_path / "data home é"
