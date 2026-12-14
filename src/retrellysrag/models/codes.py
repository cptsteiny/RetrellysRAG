"""Model and provider notice codes owned by the sizing tokenizer (MOD-075, MST-201).

`MOD_SIZING_CHARS4` is the notice a corpus created with no tokenizer file on disk raises: it
counts chunk size as characters divided by 4 for life. A notice is not retryable. The hint
names the one tool that makes a corpus with a real tokenizer, and a tool is in backticks so the
hint check of `tests/model/test_errors.py` finds only real tools.
"""

from __future__ import annotations

from retrellysrag.model.errors import ErrorDef

CODES: tuple[ErrorDef, ...] = (
    ErrorDef(
        "MOD_SIZING_CHARS4",
        "notice",
        False,
        "Nothing is needed: the corpus counts with chars4 for its whole life. To size chunks "
        "with a tokenizer, download its tokenizer.json into the models directory, then make "
        "a new corpus with `corpus_create`",
        "{subject} {why}, so this corpus counts chunk size as characters divided by 4 "
        "(chars4), for the life of the corpus.",
    ),
)
