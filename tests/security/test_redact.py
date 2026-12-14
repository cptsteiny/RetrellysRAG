"""Redaction (M1 P2 Task 7): `security/redact.py` and the logging set-up of each entry point.

SEC-082 (every log handler redacts loaded credentials, in each encoding the plugin uses, and
rule matches as `mask_text` does) and SEC-083 (`redact_url`), spec 15 section 5.3. Every
credential is built here at test time; none is a committed string.

Logging is process-wide state. The `logging_state` fixture snapshots the loggers, handlers and
filters these tests touch (the root and `retrellysrag` loggers, `logging.lastResort` and the
handlers pytest keeps on the root) and the log record factory, puts them back at teardown and
asserts they are back; the `registry` fixture gives each test an empty credential registry and
asserts the old one is back.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import logging
import sys
import urllib.parse
from collections.abc import Iterator
from pathlib import Path

import pytest

from retrellysrag.cli import main as cli_main
from retrellysrag.mcp import server as mcp_server
from retrellysrag.security import redact as redact_mod
from retrellysrag.security.redact import (
    RedactFilter,
    install_redaction,
    redact,
    redact_url,
    register_credential,
)
from retrellysrag.security.secrets import mask_text
from retrellysrag.storage import worker

UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
LOWER = UPPER.lower()
DIGITS = "0123456789"
ALNUM = UPPER + LOWER + DIGITS

SEP = "\n\x1e"  # ends each captured record, so a traceback stays with its record
WATCHED = ("", "retrellysrag", "retrellysrag.storage.jobs", "urllib3")


def gen(n: int, alphabet: str = ALNUM, seed: str = "s") -> str:
    """``n`` characters of ``alphabet``, chosen by SHA-256 of ``seed`` and a counter."""
    out: list[str] = []
    counter = 0
    while len(out) < n:
        block = hashlib.sha256(f"{seed}:{counter}".encode()).digest()
        out.extend(alphabet[b % len(alphabet)] for b in block)
        counter += 1
    return "".join(out[:n])


def make_key(seed: str) -> str:
    """A 20-character key with a `+` and a `/`, so its URL-encoded form differs from it. It is
    short and keyword-free, so the bundled rules alone do not find it (checked in each test)."""
    return gen(14, ALNUM, seed) + "+" + gen(2, ALNUM, seed + "b") + "/" + gen(2, ALNUM, seed + "c")


def forms_of(key: str, user: str = "svc") -> dict[str, str]:
    """The encodings SEC-082 names: plain, URL-encoded, base64 of `user:key`."""
    return {
        "plain": key,
        "url-encoded": urllib.parse.quote(key, safe=""),
        "base64(user:key)": base64.b64encode(f"{user}:{key}".encode()).decode("ascii"),
    }


def _redact_filters(handler: logging.Handler) -> list[logging.Filter]:
    return [f for f in handler.filters if isinstance(f, RedactFilter)]


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """An empty credential registry for this test; the module's own is put back and checked."""
    original = redact_mod._REGISTRY
    monkeypatch.setattr(redact_mod, "_REGISTRY", redact_mod._Registry())
    yield
    monkeypatch.undo()
    assert redact_mod._REGISTRY is original


@pytest.fixture
def logging_state() -> Iterator[None]:
    """Snapshot the watched loggers and every handler on them (pytest's session handlers on the
    root among them) and `logging.lastResort`; restore all of it at teardown and assert it."""
    loggers = [logging.getLogger(name) if name else logging.getLogger() for name in WATCHED]
    saved = {
        id(lg): (
            list(lg.handlers),
            lg.level,
            lg.propagate,
            "addHandler" in vars(lg),
        )
        for lg in loggers
    }
    seen: list[logging.Handler] = [h for lg in loggers for h in lg.handlers]
    if logging.lastResort is not None:
        seen.append(logging.lastResort)
    filters_before = {id(h): list(h.filters) for h in seen}
    factory = logging.getLogRecordFactory()
    yield
    logging.setLogRecordFactory(factory)
    for lg in loggers:
        handlers, level, propagate, had_add = saved[id(lg)]
        seen.extend(h for h in lg.handlers if h not in seen)
        for h in list(lg.handlers):
            if h not in handlers:
                lg.removeHandler(h)
        if not had_add:
            vars(lg).pop("addHandler", None)
        lg.setLevel(level)
        lg.propagate = propagate
    for h in seen:
        before = filters_before.get(id(h), [])
        for f in _redact_filters(h):
            if f not in before:
                h.removeFilter(f)
    for lg in loggers:
        handlers, level, propagate, had_add = saved[id(lg)]
        assert lg.handlers == handlers
        assert lg.level == level and lg.propagate == propagate
        assert ("addHandler" in vars(lg)) == had_add
    for h in seen:
        if id(h) in filters_before:
            assert h.filters == filters_before[id(h)]
    assert logging.getLogRecordFactory() is factory


