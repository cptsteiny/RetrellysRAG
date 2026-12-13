"""Redaction of credentials, rule matches and URLs in what the plugin writes out (spec 15
section 5.3: SEC-082, SEC-083).

* `register_credential(value)` records a credential the process has loaded. `redact` replaces
  it in its plain form, URL-encoded (`quote` and `quote_plus`), and inside any standard base64
  text that encodes it after any prefix (so `base64(user:key)` for every user name, the HTTP
  Basic form): the whole base64 run that holds it is masked. A value is never stored in any
  other form than these patterns, held in memory only.
* `redact(message)` applies the registered credentials, then `redact_url` to each URL in the
  text (SEC-083's "log"), then `mask_text` (the bundled rules, SEC-080).
* `RedactFilter` rewrites a log record before a handler formats it: the message with its
  arguments (`msg % args`, so `%s` and `%r` arguments and a `repr` of a mapping are covered),
  the exception text (`exc_text`, formatted here when no handler did it before) and
  `stack_info`. A record whose arguments do not fit its message is not raised into the
  caller; its message and arguments are redacted as text.
* `install_redaction(logger)` puts one `RedactFilter` on every handler of `logger` now and on
  every handler added to it later (its `addHandler` is wrapped), and on `logging.lastResort`,
  the handler a record reaches when it finds no other. A filter on handlers, not on a logger,
  sees records of child and third-party loggers that propagate to them.

Known limit: a handler a library adds to its own logger (not the root or a logger passed to
`install_redaction`) carries no filter.
"""

from __future__ import annotations

import base64
import logging
import re
import threading
import urllib.parse

from retrellysrag.security.secrets import mask_text

__all__ = ["RedactFilter", "install_redaction", "redact", "redact_url", "register_credential"]

_MIN_B64_CORE = 8  # base64 characters a credential must fill on its own to be matched there [CAL]
_B64_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/")


