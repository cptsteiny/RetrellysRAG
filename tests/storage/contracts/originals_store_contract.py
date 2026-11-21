"""Contract of the `OriginalsStore` protocol (STO-003, STO-140 to STO-143, STO-053).

A subclass provides the fixtures `originals` (an empty store) and `lease_token` (a token that
`purge` accepts as the held lease).
"""

from __future__ import annotations

import hashlib
import io

import pytest

from retrellysrag.storage.corpus import LeaseLost
from retrellysrag.storage.originals import PurgeReport, PutResult

ABC = hashlib.sha256(b"abc").hexdigest()


class OriginalsStoreContract:
    def test_put_open_exists_roundtrip__STO_140(self, originals) -> None:  # type: ignore[no-untyped-def]
        assert not originals.exists(ABC)
        put = originals.put(io.BytesIO(b"abc"))
        assert isinstance(put, PutResult)
        assert put.content_sha256 == ABC and put.size_bytes == 3 and put.existed is False
        assert originals.exists(ABC)
        with originals.open(ABC) as handle:
            assert handle.read() == b"abc"

    def test_putting_the_same_bytes_again_keeps_one_object__STO_003(self, originals) -> None:  # type: ignore[no-untyped-def]
        originals.put(io.BytesIO(b"abc"))
        again = originals.put(io.BytesIO(b"abc"))
        assert again.existed is True and again.content_sha256 == ABC

    def test_a_hash_that_is_not_a_hash_is_refused__STO_003(self, originals) -> None:  # type: ignore[no-untyped-def]
        for bad in ("", "abc", "G" * 64, ABC.upper()):
            with pytest.raises(ValueError):
                originals.exists(bad)

    def test_nothing_stored_means_nothing_listed__STO_142(self, originals) -> None:  # type: ignore[no-untyped-def]
        assert originals.list(exclude_secret=False) == []
        assert originals.list(exclude_secret=True) == []
        assert originals.usage() == 0

    def test_purge_needs_a_lease__STO_053(self, originals) -> None:  # type: ignore[no-untyped-def]
        originals.put(io.BytesIO(b"abc"))
        with pytest.raises(LeaseLost):
            originals.purge([ABC])
        assert originals.exists(ABC)  # refused before any file was touched

    def test_purge_ignores_an_object_with_no_row__STO_143(self, originals, lease_token) -> None:  # type: ignore[no-untyped-def]
        originals.put(io.BytesIO(b"abc"))  # a file whose row `record` has not written
        report = originals.purge([ABC, "f" * 64], lease=lease_token)
        assert isinstance(report, PurgeReport)
        assert report.purged == () and report.failed == () and report.bytes_freed == 0
        assert originals.exists(ABC)
