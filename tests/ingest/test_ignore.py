"""Gitignore-style matcher (M1 P2 Task 11; spec 03 ING-017 to ING-019).

The table of `test_gitignore_documentation_examples__ING_018` is built from the gitignore
documentation (git-scm.com/docs/gitignore),
sections PATTERN FORMAT and EXAMPLES; each row cites the sentence it comes from. Rows test one
rule set through `IgnoreRules.match` (what the rules decide for exactly that path, no parent
check) or the whole stack through `IgnoreStack.ignored` (what a walk would do).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path

import pytest

from retrellysrag.ingest.ignore import DEFAULT_EXCLUDES, IgnoreRules, IgnoreStack


def rule_match(text: str, path: str, *, is_dir: bool = False, base: str = "") -> bool | None:
    return IgnoreRules.parse(text, base=base).match(path, is_dir=is_dir)


def stack_ignored(text: str, path: str, *, is_dir: bool = False) -> bool:
    return IgnoreStack().push(IgnoreRules.parse(text)).ignored(path, is_dir=is_dir)


# (documentation sentence, pattern text, path, is_dir, expected `match` result: True, False
# (a `!` rule decided) or None (no rule decided))
DOC_ROWS: list[tuple[str, str, str, bool, bool | None]] = [
    # PATTERN FORMAT
    ("blank line matches nothing", "\n\n   \n", "a", False, None),
    ("comment line", "# a comment\n", "a", False, None),
    ("comment line text is not a pattern", "# a comment\n", "# a comment", False, None),
    ("\\# for a leading hash", "\\#hash", "#hash", False, True),
    ("\\# does not match without the hash", "\\#hash", "hash", False, None),
    ("trailing spaces ignored", "foo  \n", "foo", False, True),
    ("trailing spaces are not part of the name", "foo  \n", "foo  ", False, None),
    ("backslash quotes a trailing space", "foo\\ \n", "foo ", False, True),
    ("a quoted trailing space is not optional", "foo\\ \n", "foo", False, None),
    ("inner spaces stay", "a b\n", "a b", False, True),
    ("! re-includes", "*.html\n!foo.html\n", "foo.html", False, False),
    ("! leaves other matches", "*.html\n!foo.html\n", "bar.html", False, True),
    ("\\! for a literal bang", "\\!important!.txt", "!important!.txt", False, True),
    ("\\! does not match without the bang", "\\!important!.txt", "important!.txt", False, None),
    ("separator at the beginning anchors", "/hello.*", "hello.txt", False, True),
    ("separator at the beginning: not below", "/hello.*", "a/hello.java", False, None),
    ("no separator: any level below", "hello.*", "a/hello.java", False, True),
    ("no separator: any depth", "hello.*", "a/b/c/hello.c", False, True),
    ("no separator: a directory too", "hello.*", "a/hello.d", True, True),
    ("separator in the middle anchors", "doc/frotz", "doc/frotz", False, True),
    ("separator in the middle: not below", "doc/frotz", "a/doc/frotz", False, None),
    ("separator at the end: directories only", "doc/frotz/", "doc/frotz", True, True),
    ("separator at the end: not a file", "doc/frotz/", "doc/frotz", False, None),
    ("doc/frotz/ not a/doc/frotz", "doc/frotz/", "a/doc/frotz", True, None),
    ("frotz/ matches frotz", "frotz/", "frotz", True, True),
    ("frotz/ matches a/frotz", "frotz/", "a/frotz", True, True),
    ("* matches anything except a slash", "a*c", "abbbc", False, True),
    ("* matches an empty run", "a*c", "ac", False, True),
    ("* does not cross a slash", "a*c", "ab/bc", False, None),
    ("* anchored does not cross a slash", "/a*c", "ab/c", False, None),
    ("? matches one character", "?.txt", "a.txt", False, True),
    ("? matches only one", "?.txt", "ab.txt", False, None),
    ("? does not match a slash", "a?b", "a/b", False, None),
    ("range [a-zA-Z]", "[a-zA-Z]1", "Q1", False, True),
    ("range [a-zA-Z] excludes digits", "[a-zA-Z]1", "51", False, None),
    ("range [a-zA-Z] excludes the bounds' neighbours", "[a-c]x", "dx", False, None),
    ("negated range [!a-c]", "[!a-c]x", "dx", False, True),
    ("negated range [!a-c] excludes members", "[!a-c]x", "bx", False, None),
    ("negated range with ^", "[^a-c]x", "dx", False, True),
    ("a range does not match a slash", "a[+-0]b", "a/b", False, None),
    ("a negated range does not match a slash", "a[!x]b", "a/b", False, None),
    ("a class keeps a literal ]  first", "[]]x", "]x", False, True),
    ("POSIX class [[:digit:]]", "f[[:digit:]]", "f7", False, True),
    ("POSIX class [[:digit:]] excludes letters", "f[[:digit:]]", "fa", False, None),
    ("an unclosed [ matches nothing (CH-069)", "a[b", "a[b", False, None),
    ("an unclosed [ matches nothing: not a", "a[b", "a", False, None),
    ("an unclosed [ at the start matches nothing", "[x", "[x", False, None),
    ("an unclosed [ after a closed class", "[a]x[", "ax[", False, None),
    ("an unclosed [ never re-includes", "*.txt\n!a[b.txt", "a[b.txt", False, True),
    ("an escaped [ is literal", "a\\[b", "a[b", False, True),
    # escaped slashes, as git 2.54 reads them
    ("an inner \\/ separates segments", "a\\/b", "a/b", False, True),
    ("an inner \\/ anchors", "a\\/b", "x/a/b", False, None),
    ("a leading \\/ matches nothing", "\\/x1", "x1", False, None),
    ("a trailing \\/ matches nothing", "q\\/", "q", True, None),
    ("**\\/ is **/ for one or more directories", "**\\/b", "x/b", False, True),
    ("**\\/ needs a directory", "**\\/b", "b", False, None),
    ("a/**\\/b needs a directory between", "a/**\\/b", "a/b", False, None),
    ("a/**\\/b with one between", "a/**\\/b", "a/x/b", False, True),
    ("\\/** at the end is a trailing /**", "*\\/**", "x/a.b/a.b", False, True),
    ("\\* matches a literal asterisk", "\\*x", "*x", False, True),
    ("\\* does not match another character", "\\*x", "ax", False, None),
    ("\\a matches a", "\\a", "a", False, True),
    ("a backslash at the end never matches", "foo\\", "foo", False, None),
    ("a backslash at the end never matches (with it)", "foo\\", "foo\\", False, None),
    ("leading **/ matches in all directories", "**/foo", "foo", False, True),
    ("leading **/ at depth 1", "**/foo", "a/foo", False, True),
    ("leading **/ at depth 3", "**/foo", "a/b/c/foo", True, True),
    ("leading **/ is not a prefix match", "**/foo", "a/foobar", False, None),
    ("**/foo/bar directly under foo", "**/foo/bar", "a/foo/bar", False, True),
    ("**/foo/bar at the top", "**/foo/bar", "foo/bar", False, True),
    ("**/foo/bar not elsewhere", "**/foo/bar", "bar", False, None),
    ("**/foo/bar not deeper", "**/foo/bar", "foo/x/bar", False, None),
    ("trailing /** matches everything inside", "abc/**", "abc/x", False, True),
    ("trailing /** with infinite depth", "abc/**", "abc/x/y/z", False, True),
    ("trailing /** not the directory itself", "abc/**", "abc", True, None),
    ("trailing /** is relative to the file", "abc/**", "x/abc/y", False, None),
    ("a/**/b matches a/b", "a/**/b", "a/b", False, True),
    ("a/**/b matches a/x/b", "a/**/b", "a/x/b", False, True),
    ("a/**/b matches a/x/y/b", "a/**/b", "a/x/y/b", False, True),
    ("a/**/b needs the whole name", "a/**/b", "a/xb", False, None),
    ("a/**/b is anchored", "a/**/b", "x/a/b", False, None),
    ("a/**/**/b collapses", "a/**/**/b", "a/x/y/b", False, True),
    ("other ** are regular asterisks", "a**b", "axxb", False, True),
    ("other ** do not cross a slash", "a**b", "a/b", False, None),
    ("a segment **b is a regular star", "a/**b", "a/xb", False, True),
    ("a segment **b does not cross a slash", "a/**b", "a/x/xb", False, None),
    ("a lone ** matches everything", "**", "a/b", False, True),
    # EXAMPLES
    ("hello.* matches hello.txt", "hello.*", "hello.txt", False, True),
    ("hello.* matches hello.c", "hello.*", "hello.c", False, True),
    ("/hello.* matches hello.txt", "/hello.*", "hello.txt", False, True),
    ("/hello.* matches hello.c", "/hello.*", "hello.c", False, True),
    ("/hello.* not a/hello.java", "/hello.*", "a/hello.java", False, None),
    ("foo/ matches a directory foo", "foo/", "foo", True, True),
    ("foo/ not a regular file foo", "foo/", "foo", False, None),
    ("doc/frotz and /doc/frotz alike (1)", "doc/frotz", "doc/frotz", True, True),
    ("doc/frotz and /doc/frotz alike (2)", "/doc/frotz", "doc/frotz", True, True),
    ("doc/frotz and /doc/frotz alike (3)", "/doc/frotz", "x/doc/frotz", True, None),
    ("foo/* matches foo/test.json", "foo/*", "foo/test.json", False, True),
    ("foo/* matches the directory foo/bar", "foo/*", "foo/bar", True, True),
    ("foo/* does not match foo/bar/hello.c", "foo/*", "foo/bar/hello.c", False, None),
    ("*.[oa] matches file.o", "*.[oa]", "file.o", False, True),
    ("*.[oa] matches lib.a", "*.[oa]", "lib.a", False, True),
    ("*.[oa] matches src/internal.o", "*.[oa]", "src/internal.o", False, True),
    ("*.[oa] not file.c", "*.[oa]", "file.c", False, None),
    ("*.html then !foo.html: foo.html", "*.html\n# by hand\n!foo.html\n", "foo.html", False, False),
    ("*.html then !foo.html: gitignore.html", "*.html\n!foo.html\n", "gitignore.html", False, True),
    ("/* matches a top-level name", "/*", "foo", True, True),
    ("/* not below the top", "/*", "foo/bar", True, None),
]


@pytest.mark.parametrize(
    ("why", "text", "path", "is_dir", "expected"), DOC_ROWS, ids=[r[0] for r in DOC_ROWS]
)
def test_gitignore_documentation_examples__ING_018(
    why: str, text: str, path: str, is_dir: bool, expected: bool | None
) -> None:
    assert rule_match(text, path, is_dir=is_dir) is expected


# (documentation example, rule files as (base, text) from the root down, path, is_dir, ignored)
STACK_ROWS: list[tuple[str, list[tuple[str, str]], str, bool, bool]] = [
    (
        "info/exclude `*.[oa]` and Documentation/.gitignore: file.o ignored",
        [("", "*.[oa]\n"), ("Documentation", "*.html\n!foo.html\n")],
        "file.o",
        False,
        True,
    ),
    (
        "Documentation/foo.html stays",
        [("", "*.[oa]\n"), ("Documentation", "*.html\n!foo.html\n")],
        "Documentation/foo.html",
        False,
        False,
    ),
    (
        "Documentation/gitignore.html ignored",
        [("", "*.[oa]\n"), ("Documentation", "*.html\n!foo.html\n")],
        "Documentation/gitignore.html",
        False,
        True,
    ),
    (
        "a rule file applies only below its folder",
        [("", "*.[oa]\n"), ("Documentation", "*.html\n!foo.html\n")],
        "other/gitignore.html",
        False,
        False,
    ),
    (
        "src/internal.o ignored",
        [("", "*.[oa]\n"), ("Documentation", "*.html\n!foo.html\n")],
        "src/internal.o",
        False,
        True,
    ),
    (
        "vmlinux* then !/vmlinux* below: the second file wins",
        [("", "vmlinux*\n"), ("arch/foo/kernel", "!/vmlinux*\n")],
        "arch/foo/kernel/vmlinux.lds.S",
        False,
        False,
    ),
    (
        "vmlinux* elsewhere still ignored",
        [("", "vmlinux*\n"), ("arch/foo/kernel", "!/vmlinux*\n")],
        "arch/foo/vmlinux.lds.S",
        False,
        True,
    ),
    (
        "vmlinux* in a deeper folder of the second file's folder: `/` anchors",
        [("", "vmlinux*\n"), ("arch/foo/kernel", "!/vmlinux*\n")],
        "arch/foo/kernel/sub/vmlinux.o",
        False,
        True,
    ),
    (
        "everything except foo/bar: a top file is ignored",
        [("", "/*\n!/foo\n/foo/*\n!/foo/bar\n")],
        "top.txt",
        False,
        True,
    ),
    (
        "everything except foo/bar: foo stays",
        [("", "/*\n!/foo\n/foo/*\n!/foo/bar\n")],
        "foo",
        True,
        False,
    ),
    (
        "everything except foo/bar: foo/x is ignored",
        [("", "/*\n!/foo\n/foo/*\n!/foo/bar\n")],
        "foo/x",
        False,
        True,
    ),
    (
        "everything except foo/bar: foo/bar stays",
        [("", "/*\n!/foo\n/foo/*\n!/foo/bar\n")],
        "foo/bar",
        True,
        False,
    ),
    (
        "everything except foo/bar: a file inside foo/bar stays",
        [("", "/*\n!/foo\n/foo/*\n!/foo/bar\n")],
        "foo/bar/z.txt",
        False,
        False,
    ),
    (
        "everything except foo/bar: foo/baz/z.txt is under an excluded directory",
        [("", "/*\n!/foo\n/foo/*\n!/foo/bar\n")],
        "foo/baz/z.txt",
        False,
        True,
    ),
    (
        "foo/* of the docs: the file under foo/bar is under an excluded directory",
        [("", "foo/*\n")],
        "foo/bar/hello.c",
        False,
        True,
    ),
    (
        "foo/ ignores paths underneath",
        [("", "foo/\n")],
        "foo/deep/x.txt",
        False,
        True,
    ),
    (
        "foo/ does not ignore a regular file foo",
        [("", "foo/\n")],
        "foo",
        False,
        False,
    ),
]


@pytest.mark.parametrize(
    ("why", "files", "path", "is_dir", "expected"), STACK_ROWS, ids=[r[0] for r in STACK_ROWS]
)
def test_gitignore_documentation_examples_through_the_stack__ING_018(
    why: str, files: list[tuple[str, str]], path: str, is_dir: bool, expected: bool
) -> None:
    stack = IgnoreStack()
    for base, text in files:
        stack = stack.push(IgnoreRules.parse(text, base=base))
    assert stack.ignored(path, is_dir=is_dir) is expected


def test_parent_excluded_file_never_reincluded__ING_018() -> None:
    text = "build/\n!build/keep.txt\n"
    assert stack_ignored(text, "build/keep.txt") is True
    assert stack_ignored(text, "build/sub/keep.txt") is True
    assert stack_ignored(text, "build", is_dir=True) is True
    # the second rule alone does decide the path: the stack's parent walk is what keeps it out
    assert rule_match(text, "build/keep.txt") is False


def test_parent_excluded_by_a_higher_file_is_not_reincluded_by_a_deeper_one__ING_018() -> None:
    stack = (
        IgnoreStack()
        .push(IgnoreRules.parse("build/\n"))
        .push(IgnoreRules.parse("!keep.txt\n!*.md\n", base="build"))
    )
    assert stack.ignored("build/keep.txt", is_dir=False) is True
    assert stack.ignored("build/a/readme.md", is_dir=False) is True


def test_parent_re_included_directory_lets_a_child_rule_apply__ING_018() -> None:
    # `!sub` re-includes the directory; the rule on its contents then decides
    text = "/*\n!/sub\n/sub/*.tmp\n"
    assert stack_ignored(text, "sub", is_dir=True) is False
    assert stack_ignored(text, "sub/a.txt") is False
    assert stack_ignored(text, "sub/a.tmp") is True


def test_stack_applies_last_match_from_root_down__ING_018() -> None:
    root = IgnoreRules.parse("*.log\n!keep.log\n")
    mid = IgnoreRules.parse("keep.log\n", base="a")
    leaf = IgnoreRules.parse("!keep.log\n", base="a/b")
    stack = IgnoreStack().push(root)
    # root alone: last match inside one file wins
    assert stack.ignored("x.log", is_dir=False) is True
    assert stack.ignored("keep.log", is_dir=False) is False
    # a deeper file overrides a shallower one
    stack = stack.push(mid)
    assert stack.ignored("a/keep.log", is_dir=False) is True
    assert stack.ignored("a/x.log", is_dir=False) is True
    stack = stack.push(leaf)
    assert stack.ignored("a/b/keep.log", is_dir=False) is False
    assert stack.ignored("a/b/x.log", is_dir=False) is True
    # a deeper file does not reach beside its folder
    assert stack.ignored("a/c/keep.log", is_dir=False) is True
    assert stack.ignored("keep.log", is_dir=False) is False
    # the empty stack ignores nothing
    assert IgnoreStack().ignored("anything.log", is_dir=False) is False


def test_push_returns_a_new_stack__ING_018() -> None:
    base = IgnoreStack()
    pushed = base.push(IgnoreRules.parse("*.x\n"))
    assert base.ignored("a.x", is_dir=False) is False
    assert pushed.ignored("a.x", is_dir=False) is True


def test_a_rule_file_does_not_govern_its_own_folder_name__ING_018() -> None:
    rules = IgnoreRules.parse("*\n", base="docs")
    assert rules.match("docs", is_dir=True) is None
    assert rules.match("other/x", is_dir=False) is None
    assert rules.match("docs/x", is_dir=False) is True
    assert rules.match("docs/a/b", is_dir=False) is True
    # a folder whose name only starts like the base is not below it
    assert rules.match("docs2/x", is_dir=False) is None
    # the root's own rule file does not govern the root (the empty path) either
    assert IgnoreRules.parse("*\n").match("", is_dir=True) is None


def test_crlf_bom_and_unreadable_lines__ING_018() -> None:
    rules = IgnoreRules.parse("\ufeff*.tmp\r\n# c\r\n!keep.tmp\r\n")
    assert rules.match("a.tmp", is_dir=False) is True
    assert rules.match("keep.tmp", is_dir=False) is False
    assert IgnoreRules.parse("").match("a", is_dir=False) is None
    assert IgnoreRules.parse("!\n/\n").match("a", is_dir=False) is None


def test_invalid_lines_are_dropped_and_listed__ING_018() -> None:
    rules = IgnoreRules.parse("foo\\\n*.ok\n")
    assert rules.invalid == ("foo\\",)
    assert rules.match("a.ok", is_dir=False) is True
    assert rules.match("foo", is_dir=False) is None
    assert IgnoreRules.parse("*.ok\n").invalid == ()


def test_default_excludes_are_ing_017s_list__ING_017() -> None:
    assert DEFAULT_EXCLUDES == (
        ".git/",
        "node_modules/",
        ".venv/",
        "venv/",
        "__pycache__/",
        ".DS_Store",
        "Thumbs.db",
        "~$*",
        ".env",
        ".env.*",
        "*.pem",
        "*.key",
        "*.p12",
        "id_rsa*",
    )
    stack = IgnoreStack().push(IgnoreRules.parse("\n".join(DEFAULT_EXCLUDES)))
    for path, is_dir in [
        (".git", True),
        ("a/node_modules", True),
        ("a/node_modules/x/y.js", False),
        (".venv", True),
        ("venv", True),
        ("src/__pycache__", True),
        ("sub/.DS_Store", False),
        ("Thumbs.db", False),
        ("~$draft.docx", False),
        (".env", False),
        ("a/.env.local", False),
        ("cert.pem", False),
        ("a/b/server.key", False),
        ("store.p12", False),
        ("id_rsa", False),
        ("id_rsa.pub", False),
    ]:
        assert stack.ignored(path, is_dir=is_dir) is True, path
    for path, is_dir in [
        ("README.md", False),
        ("environment.md", False),
        ("a/env", False),
        ("keyboard.txt", False),
        ("a/git", True),
        ("venv.txt", False),
    ]:
        assert stack.ignored(path, is_dir=is_dir) is False, path
    # `.git/` is for directories: a file named `.git` (a worktree link) is not matched by it
    assert stack.ignored(".git", is_dir=False) is False


def test_patterns_match_after_nfc_and_case_rule__ING_018__ING_019() -> None:
    composed = unicodedata.normalize("NFC", "caf\u00e9.txt")
    decomposed = unicodedata.normalize("NFD", "caf\u00e9.txt")
    assert composed != decomposed
    # a composed pattern matches a decomposed name, and the other way round
    assert rule_match(composed, decomposed) is True
    assert rule_match(decomposed, composed) is True
    assert rule_match("dir/" + composed, "dir/" + decomposed) is True
    assert rule_match("*" + composed[3:], decomposed) is True
    # the rule file's folder is compared in NFC too
    assert rule_match("*", "d\u00e9/x", base="de\u0301") is True
    # the stack too
    assert stack_ignored(composed, decomposed) is True

    # the case rule: exact by default
    assert IgnoreRules.parse("*.MD").match("readme.md", is_dir=False) is None
    exact = IgnoreRules.parse("*.MD", case_rule="exact")
    fold = IgnoreRules.parse("*.MD", case_rule="fold")
    assert exact.match("readme.md", is_dir=False) is None
    assert exact.match("README.MD", is_dir=False) is True
    assert fold.match("readme.md", is_dir=False) is True
    assert fold.match("README.MD", is_dir=False) is True
    # fold reaches classes, directories, anchors and the rule file's folder
    assert IgnoreRules.parse("[A-C]x", case_rule="fold").match("bX", is_dir=False) is True
    assert IgnoreRules.parse("[A-C]x", case_rule="exact").match("bx", is_dir=False) is None
    assert IgnoreRules.parse("Build/", case_rule="fold").match("a/BUILD", is_dir=True) is True
    assert (
        IgnoreRules.parse("/Docs/*.TXT", case_rule="fold").match("docs/a.txt", is_dir=False) is True
    )
    assert (
        IgnoreRules.parse("*", base="Docs", case_rule="fold").match("DOCS/a", is_dir=False) is True
    )
    assert (
        IgnoreRules.parse("*", base="Docs", case_rule="exact").match("DOCS/a", is_dir=False) is None
    )
    # fold and NFC together
    folded = IgnoreRules.parse(composed.upper(), case_rule="fold")
    assert folded.match(decomposed, is_dir=False) is True
    # an unknown rule is refused, not guessed
    with pytest.raises(ValueError):
        IgnoreRules.parse("a", case_rule="sloppy")  # type: ignore[arg-type]


@pytest.mark.serial
def test_matching_is_linear_on_hostile_patterns__ING_018() -> None:
    # Eight separate stars over a run of one letter: a backtracking glob takes O(n^8)
    # (about 3 s at n = 48 without the atomic groups); the generated regex costs
    # O(n * pieces). Five `**` segments over a deep path: O(n^5) (about 3 s at 120
    # directories) unless the run collapses to one.
    text = "*a" * 8 + "*b\n"
    rules = IgnoreRules.parse(text)
    name = "a" * 48
    start = time.perf_counter()
    assert rules.match(name, is_dir=False) is None
    assert rules.match(name + "b", is_dir=False) is True
    # a deep path against nested `**/` prefixes
    deep = IgnoreRules.parse("a/**/**/**/**/**/z\n")
    assert deep.match("a/" + "x/" * 120 + "y", is_dir=False) is None
    assert deep.match("a/" + "x/" * 120 + "z", is_dir=False) is True
    # eight `**` segments that are not adjacent, through the stack (U3-F1: 26.5 s as regex)
    stack = IgnoreStack().push(IgnoreRules.parse(SPREAD))
    assert stack.ignored("a/" * 40 + "y", is_dir=False) is False
    assert stack.ignored("a/" * 40 + "z", is_dir=False) is True
    assert time.perf_counter() - start < 0.5


# Eight `**` segments that no collapse joins: as one backtracking regex, O(depth^8) per path.
SPREAD = "**/a/" * 8 + "**/z\n"


def _best_time(fn: Callable[[], object], *, repeats: int = 5, rounds: int = 3) -> float:
    best = float("inf")
    for _ in range(repeats):
        start = time.perf_counter()
        for _ in range(rounds):
            fn()
        best = min(best, time.perf_counter() - start)
    return best


@pytest.mark.serial
def test_matching_cost_grows_with_the_product_of_segments__ING_018() -> None:
    """U3-F1: matching costs at most pattern segments times path segments per rule (and the
    stack repeats it for each ancestor), so doubling the depth at most quadruples the stack's
    time. As one regex the spread pattern took about 700 times as long at depth 24 as at 12.
    Ratios of the best of several runs, so the bound does not depend on the machine's speed."""
    stack = IgnoreStack().push(IgnoreRules.parse(SPREAD))
    rules = IgnoreRules.parse(SPREAD)

    def ratio(fn: Callable[[str], object]) -> float:
        short = _best_time(lambda: fn("a/" * 12 + "y"))
        long = _best_time(lambda: fn("a/" * 24 + "y"))
        return long / max(short, 1e-6)

    assert ratio(lambda p: stack.ignored(p, is_dir=False)) < 12
    assert ratio(lambda p: rules.match(p, is_dir=False)) < 12