@contextlib.contextmanager
def _root_handlers_set_aside() -> Iterator[None]:
    """Take pytest's handlers off the root for the block, so the capturing handler is the only
    one a record reaches: the filter rewrites records in place, and an earlier filtered handler
    would hide a later handler that lacks the filter. They are put back afterwards."""
    root = logging.getLogger()
    aside = list(root.handlers)
    for h in aside:
        root.removeHandler(h)
    try:
        yield
    finally:
        for h in aside:
            if h not in root.handlers:
                logging.Logger.addHandler(root, h)  # not through an installed wrapper


def _strip_redaction() -> None:
    """Remove every `RedactFilter` and wrapper from the root and `retrellysrag` loggers, their
    handlers and `logging.lastResort`, so the next set-up is checked on its own."""
    for lg in (logging.getLogger(), logging.getLogger("retrellysrag")):
        vars(lg).pop("addHandler", None)
        for h in lg.handlers:
            for f in _redact_filters(h):
                h.removeFilter(f)
    if logging.lastResort is not None:
        for f in _redact_filters(logging.lastResort):
            logging.lastResort.removeFilter(f)
    factory = logging.getLogRecordFactory()
    while getattr(factory, redact_mod._WRAPPED, False):
        factory = factory.__wrapped__  # type: ignore[attr-defined]
    logging.setLogRecordFactory(factory)


def _factory_wrappers() -> int:
    """How many redacting wrappers the current log record factory holds."""
    count = 0
    factory = logging.getLogRecordFactory()
    while getattr(factory, redact_mod._WRAPPED, False):
        count += 1
        factory = factory.__wrapped__  # type: ignore[attr-defined]
    return count


def _capture_after_install() -> tuple[logging.Logger, io.StringIO]:
    """Install on the root, then add a capturing handler: SEC-082's "and later"."""
    root = logging.getLogger()
    install_redaction(root)
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    handler.setLevel(logging.DEBUG)
    handler.terminator = SEP
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    return root, out


def test_registered_key_absent_from_message_exception_and_repr__SEC_082(
    registry: None, logging_state: None
) -> None:
    """A registered key, logged in a message, as a `%s` argument, inside an exception's text
    and in a `repr` of a dict, in each of its three forms, and from the root, a child of
    `retrellysrag` and a third-party logger, reaches a handler added after the install in none
    of its forms; a rule match of the bundled rules is masked too."""
    key = make_key("k1")
    forms = forms_of(key)
    for name, form in forms.items():  # the registry, not the rules, must hide these
        assert mask_text(f"value {form} end") == f"value {form} end", name
    register_credential(key)
    with _root_handlers_set_aside():
        root, out = _capture_after_install()
        gh = "ghp_" + gen(36, ALNUM, "redact-rule")  # a bundled rule match, never registered
        assert mask_text(gh) != gh

        child = logging.getLogger("retrellysrag.storage.jobs")
        third = logging.getLogger("urllib3")
        cases: dict[str, str] = {}
        for who in (root, child, third):
            for form_name, form in forms.items():
                tag = f"{who.name}/{form_name}"
                who.warning(f"in message {form} [{tag}/message]")
                who.warning("as argument %s [%s]", form, f"{tag}/argument")
                who.warning("as repr %r [%s]", {"value": form, "n": 1}, f"{tag}/repr")
                try:
                    raise RuntimeError(f"upstream refused {form}")
                except RuntimeError:
                    who.error("in exception [%s]", f"{tag}/exception", exc_info=True)
                for kind in ("message", "argument", "repr", "exception"):
                    cases[f"{tag}/{kind}"] = form
            who.warning("rule match %s [%s]", gh, f"{who.name}/rule")

    text = out.getvalue()
    for name in [*cases, f"{root.name}/rule"]:
        assert f"[{name}" in text, f"record {name} was not captured"
    leaks = sorted({f"{name}: {form_name}" for name, form_name in _leaks(text, forms)})
    assert leaks == [], leaks
    assert gh not in text


