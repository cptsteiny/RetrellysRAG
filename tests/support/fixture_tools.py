"""Test-only tools (M0 plan Task 21). Production code never imports this module.

``FIXTURE_CATALOG`` is the catalog the engine, MCP server and CLI tests pass in; the
production catalog is empty in M0. Handlers take ``(params, ctx)``. Only two use ``ctx``, and
only through the attributes the plan's ``HandlerContext`` names: ``ctx.notices`` (a list) for
``t_echo`` and ``ctx.engine.settings.data_home`` for ``t_gate``.

``FIXTURE_COMMANDS`` is the CLI command table of the test tools (``CommandSpec`` of Task 24).
"""

from __future__ import annotations

from pathlib import Path

from retrellysrag.cli.commands import CommandSpec
from retrellysrag.mcp.toolspec import Catalog, ConfigDefault, ParamSpec, ToolSpec
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.notices import make_notice
from retrellysrag.storage.registry import validate_corpus_id

__all__ = ["FIXTURE_CATALOG", "FIXTURE_COMMANDS", "PAGE_ROWS"]

_OWNER = "tests (Task 21 test-only tool)"
PAGE_ROWS = 25


def _slug_ok(value: object) -> bool:
    """The `Slug` rule and the reserved words of COR-014, as the corpus owner checks them."""
    if not isinstance(value, str):
        return False
    try:
        validate_corpus_id(value)
    except RagError:
        return False
    return True


def _echo(params: dict, ctx: object) -> dict:
    if params.get("notice"):
        notice = make_notice("STO_NO_WORKER", corpus=params.get("corpus"))
        ctx.notices.append(notice)  # type: ignore[attr-defined]
    return {"echo": dict(params)}


def _page(params: dict, ctx: object) -> dict:
    start = 0
    if params.get("cursor") is not None:
        from retrellysrag.mcp.cursor import decode_cursor  # added by Task 22

        position = decode_cursor(params["cursor"], "t_page", params)
        start = position if isinstance(position, int) else 0
    end = min(start + params["limit"], PAGE_ROWS)
    rows = [{"n": n} for n in range(start, end)]
    next_cursor = None
    if end < PAGE_ROWS:
        from retrellysrag.mcp.cursor import encode_cursor  # added by Task 22

        next_cursor = encode_cursor("t_page", params, end)
    return {"rows": rows, "next_cursor": next_cursor}


def _act(params: dict, ctx: object) -> dict:
    return {"action": params["action"], "value": params.get("value")}


_DRY_FLAGS = ("dry_run", "estimate_only", "inspect_only")  # API-097


def _gate(params: dict, ctx: object) -> dict:
    done = False
    if not any(params.get(flag) for flag in _DRY_FLAGS):
        data_home = ctx.engine.settings.data_home  # type: ignore[attr-defined]
        folder = Path(data_home) / "tmp"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{Path(params['target']).name}.done").write_text("done", encoding="utf-8")
        done = True
    return {"target": params["target"], "done": done}


def _gate_summary(params: dict) -> str:
    return f"Write the marker for {params['target']}"


def _fail(params: dict, ctx: object) -> dict:
    if params.get("crash"):
        raise RuntimeError("fixture crash")
    raise make_error(params["code"])


def _work(params: dict, ctx: object) -> dict:
    return {}


def _obj(properties: dict) -> dict:
    """The JSON Schema of a tool's own result fields (API-181); reserved fields come on top."""
    return {
        "type": "object",
        "properties": properties,
        "required": sorted(properties),
        "additionalProperties": False,
    }


_ECHO = ToolSpec(
    "t_echo",
    "query",
    _OWNER,
    (
        ParamSpec("text", "string", "yes"),
        ParamSpec("count", "integer", "no", default=3, minimum=1, maximum=10),
        ParamSpec("age_hours", "integer", "no", default=ConfigDefault("data.tmp.max_age_hours")),
        ParamSpec("flag", "boolean", "no", default=False),
        ParamSpec("mode", "enum", "no", default="a", enum=("a", "b")),
        ParamSpec("tags", "list", "no", item_type="string"),
        ParamSpec("options", "object", "no"),
        ParamSpec("day", "date", "no"),
        ParamSpec("left", "string", "one of", group="side"),
        ParamSpec("right", "string", "one of", group="side"),
        ParamSpec("slug", "string", "no", owner_code="COR_ID_INVALID", owner_check=_slug_ok),
        ParamSpec("corpus", "corpus_ref", "no"),
        ParamSpec("notice", "boolean", "no", default=False),
        ParamSpec("ratio", "number", "no", minimum=0, maximum=1),
    ),
    _echo,
    read_only=True,
    names_corpus=True,
    result_schema=_obj({"echo": {"type": "object"}}),
)

_PAGE = ToolSpec(
    "t_page",
    "query",
    _OWNER,
    (
        ParamSpec("limit", "integer", "no", default=10, minimum=1, maximum=50),
        ParamSpec("cursor", "cursor", "no"),
    ),
    _page,
    read_only=True,
    paged=True,
    error_codes=("API_CURSOR_INVALID",),
    result_schema=_obj(
        {
            "rows": {
                "type": "array",
                "items": _obj({"n": {"type": "integer"}}),
            }
        }
    ),
)

_ACT = ToolSpec(
    "t_act",
    "admin",
    _OWNER,
    (
        ParamSpec("action", "enum", "yes", enum=("get", "put")),
        ParamSpec("value", "string", "per action", actions=("put",)),
    ),
    _act,
    result_schema=_obj({"action": {"type": "string"}, "value": {"type": ["string", "null"]}}),
)

_GATE = ToolSpec(
    "t_gate",
    "admin",
    _OWNER,
    (
        ParamSpec("target", "string", "yes"),
        ParamSpec("dry_run", "boolean", "no", default=False),
        # No default: a call that leaves them out keeps the parameters other tests compare.
        ParamSpec("estimate_only", "boolean", "no"),
        ParamSpec("inspect_only", "boolean", "no"),
    ),
    _gate,
    gate="every_call",
    summary=_gate_summary,
    result_schema=_obj({"target": {"type": "string"}, "done": {"type": "boolean"}}),
)

_FAIL = ToolSpec(
    "t_fail",
    "admin",
    _OWNER,
    (
        ParamSpec("code", "string", "yes"),
        ParamSpec("crash", "boolean", "no", default=False),
    ),
    _fail,
)

_WORK = ToolSpec("t_work", "work", _OWNER, (), _work)

FIXTURE_CATALOG: Catalog = Catalog((_ECHO, _PAGE, _ACT, _GATE, _FAIL, _WORK))

FIXTURE_COMMANDS: tuple[CommandSpec, ...] = (
    CommandSpec("t_echo", ("test", "echo"), ("text",)),
    CommandSpec("t_page", ("test", "page")),
    CommandSpec("t_act", ("test", "act"), ("action",)),
    CommandSpec("t_gate", ("test", "gate"), ("target",)),
    CommandSpec("t_fail", ("test", "fail"), ("code",)),
    CommandSpec("t_work", ("test", "work")),
)
