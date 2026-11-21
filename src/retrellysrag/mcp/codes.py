"""Tool-layer error codes (spec 10: API-006, API-012, API-013, API-033, API-070, API-112,
API-163)."""

from __future__ import annotations

from retrellysrag.model.errors import ErrorDef

CODES: tuple[ErrorDef, ...] = (
    ErrorDef(
        "API_INVALID_PARAMETER",
        "error",
        False,
        "Correct the parameter named in `detail.parameter` to the form in `detail.expected`, "
        "then call again",
        "The parameter {parameter} is missing or has a wrong type or value.",
    ),
    ErrorDef(
        "API_UNKNOWN_PARAMETER",
        "error",
        False,
        "Remove the parameter, or check the tool's parameters in its description",
        "The parameter {parameter} is not accepted by this tool.",
    ),
    ErrorDef(
        "API_TOOL_NOT_ENABLED",
        "error",
        False,
        "Enable the `admin` toolset in the agent's server configuration, or use the CLI",
        "The tool {tool} is not enabled in this server.",
    ),
    ErrorDef(
        "API_INTERNAL_ERROR",
        "error",
        False,
        "Run `retrellys doctor`",
        "The tool failed with an unexpected error.",
    ),
    ErrorDef(
        "API_CURSOR_INVALID",
        "error",
        False,
        "Repeat the first call without a cursor",
        "The cursor is not valid for this tool and these parameters.",
    ),
    ErrorDef(
        "API_DEPRECATED",
        "notice",
        False,
        "Switch to the replacement named in the message",
        "The {item} is deprecated; use {replacement} instead.",
    ),
)
