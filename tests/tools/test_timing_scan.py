"""The timing scan (spec 16 RDM-224 (1), I1 plan Task 8 step 2).

Tests take the lease heartbeat and lapse (`data.worker.heartbeat_s`, `data.worker.lapse_s`),
the election poll (`data.worker.election_poll_s`) and the worker's idle exit (its
`idle_exit_s` argument, or `--idle-exit` of `tests.support.worker_entry`) from
`tests/support/timing.py`. The scan reads every Python file under `tests/` and reports each
place outside that file that sets one of them to a literal number. A literal number is a
number constant, a negative one, a string of digits (a command-line argument), or a name bound
to one of those at module level, also inside `int()` or `float()`. The forms it sees:

| Form | Example |
|---|---|
| keyword | `make_registry(d, data__worker__lapse_s=3)`, `run_worker(..., idle_exit_s=1)` |
| default | `def run(idle_exit_s=1.0)` |
| dict | `{"data__worker__lapse_s": 3}`, `{"data.worker.lapse_s": 3}`, `{"idle_exit_s": 1}` |
| pair | `write_user("data.worker.lapse_s", 3)`, `("data.worker.lapse_s", 3)`, `"--idle-exit", "2"`|
| subscript | `values["data.worker.lapse_s"] = 3` |
| toml | a string line `heartbeat_s = 1` (a `[data.worker]` table) or `data.worker.lapse_s = 3` |

It is a heuristic (testing rules, "Guard scans are heuristics"): a value built at run time, a
dynamic import or a `getattr` passes it. `PENDING` names the files not yet converted (Tasks 9
to 13; the coordinator empties it after wave 6). A task checks its own files with

    uv run python tests/tools/test_timing_scan.py <file> [<file> ...]

which prints each offender and exits 1 when there is one, 0 otherwise.
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TESTS = REPO / "tests"
TIMING_FILE = "tests/support/timing.py"
# This file holds the scan's planted sources, as text; it is not scanned.
SCAN_FILE = "tests/tools/test_timing_scan.py"

KEYS = ("heartbeat_s", "lapse_s", "election_poll_s")
DOTTED = frozenset(f"data.worker.{k}" for k in KEYS)
DUNDER = frozenset(f"data__worker__{k}" for k in KEYS)
IDLE = "idle_exit_s"
IDLE_FLAG = "--idle-exit"
KEYWORD_NAMES = DUNDER | {IDLE}
DICT_KEYS = DOTTED | DUNDER | {IDLE}
PAIR_KEYS = DOTTED | {IDLE_FLAG}
TOML_LINE = re.compile(
    r"^[ \t]*(?:data\.worker\.)?(?:heartbeat_s|lapse_s|election_poll_s)[ \t]*=[ \t]*[-+]?\d",
    re.MULTILINE,
)
DIGITS = re.compile(r"[-+]?\d+(\.\d+)?")

# Files not yet converted to `tests/support/timing.py`; each task of wave 6 converts its own
# and checks them with `timing_offenders`. No task edits this set (I1 plan Task 8 step 2).
PENDING = frozenset(
    {
        "tests/config/test_lapse_rule.py",
        "tests/config/test_registry.py",
        "tests/config/test_takes_effect.py",
        "tests/config/test_userfile.py",
        "tests/ingest/test_propagate.py",
        "tests/storage/test_epoch_guard_m1.py",
        "tests/storage/test_multiprocess.py",
        "tests/storage/test_purge_superseded_holder.py",
        "tests/storage/test_rebuild.py",
        "tests/storage/test_slots.py",
        "tests/storage/test_vecfile.py",
        "tests/storage/test_worker.py",
    }
)


@dataclass(frozen=True)
class Offence:
    path: str  # relative to the repository, POSIX form
    line: int
    form: str
    text: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.form}: {self.text}"


def _module_numbers(tree: ast.Module) -> tuple[set[str], dict[str, str]]:
    """Module-level names bound to a literal number, and to a string constant."""
    numbers: set[str] = set()
    strings: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            if _is_number(value, numbers):
                numbers.add(target.id)
            elif isinstance(value, ast.Constant) and isinstance(value.value, str):
                strings[target.id] = value.value
    return numbers, strings


def _is_number(node: ast.AST | None, names: set[str]) -> bool:
    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, bool):
            return False
        if isinstance(value, int | float):
            return True
        return isinstance(value, str) and DIGITS.fullmatch(value.strip()) is not None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        return _is_number(node.operand, names)
    if isinstance(node, ast.Name):
        return node.id in names
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in ("int", "float", "str")
        and len(node.args) == 1
        and not node.keywords
    ):
        return _is_number(node.args[0], names)
    return False


def _string(node: ast.AST | None, strings: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return strings.get(node.id)
    return None


def _offences_in(tree: ast.Module, path: str) -> Iterator[Offence]:
    numbers, strings = _module_numbers(tree)

    def hit(node: ast.AST, form: str) -> Offence:
        return Offence(path, getattr(node, "lineno", 0), form, ast.unparse(node)[:120])

    for node in ast.walk(tree):
        if isinstance(node, ast.keyword):
            if node.arg in KEYWORD_NAMES and _is_number(node.value, numbers):
                yield hit(node, "keyword")
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            args = node.args
            positional = [*args.posonlyargs, *args.args]
            pairs = list(
                zip(positional[len(positional) - len(args.defaults) :], args.defaults, strict=True)
            )
            pairs += [
                (a, d)
                for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True)
                if d is not None
            ]
            for arg, default in pairs:
                if arg.arg in KEYWORD_NAMES and _is_number(default, numbers):
                    yield hit(default, "default")
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if _string(key, strings) in DICT_KEYS and _is_number(value, numbers):
                    yield hit(node, "dict")
        elif isinstance(node, ast.Call | ast.Tuple | ast.List):
            items = node.args if isinstance(node, ast.Call) else node.elts
            for first, second in zip(items, items[1:], strict=False):
                if _string(first, strings) in PAIR_KEYS and _is_number(second, numbers):
                    yield hit(node, "pair")
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Subscript)
                    and _string(target.slice, strings) in DICT_KEYS
                    and _is_number(node.value, numbers)
                ):
                    yield hit(node, "subscript")
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and TOML_LINE.search(node.value)
        ):
            yield hit(node, "toml")


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def timing_offenders(paths: Iterable[Path]) -> list[Offence]:
    """Every place in `paths` that sets a timing of RDM-224 (1) to a literal number. The
    timing file itself is never an offender. Tasks 9 to 13 run this on their own files."""
    found: list[Offence] = []
    for path in paths:
        rel = _relative(path)
        if rel == TIMING_FILE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        found.extend(_offences_in(tree, rel))
    return sorted(set(found), key=lambda o: (o.path, o.line, o.form, o.text))


def _test_files() -> list[Path]:
    return sorted(
        p
        for p in TESTS.rglob("*.py")
        if _relative(p) != SCAN_FILE and not any(part.startswith(".") for part in p.parts)
    )


# --- the tests -------------------------------------------------------------------------------


def test_timings_come_from_the_fixture__RDM_224() -> None:
    """No file under `tests/` outside `PENDING` sets a timing to a literal number."""
    offenders = [o for o in timing_offenders(_test_files()) if o.path not in PENDING]
    assert offenders == [], "set these from tests/support/timing.py (RDM-224):\n" + "\n".join(
        str(o) for o in offenders
    )


PLANTED = {
    "keyword_dunder": "make_registry(home, data__worker__lapse_s=3)\n",
    "keyword_idle": "run_worker(settings, kinds=k, idle_exit_s=1)\n",
    "keyword_negative": "make_registry(home, data__worker__heartbeat_s=-1)\n",
    "keyword_module_name": "LAPSE = 3.0\nmake_registry(home, data__worker__lapse_s=int(LAPSE))\n",
    "default_idle": "def run(env, *, idle_exit_s: float = 1.0):\n    pass\n",
    "dict_dunder": 'WORKER = {"data__worker__election_poll_s": 2}\n',
    "dict_dotted": 'view = {"data.worker.heartbeat_s": 5}\n',
    "dict_idle": 'kw = {"idle_exit_s": 3, "stop": None}\n',
    "dict_named_key": 'HB = "data.worker.heartbeat_s"\nview = {HB: 5}\n',
    "pair_call": 'cfg.write_user("data.worker.lapse_s", 60, actor="t")\n',
    "pair_named_key": 'LAPSE = "data.worker.lapse_s"\nsvc.write_user(LAPSE, 3, actor="t")\n',
    "pair_tuple": 'CASES = [("data.worker.heartbeat_s", -1)]\n',
    "pair_cli": 'env.worker("--corpus", "alpha", "--idle-exit", "2")\n',
    "subscript": 'values["data.worker.lapse_s"] = 3\n',
    "toml_table": 'TEXT = "[data.worker]\\nheartbeat_s = 1\\nlapse_s = 3\\n"\n',
    "toml_dotted": 'TEXT = "data.worker.election_poll_s = 2\\n"\n',
}

NOT_OFFENCES = {
    "named_values": (
        "from tests.support import timing\n"
        "make_registry(home, **timing.worker_overrides())\n"
        "make_registry(home, data__worker__lapse_s=timing.LAPSE_S)\n"
        "run_worker(settings, kinds=k, idle_exit_s=timing.IDLE_EXIT_S)\n"
        'cfg.write_user("data.worker.lapse_s", timing.RACE_LAPSE_S, actor="t")\n'
    ),
    "never": (
        'run_worker(settings, kinds=k, idle_exit_s=None)\nenv.worker("--idle-exit", "never")\n'
        'kw = {"idle_exit_s": None}\n'
    ),
    "other_keys": (
        'make_registry(home, data__worker__max_busy_s=3)\ncfg.write_user("data.jobs.x", 3)\n'
        'TEXT = "[data.jobs]\\nretention_days = 7\\n"\n'
    ),
    "key_names_only": 'KEYS = ["data.worker.heartbeat_s", "data.worker.lapse_s"]\n',
    "loop_value": 'for n in range(3):\n    cfg.write_user("data.worker.election_poll_s", n)\n',
}


def _scan_text(tmp_path: Path, name: str, text: str) -> list[Offence]:
    path = tmp_path / f"{name}.py"
    path.write_text(text, encoding="utf-8")
    return timing_offenders([path])


def test_timing_scan_finds_each_planted_form__RDM_224(tmp_path: Path) -> None:
    """Each form of the docstring's table, planted alone in a file, is reported; the named
    values of `timing.py`, `None`, other keys and bare key names are not."""
    for name, text in PLANTED.items():
        found = _scan_text(tmp_path, name, text)
        expected = name.split("_")[0]
        assert [o.form for o in found] == [expected], (name, found)
        assert found[0].path.endswith(f"{name}.py") and found[0].line >= 1
    for name, text in NOT_OFFENCES.items():
        assert _scan_text(tmp_path, name, text) == [], name


def test_timing_file_is_exempt_and_offenders_name_their_file__RDM_224(tmp_path: Path) -> None:
    """The timing file holds the literals and is never reported; any other file is, by its
    path relative to the repository, and the command line exits 1 on it."""
    import subprocess

    assert timing_offenders([REPO / TIMING_FILE]) == []
    lease = REPO / "tests" / "storage" / "test_lease.py"
    assert lease.exists() and timing_offenders([lease]) == []
    planted = tmp_path / "test_planted.py"
    planted.write_text(PLANTED["keyword_dunder"], encoding="utf-8")
    run = [sys.executable, str(Path(__file__).resolve())]
    bad = subprocess.run([*run, str(planted)], capture_output=True, text=True, check=False)
    assert bad.returncode == 1 and "keyword" in bad.stdout and "test_planted.py:1" in bad.stdout
    good = subprocess.run([*run, str(lease)], capture_output=True, text=True, check=False)
    assert good.returncode == 0 and good.stdout.strip() == "no offenders", good.stdout


def main(argv: list[str]) -> int:
    offenders = timing_offenders(Path(a) for a in argv)
    for offence in offenders:
        print(offence)
    if not offenders:
        print("no offenders")
    return 1 if offenders else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
