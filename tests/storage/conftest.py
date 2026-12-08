"""Fixtures every storage test shares (I1 plan Task 11).

* `_template_databases` builds the template databases once per worker (a session fixture; under
  xdist each worker has its own directory), so `make_registry`, `make_env` and `open_db` copy a
  migrated file instead of running the migration scripts for each test (choice 6).
* `_reset_process_state` clears the process-wide storage state before and after each test: the
  vector-file cache, the lease verifier and the lease-lost handler. A test that needs a
  verifier installs it in its own fixture, which runs after this one.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from retrellysrag.storage import vecfile
from retrellysrag.storage.corpus import set_lease_lost_handler, set_lease_verifier
from tests.support.db_fixtures import Templates, build_templates, install_templates


@pytest.fixture(scope="session", autouse=True)
def _template_databases(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Templates]:
    found = build_templates(tmp_path_factory.mktemp("template-db"))
    install_templates(found)
    try:
        yield found
    finally:
        install_templates(None)


@pytest.fixture(autouse=True)
def _reset_process_state() -> Iterator[None]:
    vecfile.CACHE.clear()
    set_lease_verifier(None)
    set_lease_lost_handler(None)
    yield
    vecfile.CACHE.clear()
    set_lease_verifier(None)
    set_lease_lost_handler(None)