# (pattern-side spelling, path-side spelling) of one name; ING-018 (CH-069) asks that a rule
# file's folder and its patterns treat each pair alike under `fold`.
FOLD_PAIRS = [
    ("Docs", "DOCS"),
    ("ΣΟΦΟΣ", "σοφοσ"),
    ("σοφοσ", "ΣΟΦΟΣ"),
    ("σοφος", "ΣΟΦΟΣ"),
    ("İzmir", "izmir"),
    ("izmir", "İzmir"),
    ("Straße", "STRASSE"),
    ("ﬁle", "FILE"),
    ("café", "CAFÉ"),
]


@pytest.mark.parametrize(("written", "found"), FOLD_PAIRS, ids=[f"{a}-{b}" for a, b in FOLD_PAIRS])
def test_rule_folder_and_patterns_fold_alike__ING_018__ING_019(written: str, found: str) -> None:
    """U3-F7: under `fold` the folder of a rule file is compared with the same per-character
    simple folding as its patterns, so a deeper rule file governs exactly the paths that a
    pattern naming its folder would match."""
    by_pattern = IgnoreRules.parse(f"/{written}/x\n", case_rule="fold")
    by_folder = IgnoreRules.parse("x\n", base=written, case_rule="fold")
    path = f"{found}/x"
    assert by_folder.match(path, is_dir=False) is by_pattern.match(path, is_dir=False)
    # and the stack agrees with the single rule file
    stack = IgnoreStack().push(by_folder)
    assert stack.ignored(path, is_dir=False) is (by_pattern.match(path, is_dir=False) is True)


