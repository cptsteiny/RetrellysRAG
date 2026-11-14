---
paths:
  - "docs/decisions/**"
---

# Editing the decision log

- The log is append-only. Never edit or delete an existing entry.
- A new entry goes at the end of the table, before "Working agreements", with the
  next `D-NNN` number and today's date.
- Each entry states: what was decided, the alternatives considered, and why.
- An entry that changes an earlier decision says "Supersedes D-NNN" at the start
  of its Decision cell.
- Only decisions the user has agreed to are logged. Do not log proposals.
- After adding an entry, update every spec it affects in the same piece of work.
