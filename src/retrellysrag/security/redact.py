"""Redaction of credentials, rule matches and URLs in what the plugin writes out (spec 15
section 5.3: SEC-082, SEC-083).

* `register_credential(value)` records a credential the process has loaded. `redact` replaces
  it in its plain form, URL-encoded (`quote` and `quote_plus`), and inside any standard base64
  text that encodes it after any prefix (so `base64(user:key)` for every user name, the HTTP
  Basic form): the whole base64 run that holds it is masked. A value is never stored in any
  other form than these patterns, held in memory only.
* `redact(message)` applies the registered credentials, then `redact_url` to each URL in the
  text (SEC-083's "log"), then `mask_text` (the bundled rules, SEC-080).
* A record is rewritten in one way, by the record factory and by `RedactFilter`: the message
  with its arguments (`msg % args`, so `%s` and `%r` arguments and a `repr` of a mapping are
  covered; `args` is then cleared), the exception text (`exc_text`, formatted when no handler
  did it before; `exc_info` is then cleared, so no handler renders the exception itself) and
  `stack_info`. A record whose message cannot be built (arguments that do not fit, a `repr`
  or `str` that raises) is not raised into the caller: its template and arguments are used
  as text, or, when even that raises, its template and the error's class, never the argument.
* `install_redaction(logger)` wraps the process's log record factory once, so every record is
  redacted as it is made, whichever logger makes it and whichever handler writes it (a
  handler a library adds to its own logger among them). As a second guard it puts one
  `RedactFilter` on every handler of `logger` now and on every handler added to it later (its
  `addHandler` is wrapped), and on `logging.lastResort`, the handler a record reaches when it
  finds no other.

Known limit: a record built without the factory (`logging.LogRecord(...)` called directly,
`logging.makeLogRecord`) is redacted only by the filters, so only on the handlers they are on.
`extra` fields are not redacted; no formatter in the package prints one.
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
        "client_secret",
        "refresh_token",
    }
)
_PREFIXES = ("x-amz-", "x-goog-")  # signed-URL parameters (S3, Google Cloud Storage)
_MASK = "***"
_AUTHORITY = re.compile(r"\A([A-Za-z][A-Za-z0-9+.\-]*:)?//([^/?#]*)")
# `user:` right after `//`: the start of user-info whose password may hold a raw `/`, `?` or `#`
_LOOSE_USER = re.compile(r"\A([A-Za-z][A-Za-z0-9+.\-]*:)?//([^/?#@:\[\]]*):")
_PORT = re.compile(r"[0-9]{1,5}")
_DELIMITER = re.compile(r"[/?#]")
_URL_IN_TEXT = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://[^\s\"'<>]+")


def _named(raw_name: str) -> bool:
    name = urllib.parse.unquote_plus(raw_name).lower()  # names compared case-insensitively
    return name in _NAMED_PARAMS or name.startswith(_PREFIXES)


def _mask_params(params: str) -> str:
    """`params` (`a=1&b=2`) with the value of each named parameter masked, the rest as is."""
    pieces = []
    for piece in params.split("&"):
        name, eq, value = piece.partition("=")
        if eq and value and _named(name):
            piece = name + eq + _MASK
        pieces.append(piece)
    return "&".join(pieces)


def _segment_end(url: str, pos: int) -> int:
    """The index of the first `/`, `?` or `#` at or after `pos`, or the length of `url`."""
    found = _DELIMITER.search(url, pos)
    return found.start() if found is not None else len(url)


def _userinfo_span(url: str) -> tuple[int, int] | None:
    """`(start, at)`: the user-info of `url` is `url[start:at]` and `url[at]` is the `@` that
    ends it; None when `url` has none. Segments are the runs between `/`, `?` and `#`.

    1. The authority as parsed (`//` to the first `/`, `?` or `#`) holds an `@`: the `@` is
       the last one in it.
    2. It holds none, `user:` follows `//`, and the text after `user:` up to the first `/`, `?`
       or `#` is not 1 to 5 digits (a port): a password with a raw `/`, `?` or `#`. The `@` is
       the last one in the first later segment that holds one. With a port there is no
       user-info, whatever `@` comes later.
    3. Then, while the segment after the one holding the `@` holds an `@` too, the `@` moves
       to the last one in it: a password with a raw `@` before a raw delimiter.

    Over-masked, the safe side: valid user-info followed by an `@` in the first path segment or
    in a query or fragment right after the host (`u:p@h/@x`, `u:p@h?m=a@b`) loses the host.
    Still shown: a password with a raw `@` followed by two raw delimiters before the `@` that
    ends it, a password that is 1 to 5 digits before a raw delimiter, and a user name alone
    with a raw delimiter (no `:`)."""
    parsed = _AUTHORITY.match(url)
    if parsed is None:
        return None
    start = parsed.start(2)
    if "@" in parsed.group(2):
        at = url.rindex("@", start, parsed.end(2))
    else:
        loose = _LOOSE_USER.match(url)
        if loose is None or _PORT.fullmatch(url, loose.end(), parsed.end(2)):
            return None
        first = url.find("@", parsed.end(2))
        if first < 0:
            return None
        at = url.rindex("@", first, _segment_end(url, first))
    end = _segment_end(url, at)
    while end < len(url):
        following = _segment_end(url, end + 1)
        later = url.rfind("@", end + 1, following)
        if later < 0:
            break
        at, end = later, following
    return start, at


def redact_url(url: str) -> str:
    """`url` with any user-info and the value of each credential-bearing parameter, in the
    query or in the fragment (an OAuth redirect's `#access_token=`), masked (SEC-083).
    Everything else, the order and the encoding, is kept as written. User-info whose password
    holds a raw `/`, `?`, `#` or `@` is found as `_userinfo_span` says."""
    span = _userinfo_span(url)
    if span is not None:
        url = url[: span[0]] + _MASK + url[span[1] :]
    head, hash_sep, fragment = url.partition("#")
    base, query_sep, query = head.partition("?")
    return base + query_sep + _mask_params(query) + hash_sep + _mask_params(fragment)


# --- SEC-082 ---------------------------------------------------------------------------------


def redact(message: str) -> str:
    """`message` with every registered credential, every URL's credentials and every bundled
    rule match masked (SEC-082, SEC-083)."""
    text = _REGISTRY.apply(message)
    text = _URL_IN_TEXT.sub(lambda m: redact_url(m.group()), text)
    return mask_text(text)


_EXC_FORMATTER = logging.Formatter()


def _message_text(record: logging.LogRecord) -> str:
    """The record's message with its arguments, never raising: logging would otherwise print
    unfit arguments raw from `handleError`, and a `repr` that raises would leave the log call."""
    try:
        return record.getMessage()
    except Exception:  # arguments that do not fit the template
        pass
    try:
        return f"{record.msg!s} {record.args!r}"
    except Exception as err:  # a `str` or `repr` that raises: never print the argument
        template = record.msg if isinstance(record.msg, str) else type(record.msg).__name__
        return f"{template} [message not printable: {type(err).__name__}]"


def _scrub(record: logging.LogRecord) -> None:
    """Rewrite `record`'s message, arguments, exception text and stack text through `redact`."""
    record.msg = redact(_message_text(record))
    record.args = None
    if record.exc_info and not record.exc_text:
        record.exc_text = _EXC_FORMATTER.formatException(record.exc_info)
    if record.exc_text:
        record.exc_text = redact(record.exc_text)
    record.exc_info = None  # the standard `Formatter` prints `exc_text`
    if record.stack_info:
        record.stack_info = redact(record.stack_info)


class RedactFilter(logging.Filter):
    """Rewrites a record's message, arguments, exception text and stack text through `redact`
    before its handler formats it. It never drops a record."""

    def filter(self, record: logging.LogRecord) -> bool:
        _scrub(record)
        return True


_FILTER = RedactFilter()
_WRAPPED = "_retrellysrag_redaction"


def _install_factory() -> None:
    """Wrap the current log record factory once, so each record is redacted as it is made. The
    wrapper keeps the factory it wraps as `__wrapped__`."""
    previous = logging.getLogRecordFactory()
    if getattr(previous, _WRAPPED, False):
        return

    def factory(*args: object, **kwargs: object) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        _scrub(record)
        return record

    setattr(factory, _WRAPPED, True)
    factory.__wrapped__ = previous  # type: ignore[attr-defined]
    logging.setLogRecordFactory(factory)


def _guard(handler: logging.Handler) -> None:
    if not any(isinstance(f, RedactFilter) for f in handler.filters):
        handler.addFilter(_FILTER)


def install_redaction(logger: logging.Logger) -> None:
    """Every record redacted as it is made (the record factory), and a `RedactFilter` on every
    handler of `logger`, now and later, and on `logging.lastResort` (SEC-082). Calling it
    again changes nothing."""
    _install_factory()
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
