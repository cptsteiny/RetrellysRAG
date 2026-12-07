# Security policy

## Supported versions

RetrellysRAG has no release yet, so no version is supported. Until the first release,
only the `main` branch receives fixes. This table is filled in at the first release.

| Version | Supported |
|---|---|
| `main` (no release yet) | yes |

## Reporting a vulnerability

Report privately. Do not open a public issue or pull request for a vulnerability.

Use the repository's private advisory form:
<https://github.com/cptsteiny/RetrellysRAG/security/advisories/new>.

Please include:

- what is affected (a file, a tool, a command, a configuration key) and the commit or
  version you tested;
- the steps to reproduce it, with the smallest input that shows it;
- what an attacker gains (read or write of files outside a corpus, code execution, a leak
  of a secret or of private text, a bypass of an approval);
- any fix or mitigation you have in mind.

Do not include real secrets or other people's private documents in a report.

## What to expect

A first reply within 14 days `[CAL]`. After that we confirm or reject the report, agree a
date for the fix and for the disclosure with you, and credit you in the advisory unless you
ask us not to.

The design's security rules are in
[docs/specs/15-security-and-privacy.md](docs/specs/15-security-and-privacy.md).