def test_rule_folder_folds_like_the_review_cases__ING_018__ING_019() -> None:
    """The two cases of U3-F7, stated outright: a folder `ΣΟΦΟΣ` governs `σοφοσ/x`, and a
    folder `İzmir` governs `izmir/x`, as the patterns `ΣΟΦΟΣ/x` and `İzmir/x` match them;
    under `exact` neither does."""
    for folder, path in (("ΣΟΦΟΣ", "σοφοσ/x"), ("İzmir", "izmir/x")):
        assert IgnoreRules.parse("x\n", base=folder, case_rule="fold").match(path, is_dir=False), (
            folder
        )
        assert (
            IgnoreRules.parse("x\n", base=folder, case_rule="exact").match(path, is_dir=False)
            is None
        )


# U3-F9. One tree, and what `git check-ignore` answers for it under one `.gitignore`: the
# ignored paths of the tree, recorded from git 2.54 and checked against the installed git by
# `test_the_git_agreement_table_holds_for_the_installed_git__ING_018`. The matcher's own test
# runs without git. `***` or longer, filling a segment, is `**`; a `//` inside a pattern makes
# it match nothing.
GIT_TREE_FILES = ["b", "a/b", "a/x/b", "a/x/y/b", "x/y", "x/b", "xb", "a/xb", "ab", "axb"]
GIT_TREE_DIRS = ["a", "a/x", "a/x/y", "x"]
_B_UNDER_ANY_DIR = ["a/b", "a/x/b", "a/x/y/b", "b", "x/b"]
_EVERYTHING = sorted(GIT_TREE_FILES + GIT_TREE_DIRS)
# Rows whose answer git gives differently by version or platform: git 2.54 on macOS and Linux
# reads a leading `***/` as `**/`, and git 2.56.1 for Windows ignored nothing for `***/b`. The
# matcher keeps the `**/` reading, which its own test checks without git; the agreement test
# does not hold these rows to the installed git.
GIT_VERSION_DEPENDENT = frozenset(
    {
        "***/b is **/b",
        "****/b is **/b",
        "/***/b is /**/b",
        "**/***/b",
        "a rule ***/b re-includes",
        "a rule ***/b ignores after a re-include",
    }
)
GIT_AGREEMENT_ROWS: list[tuple[str, str, list[str]]] = [
    ("***/b is **/b", "***/b\n", _B_UNDER_ANY_DIR),
    ("****/b is **/b", "****/b\n", _B_UNDER_ANY_DIR),
    ("/***/b is /**/b", "/***/b\n", _B_UNDER_ANY_DIR),
    ("a/***/b is a/**/b", "a/***/b\n", ["a/b", "a/x/b", "a/x/y/b"]),
    ("**/***/b", "**/***/b\n", _B_UNDER_ANY_DIR),
    ("a rule ***/b re-includes", "b\n!***/b\n", []),
    ("a rule ***/b ignores after a re-include", "!***/b\nb\n", _B_UNDER_ANY_DIR),
    ("*** alone is everything", "***\n", _EVERYTHING),
    ("a/*** is a/**", "a/***\n", ["a/b", "a/x", "a/x/b", "a/x/y", "a/x/y/b", "a/xb"]),
    ("a/***b is a regular star", "a/***b\n", ["a/b", "a/xb"]),
    (
        "***b is a regular star",
        "***b\n",
        ["a/b", "a/x/b", "a/x/y/b", "a/xb", "ab", "axb", "b", "x/b", "xb"],
    ),
    (
        "***/ is directories at any depth",
        "***/\n",
        ["a", "a/b", "a/x", "a/x/b", "a/x/y", "a/x/y/b", "a/xb", "x", "x/b", "x/y"],
    ),
    ("**\\/b needs a directory", "**\\/b\n", ["a/b", "a/x/b", "a/x/y/b", "x/b"]),
    ("***\\/b needs a directory", "***\\/b\n", ["a/b", "a/x/b", "a/x/y/b", "x/b"]),
    ("x// matches nothing", "x//\n", []),
    ("**// matches nothing", "**//\n", []),
    ("a//b matches nothing", "a//b\n", []),
    ("//x matches nothing", "//x\n", []),
    ("x/// matches nothing", "x///\n", []),
    ("*// matches nothing", "*//\n", []),
    ("/x// matches nothing", "/x//\n", []),
    (
        "!x// re-includes nothing",
        "x\n!x//\n",
        ["a/x", "a/x/b", "a/x/y", "a/x/y/b", "x", "x/b", "x/y"],
    ),
]


