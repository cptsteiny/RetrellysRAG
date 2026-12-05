"""Contract of the `KeywordIndex` protocol (STO-090, STO-093, STO-094, STO-095, STO-096,
STO-255, STO-320).

A binding class provides four fixtures:

- `keyword_index`: the index under test;
- `writer` and `reader`: factories of context managers yielding the backend's write and read
  transactions (a write commits when its block returns, with whatever epoch raise the backend
  needs);
- `seed`: `seed(text, *, source_id, searchable) -> int`, a chunk the backend can index, in a
  current version of source `source_id` that is searchable or not; it returns the index id.

Two more fixtures have defaults here that suit the SQLite binding (they use its `_store`); a
later backend overrides both:

- `mark_rebuilding`: `mark_rebuilding()` puts the corpus in the state of a pending migration
  rebuild of the keyword index (STO-255), so `available` is false;
- `enable_trigram`: `enable_trigram()` makes the backend keep its substring index, before any
  row is added (STO-094).

A later backend reuses it with
`from tests.storage.contracts.keyword_index_contract import KeywordIndexContract`.
"""

from __future__ import annotations

import pytest

from retrellysrag.storage.protocols import KeywordFields, KeywordFilters

ARTIFACT_BASE = 2**62  # STO-108
WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)


def _fields(text: str, heading: str = "") -> KeywordFields:
    return KeywordFields(heading=heading, header="", prefix="", body=text)


