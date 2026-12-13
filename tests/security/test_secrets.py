"""Secret scan and mask (M1 P2 Task 4): `security/secrets.py` and `security/secret_rules.toml`.

SEC-060 to SEC-066 (spec 15 section 5), SEC-070, SEC-080, ING-091, and spec 03 section 4's
`secret_rules_fingerprint` (SEC-064, D-114). Every secret-shaped value is built at test time
from a documented token shape (a prefix plus generated characters), never written here as one
literal string, so GitHub's push protection and the publishable scan stay quiet (Q-73).
"""

from __future__ import annotations

import ast
import base64
import dataclasses
import hashlib
import importlib.resources
import inspect
import json
import math
import re
import time
import tomllib
from collections import Counter
from pathlib import Path

import pytest

from retrellysrag.security import secrets
from retrellysrag.security.secrets import (
    SECRETS_FOUND_SENTENCE,
    AllowEntry,
    ExtraRule,
    RuleSet,
    ScanFinding,
    load_rules,
    mask,
    mask_text,
    scan,
    secret_rules_array,
)
from tests.support.regex_check import assert_no_nested_quantifier, nested_quantifier

ROOT = Path(__file__).resolve().parents[2]
SPEC_15 = ROOT / "docs/specs/15-security-and-privacy.md"

UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
LOWER = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
ALNUM = UPPER + LOWER + DIGITS
B64 = ALNUM + "+/"
HEX = "0123456789abcdef"


def gen(n: int, alphabet: str = ALNUM, seed: str = "s") -> str:
    """``n`` characters of ``alphabet``, chosen by SHA-256 of ``seed`` and a counter."""
    out: list[str] = []
    counter = 0
    while len(out) < n:
        block = hashlib.sha256(f"{seed}:{counter}".encode()).digest()
        out.extend(alphabet[b % len(alphabet)] for b in block)
        counter += 1
    return "".join(out[:n])


def shannon(token: str) -> float:
    counts = Counter(token)
    return -sum(c / len(token) * math.log2(c / len(token)) for c in counts.values())


def token_of(once: str, twice: str = "", thrice: str = "") -> str:
    """A token holding each character of ``once`` once, ``twice`` twice and ``thrice`` three
    times, interleaved so no run looks like a word: its entropy is fixed by the counts."""
    chars = list(once) + list(twice) * 2 + list(thrice) * 3
    # A fixed, seed-free shuffle: sort by a hash of position and character.
    order = sorted(
        range(len(chars)), key=lambda i: hashlib.sha256(f"{i}{chars[i]}".encode()).hexdigest()
    )
    return "".join(chars[i] for i in order)


# Characters outside the hex alphabet, so the tokens below are measured as base64.
NONHEX = "ghijkmnpqrstuvwxyzGHJKLMNPQRSTUVWXYZ"


def rules(**settings: object) -> RuleSet:
    return load_rules({f"ingest.secrets.{k.replace('__', '.')}": v for k, v in settings.items()})


DEFAULT = load_rules()


def ids(found: list[ScanFinding]) -> set[str]:
    return {f.rule_id for f in found}


def values(text: str, found: list[ScanFinding], rule_id: str) -> list[str]:
    return [text[f.start : f.end] for f in found if f.rule_id == rule_id]


def spec_rule_ids() -> list[str]:
    """The rule ids of spec 15 section 5.1's table, in order."""
    text = SPEC_15.read_text(encoding="utf-8")
    section = text.split("### 5.1 Interface and rule set", 1)[1].split("### 5.2", 1)[0]
    return re.findall(r"^\| `(secret\.[a-z_]+)` \|", section, flags=re.MULTILINE)


def private_key_block(kind: str = "RSA") -> tuple[str, str]:
    head = "-----BEGIN " + kind + " PRIVATE" + " KEY-----"
    tail = "-----END " + kind + " PRIVATE" + " KEY-----"
    body = "\n" + "\n".join(gen(64, B64, f"pk{i}") for i in range(4)) + "\n"
    return head + body + tail, body


def fixtures() -> dict[str, tuple[str, str, str]]:
    """Rule id -> (text holding one secret, the finding's exact value, a near miss)."""
    pk_text, pk_body = private_key_block()
    pub = "-----BEGIN " + "PUBLIC KEY-----\n" + gen(20, B64, "pub") + "\n-----END PUBLIC KEY-----"
    aws_id = "AKIA" + gen(16, UPPER + DIGITS, "akid")
    aws_secret = gen(40, B64, "awss")
    gh = "ghp_" + gen(36, ALNUM, "gh")
    slack = "xoxb-" + gen(12, DIGITS, "sl") + "-" + gen(24, ALNUM, "sl2")
    anthropic = "sk-ant-" + gen(32, ALNUM, "ant")
    npm = "npm_" + gen(36, ALNUM, "npm")
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
    claims = base64.urlsafe_b64encode(b'{"sub":"fixture"}').decode().rstrip("=")
    jwt = header + "." + claims + "." + gen(43, ALNUM + "-_", "sig")
    url_pw = gen(14, ALNUM, "urlpw")
    account_key = gen(86, B64, "acct") + "=="
    return {
        "secret.private_key": (pk_text, pk_body, pub),
        "secret.aws_key_id": (f"key id {aws_id} in use", aws_id, "key id AKIA" + aws_id[4:19]),
        "secret.aws_secret": (
            f"aws_secret_access_key = {aws_secret}",
            aws_secret,
            f"aws_region_name = {aws_secret}",
        ),
        "secret.vcs_token": (f"export TOKEN_A {gh} end", gh, "use ghp_" + gh[4:39] + " here"),
        "secret.service_token": (f"slack: {slack} done", slack, "xoxz-" + slack[5:]),
        "secret.model_api_key": (f"key {anthropic} end", anthropic, "key sk-" + gen(31) + " end"),
        "secret.registry_token": (f"npm {npm} end", npm, "npm npm_" + npm[4:39] + " end"),
        "secret.jwt": (f"bearer {jwt}", jwt, "bearer eyJabc.xyzdef." + gen(10)),
        "secret.url_credential": (
            f"clone https://deploy:{url_pw}@example.org/repo.git",
            url_pw,
            "clone https://deploy@example.org/repo.git",
        ),
        "secret.connection_string": (
            "DefaultEndpointsProtocol=https;AccountName=demo;AccountKey="
            + account_key
            + ";EndpointSuffix=core.windows.net",
            account_key,
            "DefaultEndpointsProtocol=https;AccountName=demo;EndpointSuffix=core.windows.net",
        ),
        "secret.assigned": (
            "password = hunter2hunter2",
            "hunter2hunter2",
            "password = hunter2",
        ),
        "secret.entropy": (
            "the token is " + token_of(NONHEX[:16], NONHEX[16:20]) + " here",
            token_of(NONHEX[:16], NONHEX[16:20]),
            token_of(NONHEX[:16], NONHEX[16:20]) + " stands alone",
        ),
    }


# --- SEC-060: one positive and one near miss per rule -----------------------------------------


def test_each_rule_matches_its_fixture_and_not_its_near_miss__SEC_060() -> None:
    table = fixtures()
    assert list(table) == spec_rule_ids(), "one fixture per rule id of spec 15 section 5.1"
    for rule_id, (text, value, near_miss) in table.items():
        found = scan(text, DEFAULT)
        assert value in values(text, found, rule_id), (rule_id, found)
        assert rule_id not in ids(scan(near_miss, DEFAULT)), (rule_id, near_miss)


def test_finding_covers_the_value_only__SEC_060() -> None:
    text = "password = hunter2hunter2"
    found = scan(text, DEFAULT)
    assert found == [ScanFinding(11, 25, "secret.assigned")]
    assert mask(text, found) == "password = " + "*" * 14
    # The private key's header and footer lines stay readable; the body is the value.
    block, body = private_key_block("OPENSSH")
    head, tail = block.split(body)
    assert "OPENSSH PRIVATE" in head and "-----END OPENSSH" in tail
    masked_body = "".join("\n" if c == "\n" else "*" for c in body)
    assert mask(block, scan(block, DEFAULT)) == head + masked_body + tail


