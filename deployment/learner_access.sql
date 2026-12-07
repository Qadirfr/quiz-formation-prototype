-- Run with psql against the Quiz Formation database, using the application owner.
BEGIN;
CREATE SCHEMA IF NOT EXISTS formation_ecrite;
SET LOCAL search_path TO formation_ecrite,pg_catalog;
\ir ../utils/enrol_schema.sql
REVOKE ALL ON SCHEMA formation_ecrite FROM PUBLIC,anon,authenticated;
REVOKE ALL ON enrol_cohorts,enrol_accounts,enrol_owner FROM PUBLIC,anon,authenticated;
ALTER TABLE enrol_cohorts ENABLE ROW LEVEL SECURITY;
ALTER TABLE enrol_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE enrol_owner ENABLE ROW LEVEL SECURITY;
DO $$
DECLARE item text;
BEGIN
    FOREACH item IN ARRAY ARRAY['learners','learner_answers','quiz_attempts','session_participants',
                                'session_answers','training_sessions','saved_quizzes','question_bank']
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',item);
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC,anon,authenticated',item);
    END LOOP;
END $$;
COMMIT;