def _leaks(text: str, forms: dict[str, str]) -> Iterator[tuple[str, str]]:
    """(record tag, form name) for each captured record whose text holds a form."""
    for record in text.split(SEP):
        tag = record.split("[", 1)[1].split("]", 1)[0] if "[" in record else "?"
        for form_name, form in forms.items():
            if form in record:
                yield tag, form_name


def test_exception_text_already_formatted_by_an_earlier_handler_is_redacted__SEC_082(
    registry: None,
) -> None:
    """A handler without the filter that formats first leaves `exc_text` set on the record;
    the filter of a later handler still rewrites it."""
    key = make_key("k2")
    register_credential(key)
    early = logging.StreamHandler(io.StringIO())
    later_out = io.StringIO()
    later = logging.StreamHandler(later_out)
    later.addFilter(RedactFilter())
    record = logging.LogRecord("retrellysrag", logging.ERROR, __file__, 1, "failed", (), None)
    try:
        raise ValueError(f"bad {key}")
    except ValueError:
        record.exc_info = sys.exc_info()
    early.handle(record)  # sets record.exc_text, unredacted
    assert key in (record.exc_text or "")
    later.handle(record)
    assert "ValueError" in later_out.getvalue()
    assert key not in later_out.getvalue()


def test_stack_info_is_redacted__SEC_082(registry: None, logging_state: None) -> None:
    key = make_key("k3")
    register_credential(key)
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.addFilter(RedactFilter())
    record = logging.LogRecord("retrellysrag", logging.WARNING, __file__, 1, "here", (), None)
    record.stack_info = f"Stack (most recent call last):\n  frame holding {key}"
    handler.handle(record)
    assert "frame holding" in out.getvalue()
    assert key not in out.getvalue()


def test_record_whose_arguments_do_not_fit_is_redacted_not_raised__SEC_082(
    registry: None, logging_state: None
) -> None:
    """A record whose `msg % args` raises: the filter neither raises into the caller nor lets
    the arguments through unredacted (logging's own error report prints them)."""
    key = make_key("k4")
    register_credential(key)
    with _root_handlers_set_aside():
        root, out = _capture_after_install()
        logging.getLogger("retrellysrag.storage.jobs").warning("two %s %s", key)  # one argument
    text = out.getvalue()
    assert "two" in text
    assert key not in text


