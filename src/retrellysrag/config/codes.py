"""Configuration error and notice codes (spec 12: CFG-057, CFG-110 to CFG-113, CFG-121, CFG-122,
CFG-260).

`COR_KEY_FIXED` is spec 07's code (COR-003); it lives here until spec 07 has a codes module,
because every writer of configuration returns it (CFG-122).
"""

from __future__ import annotations

from retrellysrag.model.errors import ErrorDef

CODES: tuple[ErrorDef, ...] = (
    # A notice while a layer loads (CFG-112); an error when the default-location file
    # cannot be read at all (CFG-113) and for the `config` tool (CFG-260).
    ErrorDef(
        "CFG_FILE_INVALID",
        "error",
        False,
        "Fix or remove the file, or set RETRELLYSRAG_HOME",
        "The configuration file cannot be parsed.",
        also_notice=True,
    ),
    ErrorDef(
        "CFG_KEY_IGNORED",
        "notice",
        False,
        "Correct or remove the key; `retrellys config explain <key>` shows where it may be set",
        "The setting {key} in the {layer} layer was ignored ({reason}).",
    ),
    ErrorDef(
        "CFG_ENV_INVALID",
        "notice",
        False,
        "Correct or unset the environment variable",
        "The environment variable {variable} has an invalid value and was ignored.",
    ),
    ErrorDef(
        "CFG_KEY_UNKNOWN",
        "error",
        False,
        "Check the key name; `detail.suggestions` lists the nearest known keys",
        "The configuration key {key} does not exist.",
    ),
    ErrorDef(
        "CFG_VALUE_INVALID",
        "error",
        False,
        "Give a value of the type or range in `detail.expected`",
        "The value for {key} is not valid.",
    ),
    ErrorDef(
        "CFG_KEY_NOT_WRITABLE",
        "error",
        False,
        "Use the writer named in `detail.owner`, or edit the configuration file by hand",
        "The key {key} cannot be written this way.",
    ),
    ErrorDef(
        "CFG_WRITE_BUSY",
        "error",
        True,
        "Retry in a moment; another process is writing the configuration file",
        "The configuration file is locked by another process.",
    ),
    ErrorDef(
        "CFG_WRITE_FAILED",
        "error",
        False,
        "Check that the configuration directory is writable and the disk is not full; "
        "the old file is unchanged",
        "The file system refused the configuration write.",
    ),
    # A write of a fixed fact of a corpus (COR-003, CFG-037, CFG-122), from every writer.
    ErrorDef(
        "COR_KEY_FIXED",
        "error",
        False,
        "This value is fixed for the corpus's life; create a new corpus to change it",
        "The setting {key} is fixed for this corpus.",
    ),
)
