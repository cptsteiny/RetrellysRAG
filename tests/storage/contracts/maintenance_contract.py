"""Contract of the `Maintenance` protocol (STO-279 to STO-281, STO-286).

A subclass provides the fixtures `maintenance` and `corpus_uid` (a healthy, empty corpus).
"""

from __future__ import annotations

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.storage.maintenance import CheckReport, CollectReport


class MaintenanceContract:
    def test_collect_tmp_on_a_clean_home_finds_nothing__STO_279(self, maintenance) -> None:  # type: ignore[no-untyped-def]
        for apply in (False, True):
            report = maintenance.collect_tmp(apply=apply)
            assert isinstance(report, CollectReport)
            assert (report.files, report.bytes, report.paths) == (0, 0, ())

    def test_check_data_home_of_a_healthy_home_is_ok__STO_280(self, maintenance) -> None:  # type: ignore[no-untyped-def]
        report = maintenance.check_data_home()
        assert isinstance(report, CheckReport) and report.ok

    @pytest.mark.parametrize("level", ["quick", "full"])
    def test_check_corpus_of_a_healthy_corpus_is_ok__STO_281(
        self, maintenance, corpus_uid, level
    ) -> None:  # type: ignore[no-untyped-def]
        report = maintenance.check_corpus(corpus_uid, level)
        assert report.ok and report.level == level and report.findings == ()

    def test_check_corpus_refuses_an_unknown_level_or_corpus__STO_281(
        self, maintenance, corpus_uid
    ) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(ValueError):
            maintenance.check_corpus(corpus_uid, "deep")
        with pytest.raises(RagError) as err:
            maintenance.check_corpus("no-such-corpus", "quick")
        assert err.value.code == "COR_CORPUS_NOT_FOUND"

    def test_the_lease_hook_collects__STO_279(self, maintenance) -> None:  # type: ignore[no-untyped-def]
        maintenance.collect_tmp_hook(None)  # the token is not used
