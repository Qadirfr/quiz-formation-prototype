"""Private draft migration and CAS on the same disposable service as enrolment."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path

import pytest

from utils import db_runtime as db, learner_db as records, quiz_progress as draft


@pytest.mark.skipif(not os.environ.get("QUIZ_ACCESS_TEST_DSN"), reason="requires disposable PostgreSQL")
def test_private_progress(monkeypatch):
    from utils import session_db

    monkeypatch.setenv("APP_DATABASE_MODE", "postgres")
    monkeypatch.setenv("DATABASE_URL", os.environ["QUIZ_ACCESS_TEST_DSN"])
    root = Path(__file__).resolve().parents[1]
    with db.get_connection() as conn:
        assert conn.execute("SELECT current_database() AS name").fetchone()["name"] == "quiz_access_ci"
        bootstrap = not conn.execute("SELECT to_regclass('formation_stagiaires.learners') AS t").fetchone()["t"]
    # Also allow this test to be run alone against a fresh service.
    if bootstrap:
        records.init_learner_db.cache_clear()
        session_db.init_session_db.cache_clear()
        records.init_learner_db()
        session_db.init_session_db()
        with db.get_connection() as conn:
            for role in ("anon", "authenticated"):
                if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
                    conn.execute("CREATE ROLE " + role)
            conn.execute((root / "deployment/learner_access.sql").read_text().replace(
                r"\ir ../utils/enrol_schema.sql", (root / "utils/enrol_schema.sql").read_text()
            ))
    with db.get_connection() as conn:
        migration = (root / "deployment/quiz_progress.sql").read_text()
        conn.execute(migration)
        conn.execute(migration)
        assert not conn.execute("SELECT to_regclass('public.quiz_progress') AS t").fetchone()["t"]
        assert conn.execute("SELECT relrowsecurity FROM pg_class WHERE "
                            "oid='formation_stagiaires.quiz_progress'::regclass").fetchone()["relrowsecurity"]
        for role in ("anon", "authenticated"):
            assert not conn.execute(
                "SELECT has_table_privilege(%s,'formation_stagiaires.quiz_progress','SELECT,INSERT,UPDATE,DELETE') AS ok",
                (role,),
            ).fetchone()["ok"]

    quiz = {"quiz_title": "QCM", "questions": [{"type": "single_choice", "question": "Couleur ?",
            "options": ["Jaune", "Bleu", "Rouge"], "correct_answer": "B"} for _ in range(80)]}
    with db.learner_records():
        owner = records.create_or_get_learner("Pilote", "progress@example.invalid", "Test")["id"]
        other = records.create_or_get_learner("Autre", "other@example.invalid", "Test")["id"]
        with pytest.raises(PermissionError):
            draft.list_open_for_trainer()

    def launch(_):
        with db.learner_records():
            return draft.begin(owner, "quiz:81", 81, quiz)["attempt_id"]

    def checkpoint(i):
        with db.learner_records():
            try:
                draft.checkpoint(owner, aid, 0, {"0": {"choice": i}}, 1)
                return True
            except draft.Conflict:
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        aid, repeated = pool.map(launch, (0, 1))
        assert aid == repeated
        assert sum(pool.map(checkpoint, (0, 1))) == 1

    with db.learner_records(trainer=True):
        summary, = [r for r in draft.list_open_for_trainer() if r["attempt_id"] == aid]
        assert summary["learner_name"] == "Pilote" and summary["count"] == 1
        assert "snapshot" not in summary and "entries" not in summary
        with pytest.raises(PermissionError):
            draft.load(owner, aid, "quiz:81")
    with pytest.raises(PermissionError):
        draft.checkpoint(owner, aid, 1, {}, 0)

    with db.learner_records():
        assert draft.load(other, aid, "quiz:81") is None
        with pytest.raises(draft.Conflict):
            draft.checkpoint(other, aid, 1, {}, 2)
        with pytest.raises(draft.Conflict):
            draft.restart(other, aid, 1)
        assert draft.checkpoint(owner, aid, 1, {"0": None, "1": {"x": [None, 42]}}, 2) == 2
        assert draft.load(owner, aid, "quiz:81")["entries"] == {"1": {"x": [None, 42]}}
        answers = {str(i): "B" for i in range(80)}
        rev = draft.checkpoint(owner, aid, 2, answers, 79)
        assert draft.begin(owner, "quiz:81", 81, {"quiz_title": "Édité"})["quiz"] == quiz
        assert draft.list_open(owner, ["quiz:81"])[0]["count"] == 80
        results = [dict(question=q, question_index=i, user_answer="B", correct_answer="B",
                        is_correct=True, score=1) for i, q in enumerate(quiz["questions"], 1)]

        def submit(revision, level):
            records.submit_graded_attempt(aid, owner, "QCM", results, level, revision=revision)

        with pytest.raises(draft.Conflict):
            submit(rev - 1, str)
        with pytest.raises(ZeroDivisionError):
            submit(rev, lambda pct: pct / 0)
        assert draft.load(owner, aid, "quiz:81")["entries"] == answers
        assert not records.get_attempt_answers(aid)
        submit(rev, str)
        submit(rev, str)
        assert len(records.get_attempt_answers(aid)) == 80
        assert not draft.list_open(owner, ["quiz:81"])
        with pytest.raises(draft.Conflict):
            draft.checkpoint(owner, aid, rev, {}, 1)
        other_attempt = draft.begin(owner, "quiz:81", 81, quiz)
        assert other_attempt["attempt_id"] != aid
        draft.restart(owner, other_attempt["attempt_id"], 0)
        assert not draft.list_open(owner, ["quiz:81"])
        pre = draft.begin(owner, "pre", None, quiz)["attempt_id"]
        draft.checkpoint(owner, pre, 0, {"0": "A"}, 1)
        legacy = records.start_or_resume_learner_attempt(owner, "QCM")
        assert pre != legacy and legacy == records.start_or_resume_learner_attempt(owner, "QCM")
        records.submit_graded_attempt(legacy, owner, "QCM", results, str)
        assert draft.load(owner, pre, "pre")["entries"] == {"0": "A"}
        assert pre not in {a["id"] for a in records.get_attempts_summary(completed_only=True)}
        draft.restart(owner, pre, 1)
    with db.get_connection() as conn:
        assert not conn.execute("SELECT 1 FROM formation_stagiaires.quiz_progress WHERE learner_id=%s",
                                (owner,)).fetchone()
        assert conn.execute("SELECT 1 FROM formation_stagiaires.quiz_attempts WHERE id=%s",
                            (other_attempt["attempt_id"],)).fetchone()
        assert not conn.execute("SELECT 1 FROM public.quiz_attempts WHERE id=%s", (aid,)).fetchone()