def test_private_key_kinds_and_url_password__SEC_060() -> None:
    for kind in ("RSA", "EC", "DSA", "OPENSSH", "ENCRYPTED"):
        block, body = private_key_block(kind)
        assert values(block, scan(block, DEFAULT), "secret.private_key") == [body], kind
    pgp = "-----BEGIN PGP PRIVATE" + " KEY BLOCK-----\n" + gen(30, B64, "pgp") + "\n"
    pgp += "-----END PGP PRIVATE KEY BLOCK-----"
    assert ids(scan(pgp, DEFAULT)) >= {"secret.private_key"}
    pkcs8 = (
        "-----BEGIN PRIVATE" + " KEY-----\n" + gen(30, B64, "p8") + "\n-----END PRIVATE KEY-----"
    )
    assert ids(scan(pkcs8, DEFAULT)) >= {"secret.private_key"}
    # Only the password of a URL is the finding; the user name stays readable.
    text = "postgres://reader:" + gen(12, ALNUM, "pg") + "@db.internal:5432/app"
    assert values(text, scan(text, DEFAULT), "secret.url_credential") == [text[18:30]]


def test_each_assigned_keyword_is_a_finding__SEC_060() -> None:
    for name in ("password", "passwd", "pwd", "secret", "api_key", "apikey", "token", "auth"):
        for line in (f"{name} = s3cr3tvalue", f'"MY_{name.upper()}": "s3cr3tvalue"'):
            found = scan(line, DEFAULT)
            assert values(line, found, "secret.assigned") == ["s3cr3tvalue"], line
    assert values(
        "credential: s3cr3tvalue", scan("credential: s3cr3tvalue", DEFAULT), "secret.assigned"
    )
    assert scan("username = s3cr3tvalue", DEFAULT) == []


def spec_keywords() -> list[str]:
    """The names of spec 15 section 5.1's `secret.assigned` row, in order."""
    text = SPEC_15.read_text(encoding="utf-8")
    row = re.search(r"^\| `secret\.assigned` \|.*$", text, flags=re.MULTILINE)
    assert row is not None
    names = row.group().split("A name containing", 1)[1].split("then", 1)[0]
    return re.findall(r"`([a-z_]+)`", names)


def test_keyword_list_is_the_spec_list_and_each_keyword_counts__SEC_060__SEC_061() -> None:
    keywords = spec_keywords()
    assert len(keywords) == 9 and "credential" in keywords and "pwd" in keywords
    assert rule_file()["keywords"] == keywords
    # The line check finds one keyword per start, which needs no keyword to begin another.
    assert not [(a, b) for a in keywords for b in keywords if a != b and b.startswith(a)]
    uuid = "123e4567-e89b-42d3-a456-" + gen(12, HEX, "kwuuid")
    hexes = rules(rules__extra=[{"id": "x.hex", "regex": "[0-9a-f-]{32,64}"}])
    tok24 = token_of(NONHEX[:16], NONHEX[16:20])
    assert entropy_findings(f"the value is {tok24} here") == []
    for kw in keywords:
        # The assignment rule finds each name, and each name lifts SEC-061's exclusions.
        assert values(
            f"{kw} = s3cr3tvalue", scan(f"{kw} = s3cr3tvalue", DEFAULT), "secret.assigned"
        )
        assert values(f"{kw} = {uuid}", scan(f"{kw} = {uuid}", DEFAULT), "secret.assigned") == [
            uuid
        ], kw
        line = f"my {kw} for {uuid}"
        assert values(line, scan(line, hexes), "x.hex") == [uuid], kw
        # Each name is the entropy rule's keyword too.
        assert entropy_findings(f"the {kw} is {tok24} here") == [tok24], kw


def mixed_case(word: str) -> str:
    """``word`` with every second letter upper-cased (`pAsSwOrD`)."""
    return "".join(c.upper() if i % 2 else c for i, c in enumerate(word))


def test_keywords_count_in_any_letter_case__SEC_060__SEC_061() -> None:
    """Invariant K (U1-F15): each keyword of the rule file counts in lower, upper and mixed
    case, at each place a keyword decides a finding: the `secret.assigned` keyword, the keyword
    that lifts SEC-061's UUID exclusion, and the keyword SEC-060's entropy rule needs."""
    uuid = "123e4567-e89b-42d3-a456-" + gen(12, HEX, "kwuuid")
    hexes = rules(rules__extra=[{"id": "x.hex", "regex": "[0-9a-f-]{32,64}"}])
    tok24 = token_of(NONHEX[:16], NONHEX[16:20])
    for kw in rule_file()["keywords"]:
        for name in (kw, kw.upper(), mixed_case(kw)):
            # `secret.assigned`: the keyword and a UUID-shaped value (excluded without a keyword).
            line = f"{name} = {uuid}"
            assert values(line, scan(line, DEFAULT), "secret.assigned") == [uuid], name
            # The keyword outside the value lifts the UUID exclusion for any rule.
            line = f"my {name} for {uuid}"
            assert values(line, scan(line, hexes), "x.hex") == [uuid], name
            # The keyword is the entropy rule's keyword (no keyword: not a finding, above).
            assert entropy_findings(f"the {name} is {tok24} here") == [tok24], name
    # The three shapes of an environment file or CI setting.
    api_key = f"API_KEY = {uuid}"
    assert values(api_key, scan(api_key, DEFAULT), "secret.assigned") == [uuid]
    token_line = f"TOKEN {tok24}"
    assert entropy_findings(token_line) == [tok24]
    export = f"export API_TOKEN={tok24}"
    assert values(export, scan(export, DEFAULT), "secret.assigned") == [tok24]
    assert entropy_findings(export) == [tok24]


def test_thresholds_hold_at_their_exact_bounds__SEC_060() -> None:
    # `secret.assigned`: a value of 8 or more characters.
    assert values(
        "password = hunter22", scan("password = hunter22", DEFAULT), "secret.assigned"
    ) == ["hunter22"]
    assert scan("password = hunter2", DEFAULT) == []
    # `secret.entropy`: 20 or more characters with a keyword (inclusive).
    tok20 = token_of(NONHEX[:20])
    assert len(tok20) == 20 and shannon(tok20) >= 4.0
    assert entropy_findings(f"the token is {tok20} here") == [tok20]
    # Without a keyword: 40 or more characters (inclusive).
    tok40 = token_of(NONHEX[:31] + "abcdef012")
    assert len(tok40) == 40 and shannon(tok40) >= 4.5
    assert entropy_findings(f"plain {tok40} text") == [tok40]
    # `sk-ant-` plus 20 or more characters.
    ant20 = "sk-ant-" + gen(20, ALNUM, "ant20")
    ant19 = "sk-ant-" + gen(19, ALNUM, "ant19")
    line = f"key {ant20} end"
    assert values(line, scan(line, DEFAULT), "secret.model_api_key") == [ant20]
    assert "secret.model_api_key" not in ids(scan(f"key {ant19} end", DEFAULT))


def test_assigned_accepts_walrus_and_arrow_operators__SEC_060() -> None:
    for line in (
        'password := "hunter2hunter2"',
        "'password' => 'hunter2hunter2',",
        'password => "hunter2hunter2"',
    ):
        assert values(line, scan(line, DEFAULT), "secret.assigned") == ["hunter2hunter2"], line
    assert scan('if password == "hunter2hunter2":', DEFAULT) == []


def test_comparison_is_not_an_assignment__SEC_060() -> None:
    # A single `=` or `:` assigns, spaced or not; `==`, `===`, `!=`, `<=` and `>=` compare.
    for line in ("password=hunter2hunter2", "password:hunter2hunter2"):
        assert values(line, scan(line, DEFAULT), "secret.assigned") == ["hunter2hunter2"], line
    for line in (
        "password==hunter2hunter2",
        "password===hunter2hunter2",
        "if password==stored_password_hash:",
        "token==expected_token_value",
        "password!=hunter2hunter2",
        "password<=hunter2hunter2",
        "password>=hunter2hunter2",
    ):
        assert scan(line, DEFAULT) == [], line