def _matcher_ignored(text: str) -> list[str]:
    stack = IgnoreStack().push(IgnoreRules.parse(text))
    dirs = set(GIT_TREE_DIRS)
    return sorted(p for p in _EVERYTHING if stack.ignored(p, is_dir=p in dirs))


@pytest.mark.parametrize(
    ("why", "text", "ignored"), GIT_AGREEMENT_ROWS, ids=[r[0] for r in GIT_AGREEMENT_ROWS]
)
def test_runs_of_stars_and_empty_segments_answer_as_git_does__ING_018(
    why: str, text: str, ignored: list[str]
) -> None:
    """U3-F9: the matcher gives, for each path of the tree, the answer `git check-ignore`
    gave (the table is checked against the installed git by the next test)."""
    assert _matcher_ignored(text) == ignored


def test_a_rule_with_an_empty_segment_is_valid_and_matches_nothing__ING_018() -> None:
    """U3-F9: git accepts `x//` and matches nothing, so it is not an invalid line; the line
    after it still applies."""
    rules = IgnoreRules.parse("x//\n**//\nb\n")
    assert rules.invalid == ()
    assert rules.match("x", is_dir=True) is None
    assert rules.match("a/b", is_dir=False) is True


# a class that holds a `/`: git reads one class, the matcher cuts the pattern at the `/` first
CLASS_WITH_SLASH = "a[x/]b\n"


