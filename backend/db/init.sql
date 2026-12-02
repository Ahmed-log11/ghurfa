-- backend/db/init.sql
-- Owner: Ahmed
-- Runs once, the first time the Postgres volume is created.
-- Tables come later; for now only the pgvector extension (CLIP embeddings).

CREATE EXTENSION IF NOT EXISTS vector;
