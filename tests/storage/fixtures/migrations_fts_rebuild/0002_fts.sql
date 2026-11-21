-- additive: false
-- rebuilds: chunk_fts
CREATE VIRTUAL TABLE chunk_fts USING fts5(body);
