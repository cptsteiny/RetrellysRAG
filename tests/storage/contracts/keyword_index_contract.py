"""Contract of the `KeywordIndex` protocol (STO-090, STO-093, STO-095, STO-096, STO-320).

A binding class provides four fixtures:

- `keyword_index`: the index under test;
- `writer` and `reader`: factories of context managers yielding the backend's write and read
  transactions (a write commits when its block returns, with whatever epoch raise the backend
  needs);
- `seed`: `seed(text, *, source_id, searchable) -> int`, a chunk the backend can index, in a
  current version of source `source_id` that is searchable or not; it returns the index id.

A later backend reuses it with
`from tests.storage.contracts.keyword_index_contract import KeywordIndexContract`.
"""

from __future__ import annotations

from retrellysrag.storage.protocols import KeywordFields, KeywordFilters

ARTIFACT_BASE = 2**62  # STO-108
WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)


def _fields(text: str, heading: str = "") -> KeywordFields:
    return KeywordFields(heading=heading, header="", prefix="", body=text)


class KeywordIndexContract:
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
        self, keyword_index, writer, reader, seed
    ) -> None:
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
        assert type(substring) is list and all(type(i) is int for i in substring)
        assert type(count) is int and type(available) is bool and available is True
