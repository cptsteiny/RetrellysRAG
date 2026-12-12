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


# --- SEC-065: no catastrophic backtracking, long lines, the scan rate -------------------------


def rule_file() -> dict[str, object]:
    resource = importlib.resources.files("retrellysrag.security") / "secret_rules.toml"
    return tomllib.loads(resource.read_text(encoding="utf-8"))


def test_patterns_have_no_nested_quantifier__SEC_065() -> None:
    data = rule_file()
    patterns = []
    for rule in data["rules"]:
        patterns.append(rule["regex"])
        if "keyword_line" in rule:
            patterns.append(rule["keyword_line"])
    assert [r["id"] for r in data["rules"]] == spec_rule_ids()
    for pattern in patterns:
        assert_no_nested_quantifier(pattern)
    for planted in ("(a+)+b", "(?:x|y*)*", "(?:(?=a+)b)+", "(?:a(?:b{2,})c){3,}", "(a*?)*"):
        assert nested_quantifier(planted) is not None, planted
        with pytest.raises(AssertionError):
            assert_no_nested_quantifier(planted)
    assert nested_quantifier("(?:a+)?b") is None


def test_known_limit_overlapping_alternation_passes__SEC_065() -> None:
    assert nested_quantifier("(?:a|a)*b") is None


def test_known_limit_adjacent_repeats_pass__SEC_065() -> None:
    assert nested_quantifier("a*a*b") is None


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
