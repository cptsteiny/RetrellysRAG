"""Command-line error codes (spec 11: PLG-204, PLG-300)."""

from __future__ import annotations

from retrellysrag.model.errors import ErrorDef

CODES: tuple[ErrorDef, ...] = (
    ErrorDef(
        "PLG_USAGE",
        "error",
        False,
        "Run the command with `--help` to see its usage",
        "The command line is not valid.",
    ),
)
