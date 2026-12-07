CREATE TABLE IF NOT EXISTS written_exams (
    slug text PRIMARY KEY, title text NOT NULL, minutes integer NOT NULL,
    questions text NOT NULL, correction text NOT NULL, staff_hash text NOT NULL
);
CREATE TABLE IF NOT EXISTS written_copies (
    id text PRIMARY KEY, exam text NOT NULL REFERENCES written_exams(slug),
    login text NOT NULL, token_hash text NOT NULL UNIQUE,
    limits text NOT NULL, answers text NOT NULL DEFAULT '{}', scratch text NOT NULL DEFAULT '{}',
    marks text NOT NULL DEFAULT '{}', version integer NOT NULL DEFAULT 0,
    state text NOT NULL DEFAULT 'draft' CHECK (state IN ('draft','submitted','published')),
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    submitted_at timestamptz, published_at timestamptz, last_event text
);
CREATE INDEX IF NOT EXISTS written_copies_exam_state ON written_copies(exam,state);