def test_record_with_no_handler_reaches_last_resort_redacted__SEC_082(
    registry: None, logging_state: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """A record that finds no handler goes to `logging.lastResort`, which writes to standard
    error: it is a handler too, and carries the filter after an install on the root."""
    key = make_key("k5")
    register_credential(key)
    install_redaction(logging.getLogger())
    lonely = logging.getLogger("retrellysrag.redact-test-no-handler")
    lonely.propagate = False
    try:
        lonely.warning("lonely %s", key)
    finally:
        lonely.propagate = True
    err = capsys.readouterr().err
    assert "lonely" in err
    assert key not in err


def test_redact_masks_each_registered_form_and_rule_matches__SEC_082(registry: None) -> None:
    """`redact` on plain text: each form of a registered key, the `user:key` base64 under any
    user name (three alignments), `quote_plus`, and a bundled rule match."""
    key = make_key("k6")
    register_credential(key)
    for user in ("u", "us", "usr", "service-account"):
        encoded = base64.b64encode(f"{user}:{key}".encode()).decode("ascii")
        assert encoded not in redact(f"Basic {encoded}"), user
    for name, form in forms_of(key).items():
        assert form not in redact(f"see {form} here"), name
    plus = urllib.parse.quote_plus(key)
    assert plus not in redact(f"q={plus}")
    spaced = gen(10, ALNUM, "k6-space") + " " + gen(10, ALNUM, "k6-space-b")
    register_credential(spaced)
    form_encoded = urllib.parse.quote_plus(spaced, safe="")  # `+` for the space
    assert form_encoded != urllib.parse.quote(spaced, safe="")  # only `quote_plus` makes it
    assert mask_text(f"q={form_encoded}") == f"q={form_encoded}"  # the rules alone miss it
    assert form_encoded not in redact(f"q={form_encoded}&n=1")
    other = make_key("k6-other")
    register_credential(other)
    both = base64.b64encode(f"{key}:{other}".encode()).decode("ascii")  # one run, two matches
    masked = redact(f"<{both}>")
    assert masked == "<" + "*" * len(both) + ">"
    gh = "ghp_" + gen(36, ALNUM, "redact-plain")
    assert gh not in redact(f"x {gh} y")
    assert redact("nothing to hide here") == "nothing to hide here"
    register_credential("")  # an empty value registers nothing
    assert redact("nothing to hide here") == "nothing to hide here"


def test_url_in_a_log_message_passes_through_redact_url__SEC_083(registry: None) -> None:
    """SEC-083's "log": a URL inside a logged message is redacted by `redact`."""
    sig = gen(24, ALNUM, "sig")
    text = redact(f"fetched https://example.invalid/a/b?page=2&sig={sig} in 3 ms")
    assert sig not in text
    assert "https://example.invalid/a/b?page=2&sig=" in text


def test_cli_debug_handler_redacts_without_entry__SEC_082(
    registry: None, logging_state: None
) -> None:
    """`--debug`'s handler carries the filter itself, so `main` called without `entry` (as
    tests and embedders do) still redacts."""
    key = make_key("k7")
    register_credential(key)
    out = io.StringIO()
    with cli_main._debug_logging(out, True):
        logging.getLogger("retrellysrag.engine").debug("debug %s", key)
    assert "debug" in out.getvalue()
    assert key not in out.getvalue()


def test_every_entry_point_installs_the_filter__SEC_082(
    logging_state: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The logging set-up of `retrellys` (`cli/main.py`), the worker's `main` and the MCP
    server's start each leaves a `RedactFilter` on every handler of the root and `retrellysrag`
    loggers, now and for a handler added later; and each entry point calls its set-up."""
    root = logging.getLogger()
    pkg = logging.getLogger("retrellysrag")
    setups = {
        "cli": cli_main.setup_logging,
        "worker": worker.setup_logging,
        "mcp": mcp_server.setup_logging,
    }
    for name, setup in setups.items():
        _strip_redaction()  # each set-up is checked from nothing, not on an earlier one's work
        setup()
        later = logging.StreamHandler(io.StringIO())
        pkg.addHandler(later)
        for lg in (root, pkg):
            assert lg.handlers, f"{name}: {lg.name} has no handler to check"
            for h in lg.handlers:
                assert len(_redact_filters(h)) == 1, f"{name}: {lg.name} {h!r}"
        assert logging.lastResort is not None
        assert len(_redact_filters(logging.lastResort)) == 1, name
        assert _factory_wrappers() == 1, name  # every record is redacted as it is made
        setup()  # a second set-up changes nothing
        assert _factory_wrappers() == 1, name
        for lg in (root, pkg):
            for h in lg.handlers:
                assert len(_redact_filters(h)) == 1, f"{name} again: {lg.name} {h!r}"
        pkg.removeHandler(later)

    class Called(Exception):
        pass

    class Skipped(Exception):
        """The step after the set-up ran: the set-up was not called first."""

    def stop() -> None:
        raise Called

    def next_step(*args: object, **kwargs: object) -> None:
        raise Skipped

    for module in (cli_main, worker, mcp_server):
        monkeypatch.setattr(module, "setup_logging", stop)
    monkeypatch.setattr(mcp_server, "raise_open_file_limit", lambda: None)
    monkeypatch.setattr(cli_main, "raise_open_file_limit", next_step)
    monkeypatch.setattr(cli_main, "main", next_step)
    monkeypatch.setattr(worker, "raise_open_file_limit", next_step)
    monkeypatch.setattr(mcp_server, "Engine", next_step)
    data_home = tmp_path / "home"
    with pytest.raises(Called):
        cli_main.entry()
    with pytest.raises(Called):
        worker.main(["--data-home", str(data_home)])
    with pytest.raises(Called):
        mcp_server.main(["--data-home", str(data_home)], env={})


def test_redact_url_masks_named_parameters_and_userinfo__SEC_083() -> None:
    """Each named parameter, `X-Amz-` parameters, and user-info are masked; other parameters,
    the path, the fragment and the order stay as written."""
    named = (
        "token",
        "key",
        "api_key",
        "apikey",
        "secret",
        "sig",
        "signature",
        "password",
        "auth",
        "access_token",
    )
    for name in named:
        value = gen(16, ALNUM, name)
        url = f"https://example.invalid/p/a%20th?page=2&{name}={value}&lang=en#part"
        got = redact_url(url)
        assert value not in got, name
        assert got.startswith("https://example.invalid/p/a%20th?page=2&"), got
        assert got.endswith("&lang=en#part"), got
        assert f"{name}=" in got

    amz = gen(32, ALNUM, "amz")
    cred = gen(20, ALNUM, "amzcred")
    url = f"https://bucket.example.invalid/o?X-Amz-Signature={amz}&X-Amz-Credential={cred}&v=1"
    got = redact_url(url)
    assert amz not in got and cred not in got
    assert got.endswith("&v=1")

    upper = gen(16, ALNUM, "upper")
    assert upper not in redact_url(f"https://example.invalid/?Signature={upper}")
    encoded_name = gen(16, ALNUM, "encname")
    assert encoded_name not in redact_url(f"https://example.invalid/?api%5Fkey={encoded_name}")

    pw = gen(12, ALNUM, "pw")
    got = redact_url(f"https://someone:{pw}@example.invalid:8443/repo.git?ref=main")
    assert pw not in got and "someone" not in got
    assert got.endswith("@example.invalid:8443/repo.git?ref=main")
    assert got.startswith("https://")
    only_user = gen(20, ALNUM, "onlyuser")
    assert only_user not in redact_url(f"https://{only_user}@example.invalid/x")

    plain = "https://example.invalid/docs/page?page=2&lang=en#intro"
    assert redact_url(plain) == plain
    at_in_path = "https://example.invalid/members/@someone?x=1"
    assert redact_url(at_in_path) == at_in_path
    assert redact_url("not a url") == "not a url"


def test_handler_a_library_puts_on_its_own_logger_never_writes_a_key__SEC_082(
    registry: None, logging_state: None
) -> None:
    """After each entry point's set-up, a handler that is not on the root or the package logger
    writes no form of a registered key: one added to a third-party logger that does not
    propagate, and the `StreamHandler` that importing `huggingface_hub` puts on its own logger
    (an import only: no network, no download). Message, `%s` argument and exception text."""
    import huggingface_hub.utils.logging  # noqa: F401  adds the library's handler on import

    key = make_key("k8")
    forms = forms_of(key)
    register_credential(key)
    hub = logging.getLogger("huggingface_hub")
    hub_handlers = [h for h in hub.handlers if type(h) is logging.StreamHandler]
    assert hub_handlers, "importing huggingface_hub added no handler to its logger"
    lone = logging.getLogger("redact-test-library")
    lone_out = io.StringIO()
    lone_handler = logging.StreamHandler(lone_out)  # never passes the root's `addHandler`
    lone_handler.terminator = SEP
    lone.addHandler(lone_handler)
    lone.propagate = False
    lone.setLevel(logging.DEBUG)
    setups = {
        "cli": cli_main.setup_logging,
        "worker": worker.setup_logging,
        "mcp": mcp_server.setup_logging,
    }
    hub_out = io.StringIO()
    previous_streams = [h.setStream(hub_out) for h in hub_handlers]
    try:
        for name, setup in setups.items():
            _strip_redaction()
            setup()
            for who in (lone, logging.getLogger("huggingface_hub.file_download")):
                for form_name, form in forms.items():
                    tag = f"{name}/{who.name}/{form_name}"
                    who.warning(f"in message {form} [{tag}/message]")
                    who.warning("as argument %s [%s]", form, f"{tag}/argument")
                    try:
                        raise RuntimeError(f"download refused {form}")
                    except RuntimeError:
                        who.error("in exception [%s]", f"{tag}/exception", exc_info=True)
    finally:
        for h, stream in zip(hub_handlers, previous_streams, strict=True):
            h.setStream(stream)
        lone.removeHandler(lone_handler)
        lone.propagate = True
        lone.setLevel(logging.NOTSET)
    for out, who_name in ((lone_out, lone.name), (hub_out, "huggingface_hub.file_download")):
        text = out.getvalue()
        for name in setups:
            for form_name in forms:
                for kind in ("message", "argument", "exception"):
                    tag = f"{name}/{who_name}/{form_name}/{kind}"
                    assert f"[{tag}" in text, f"record {tag} was not written"
        assert "RuntimeError: download refused" in text
        leaks = sorted({f"{tag}: {form_name}" for tag, form_name in _leaks(text, forms)})
        assert leaks == [], leaks


def test_handler_that_renders_exc_info_itself_writes_no_key__SEC_082(
    registry: None, logging_state: None
) -> None:
    """A library handler that formats `record.exc_info` itself, not `exc_text`, on a logger
    that does not propagate: after the install it writes the exception's text redacted."""
    import traceback

    key = make_key("k10")
    register_credential(key)
    out = io.StringIO()

    class OwnTraceback(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            out.write(record.getMessage() + "\n")
            if record.exc_info:
                out.write("".join(traceback.format_exception(*record.exc_info)))
            elif record.exc_text:
                out.write(record.exc_text)

    lg = logging.getLogger("redact-test-own-traceback")
    handler = OwnTraceback()
    lg.addHandler(handler)
    lg.propagate = False
    install_redaction(logging.getLogger())
    try:
        try:
            raise RuntimeError(f"refused {key}")
        except RuntimeError:
            lg.error("call failed", exc_info=True)
    finally:
        lg.removeHandler(handler)
        lg.propagate = True
    assert "call failed" in out.getvalue() and "RuntimeError: refused" in out.getvalue()
    assert key not in out.getvalue()


class _Unprintable:
    """An object whose `repr` and `str` raise, as a half-built object in an error path can."""

    def __init__(self, secret: str) -> None:
        self.secret = secret

    def __repr__(self) -> str:
        raise RuntimeError(f"repr failed near {self.secret}")

    __str__ = __repr__


def test_log_argument_that_cannot_be_printed_does_not_raise_into_the_caller__SEC_082(
    registry: None, logging_state: None
) -> None:
    """A `%r` argument whose `repr` raises, and a message object whose `str` raises: the log call
    returns, as it does without redaction, a record is written, and no key is in it. Both with
    the filter on a handler alone and with the installed record factory."""
    key = make_key("k9")
    register_credential(key)
    lg = logging.getLogger("retrellysrag.redact-test-unprintable")
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.terminator = SEP
    handler.addFilter(RedactFilter())
    lg.addHandler(handler)
    lg.propagate = False
    try:
        for stage in ("filter", "factory"):
            if stage == "factory":
                install_redaction(logging.getLogger())
            lg.warning(f"job for {key} failed %r [{stage}/argument]", _Unprintable(key))
            lg.warning(_Unprintable(key))
    finally:
        lg.removeHandler(handler)
        lg.propagate = True
    records = [r for r in out.getvalue().split(SEP) if r]
    assert len(records) == 4, records
    assert "[filter/argument]" in records[0] and "[factory/argument]" in records[2]
    assert all("RuntimeError" in r for r in records), records
    assert key not in out.getvalue()


def test_handler_error_still_goes_to_handle_error__SEC_082(
    registry: None, logging_state: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Logging's own error path holds with redaction installed: a handler whose stream fails
    reports through `handleError`, and the log call returns."""

    class FailingStream(io.StringIO):
        def write(self, s: str) -> int:
            raise OSError("stream closed")

    install_redaction(logging.getLogger())
    handler = logging.StreamHandler(FailingStream())
    handler.addFilter(RedactFilter())
    handled: list[logging.LogRecord] = []
    monkeypatch.setattr(handler, "handleError", handled.append)
    lg = logging.getLogger("retrellysrag.redact-test-failing")
    lg.addHandler(handler)
    lg.propagate = False
    try:
        lg.warning("value %s", 3)
    finally:
        lg.removeHandler(handler)
        lg.propagate = True
    assert [r.getMessage() for r in handled] == ["value 3"]


def test_redact_url_masks_userinfo_whose_password_holds_a_delimiter__SEC_083(
    registry: None,
) -> None:
    """A password written with a raw `/`, `?` or `#`: the user and every part of the password
    are masked, by `redact_url` and inside a logged line; URLs with no user-info keep their
    `@` in the path and their port."""
    left, right = gen(6, ALNUM, "pw-left"), gen(6, ALNUM, "pw-right")
    for delimiter in "/?#":
        url = f"https://deploy:{left}{delimiter}{right}@example.invalid/repo.git?ref=main"
        for got in (redact_url(url), redact(f"clone of {url} failed")):
            for part in ("deploy", left, right):
                assert part not in got, (delimiter, got)
            assert "example.invalid/repo.git?ref=main" in got, (delimiter, got)
    for unchanged in (
        "https://example.invalid/members/@someone",
        "https://example.invalid:8443/a",
        "https://example.invalid:8443/a?x=1#top",
        "https://[::1]:8443/a",
    ):
        assert redact_url(unchanged) == unchanged


def test_redact_url_keeps_host_and_port_when_an_at_follows_a_port__SEC_083(
    registry: None,
) -> None:
    """FB-U7-R1: a URL with no user-info and an explicit port (1 to 5 digits after `host:`),
    whose path, query or fragment holds an `@`, is unchanged, by `redact_url` and inside a
    logged line; IPv6 hosts too. A password of six digits before a raw `/` is not a port and
    stays masked."""
    for unchanged in (
        "http://localhost:4873/@scope/pkg",
        "http://localhost:8000/search?q=a@example.com",
        "https://h.example.org:8443/members/@x",
        "https://h.example.org:8443/a#to=me@example.org",
        "http://127.0.0.1:8080/?who=a@example.net",
        "http://localhost:4873",
        "http://[::1]:4873/@scope/pkg",
        "https://[2001:db8::1]:8443/a?q=a@example.com",
        "http://[::1]/@scope/pkg",
    ):
        assert redact_url(unchanged) == unchanged
        assert redact(f"GET {unchanged} took 3 ms") == f"GET {unchanged} took 3 ms"
    # A port followed by `?` or `#` right away; `redact_url` only, since a bundled rule of
    # `mask_text` (SEC-080) masks `:8080?who=a@` on its own
    for unchanged in ("http://127.0.0.1:8080?who=a@example.net", "http://h:8080#to=a@example.net"):
        assert redact_url(unchanged) == unchanged
    digits, right = gen(6, DIGITS, "pw-digits"), gen(6, ALNUM, "pw-digits-right")
    url = f"https://deploy:{digits}/{right}@example.net/repo.git"
    for got in (redact_url(url), redact(f"clone of {url} failed")):
        assert "https://***@example.net/repo.git" in got, got
        for part in ("deploy", digits, right):
            assert part not in got, got


def test_redact_url_masks_a_password_holding_an_at_and_a_delimiter__SEC_083(
    registry: None,
) -> None:
    """FB-U7-R2: a password with a raw `@` before a raw `/`, `?` or `#` (and the mixed forms)
    is masked whole and the host after it is kept, by `redact_url` and inside a logged line.
    Valid user-info (user and password, user alone, empty password; IPv6 hosts) is masked
    whole; a later `@` in a path segment after the first one does not take the host away."""
    a, b, c, d, e = (gen(6, ALNUM, f"r2-{n}") for n in "abcde")
    passwords = {
        "@ then /": f"{a}@{b}/{c}",
        "@ then ?": f"{a}@{b}?{c}",
        "@ then #": f"{a}@{b}#{c}",
        "/ then @": f"{a}/{b}@{c}",
        "/ then @ then /": f"{a}/{b}@{c}/{d}",
        "@ then / twice": f"{a}@{b}/{c}@{d}/{e}",
        "plain": f"{a}{b}",
        "empty": "",
    }
    for name, pw in passwords.items():
        url = f"https://deploy:{pw}@example.net/repo.git?ref=main"
        want = "https://***@example.net/repo.git?ref=main"
        assert redact_url(url) == want, (name, redact_url(url))
        assert redact(f"clone of {url} failed") == f"clone of {want} failed", name
    token = gen(20, ALNUM, "r2-token")
    assert redact_url(f"https://{token}@example.net/r") == "https://***@example.net/r"
    for pw in (f"{a}{b}", f"{a}/{b}"):
        got = redact_url(f"https://deploy:{pw}@[::1]:8443/a?x=1")
        assert got == "https://***@[::1]:8443/a?x=1", got
    for tail in ("/x?mail=me@example.org", ":8443/members/@x", "/a/b@c"):
        url = f"https://deploy:{a}@h.example.org{tail}"
        assert redact_url(url) == f"https://***@h.example.org{tail}", tail
    two = f"fetch http://localhost:4873/@scope/pkg then https://deploy:{a}@{b}/{c}@example.net/r"
    assert redact(two) == ("fetch http://localhost:4873/@scope/pkg then https://***@example.net/r")


def test_redact_url_step_1_ends_the_userinfo_at_the_last_at_of_the_authority__SEC_083(
    registry: None,
) -> None:
    """FB-U7b-R1: a password holding a raw `@` and no raw delimiter has two `@` in the parsed
    authority; the user-info ends at the last one, so no part of the password is shown."""
    a, b, c = (gen(6, ALNUM, f"r1-{n}") for n in "abc")
    for pw in (f"{a}@{b}", f"{a}@{b}@{c}"):
        url = f"https://deploy:{pw}@example.net/r"
        for got in (redact_url(url), redact(f"GET {url} took 3 ms")):
            assert "https://***@example.net/r" in got, got
            for part in ("deploy", a, b, c):
                assert part not in got, got


def test_redact_url_step_2_takes_the_first_later_segment_holding_an_at__SEC_083(
    registry: None,
) -> None:
    """FB-U7b-R2: a password with a raw `/` ends at the `@` of the first later segment that
    holds one, not at the last `@` of the URL: the host is kept when a query holds an `@`."""
    a, b = gen(6, ALNUM, "r2a-a"), gen(6, ALNUM, "r2a-b")
    url = f"https://deploy:{a}/{b}@h.example.org/x?mail=me@example.org"
    want = "https://***@h.example.org/x?mail=me@example.org"
    assert redact_url(url) == want
    assert redact(f"GET {url} took 3 ms") == f"GET {want} took 3 ms"


def test_redact_url_masks_fragment_goog_and_oauth_parameters__SEC_083() -> None:
    """The widened list: a named parameter in the fragment as in the query (an OAuth implicit
    redirect), parameters starting `X-Goog-` (Google Cloud Storage signed URLs), and
    `client_secret` and `refresh_token`, each name in any case; the other parameters, their
    order and a fragment that is not parameters stay as written."""
    tok = gen(24, ALNUM, "frag-token")
    url = f"https://app.example.invalid/cb#access_token={tok}&token_type=bearer&state=s1"
    assert redact_url(url) == (
        "https://app.example.invalid/cb#access_token=***&token_type=bearer&state=s1"
    )
    both = redact_url(f"https://example.invalid/?key={tok}&a=1#a=2&Token={tok}")
    assert both == "https://example.invalid/?key=***&a=1#a=2&Token=***"

    sig, cred = gen(32, ALNUM, "goog-sig"), gen(20, ALNUM, "goog-cred")
    goog = (
        f"https://storage.example.invalid/b/o?X-Goog-Algorithm=GOOG4-RSA-SHA256"
        f"&X-Goog-Credential={cred}&x-goog-signature={sig}&v=1"
    )
    got = redact_url(goog)
    assert sig not in got and cred not in got and "GOOG4-RSA-SHA256" not in got
    assert got.startswith("https://storage.example.invalid/b/o?X-Goog-Algorithm=***&")
    assert got.endswith("&v=1")

    for name in ("client_secret", "refresh_token", "CLIENT_SECRET", "Refresh_Token"):
        value = gen(16, ALNUM, f"oauth-{name}")
        got = redact_url(f"https://auth.example.invalid/token?grant=x&{name}={value}&n=2")
        assert got == f"https://auth.example.invalid/token?grant=x&{name}=***&n=2", name
        frag = redact_url(f"https://auth.example.invalid/cb#{name}={value}")
        assert frag == f"https://auth.example.invalid/cb#{name}=***", name

    for unchanged in (
        "https://example.invalid/docs#intro",
        "https://example.invalid/app#/route?tab=2&page=3",
        "https://example.invalid/?a=1#b=2&c=3",
    ):
        assert redact_url(unchanged) == unchanged
