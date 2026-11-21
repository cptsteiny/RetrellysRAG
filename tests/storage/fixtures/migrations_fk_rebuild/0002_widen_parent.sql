-- additive: false
-- foreign_keys: off
-- Rebuilds `parent` to widen its CHECK (SQLite's table-rebuild procedure): create the new table,
-- copy, drop the old one, rename. `child` references `parent`.
CREATE TABLE parent_new (
    id INTEGER PRIMARY KEY,
    state TEXT NOT NULL CHECK (state IN ('a', 'b', 'c'))
);
INSERT INTO parent_new (id, state) SELECT id, state FROM parent;
DROP TABLE parent;
ALTER TABLE parent_new RENAME TO parent;