class KeywordIndexContract:
    @pytest.fixture
    def mark_rebuilding(self, _store):  # type: ignore[no-untyped-def]
        from tests.storage.test_keyword import plant_meta

        return lambda: plant_meta(_store, "keyword_rebuild_pending", "2")

    @pytest.fixture
    def enable_trigram(self, _store):  # type: ignore[no-untyped-def]
        from tests.storage.test_keyword import enable_trigram

        return lambda: enable_trigram(_store)

    def _add(self, writer, keyword_index, rows) -> None:  # type: ignore[no-untyped-def]
        with writer() as txn:
            for index_id, fields in rows:
                keyword_index.add(txn, index_id, fields)

    def _search(self, reader, keyword_index, expression, **kw):  # type: ignore[no-untyped-def]
        with reader() as txn:
            return keyword_index.search(
                txn, expression, weights=kw.pop("weights", WEIGHTS), limit=kw.pop("limit", 50), **kw
            )

    def test_contract_add_search_remove__STO_093(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed
    ) -> None:
        a = seed("alpha beta", source_id="src_a", searchable=True)
        b = seed("gamma", source_id="src_a", searchable=True)
        self._add(writer, keyword_index, [(a, _fields("alpha beta")), (b, _fields("gamma"))])
        assert [i for i, _ in self._search(reader, keyword_index, "alpha")] == [a]
        with writer() as txn:
            keyword_index.remove(txn, [a])
        assert self._search(reader, keyword_index, "alpha") == []
        assert [i for i, _ in self._search(reader, keyword_index, "gamma")] == [b]

    def test_contract_scores_best_first__STO_095(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed
    ) -> None:
        rows = []
        for n in range(4):
            text = "needle " + " ".join(["pad"] * (n * 3))
            rows.append((seed(text, source_id="src_a", searchable=True), _fields(text)))
        self._add(writer, keyword_index, rows)
        found = self._search(reader, keyword_index, "needle")
        assert [i for i, _ in found] == [i for i, _ in rows]  # the shortest row ranks first
        scores = [s for _, s in found]
        assert scores == sorted(scores, reverse=True) and len(set(scores)) == 4

    def test_contract_filters_before_limit__STO_095(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed
    ) -> None:
        rows = []
        for n in range(12):
            source, searchable = ("src_a", True) if n % 4 == 3 else ("src_b", n % 2 == 0)
            text = "needle " + " ".join(["pad"] * n)
            rows.append((seed(text, source_id=source, searchable=searchable), _fields(text)))
        self._add(writer, keyword_index, rows)
        passing = [rows[n][0] for n in (3, 7, 11)]
        only_a = KeywordFilters(source_ids=frozenset({"src_a"}))
        found = self._search(reader, keyword_index, "needle", limit=2, filters=only_a)
        assert [i for i, _ in found] == passing[:2]
        searchable = self._search(reader, keyword_index, "needle", filters=KeywordFilters())
        assert {i for i, _ in searchable} == {rows[n][0] for n in range(12) if n % 4 != 1}
        unfiltered = self._search(reader, keyword_index, "needle", filters=None)
        assert len(unfiltered) == 12

    def test_contract_snake_case_token__STO_090(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed
    ) -> None:
        a = seed("json_decoder loads", source_id="src_a", searchable=True)
        self._add(writer, keyword_index, [(a, _fields("json_decoder loads"))])
        assert [i for i, _ in self._search(reader, keyword_index, "json_decoder")] == [a]
        assert self._search(reader, keyword_index, "body: json") == []

    def test_contract_artifact_index_ids__STO_096(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed
    ) -> None:
        artifact = ARTIFACT_BASE + 7
        self._add(writer, keyword_index, [(artifact, _fields("quarterly", heading="Revenue"))])
        found = self._search(reader, keyword_index, "quarterly", filters=None)
        assert [i for i, _ in found] == [artifact]
        with writer() as txn:
            keyword_index.remove(txn, [artifact])
        assert self._search(reader, keyword_index, "quarterly", filters=None) == []

    def test_contract_count_matches_rows__STO_093(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed
    ) -> None:
        ids = [seed(f"word{n}", source_id="src_a", searchable=True) for n in range(3)]
        self._add(writer, keyword_index, [(i, _fields(f"w {i}")) for i in ids])
        self._add(writer, keyword_index, [(ids[0], _fields("again"))])  # replaced, not added
        with reader() as txn:
            assert keyword_index.count(txn) == 3
        with writer() as txn:
            keyword_index.remove(txn, ids[:2])
            keyword_index.remove(txn, ids[:2])  # a second remove changes nothing
        with reader() as txn:
            assert keyword_index.count(txn) == 1

    def test_contract_returns_no_third_party_types__STO_320(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed, enable_trigram
    ) -> None:
        enable_trigram()  # so that `trigram_search` has an element to type-check
        a = seed("alpha", source_id="src_a", searchable=True)
        self._add(writer, keyword_index, [(a, _fields("alpha"))])
        with reader() as txn:
            found = keyword_index.search(txn, "alpha", weights=WEIGHTS, limit=5)
            substring = keyword_index.trigram_search(txn, "alp", limit=5)
            count = keyword_index.count(txn)
            available = keyword_index.available(txn)
        assert type(found) is list and found
        for row in found:
            assert type(row) is tuple and len(row) == 2
            assert type(row[0]) is int and type(row[1]) is float
        assert type(substring) is list and substring == [a] and type(substring[0]) is int
        assert type(count) is int and type(available) is bool and available is True

    def test_contract_trigram_search__STO_094(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed, enable_trigram
    ) -> None:
        enable_trigram()
        a = seed("raise JSONDecodeError", source_id="src_a", searchable=True)
        b = seed("other words", source_id="src_a", searchable=True)
        self._add(
            writer,
            keyword_index,
            [(a, _fields("raise JSONDecodeError")), (b, _fields("other words"))],
        )
        with reader() as txn:
            assert keyword_index.trigram_search(txn, "SONDecodeErr", limit=5) == [a]
            assert keyword_index.trigram_search(txn, "sondecodeerr", limit=5) == [a]  # ASCII case
            assert keyword_index.trigram_search(txn, "nothing here", limit=5) == []
        with writer() as txn:
            keyword_index.remove(txn, [a])
        with reader() as txn:
            assert keyword_index.trigram_search(txn, "SONDecodeErr", limit=5) == []

    @pytest.mark.parametrize("substring", ["js", "a%b_c", "%%%", "ab_cd", ""])
    def test_contract_trigram_refuses_short_substrings__STO_094(  # type: ignore[no-untyped-def]
        self, keyword_index, reader, enable_trigram, substring
    ) -> None:
        """No run of 3 characters free of `%` and `_` is a caller error, index on or off."""
        with reader() as txn, pytest.raises(ValueError):
            keyword_index.trigram_search(txn, substring, limit=5)
        enable_trigram()
        with reader() as txn, pytest.raises(ValueError):
            keyword_index.trigram_search(txn, substring, limit=5)

    @pytest.mark.parametrize(
        "expression",
        ['"unterminated', "(", "a AND", "foo: bar", "NEAR(a b, x)", " NOT ".join(["a"] * 2000)],
        ids=lambda e: e[:14],
    )
    def test_contract_malformed_expression_is_a_value_error__STO_095(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed, expression
    ) -> None:
        a = seed("alpha", source_id="src_a", searchable=True)
        self._add(writer, keyword_index, [(a, _fields("alpha"))])
        with reader() as txn, pytest.raises(ValueError):
            keyword_index.search(txn, expression, weights=WEIGHTS, limit=5)

    def test_contract_pending_rebuild_gives_no_rows_and_a_notice__STO_255(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed, mark_rebuilding
    ) -> None:
        a = seed("alpha", source_id="src_a", searchable=True)
        self._add(writer, keyword_index, [(a, _fields("alpha"))])
        with reader() as txn:
            assert keyword_index.available(txn) is True
        notices: list = []
        assert [i for i, _ in self._search(reader, keyword_index, "alpha", notices=notices)] == [a]
        assert notices == []

        mark_rebuilding()
        with reader() as txn:
            assert keyword_index.available(txn) is False
        notices = []
        assert self._search(reader, keyword_index, "alpha", notices=notices) == []
        assert [n.code for n in notices] == ["STO_KEYWORD_REBUILDING"]
        assert self._search(reader, keyword_index, "alpha") == []  # no list given: still no rows

    def test_contract_has_rows__STO_093(  # type: ignore[no-untyped-def]
        self, keyword_index, writer, reader, seed
    ) -> None:
        """`has_rows` names the ids among those given that hold a row, chunks and artifacts
        alike, so a caller checks rows without reading the backend's tables (DAT-170, MST-040;
        review R9-F7)."""
        a = seed("alpha", source_id="src_a", searchable=True)
        b = seed("beta", source_id="src_a", searchable=True)
        artifact = ARTIFACT_BASE + 3
        self._add(writer, keyword_index, [(a, _fields("alpha")), (artifact, _fields("summary"))])
        with reader() as txn:
            assert keyword_index.has_rows(txn, [a, b, artifact, ARTIFACT_BASE + 4]) == {
                a,
                artifact,
            }
            assert keyword_index.has_rows(txn, []) == set()
        with writer() as txn:
            keyword_index.remove(txn, [a])
            assert keyword_index.has_rows(txn, [a, artifact]) == {artifact}  # in a write too
