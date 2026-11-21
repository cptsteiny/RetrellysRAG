"""Contract of the `Migrator` protocol (STO-250 to STO-257).

A subclass provides the fixtures `migrator` (for one kind of database), `database_path` (a
database of that kind at the newest version) and `missing_path` (a path with no file).
"""

from __future__ import annotations


class MigratorContract:
    def test_scripts_are_numbered_without_gaps__STO_251(self, migrator) -> None:  # type: ignore[no-untyped-def]
        known = migrator.known()
        assert known, "a database kind ships at least its first script"
        assert [m.version for m in known] == list(range(1, len(known) + 1))
        assert all(len(m.sha256) == 64 for m in known)

    def test_a_current_database_is_at_the_newest_version__STO_252(
        self, migrator, database_path
    ) -> None:  # type: ignore[no-untyped-def]
        assert migrator.current_version(database_path) == migrator.known()[-1].version

    def test_a_missing_file_is_version_0__STO_250(self, migrator, missing_path) -> None:  # type: ignore[no-untyped-def]
        assert migrator.current_version(missing_path) == 0
        assert not missing_path.exists()  # looking never creates the file

    def test_a_fresh_runner_has_applied_nothing__STO_255(self, migrator) -> None:  # type: ignore[no-untyped-def]
        assert migrator.applied == [] and migrator.pending_rebuilds == []
