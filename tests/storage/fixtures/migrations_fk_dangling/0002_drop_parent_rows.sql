-- additive: false
-- foreign_keys: off
-- A faulty rebuild of `parent` that copies only some rows: a `child` row is left dangling, so
-- the runner's foreign-key check refuses to commit.
CREATE TABLE parent_new (
    id INTEGER PRIMARY KEY,
    state TEXT NOT NULL CHECK (state IN ('a', 'b', 'c'))
);
INSERT INTO parent_new (id, state) SELECT id, state FROM parent WHERE id <> 2;
DROP TABLE parent;
ALTER TABLE parent_new RENAME TO parent;