@pytest.mark.parametrize(
    "rule_id, text",
    [
        pytest.param(
            "secret.vcs_token", "github_pat_" + gen(22, ALNUM + "_", "pat"), id="github_pat"
        ),
        pytest.param("secret.vcs_token", "glpat-" + gen(20, ALNUM, "glpat"), id="glpat"),
        pytest.param("secret.service_token", "sk_live_" + gen(16, ALNUM, "stripe"), id="stripe"),
        pytest.param("secret.service_token", "AIza" + gen(35, ALNUM, "gapi"), id="google"),
        pytest.param(
            "secret.service_token",
            "https://hooks.slack.com/services/T0" + gen(30, ALNUM, "hook"),
            id="slack_webhook",
        ),
        pytest.param("secret.model_api_key", "sk-proj-" + gen(32, ALNUM, "proj"), id="sk_proj"),
        pytest.param("secret.model_api_key", "sk-" + gen(32, ALNUM, "oai"), id="sk"),
        pytest.param("secret.model_api_key", "hf_" + gen(30, UPPER + LOWER, "hf"), id="hf"),
        pytest.param(
            "secret.registry_token", "pypi-" + "AgEIcHlwaS5vcmc" + gen(60, ALNUM, "pypi"), id="pypi"
        ),
        pytest.param("secret.aws_key_id", "ASIA" + gen(16, UPPER + DIGITS, "asia"), id="asia"),
    ],
)
def test_other_documented_shapes_match__SEC_060(rule_id: str, text: str) -> None:
    assert rule_id in ids(scan(f"value {text} end", DEFAULT))


# --- SEC-060: the entropy rule ----------------------------------------------------------------


def entropy_findings(text: str, rule_set: RuleSet = DEFAULT) -> list[str]:
    return values(text, scan(text, rule_set), "secret.entropy")


def test_entropy_rule_needs_keyword_or_length__SEC_060() -> None:
    tok24 = token_of(NONHEX[:16], NONHEX[16:20])
    assert len(tok24) == 24 and 4.0 <= shannon(tok24) < 4.5
    assert scan(f"the token is {tok24} here", DEFAULT) == [ScanFinding(13, 37, "secret.entropy")]
    assert scan(f"the value is {tok24} here", DEFAULT) == []
    assert scan(tok24, DEFAULT) == []

    tok44 = token_of(NONHEX[:6], NONHEX[6:25])
    assert len(tok44) == 44 and 4.5 <= shannon(tok44) < 4.7
    assert entropy_findings(f"plain {tok44} text") == [tok44]

    # Each bound, just missed.
    low44 = token_of("", NONHEX[:22])
    assert len(low44) == 44 and shannon(low44) < 4.5
    assert entropy_findings(f"plain {low44} text") == []
    tok39 = token_of(NONHEX[:30] + "abcdef012")
    assert len(tok39) == 39 and shannon(tok39) >= 4.5
    assert entropy_findings(f"plain {tok39} text") == []
    tok19 = token_of(NONHEX[:19])
    assert shannon(tok19) >= 4.0
    assert entropy_findings(f"the token is {tok19} here") == []
    low24 = token_of("", "", NONHEX[:8])
    assert len(low24) == 24 and shannon(low24) < 4.0
    assert entropy_findings(f"the token is {low24} here") == []


def test_entropy_hex_alphabet_uses_hex_minimum__SEC_060() -> None:
    hex24 = token_of(HEX[:8], HEX[8:16])
    assert len(hex24) == 24 and 3.0 <= shannon(hex24) < 4.0
    assert entropy_findings(f"the token is {hex24} here") == [hex24]
    hex_low = token_of("", "", HEX[:4]) * 2
    assert len(hex_low) == 24 and shannon(hex_low) < 3.0
    assert entropy_findings(f"the token is {hex_low} here") == []
    # The minimum is inclusive: entropy exactly 3.0 fires.
    hex_edge = token_of("", "", HEX[:8])
    assert shannon(hex_edge) == pytest.approx(3.0)
    assert entropy_findings(f"the token is {hex_edge} here") == [hex_edge]


def test_entropy_settings_are_read__SEC_060() -> None:
    tok24 = token_of(NONHEX[:16], NONHEX[16:20])
    line = f"the token is {tok24} here"
    assert entropy_findings(line) == [tok24]
    assert entropy_findings(line, rules(entropy__min_length=30)) == []
    assert entropy_findings(line, rules(entropy__base64_min=4.3)) == []
    hex24 = token_of(HEX[:8], HEX[8:16])
    assert entropy_findings(f"the token is {hex24} here", rules(entropy__hex_min=3.85)) == [hex24]
    assert entropy_findings(f"the token is {hex24} here", rules(entropy__hex_min=3.95)) == []


# --- SEC-061: exclusions and placeholders -----------------------------------------------------


def test_data_uri_head_up_to_100_characters_is_excluded_at_any_distance__SEC_061() -> None:
    """The data-URI exclusion looks back over a head of up to 100 characters between `data:` and
    the comma (U1-F16): a long media type is still a data URI, a head of 101 is not."""
    tok44 = token_of(NONHEX[:6], NONHEX[6:25])
    assert len(tok44) == 44 and shannon(tok44) >= 4.5
    plain = f"x {tok44} y"
    assert entropy_findings(plain) == [tok44]
    word = "application/vnd.openxmlformats-officedocument.wordprocessingml.document;base64"
    assert len(word) > 60
    for head_len in (16, 22, len(word), 100):
        head = (word + "a" * 100)[:head_len]
        assert len(head) == head_len
        assert entropy_findings(f"x data:{head},{tok44} y") == [], head_len
    over = "a" * 101
    assert entropy_findings(f"x data:{over},{tok44} y") == [tok44]


@pytest.mark.parametrize(
    ("key", "field", "negative"),
    [
        ("entropy.min_length", "entropy_min_length", -1),
        ("entropy.base64_min", "entropy_base64_min", -0.5),
        ("entropy.hex_min", "entropy_hex_min", -0.5),
        ("max_line_chars", "max_line_chars", -1),
    ],
)
def test_scan_number_accepts_zero_and_refuses_a_negative__SEC_060__CFG_102(
    key: str, field: str, negative: float
) -> None:
    """CFG-102 says at least 0: `load_rules` takes 0 for the number (T9-3), and refuses a
    negative one."""
    full = f"ingest.secrets.{key}"
    assert getattr(load_rules({full: 0}), field) == 0
    with pytest.raises(ValueError, match="non-negative"):
        load_rules({full: negative})


def test_a_zero_number_means_no_minimum_or_no_analysis__SEC_060__CFG_102() -> None:
    tok24 = token_of(NONHEX[:16], NONHEX[16:20])
    line = f"the token is {tok24} here"
    assert entropy_findings(line, rules(entropy__min_length=0)) == [tok24]
    assert entropy_findings(line, rules(entropy__base64_min=0)) == [tok24]
    # No line is short enough to analyse when the limit is 0.
    assert entropy_findings(line, rules(max_line_chars=0)) == []
    hex24 = token_of(HEX[:8], HEX[8:16])
    assert entropy_findings(f"the token is {hex24} here", rules(entropy__hex_min=0)) == [hex24]
    # Zero minimums let a short token on a keyword line through (and so every word of it).
    short = "the token is xyz here"
    assert entropy_findings(short) == []
    zero = rules(entropy__min_length=0, entropy__base64_min=0)
    assert "xyz" in entropy_findings(short, zero)