def test_a_class_holding_a_slash_is_a_known_limit__ING_018() -> None:
    """The docstring's known limit, pinned: git ignores `axb` for `a[x/]b`, the matcher reads
    `a[x` (an unclosed class, so nothing) and `]b` and ignores nothing."""
    assert _matcher_ignored(CLASS_WITH_SLASH) == []


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_the_git_agreement_table_holds_for_the_installed_git__ING_018(tmp_path: Path) -> None:
    """The recorded answers of `GIT_AGREEMENT_ROWS` are what this git says (U3-F9), and git
    reads the known-limit class as it is documented."""
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }

    def git(*args: str, stdin: str | None = None) -> str:
        done = subprocess.run(
            ["git", *args],
            cwd=tmp_path,
            env=env,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert done.returncode in (0, 1), done.stderr  # `check-ignore` exits 1: none ignored
        return done.stdout

    git("init", "-q")
    for folder in GIT_TREE_DIRS:
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
    for name in GIT_TREE_FILES:
        (tmp_path / name).touch()
    listing = "\n".join(_EVERYTHING) + "\n"
    version = git("--version").strip()
    mismatches: list[str] = []
    for why, text, ignored in [
        *GIT_AGREEMENT_ROWS,
        ("a class holding a slash", CLASS_WITH_SLASH, ["axb"]),
    ]:
        (tmp_path / ".gitignore").write_text(text, encoding="utf-8")
        said = sorted(git("check-ignore", "--stdin", stdin=listing).split())
        if said != ignored and why not in GIT_VERSION_DEPENDENT:
            mismatches.append(f"{why}: git says {said}, the table {ignored}")
    assert not mismatches, f"{version}: " + "; ".join(mismatches)
