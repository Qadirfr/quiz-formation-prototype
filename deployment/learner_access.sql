-- Run with psql against the Quiz Formation database, using the application owner.
BEGIN;
CREATE SCHEMA IF NOT EXISTS formation_ecrite;
SET LOCAL search_path TO formation_ecrite,pg_catalog;
\ir ../utils/enrol_schema.sql
REVOKE ALL ON enrol_cohorts,enrol_accounts,enrol_owner FROM PUBLIC,anon,authenticated;
ALTER TABLE enrol_cohorts ENABLE ROW LEVEL SECURITY;
ALTER TABLE enrol_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE enrol_owner ENABLE ROW LEVEL SECURITY;

-- New enrolments have independent tables. Shared sequences keep attempt IDs unique in trainer reports.
CREATE SCHEMA IF NOT EXISTS formation_stagiaires;
CREATE SCHEMA IF NOT EXISTS formation_bilans;
REVOKE ALL ON SCHEMA formation_stagiaires,formation_bilans FROM PUBLIC,anon,authenticated;
DO $$
DECLARE item text;
BEGIN
    FOREACH item IN ARRAY ARRAY['learners','quiz_attempts','learner_answers','session_participants','session_answers']
    LOOP
        EXECUTE format('CREATE TABLE IF NOT EXISTS formation_stagiaires.%I (LIKE public.%I INCLUDING DEFAULTS INCLUDING CONSTRAINTS INCLUDING INDEXES)',item,item);
        EXECUTE format('ALTER TABLE formation_stagiaires.%I ENABLE ROW LEVEL SECURITY',item);
        EXECUTE format('CREATE OR REPLACE VIEW formation_bilans.%I WITH (security_invoker=true) AS SELECT * FROM public.%I UNION ALL SELECT * FROM formation_stagiaires.%I',item,item,item);
        EXECUTE format('REVOKE ALL ON formation_stagiaires.%I,formation_bilans.%I FROM PUBLIC,anon,authenticated',item,item);
    END LOOP;
END $$;
DO $$
DECLARE rel text; col text; parent text;
BEGIN
    FOR rel,col,parent IN VALUES ('quiz_attempts','learner_id','formation_stagiaires.learners'),
        ('learner_answers','attempt_id','formation_stagiaires.quiz_attempts'),
        ('session_participants','learner_id','formation_stagiaires.learners'),
        ('session_participants','session_id','public.training_sessions'),
        ('session_answers','learner_id','formation_stagiaires.learners'),
        ('session_answers','participant_id','formation_stagiaires.session_participants'),
        ('session_answers','session_id','public.training_sessions')
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid=format('formation_stagiaires.%I',rel)::regclass AND conname='ref_'||col) THEN
            EXECUTE format('ALTER TABLE formation_stagiaires.%I ADD CONSTRAINT %I FOREIGN KEY (%I) REFERENCES %s(id) ON DELETE CASCADE', rel,'ref_'||col,col,parent);
        END IF;
    END LOOP;
END $$;
COMMIT;