def test_exclusions_and_placeholders_are_never_findings__SEC_061() -> None:
    uuid = "123e4567-e89b-42d3-a456-" + gen(12, HEX, "uuid")
    md5 = hashlib.md5(b"x").hexdigest()
    sha1 = hashlib.sha1(b"x").hexdigest()
    sha256 = hashlib.sha256(b"x").hexdigest()
    b64_line = base64.b64encode(gen(57, ALNUM, "b64").encode()).decode()
    assert len(b64_line) == 76
    data_uri = "data:image/png;base64," + base64.b64encode(gen(300, B64, "png").encode()).decode()
    # Each would be found without its exclusion: the base64 line and the data URI by the
    # entropy rule, the UUID and the digests by an extra rule that matches them.
    hexes = rules(rules__extra=[{"id": "x.hex", "regex": "[0-9a-f-]{32,64}"}])
    for text in (uuid, md5, sha1, sha256):
        assert scan(f"see {text} there", hexes) == [], text
    assert ids(scan(f"see {sha256[:48]} there", hexes)) == {"x.hex"}
    for text in (b64_line, f"<img src={data_uri}>"):
        assert scan(text, DEFAULT) == [], text[:30]
    assert ids(scan(b64_line[:75], DEFAULT)) == {"secret.entropy"}
    # A keyword spelled inside the token itself is not a keyword on the line.
    spelled = gen(36, B64, "in1") + "Auth" + gen(36, B64, "in2")
    assert scan(spelled, DEFAULT) == []
    assert ids(scan(spelled + " auth", DEFAULT)) == {"secret.entropy"}

    placeholders = [
        "xxxxxxxx",
        "********",
        "........",
        "<your-key>",
        "${API_KEY}",
        "{{api_key}}",
        "your_api_key",
        "EXAMPLE_value_1",
        "dummy-secret-value",
        "changeme",
        "ChangeMe",
        "password",
        "placeholder",
    ]
    for value in placeholders:
        assert scan(f"api_key = {value}", DEFAULT) == [], value
    example = "AKIA" + "IOSFODNN7" + "EXAMPLE"
    assert scan(example, DEFAULT) == []
    assert scan(f"api_key = {example}", DEFAULT) == []
    example_secret = "wJalrXUtnFEMI/K7MDENG/bPxRfiCY" + "EXAMPLEKEY"
    assert scan(f"aws_secret_access_key = {example_secret}", DEFAULT) == []
    # A private-key block that only shows its shape is a placeholder too.
    shape = "-----BEGIN RSA PRIVATE" + " KEY-----\n...\n-----END RSA PRIVATE KEY-----"
    assert scan(shape, DEFAULT) == []

    # The exclusions hold only without a keyword on the line.
    for text in (f"api_key = {uuid}", f"secret: {sha256}"):
        value = text.split(" ", 2)[-1]
        assert value in values(text, scan(text, DEFAULT), "secret.assigned"), text
    assert ids(scan(f"token for {uuid}", hexes)) == {"x.hex"}


def long_prefix_tokens() -> dict[str, tuple[str, str]]:
    """Name -> (rule id, a listed token long enough to fill a 76-character line alone)."""
    return {
        "sk_ant": ("secret.model_api_key", "sk-ant-api03-" + gen(95, ALNUM + "-_", "antl")),
        "sk_proj": ("secret.model_api_key", "sk-proj-" + gen(156, ALNUM + "-_", "projl")),
        "github_pat": ("secret.vcs_token", "github_pat_" + gen(82, ALNUM + "_", "patl")),
        "pypi": (
            "secret.registry_token",
            "pypi-" + "AgEIcHlwaS5vcmc" + gen(160, ALNUM + "-_", "pypil"),
        ),
    }


@pytest.mark.parametrize("name", ["sk_ant", "sk_proj", "github_pat", "pypi"])
def test_prefix_token_alone_on_a_long_line_is_found__SEC_060__SEC_061__SEC_080(name: str) -> None:
    rule_id, token = long_prefix_tokens()[name]
    assert len(token) >= 76
    text = f"My key:\n{token}\n"
    assert values(text, scan(text, DEFAULT), rule_id) == [token]
    assert mask_text(token) == "*" * len(token)
    assert mask_text(text) == "My key:\n" + "*" * len(token) + "\n"


def test_encoded_data_exclusions_hold_only_for_entropy_and_extra_rules__SEC_061() -> None:
    # A prefix rule's finding is a secret by its prefix: a 76-character line of standard base64
    # characters that is one listed token, or a token just after a data URI's comma, is found.
    google = "AIza" + gen(72, ALNUM, "goog")
    assert len(google) == 76
    text = f"Key:\n{google}\n"
    assert values(text, scan(text, DEFAULT), "secret.service_token") == [google]
    gh = "ghp_" + gen(36, ALNUM, "uri")
    uri = f"see data:text/plain,{gh} end"
    assert values(uri, scan(uri, DEFAULT), "secret.vcs_token") == [gh]
    # Entropy and extra-rule findings stay excluded on a base64 line.
    b64_line = base64.b64encode(gen(57, ALNUM, "b64").encode()).decode()
    wide = rules(rules__extra=[{"id": "x.wide", "regex": "[A-Za-z0-9+/]{60,}"}])
    assert scan(b64_line, wide) == []
    assert ids(scan(b64_line[:75], wide)) == {"x.wide", "secret.entropy"}
    # SEC-061's line is standard base64: a base64url line (with `-` or `_`) is not excluded.
    url_line = gen(80, ALNUM + "-_", "b64url")
    assert set(url_line) & {"-", "_"}
    assert ids(scan(url_line, DEFAULT)) == {"secret.entropy"}


# --- SEC-063: allow-list, marker, disabled and extra rules ------------------------------------


def test_allowlist_entry_drops_finding_only_when_every_key_matches__SEC_063() -> None:
    text = "password = hunter2hunter2"
    entry = {"reason": "fixture", "rule": "secret.assigned", "path_glob": "docs/*"}
    both = rules(allowlist=[entry])
    assert scan(text, both, path="docs/a.md") == []
    assert ids(scan(text, both, path="src/a.md")) == {"secret.assigned"}
    assert ids(scan(text, both)) == {"secret.assigned"}
    wrong_rule = rules(allowlist=[{**entry, "rule": "secret.jwt"}])
    assert ids(scan(text, wrong_rule, path="docs/a.md")) == {"secret.assigned"}

    digest = hashlib.sha256(b"hunter2hunter2").hexdigest()
    by_hash = rules(allowlist=[{"reason": "r", "value_sha256": digest}])
    assert scan(text, by_hash) == []
    assert ids(scan("password = hunter3hunter3", by_hash)) == {"secret.assigned"}
    upper = rules(allowlist=[{"reason": "r", "value_sha256": digest.upper()}])
    assert scan(text, upper) == []

    by_regex = rules(allowlist=[{"reason": "r", "regex": "^hunter2"}])
    assert scan(text, by_regex) == []
    assert ids(scan("password = hunter3hunter3", by_regex)) == {"secret.assigned"}

    # Two entries: one matching entry is enough; keys of different entries do not combine.
    split = rules(
        allowlist=[
            {"reason": "a", "rule": "secret.assigned", "regex": "^nomatch"},
            {"reason": "b", "path_glob": "src/*", "value_sha256": "0" * 64},
        ]
    )
    assert ids(scan(text, split, path="src/a.md")) == {"secret.assigned"}

    marked = f"{text}  # retrellys:allow-secret\n{text}"
    assert scan(marked, DEFAULT) == [ScanFinding(len(marked) - 14, len(marked), "secret.assigned")]

    assert scan(text, rules(rules__disabled=["secret.assigned"])) == []
    tok44 = token_of(NONHEX[:6], NONHEX[6:25])
    assert ids(scan(f"plain {tok44} text", DEFAULT)) == {"secret.entropy"}
    assert scan(f"plain {tok44} text", rules(rules__disabled=["secret.entropy"])) == []
    extra = rules(
        rules__extra=[{"id": "x.custom", "regex": "CUSTOM-(?P<v>[0-9]{8})", "group": "v"}]
    )
    custom = "ref CUSTOM-12345678 end"
    assert scan(custom, extra) == [ScanFinding(11, 19, "x.custom")]
    whole = rules(rules__extra=[{"id": "x.custom", "regex": "CUSTOM-[0-9]{8}"}])
    assert scan(custom, whole) == [ScanFinding(4, 19, "x.custom")]
    numbered = rules(rules__extra=[{"id": "x.custom", "regex": "CUSTOM-([0-9]{8})", "group": "1"}])
    assert scan(custom, numbered) == [ScanFinding(11, 19, "x.custom")]
    off = rules(
        rules__extra=[{"id": "x.custom", "regex": "CUSTOM-[0-9]{8}"}],
        rules__disabled=["x.custom"],
    )
    assert scan(custom, off) == []


