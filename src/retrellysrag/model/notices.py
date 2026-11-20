"""Notices (MST-201) and the once-per-session rule (MST-083, API-036)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from retrellysrag.model.errors import lookup, render_message


@dataclass(frozen=True)
class Notice:
    """``code`` and ``message``; ``corpus`` when it concerns one corpus.

    ``key_extra`` extends the once-per-session key (a ruling id, a deprecated
    tool name) and is never on the wire.
    """

    code: str
    message: str
    corpus: str | None = None
    key_extra: str | None = None

    def to_wire(self) -> dict[str, object]:
        wire: dict[str, object] = {"code": self.code, "message": self.message}
        if self.corpus is not None:
            wire["corpus"] = self.corpus
        return wire

    def key(self) -> tuple[str, str | None, str | None]:
        return (self.code, self.corpus, self.key_extra)


def make_notice(
    code: str, *, corpus: str | None = None, key_extra: str | None = None, **fmt: object
) -> Notice:
    d = lookup(code)
    if d.kind != "notice" and not d.also_notice:
        raise ValueError(f"{code} is an error, not a notice")
    return Notice(code, render_message(d.message, fmt), corpus, key_extra)


class NoticeLog:
    """One per session: admits each notice key once."""

    def __init__(self) -> None:
        self._seen: set[tuple[str, str | None, str | None]] = set()

    def admit(self, notices: Iterable[Notice]) -> list[Notice]:
        admitted: list[Notice] = []
        for n in notices:
            key = n.key()
            if key in self._seen:
                continue
            self._seen.add(key)
            admitted.append(n)
        return admitted
