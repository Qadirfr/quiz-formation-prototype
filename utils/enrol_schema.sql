CREATE TABLE IF NOT EXISTS enrol_cohorts (
    name text PRIMARY KEY, starts text NOT NULL, exams_until text NOT NULL,
    results_until text NOT NULL, activities text NOT NULL, revision integer NOT NULL DEFAULT 1,
    CHECK (starts <= exams_until AND exams_until <= results_until)
);
CREATE TABLE IF NOT EXISTS enrol_accounts (
    login text PRIMARY KEY, name text NOT NULL, cohort text NOT NULL REFERENCES enrol_cohorts(name),
    code_hash text NOT NULL UNIQUE, paper_key text NOT NULL,
    active integer NOT NULL DEFAULT 1 CHECK (active IN (0,1)), revision integer NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS enrol_owner (id integer PRIMARY KEY CHECK(id=1), code_hash text NOT NULL);