@pytest.mark.parametrize(
    "settings",
    [
        {"allowlist": [{"rule": "secret.jwt"}]},  # no reason
        {"allowlist": [{"reason": "only a reason"}]},  # would drop every finding
        {"allowlist": [{"reason": "r", "colour": "red"}]},
        {"allowlist": [{"reason": "r", "regex": "("}]},
        {"allowlist": [{"reason": "r", "value_sha256": "abc"}]},
        {"rules__extra": [{"id": "x", "regex": "("}]},
        {"rules__extra": [{"regex": "abc"}]},
        {"rules__extra": [{"id": "x", "regex": "abc", "group": "v"}]},
        {"rules__disabled": "secret.jwt"},
        {"entropy__min_length": "20"},
        {"max_line_chars": True},
    ],
)
def test_invalid_rule_settings_are_refused__SEC_063(settings: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        rules(**settings)


@pytest.mark.parametrize(
    "settings",
    [
        {"rules__extra": [{"id": "x", "regex": "(a+)+b"}]},
        {"rules__extra": [{"id": "x", "regex": "x(?:y|z*)*"}]},
        {"allowlist": [{"reason": "r", "regex": "^(?:ab+)+$"}]},
    ],
)
def test_nested_quantifier_in_a_user_regex_is_refused__SEC_063__SEC_065(
    settings: dict[str, object],
) -> None:
    with pytest.raises(ValueError, match="nested quantifier"):
        rules(**settings)


def test_fixed_count_repeat_in_a_user_regex_is_accepted__SEC_063__SEC_065() -> None:
    # A repeat of fixed count matches one way, so it can sit inside another repeat.
    vendor = "(?:[0-9a-f]{4}-){3}[0-9a-f]{4}"
    loaded = rules(
        rules__extra=[{"id": "x.vendor", "regex": vendor}],
        allowlist=[{"reason": "r", "regex": "^(?:[A-Z]{2}[0-9]{2}){2}$"}],
    )
    key = "-".join(gen(4, "0123456789abcdef", f"v{i}") for i in range(4))
    assert values(f"ref {key} end", scan(f"ref {key} end", loaded), "x.vendor") == [key]
    # A count that varies inside a repeat is still refused, also under a fixed-count group
    # (`{1}` runs its body once, so only the outer `+` repeats the inner `a+`).
    for regex in (
        "(?:[0-9a-f]{1,4}-)+",
        "(?:(?:a+){2})+b",
        "(?:(?:a+){1})+b",
        "acme_(?:-?[A-Z0-9])+",
    ):
        with pytest.raises(ValueError, match="nested quantifier"):
            rules(rules__extra=[{"id": "x", "regex": regex}])
    assert nested_quantifier(vendor) is None
    assert nested_quantifier("(?:(?:a+){2})+b") is not None


@pytest.mark.parametrize(
    "settings",
    [
        {"rules__extra": [{"id": "x", "regex": "(?:a|a)*b"}]},
        {"rules__extra": [{"id": "x", "regex": "(?:a|ab)*c"}]},
        {"rules__extra": [{"id": "x", "regex": "(?:ab|cd|abcd)+x"}]},
        {"rules__extra": [{"id": "x", "regex": "(?:a|a){30}b"}]},
        {"allowlist": [{"reason": "r", "regex": "^(?:ab|a)+$"}]},
    ],
)
def test_repeat_over_an_alternation_in_a_user_regex_is_refused__SEC_063__SEC_065(
    settings: dict[str, object],
) -> None:
    with pytest.raises(ValueError, match="repeats an alternation"):
        rules(**settings)


def test_alternation_of_single_characters_or_outside_a_repeat_is_accepted__SEC_063() -> None:
    # The parser makes `(?:a|b)` a character class, which matches one way; an alternation
    # under no repeat, or under one that runs at most once, cannot multiply its choices.
    for regex in (
        "(?:a|b)*c",
        "(?:[A-Za-z]|[A-Za-z0-9])+_key",
        "(?:abc|abd)-[0-9]{8}",
        "key_(?:live|test)_[0-9]{8}",
        "(?:ab|c)?d",
    ):
        assert rules(rules__extra=[{"id": "x", "regex": regex}]).extra[0].regex == regex


def test_refusals_suggest_spelling_the_group_out_or_a_class__SEC_063__SEC_065() -> None:
    """SEC-065 (CH-078): the refusal names the setting and suggests the rewrite, for both
    checks and for both user regexes (extra rule, allow-list)."""
    cases = (
        ({"rules__extra": [{"id": "x.n", "regex": "(a+)+b"}]}, "extra rule x.n", "nested"),
        ({"rules__extra": [{"id": "x.a", "regex": "(?:a|ab)*c"}]}, "extra rule x.a", "alternation"),
        ({"allowlist": [{"reason": "r", "regex": "^(?:ab+)+$"}]}, "allow-list regex", "nested"),
        (
            {"allowlist": [{"reason": "r", "regex": "^(?:ab|a)+$"}]},
            "allow-list regex",
            "alternation",
        ),
    )
    for settings, setting, kind in cases:
        with pytest.raises(ValueError) as caught:
            rules(**settings)
        message = str(caught.value)
        assert message.startswith(setting), message
        assert kind in message, message
        assert "spell the group out or use a character class" in message, message
    # A pattern that does not compile has no such hint: it is not a shape the rewrite cures.
    with pytest.raises(ValueError) as caught:
        rules(rules__extra=[{"id": "x", "regex": "("}])
    assert "character class" not in str(caught.value)


# --- SEC-064: the rule-set fingerprint --------------------------------------------------------

GOLDEN_BYTES = (
    '["secret_rules","1",[{"path_glob":"docs/Straße/*","regex":null,"rule":null,'
    '"value_sha256":null}],["secret.entropy","secret.jwt"],[]]'
).encode()
GOLDEN_SHA = "92f1f935e32df2a30e6525029ac3bf85663706d77d432098c40df01bfb588442"


def golden() -> RuleSet:
    return RuleSet(
        version="1",
        allowlist=(AllowEntry("fixture", None, "docs/Straße/*", None, None),),
        disabled=frozenset(["secret.jwt", "secret.entropy"]),
        extra=(),
    )


def test_rule_fingerprint_golden_vector__SEC_064() -> None:
    from retrellysrag.model.ids import canonical_json

    assert canonical_json(secret_rules_array(golden())).encode("utf-8") == GOLDEN_BYTES
    assert golden().fingerprint() == GOLDEN_SHA
    assert hashlib.sha256(GOLDEN_BYTES).hexdigest() == GOLDEN_SHA

    # Through configuration: the bundled version is "1", and the order of `disabled` and an
    # entry's reason do not count.
    entry = {"path_glob": "docs/Straße/*", "reason": "fixture"}
    for disabled in (["secret.jwt", "secret.entropy"], ["secret.entropy", "secret.jwt"]):
        configured = load_rules(
            {"ingest.secrets.allowlist": [entry], "ingest.secrets.rules.disabled": disabled}
        )
        assert configured.version == "1"
        assert configured.fingerprint() == GOLDEN_SHA
    other_reason = dataclasses.replace(
        golden(), allowlist=(dataclasses.replace(golden().allowlist[0], reason="changed"),)
    )
    assert other_reason.fingerprint() == GOLDEN_SHA
    # Settings that enter the processing fingerprint as options, not here.
    assert dataclasses.replace(golden(), entropy_min_length=30).fingerprint() == GOLDEN_SHA

    # A many-element disabled set is written sorted by code point, each once.
    many = ["secret.zz", "secret.B", "secret.a", "secret.é", "secret.m", "secret.Z"]
    many += ["secret.c", "secret.q", "secret.a"]
    arr = secret_rules_array(dataclasses.replace(golden(), disabled=frozenset(many)))
    assert arr[3] == sorted(set(many))

    base = golden()
    entry0 = base.allowlist[0]
    changed = [
        dataclasses.replace(base, version="2"),
        dataclasses.replace(base, allowlist=(dataclasses.replace(entry0, path_glob="docs/*"),)),
        dataclasses.replace(base, allowlist=(dataclasses.replace(entry0, regex="^a"),)),
        dataclasses.replace(base, allowlist=(dataclasses.replace(entry0, rule="secret.jwt"),)),
        dataclasses.replace(base, allowlist=(dataclasses.replace(entry0, value_sha256="0" * 64),)),
        dataclasses.replace(
            base, allowlist=(entry0, AllowEntry("r", "secret.jwt", None, None, None))
        ),
        dataclasses.replace(base, disabled=frozenset(["secret.jwt"])),
        dataclasses.replace(base, extra=(ExtraRule("x.a", "abc", None),)),
    ]
    with_extra = dataclasses.replace(base, extra=(ExtraRule("x.a", "abc", None),))
    changed += [
        dataclasses.replace(with_extra, extra=(ExtraRule("x.b", "abc", None),)),
        dataclasses.replace(with_extra, extra=(ExtraRule("x.a", "abd", None),)),
        dataclasses.replace(with_extra, extra=(ExtraRule("x.a", "a(?P<g>bc)", "g"),)),
    ]
    prints = [r.fingerprint() for r in changed]
    assert GOLDEN_SHA not in prints
    assert len(set(prints)) == len(prints)
    assert with_extra.fingerprint() != prints[-1]
    assert secret_rules_array(with_extra)[4] == [{"group": None, "id": "x.a", "regex": "abc"}]


# SHA-256 of the rule file's tables (comments left out) for each rule-set version. An edit to
# `secret_rules.toml` that can change a finding bumps its `version` and adds the new hash here.
RULE_TABLES_SHA256 = {
    "1": "a1938fdb924bad3990464947e6dbde83bda69c2e0f338e2c26a0ba740da210d6",
}


def rule_tables_digest() -> str:
    data = json.dumps(rule_file(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def test_rule_file_content_is_tied_to_its_version__SEC_064() -> None:
    version = rule_file()["version"]
    assert load_rules().version == version
    assert RULE_TABLES_SHA256.get(version) == rule_tables_digest(), (
        "secret_rules.toml changed under the same version: bump `version` and pin the new hash "
        "in RULE_TABLES_SHA256 (SEC-064, SEC-073)"
    )


# The module constants of `secrets.py` that change findings, and those that do not. A new
# module-level constant (a name in upper case, with or without a leading underscore) must be
# placed in one of the two. What the pin below sees: those constants' values, and the findings
# of the sampled corpus (`behaviour_corpus`). It does not see a value written as a literal in a
# function or a lower-case module name: a finding-changing number belongs in a named constant,
# and a new boundary in the corpus (U1-F16).
SCAN_CONSTANTS = (
    "ALLOW_MARKER",
    "ENTROPY_RULE",
    "DEFAULT_MIN_LENGTH",
    "DEFAULT_BASE64_MIN",
    "DEFAULT_HEX_MIN",
    "DEFAULT_MAX_LINE_CHARS",
    "_UUID",
    "_HEX",
    "_BASE64_LINE",
    "_DATA_URI_HEAD",
    "_DATA_URI_LOOKBACK",
    "_EXCLUDED_HEX_LENGTHS",
    "_BASE64_LINE_MIN",
)
# `_REPEATS` holds the regex parser's repeat opcodes, used only by the regex checks; `_HINT` is
# the refusal message's hint.
OTHER_CONSTANTS = frozenset(
    {"SECRETS_FOUND_SENTENCE", "_KEY", "_ALLOW_KEYS", "_EXTRA_KEYS", "_REPEATS", "_HINT"}
)


def scan_constants() -> dict[str, object]:
    out: dict[str, object] = {}
    for name in SCAN_CONSTANTS:
        value = getattr(secrets, name)
        if isinstance(value, re.Pattern):
            value = [value.pattern, value.flags]
        elif isinstance(value, frozenset):
            value = sorted(value)
        out[name] = value
    return out


def behaviour_corpus() -> list[tuple[str, str]]:
    """(rule set name, text): each exclusion, boundary and pairing case whose findings a change
    in code could move. Entropy values here are well away from each minimum, so the result
    does not hang on the last bit of a float."""
    items: list[tuple[str, str]] = []
    for text, _, near_miss in fixtures().values():
        items += [("default", text), ("default", near_miss)]
    for n in range(72, 82):  # standard base64 lines around SEC-061's 76
        line = gen(n, B64, f"line{n}")
        items += [("default", line), ("wide", line), ("default", f"token {line}")]
    items += [("default", gen(80, ALNUM + "-_", "b64url")), ("wide", gen(80, ALNUM + "-_", "u"))]
    tok44 = token_of(NONHEX[:6], NONHEX[6:25])
    gh = "ghp_" + gen(36, ALNUM, "uri")
    items += [
        ("default", f"see data:text/plain,{gh} end"),
        ("default", f"see data:text/plain;base64,{tok44} end"),
        ("wide", "x data:image/png;base64," + gen(90, B64, "png") + " y"),
        ("default", "Key:\n" + "AIza" + gen(72, ALNUM, "goog") + "\n"),
    ]
    # A data URI whose head is long: a long media type, a head of exactly 100 characters (the
    # most the exclusion allows) and one of 101, so the look-back window is on the corpus.
    media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document;base64"
    for head in (media, (media + "a" * 100)[:100], "a" * 101):
        items.append(("default", f"x data:{head},{tok44} y"))
    items += [("default", f"My key:\n{token}\n") for _, token in long_prefix_tokens().values()]
    uuid = "123e4567-e89b-42d3-a456-" + gen(12, HEX, "uuid")
    for digest in (uuid, gen(32, HEX, "h32"), gen(40, HEX, "h40"), gen(64, HEX, "h64")):
        items += [("hexes", f"see {digest} there"), ("hexes", f"token {digest} there")]
        items += [("hexes", f"see {digest[:-1]} there"), ("default", f"api_key = {digest}")]
    items += [("default", text) for text in block_cases().values()]
    for line in ("password := hunter2hunter2", "password => hunter2hunter2", "pwd=hunter2hunter2"):
        items.append(("default", line))
    items += [("default", "password==hunter2hunter2"), ("default", "Password=hunter2hunter2")]
    items += [("default", f"api_key = {v}") for v in ("xxxxxxxx", "<your-key>", "changeme")]
    items.append(("default", f"{gh} retrellys:allow-secret\n{gh}"))
    # Keywords in upper and mixed case, in the places a keyword decides a finding (U1-F15).
    tok24 = token_of(NONHEX[:16], NONHEX[16:20])
    items += [
        ("default", f"API_KEY = {uuid}"),
        ("default", f"TOKEN {tok24}"),
        ("default", f"export API_TOKEN={tok24}"),
        ("hexes", f"my PaSsWoRd for {uuid}"),
    ]
    return items


def scan_behaviour_digest() -> str:
    sets = {
        "default": DEFAULT,
        "wide": rules(rules__extra=[{"id": "x.wide", "regex": "[A-Za-z0-9+/]{60,}"}]),
        "hexes": rules(rules__extra=[{"id": "x.hex", "regex": "[0-9a-f-]{32,64}"}]),
    }
    found = [
        [[f.rule_id, f.start, f.end] for f in scan(text, sets[name])]
        for name, text in behaviour_corpus()
    ]
    data = json.dumps({"constants": scan_constants(), "findings": found}, sort_keys=True)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


# SHA-256 of the scan constants and the corpus findings above, for each rule-set version. A
# change in `secrets.py` that can change a finding bumps the rule file's `version` and adds the
# new hash here, as an edit of the rule file does (SEC-064).
SCAN_BEHAVIOUR_SHA256 = {
    "1": "88b0c3ec83fb2455add9539b24f14b2028eebc4ab82ed7b12817dd553be0a56e",
}


def test_scan_code_is_tied_to_the_rules_version__SEC_064() -> None:
    names = {n for n in vars(secrets) if re.fullmatch(r"_?[A-Z][A-Z0-9_]*", n)}
    assert names == set(SCAN_CONSTANTS) | OTHER_CONSTANTS, (
        "place each module constant of secrets.py in SCAN_CONSTANTS or OTHER_CONSTANTS"
    )
    version = rule_file()["version"]
    assert SCAN_BEHAVIOUR_SHA256.get(version) == scan_behaviour_digest(), (
        "the scan's constants or findings changed under the same rules version: bump `version` "
        "in secret_rules.toml and pin the new hashes (SEC-064, SEC-073)"
    )


# --- SEC-065: no catastrophic backtracking, long lines, the scan rate -------------------------


def rule_file() -> dict[str, object]:
    resource = importlib.resources.files("retrellysrag.security") / "secret_rules.toml"
    return tomllib.loads(resource.read_text(encoding="utf-8"))


def test_patterns_have_no_nested_quantifier__SEC_065() -> None:
    data = rule_file()
    patterns = []
    for rule in data["rules"]:
        patterns.append(rule["regex"])
        for key in ("keyword_line", "end"):
            if key in rule:
                patterns.append(rule[key])
    assert [r["id"] for r in data["rules"]] == spec_rule_ids()
    for pattern in patterns:
        assert_no_nested_quantifier(pattern)
        # The bundled rules also pass the check `load_rules` applies to user regexes.
        assert secrets.repeated_alternation(pattern) is None, pattern
    for planted in ("(a+)+b", "(?:x|y*)*", "(?:(?=a+)b)+", "(?:a(?:b{2,})c){3,}", "(a*?)*"):
        assert nested_quantifier(planted) is not None, planted
        with pytest.raises(AssertionError):
            assert_no_nested_quantifier(planted)
    assert nested_quantifier("(?:a+)?b") is None


def test_known_limit_overlapping_alternation_passes__SEC_065() -> None:
    assert nested_quantifier("(?:a|a)*b") is None


def test_known_limit_adjacent_repeats_pass__SEC_065() -> None:
    assert nested_quantifier("a*a*b") is None


def test_known_limit_lazy_run_before_missing_literal_passes__SEC_065() -> None:
    assert nested_quantifier(r"BEGIN[\s\S]*?END") is None


def test_private_key_header_pairs_with_the_next_footer__SEC_060__SEC_065() -> None:
    block, body = private_key_block()
    head = "-----BEGIN RSA PRIVATE" + " KEY-----"
    tail = "-----END RSA PRIVATE" + " KEY-----"
    # A header with no footer of its own does not stretch the next block's value back to
    # itself; its own value runs to the next header.
    text = head + "\nonly a header, shown in a tutorial\n" + block
    assert values(text, scan(text, DEFAULT), "secret.private_key") == [
        "\nonly a header, shown in a tutorial\n",
        body,
    ]
    # A legacy encrypted PEM body holds hyphens; it is still the value.
    enc_body = (
        "\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,"
        + gen(32, HEX.upper(), "iv")
        + "\n\n"
        + gen(64, B64, "enc")
        + "\n"
    )
    enc = head + enc_body + tail
    assert values(enc, scan(enc, DEFAULT), "secret.private_key") == [enc_body]
    # Two blocks give two findings; a footer with no header gives none.
    two = block + "\n" + block
    assert values(two, scan(two, DEFAULT), "secret.private_key") == [body, body]
    lone = tail + "\n" + gen(64, B64, "lone") + "\n" + tail
    assert "secret.private_key" not in ids(scan(lone, DEFAULT))


def pk_head(kind: str = "RSA") -> str:
    return "-----BEGIN " + kind + " PRIVATE" + " KEY-----"


def pk_tail(kind: str = "RSA") -> str:
    return "-----END " + kind + " PRIVATE" + " KEY-----"


def truncated_body(seed: str = "trunc") -> str:
    """A key body whose footer was lost: three full 64-character lines and a short last one."""
    return "\n" + "\n".join(gen(64, B64, f"{seed}{i}") for i in range(3)) + "\n"


def test_unclosed_header_body_runs_to_the_next_header__SEC_060__SEC_065() -> None:
    # A truncated key (its footer lost), then a full key: both bodies are masked, as the lazy
    # single regex before FB-U1 masked them; the header lines stay readable.
    short = gen(28, B64, "short")
    lost = truncated_body() + short + "\n"
    block, body = private_key_block()
    text = "My keys:\n" + pk_head() + lost + block + "\nend\n"
    assert values(text, scan(text, DEFAULT), "secret.private_key") == [lost, body]
    masked = mask_text(text)
    assert short not in masked
    assert masked.count(pk_head()) == 2 and masked.count(pk_tail()) == 1
    assert masked.startswith("My keys:\n") and masked.endswith("\nend\n")
    # Two headers, a footer, a body and a second footer: the run before the first footer is
    # masked; the text between the footers has no header and is not a block value.
    b1, b2, b3 = (f"\n{gen(30, B64, s)}\n" for s in ("b1", "b2", "b3"))
    text = pk_head() + b1 + pk_head("EC") + b2 + pk_tail() + b3 + pk_tail()
    assert values(text, scan(text, DEFAULT), "secret.private_key") == [b1, b2]
    # CRLF line ends; a footer that begins in the header's own trailing dashes is not paired.
    crlf = pk_head() + "\r\n" + gen(64, B64, "crlf") + "\r\n" + pk_tail()
    assert values(crlf, scan(crlf, DEFAULT), "secret.private_key") == [
        crlf[len(pk_head()) : -len(pk_tail())]
    ]
    glued = pk_head() + pk_tail()[5:] + body + pk_tail()
    assert values(glued, scan(glued, DEFAULT), "secret.private_key") == [pk_tail()[5:] + body]


# The private-key rule before FB-U1: one lazy regex from a header to the first footer after it.
OLD_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----(?P<value>[\s\S]*?)"
    r"-----END [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----"
)
PK_HEADER = re.compile(r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----")


def block_cases() -> dict[str, str]:
    """Texts of private-key headers, bodies and footers in the orders a document can hold."""
    block, _ = private_key_block()
    b = [f"\n{gen(40, B64, f'case{i}')}\n" for i in range(4)]
    h, t = pk_head(), pk_tail()
    return {
        "block": block,
        "truncated_then_block": h + truncated_body() + gen(28, B64, "c") + "\n" + block,
        "two_heads_two_feet": h + b[0] + h + b[1] + t + b[2] + t,
        "head_foot_foot": h + b[0] + t + b[1] + t,
        "three_unclosed_then_block": h + b[0] + h + b[1] + h + b[2] + block,
        "two_blocks": block + "\n" + block,
        "lone_footer": t + b[0] + t,
        "headers_only": h + b[0] + h + b[1],
        "block_then_unclosed": block + b[0] + h + b[1],
        "mixed_kinds": pk_head("EC") + b[0] + pk_head("OPENSSH") + b[1] + pk_tail("RSA"),
        "crlf": h + "\r\n" + gen(64, B64, "crlf") + "\r\n" + t,
        "glued_footer": h + t[5:] + b[0] + t,
        "prose_between": "intro\n" + h + b[0] + "prose\n" + h + b[1] + t + "\noutro",
    }


def private_key_positions(text: str, found: list[ScanFinding]) -> set[int]:
    return {i for f in found if f.rule_id == "secret.private_key" for i in range(f.start, f.end)}


@pytest.mark.parametrize("name", list(block_cases()))
def test_block_rule_masks_all_the_old_lazy_regex_masked__SEC_060(name: str) -> None:
    text = block_cases()[name]
    old = {i for m in OLD_PRIVATE_KEY.finditer(text) for i in range(*m.span("value"))}
    header_chars = {i for m in PK_HEADER.finditer(text) for i in range(*m.span())}
    new = private_key_positions(text, scan(text, DEFAULT))
    assert old - header_chars <= new, sorted(old - header_chars - new)[:5]
    # No header line is masked: the name stays readable (spec 15 section 5.1).
    assert not new & header_chars


def best_time(run: object, repeat: int = 3) -> float:
    """The shortest of ``repeat`` timed calls of ``run``."""
    best = math.inf
    for _ in range(repeat):
        start = time.perf_counter()
        run()  # type: ignore[operator]
        best = min(best, time.perf_counter() - start)
    return best


def assert_linear(scan_small: object, scan_large: object, factor: int) -> None:
    """The scan of a text ``factor`` times longer takes well under ``factor`` squared times as
    long: a scan linear in the text gives about ``factor``, a quadratic one about its square."""
    ratio = best_time(scan_large) / best_time(scan_small)
    assert ratio < factor * 2.5, f"time grew {ratio:.1f} times for {factor} times the text"


def many_findings_line(n: int) -> str:
    units = (f"ghp_{gen(36, ALNUM, f'lin{i}')} {gen(40, B64, f'aws{i}')}" for i in range(n))
    # The names sit at the end, so a line search for them reads the whole line.
    return " ".join(units) + " aws_secret_access_key token"


def test_one_long_line_with_many_findings_scans_in_linear_time__SEC_065() -> None:
    # The entropy pass runs on the line too, so every rule's per-finding work is measured.
    wide = rules(max_line_chars=10_000_000)
    small, large = many_findings_line(300), many_findings_line(2400)
    found = scan(large, wide)
    assert Counter(f.rule_id for f in found)["secret.vcs_token"] == 2400
    assert Counter(f.rule_id for f in found)["secret.aws_secret"] == 2400
    assert_linear(lambda: scan(small, wide), lambda: scan(large, wide), 8)


def unclosed_headers(n: int) -> str:
    return ("-----BEGIN RSA PRIVATE" + " KEY-----\nplain words here\n") * n


def test_unclosed_private_key_headers_scan_in_linear_time__SEC_065() -> None:
    small, large = unclosed_headers(500), unclosed_headers(4000)
    assert scan(large, DEFAULT) == []
    assert_linear(lambda: scan(small, DEFAULT), lambda: scan(large, DEFAULT), 8)


def test_many_headers_before_one_footer_scan_in_linear_time__SEC_065() -> None:
    # Each header before the footer gives a value (it runs to the next header, the last one to
    # the footer); the pairing stays one pass.
    footer = "-----END RSA PRIVATE" + " KEY-----"
    small, large = unclosed_headers(500) + footer, unclosed_headers(4000) + footer
    found = scan(large, DEFAULT)
    assert [f.rule_id for f in found] == ["secret.private_key"] * 4000
    assert_linear(lambda: scan(small, DEFAULT), lambda: scan(large, DEFAULT), 8)


def test_scan_of_long_lines_skips_entropy__SEC_065() -> None:
    tok44 = token_of(NONHEX[:6], NONHEX[6:25])
    key = "AKIA" + gen(16, UPPER + DIGITS, "long")
    short = f"{tok44} {key} "
    assert ids(scan(short, DEFAULT)) == {"secret.entropy", "secret.aws_key_id"}
    long_line = short + "word " * 25_000
    assert len(long_line) > 100_000
    assert ids(scan(long_line, DEFAULT)) == {"secret.aws_key_id"}
    # The limit is per line and read from the settings.
    small = rules(max_line_chars=200)
    padded = short + "w" * 200
    assert ids(scan(padded, small)) == {"secret.aws_key_id"}
    assert ids(scan(short + "\n" + "w" * 300, small)) == {"secret.entropy", "secret.aws_key_id"}


def corpus_text(mb: int) -> str:
    """About ``mb`` megabytes of prose, code and config lines with a secret now and then."""
    lines = [
        "The quarterly review covers the retrieval tiers and the ingestion pipeline in detail.",
        "def handle(request, timeout=30):  # returns the parsed body or raises ValueError",
        'config = {"host": "db.internal", "port": 5432, "user": "reader", "retries": 3}',
        "    for index, item in enumerate(items): total += item.weight * factor[index]",
        "commit " + hashlib.sha1(b"c").hexdigest() + " merged the branch into main",
        "password = " + gen(16, ALNUM, "pw"),
        "| column one | column two | column three | 42 | 3.14 | 2026-12-11 |",
        base64.b64encode(gen(57, ALNUM, "blob").encode()).decode(),
    ]
    block = "\n".join(lines) + "\n"
    return block * (mb * 1_000_000 // len(block) + 1)


@pytest.mark.slow
def test_scan_rate_recorded__SEC_065(record_property: pytest.RecordProperty) -> None:
    text = corpus_text(10)
    start = time.perf_counter()
    found = scan(text, DEFAULT)
    elapsed = time.perf_counter() - start
    rate = len(text.encode("utf-8")) / 1_000_000 / elapsed
    record_property("scan_mb_per_s", round(rate, 2))
    assert found  # the planted passwords were found; the rate is reported, not asserted (Q-75)


# --- SEC-066: honest wording ------------------------------------------------------------------


def test_report_wording_says_found_never_none__SEC_066() -> None:
    spec = SPEC_15.read_text(encoding="utf-8")
    quoted = re.search(r'carries this sentence word for word \(PLG-087\): "([^"]+)"', spec)
    assert quoted is not None
    assert SECRETS_FOUND_SENTENCE == quoted.group(1)
    source = Path(inspect.getfile(secrets)).read_text(encoding="utf-8")
    strings = [
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    assert strings
    for value in strings:
        assert "no secret" not in value.lower(), value


# --- SEC-070, ING-091: the mask ---------------------------------------------------------------


def test_mask_keeps_length_offsets_and_newlines__SEC_070__ING_091() -> None:
    block, body = private_key_block()
    text = "before\n" + block + "\nafter"
    masked = mask(text, scan(text, DEFAULT))
    assert len(masked) == len(text)
    assert [i for i, c in enumerate(masked) if c == "\n"] == [
        i for i, c in enumerate(text) if c == "\n"
    ]
    assert masked.splitlines()[0] == "before" and masked.splitlines()[-1] == "after"
    assert body.strip("\n").split("\n")[0] not in masked

    # Overlapping and adjacent findings merge; order does not matter.
    plain = "abcdefghijkl"
    spans = [ScanFinding(6, 9, "b"), ScanFinding(1, 4, "a"), ScanFinding(3, 6, "c")]
    assert mask(plain, spans) == "a********jkl"
    assert mask(plain, [ScanFinding(2, 5, "a"), ScanFinding(4, 7, "b")]) == "ab*****hijkl"
    assert mask(plain, []) == plain
    assert mask("a\r\nb", [ScanFinding(0, 4, "x")]) == "**\n*"

    # Code points, not UTF-16 units: an astral character is one `*`.
    astral = "key \U0001f600\U0001f511 end"
    out = mask(astral, [ScanFinding(4, 6, "x")])
    assert out == "key ** end" and len(out) == len(astral)
    gh = "ghp_" + gen(36, ALNUM, "astral")
    text = "\U0001f600 " + gh + " \U0001f600"
    found = scan(text, DEFAULT)
    assert ScanFinding(2, 42, "secret.vcs_token") in found
    assert mask(text, found) == "\U0001f600 " + "*" * 40 + " \U0001f600"


# --- SEC-080: mask_text -----------------------------------------------------------------------


def test_mask_text_always_masks__SEC_080() -> None:
    assert list(inspect.signature(mask_text).parameters) == ["text"]
    gh = "ghp_" + gen(36, ALNUM, "free")
    text = f"note: my key is {gh} thanks"
    assert mask_text(text) == "note: my key is " + "*" * 40 + " thanks"
    # No setting reaches it: a mode, a disabled rule or a line marker does not turn it off.
    load_rules(
        {"ingest.secrets.mode": "off", "ingest.secrets.rules.disabled": ["secret.vcs_token"]}
    )
    assert mask_text(text) == "note: my key is " + "*" * 40 + " thanks"
    marked = f"{gh} retrellys:allow-secret"
    assert mask_text(marked) == "*" * 40 + " retrellys:allow-secret"
    assert mask_text("password = hunter2hunter2") == "password = " + "*" * 14
    assert mask_text("nothing here") == "nothing here"


@pytest.mark.parametrize(
    ("rule_id", "make"),
    [
        ("secret.aws_secret", lambda v: f"AWS_SECRET_ACCESS_KEY = {v}"),
        ("secret.aws_secret", lambda v: f"Aws_Secret_Key: {v}"),
        ("secret.connection_string", lambda v: f"Endpoint=x;ACCOUNTKEY={v};Suffix=y"),
        ("secret.connection_string", lambda v: f"Server=x;password={v};"),
    ],
)
def test_rule_keywords_count_in_any_letter_case__SEC_060(rule_id: str, make) -> None:
    """FBU1c-N1: the rule file's own keywords (`secret.aws_secret`'s keyword line and the
    connection-string names) match case-insensitively, as SEC-060's table states, with only
    that rule enabled so another rule's finding cannot stand in for it."""
    value = gen(40, B64, "awsN1") if rule_id == "secret.aws_secret" else gen(20, ALNUM, "csN1")
    others = [r for r in fixtures() if r != rule_id]
    rules = load_rules({"ingest.secrets.rules.disabled": others})
    text = make(value)
    found = scan(text, rules)
    assert [(f.rule_id, text[f.start : f.end]) for f in found] == [(rule_id, value)]
