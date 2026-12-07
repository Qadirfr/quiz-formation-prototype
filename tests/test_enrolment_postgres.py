"""Integration against an empty, disposable database supplied by CI."""

import os
from pathlib import Path

import pytest


@pytest.mark.skipif(
    not os.environ.get("QUIZ_ACCESS_TEST_DSN"), reason="requires the disposable PostgreSQL service"
)
def test_new_records_are_private_and_trainer_reports_include_legacy(monkeypatch):
    from utils import database, learner_db, session_db, question_bank
    from utils.db_runtime import get_connection, learner_records
    from utils.enrolment import today, cohort_settings, invite, account

    monkeypatch.setenv("APP_DATABASE_MODE", "postgres")
    monkeypatch.setenv("DATABASE_URL", os.environ["QUIZ_ACCESS_TEST_DSN"])
    root = Path(__file__).resolve().parents[1]
    with get_connection() as conn:
        assert conn.execute("SELECT current_database() AS name").fetchone()["name"] == "quiz_access_ci"
        for role in ("anon", "authenticated"):
            conn.execute("CREATE ROLE " + role)
    for init in (
        database.init_quiz_history_db,
        learner_db.init_learner_db,
        session_db.init_session_db,
        question_bank.init_question_bank_db,
    ):
        init.cache_clear()
        init()
    with get_connection() as conn:
        conn.execute("GRANT SELECT ON ALL TABLES IN SCHEMA public TO anon")
        migration = (
            (root / "deployment/learner_access.sql")
            .read_text()
            .replace(r"\ir ../utils/enrol_schema.sql", (root / "utils/enrol_schema.sql").read_text())
        )
        conn.execute(migration)
    cohort_settings("CDPO", today(), today(), today(), ["pre"])
    code = invite("Camille", "camille", "CDPO")
    assert account("camille", code=code)
    historic = learner_db.create_or_get_learner("Pilote", "test-ecrit-02")
    learner_db.start_attempt(historic["id"], None, "Historique")
    sid = session_db.create_training_session("Séance", "SEANCE", [])
    with learner_records():
        person = learner_db.create_or_get_learner("Camille", "camille", "CDPO")
        learner_db.start_attempt(person["id"], None, "Privé")
        part = session_db.join_training_session(sid, person["id"])
        session_db.save_session_answer(sid, part["id"], person["id"], 1, {}, "A", "A", True, 1)
        assert len(learner_db.get_attempts_summary()) == 1
    with learner_records(trainer=True):
        assert len(learner_db.get_attempts_summary()) == 2
        assert session_db.list_session_participants(sid)[0]["email"] == "camille"
        assert len(session_db.list_session_answers(sid)) == 1
    with get_connection() as conn:
        assert not conn.execute("SELECT 1 FROM public.learners WHERE email='camille'").fetchone()
        assert not conn.execute("SELECT 1 FROM public.session_answers").fetchone()
        for table in ("formation_stagiaires.learners", "formation_bilans.session_answers"):
            assert not conn.execute(
                "SELECT has_table_privilege('anon', %s, 'select') AS ok", (table,)
            ).fetchone()["ok"]
        assert conn.execute(
            "SELECT has_table_privilege('anon','public.learners','select') AS ok"
        ).fetchone()["ok"]
