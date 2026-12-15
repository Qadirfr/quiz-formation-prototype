-- Apply as the application owner AFTER learner_access.sql, before enabling
-- QUIZ_RESUME_ENABLED. No changes to results, the question bank or access policy.
BEGIN;
CREATE TABLE IF NOT EXISTS formation_stagiaires.quiz_progress (
    attempt_id bigint PRIMARY KEY REFERENCES formation_stagiaires.quiz_attempts(id) ON DELETE CASCADE,
    learner_id bigint NOT NULL REFERENCES formation_stagiaires.learners(id) ON DELETE CASCADE,
    activity text NOT NULL CHECK (activity IN ('pre','bank') OR activity ~ '^quiz:[1-9][0-9]*$'),
    snapshot text NOT NULL,
    total integer NOT NULL CHECK (total > 0),
    position integer NOT NULL DEFAULT 0 CHECK (position >= 0 AND position < total),
    entries jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(entries) = 'object'),
    revision bigint NOT NULL DEFAULT 0 CHECK (revision >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (learner_id, activity)
);
-- Snapshot contains private answer keys. Never expose this table via a public
-- view, the browser or a generic trainer export. Only the server owner uses it.
REVOKE ALL ON formation_stagiaires.quiz_progress FROM PUBLIC, anon, authenticated;
ALTER TABLE formation_stagiaires.quiz_progress ENABLE ROW LEVEL SECURITY;
COMMIT;
