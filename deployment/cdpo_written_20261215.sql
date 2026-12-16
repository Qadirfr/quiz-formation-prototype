-- psql, application owner, after the written pilot and learner_access.sql.
-- No data import, no DDL on existing tables. Never expose the private schema.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path TO formation_ecrite,pg_catalog;
\ir ../utils/written_timing.sql
\ir ../utils/written_review.sql
REVOKE ALL ON written_timing,written_reviews FROM PUBLIC,anon,authenticated;
ALTER TABLE written_timing ENABLE ROW LEVEL SECURITY;
ALTER TABLE written_reviews ENABLE ROW LEVEL SECURITY;
COMMIT;