def _b64_cores(value: bytes) -> list[str]:
    """For each of the three alignments of `value` after a prefix, the base64 characters that
    depend on `value`'s bytes alone: any base64 text encoding `prefix + value` holds one."""
    cores = []
    for offset in range(3):
        encoded = base64.b64encode(b"\0" * offset + value).decode("ascii")
        start = -(-8 * offset // 6)  # first character whose six bits all come from `value`
        end = 8 * (offset + len(value)) // 6
        core = encoded[start:end]
        if len(core) >= _MIN_B64_CORE:
            cores.append(core)
    return cores


class _Registry:
    """The credentials this process has loaded, as patterns. Thread-safe."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._exact: set[str] = set()
        self._cores: set[str] = set()
        self._exact_re: re.Pattern[str] | None = None
        self._core_re: re.Pattern[str] | None = None

    @staticmethod
    def _alternation(items: set[str]) -> re.Pattern[str] | None:
        if not items:
            return None
        ordered = sorted(items, key=lambda s: (-len(s), s))  # longest first
        return re.compile("|".join(re.escape(s) for s in ordered))

    def add(self, value: str) -> None:
        if not value:
            return
        forms = {
            value,
            urllib.parse.quote(value, safe=""),
            urllib.parse.quote_plus(value, safe=""),
        }
        cores = set(_b64_cores(value.encode("utf-8")))
        with self._lock:
            self._exact |= forms
            self._cores |= cores
            self._exact_re = self._alternation(self._exact)
            self._core_re = self._alternation(self._cores)

    def apply(self, text: str) -> str:
        exact_re, core_re = self._exact_re, self._core_re
        if exact_re is not None:
            text = exact_re.sub(lambda m: "*" * len(m.group()), text)
        if core_re is not None:
            text = _mask_b64_runs(text, core_re)
        return text


def _mask_b64_runs(text: str, core_re: re.Pattern[str]) -> str:
    """Mask the whole run of base64 characters (and its `=` padding) around each match."""
    spans: list[tuple[int, int]] = []
    for match in core_re.finditer(text):
        start, end = match.start(), match.end()
        while start > 0 and text[start - 1] in _B64_CHARS:
            start -= 1
        while end < len(text) and text[end] in _B64_CHARS:
            end += 1
        while end < len(text) and text[end] == "=":
            end += 1
        spans.append((start, end))
    if not spans:
        return text
    out: list[str] = []
    last = 0
    for start, end in spans:
        start = max(start, last)
        out.append(text[last:start])
        out.append("*" * (end - start))
        last = max(last, end)
    out.append(text[last:])
    return "".join(out)


_REGISTRY = _Registry()


def register_credential(value: str) -> None:
    """Record a credential this process has loaded, so `redact` hides it (SEC-082)."""
    _REGISTRY.add(value)


# --- SEC-083 ---------------------------------------------------------------------------------

_NAMED_PARAMS = frozenset(
    {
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
    }
)
_AMZ_PREFIX = "x-amz-"
_MASK = "***"
_AUTHORITY = re.compile(r"\A([A-Za-z][A-Za-z0-9+.\-]*:)?//([^/?#]*)")
_URL_IN_TEXT = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://[^\s\"'<>]+")


def _named(raw_name: str) -> bool:
    name = urllib.parse.unquote_plus(raw_name).lower()  # names compared case-insensitively
    return name in _NAMED_PARAMS or name.startswith(_AMZ_PREFIX)


def redact_url(url: str) -> str:
    """`url` with any user-info and the value of each credential-bearing query parameter
    masked (SEC-083). Everything else, the order and the encoding, is kept as written."""
    head, hash_sep, fragment = url.partition("#")
    base, query_sep, query = head.partition("?")
    authority = _AUTHORITY.match(base)
    if authority is not None and "@" in authority.group(2):
        host = authority.group(2).rpartition("@")[2]
        base = base[: authority.start(2)] + _MASK + "@" + host + base[authority.end(2) :]
    if query:
        pieces = []
        for piece in query.split("&"):
            name, eq, value = piece.partition("=")
            if eq and value and _named(name):
                piece = name + eq + _MASK
            pieces.append(piece)
        query = "&".join(pieces)
    return base + query_sep + query + hash_sep + fragment


# --- SEC-082 ---------------------------------------------------------------------------------


def redact(message: str) -> str:
    """`message` with every registered credential, every URL's credentials and every bundled
    rule match masked (SEC-082, SEC-083)."""
    text = _REGISTRY.apply(message)
    text = _URL_IN_TEXT.sub(lambda m: redact_url(m.group()), text)
    return mask_text(text)


_EXC_FORMATTER = logging.Formatter()


class RedactFilter(logging.Filter):
    """Rewrites a record's message, arguments, exception text and stack text through `redact`
    before its handler formats it. It never drops a record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            text = record.getMessage()
        except Exception:  # arguments that do not fit: logging would print them raw
            text = f"{record.msg!s} {record.args!r}"
        record.msg = redact(text)
        record.args = None
        if record.exc_info and not record.exc_text:
            record.exc_text = _EXC_FORMATTER.formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


_FILTER = RedactFilter()
_WRAPPED = "_retrellysrag_redaction"


def _guard(handler: logging.Handler) -> None:
    if not any(isinstance(f, RedactFilter) for f in handler.filters):
        handler.addFilter(_FILTER)


def install_redaction(logger: logging.Logger) -> None:
    """A `RedactFilter` on every handler of `logger`, now and later, and on
    `logging.lastResort` (SEC-082). Calling it again changes nothing."""
    for handler in list(logger.handlers):
        _guard(handler)
    if logging.lastResort is not None:
        _guard(logging.lastResort)
    if getattr(logger.addHandler, _WRAPPED, False):
        return
    original = logger.addHandler

    def add_handler(hdlr: logging.Handler) -> None:
        _guard(hdlr)
        original(hdlr)

    setattr(add_handler, _WRAPPED, True)
    logger.addHandler = add_handler  # type: ignore[method-assign]
