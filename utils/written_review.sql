-- Private append-only snapshots: updating a working grade never changes the
-- initial proposal, a previous decision, or the candidate's submitted answers.
CREATE TABLE IF NOT EXISTS written_reviews (
    copy_id text NOT NULL REFERENCES written_copies(id),
    revision integer NOT NULL CHECK (revision > 0),
    operation text NOT NULL,
    payload text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (copy_id,revision)
);
