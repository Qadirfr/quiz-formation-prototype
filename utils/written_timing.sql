-- Only an explicit start creates a clock. Never backfill legacy papers.
CREATE TABLE IF NOT EXISTS written_timing (
    copy_id text PRIMARY KEY NOT NULL REFERENCES written_copies(id) ON DELETE CASCADE,
    started_at double precision NOT NULL,
    deadline double precision NOT NULL CHECK (deadline > started_at),
    position integer NOT NULL DEFAULT 1 CHECK (position BETWEEN 1 AND 12),
    flags text NOT NULL DEFAULT '[]',
    question_filter text NOT NULL DEFAULT 'all'
        CHECK (question_filter IN ('all','flagged','empty','answered','draft')),
    submission_mode text CHECK (submission_mode IN ('manual','timeout'))
);
CREATE INDEX IF NOT EXISTS written_timing_due ON written_timing(deadline) WHERE submission_mode IS NULL;
