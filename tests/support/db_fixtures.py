"""Shared pieces of the SQLite and migration tests (M0 plan Task 12).

Template databases (I1 plan choice 6, Task 11). Running the migration scripts is most of what
`make_registry`, `make_env` and `open_db` cost, so each worker process migrates one registry,
one corpus and one query-log database, closed cleanly so that each is a single file, and the
helpers copy the file into a test's data home. A copy holds no identity: the corpus template
has no `corpus_uid`, `corpus_id` or `created_at` row, and `store_fixtures.make_corpus` writes
those and the registry row for each copy. A test of the migration runner itself keeps
migrating from scratch (it passes its own scripts, or builds the files with `Migrator`).

`tests/storage/conftest.py` builds the templates once per worker in a session fixture; a test
outside `tests/storage` that uses the helpers builds them on first use, in a temporary
directory that is removed when the process ends.
"""

from __future__ import annotations

import atexit
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from retrellysrag.config.registry import default_registry
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.service import ConfigService
from retrellysrag.model.notices import NoticeLog
from retrellysrag.security.files import private_file
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.sqlite import DbKind

FIXTURES = Path(__file__).resolve().parents[1] / "storage" / "fixtures"


def config_service(data_home: Path) -> ConfigService:
    data_home.mkdir(parents=True, exist_ok=True)
    return ConfigService(data_home / "config.toml", default_registry(), NoticeLog())


def snapshot(data_home: Path, **overrides: object) -> ConfigSnapshot:
    """A snapshot with user values; keys are given with `__` for `.` (`data__sqlite__x`)."""
    svc = config_service(data_home)
    for key, value in overrides.items():
        svc.write_user(key.replace("__", "."), value, actor="test")
    return svc.snapshot()


def scripts(tmp_path: Path, fixture: str, *names: str) -> Path:
    """A fresh directory with a copy of `names` (all files when none) from a fixture set."""
    target = tmp_path / f"scripts-{fixture}-{len(names)}"
    target.mkdir(parents=True, exist_ok=True)
    source = FIXTURES / fixture
    for item in sorted(source.glob("*.sql")):
        if not names or item.name in names or item.name[:4] in names:
            shutil.copyfile(item, target / item.name)
    return target


@dataclass(frozen=True)
class Templates:
    """A directory holding one migrated database of each kind."""

    root: Path

    def path(self, kind: DbKind) -> Path:
        return self.root / f"{kind}.db"


_TEMPLATE_KINDS: tuple[DbKind, ...] = ("corpus", "registry", "querylog")
_installed: Templates | None = None


def build_templates(root: Path) -> Templates:
    """Migrate one database of each kind into `root` and close it so it is one file."""
    root.mkdir(parents=True, exist_ok=True)
    cfg = snapshot(root / "config")
    for kind in _TEMPLATE_KINDS:
        target = root / f"{kind}.db"
        scratch = root / f"build-{kind}"
        scratch.mkdir(exist_ok=True)
        conn = Migrator(kind).open_for_write(
            scratch / target.name, cfg, backup_dir=scratch / "backups"
        )
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        finally:
            conn.close()
        shutil.move(scratch / target.name, target)
        for left in scratch.glob(f"{target.name}-*"):
            raise RuntimeError(f"the {kind} template is not one file: {left.name}")
        shutil.rmtree(scratch)
    return Templates(root)


def install_templates(found: Templates | None) -> None:
    """Make `found` the templates `templates()` returns (`None`: build them on first use)."""
    global _installed
    _installed = found


def templates() -> Templates:
    """This process's templates, built on first use when none was installed."""
    global _installed
    if _installed is None:
        root = Path(tempfile.mkdtemp(prefix="retrellys-template-"))
        atexit.register(shutil.rmtree, root, ignore_errors=True)
        _installed = build_templates(root)
    return _installed


def seed_database(kind: DbKind, target: Path) -> bool:
    """Copy the template of `kind` to `target` unless a file is there; True when it copied.

    The copy has the mode `0600` of a database the migrator creates (SEC-220), and the
    `migrate.lock` beside it that the migrator's own open creates, so the directory holds what
    it would after a migration from scratch.
    """
    if target.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    private_file(target)
    shutil.copyfile(templates().path(kind), target)
    private_file(target.parent / "migrate.lock")
    return True
