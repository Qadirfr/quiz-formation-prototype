"""Read-only dashboard projections on synthetic invitations and historical grades."""
from datetime import timedelta
import os
from pathlib import Path

import pytest

from utils import db_runtime as db, enrolment, learner_db as records, quiz_progress
from utils.progress_quiz import learner_quiz_records, quiz_records


def _roster():
    today = enrolment.today()
    users = {}
    for cohort, names in (("Demo A", ["a", "b"]), ("Demo B", ["c"])):
        enrolment.cohort_settings(cohort, today, today, today + timedelta(days=4), ["quiz:1"])
        for login in names:
            code = enrolment.invite("Même prénom", login, cohort)
            account = enrolment.account(login, code=code)
            with db.learner_records():
                learner = records.create_or_get_learner("Même prénom", login, cohort)
            users[login] = (account, learner["id"])
    return users


@pytest.fixture
def roster(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "test.sqlite"))
    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "1")
    records.init_learner_db.cache_clear()
    yield _roster()
    records.init_learner_db.cache_clear()


def _grade(owner, quiz_id=1):
    attempt = records.start_attempt(owner, quiz_id, "CDPO • Démo")
    for i, (domain, name, mark) in enumerate([
        ("D2", "Sous-thème", 1), ("D2", "Sous-thème", 0), ("D3", "Sous-thème", 0),
        ("D1", "Non noté", None)
    ], 1):
        q = dict(domain=domain, subdomain=name, question="Sensible", explanation="Confidentiel")
        records.save_attempt_result(attempt, i, q, "Réponse privée", "Corrigé", mark, mark or 0)
    records.finish_attempt(attempt, 1, 3, 33.3, "niveau", manual_count=1)
    return attempt


def test_separate_same_titles_people_and_domains_preserve_zero_and_retries(roster):
    with db.learner_records():
        first = _grade(roster["a"][1], None)
        second = _grade(roster["a"][1])
        _grade(roster["b"][1])
        _grade(roster["c"][1])
        rows = learner_quiz_records(*roster["a"])
        assert [(r["attempt_id"], r["domain"], r["points"], r["possible"]) for r in rows] == [
            (first, "D2", 1, 2), (first, "D3", 0, 1), (second, "D2", 1, 2), (second, "D3", 0, 1)
        ]
        assert rows[0]["quiz_id"] is None
        assert set(rows[0]) == {
            "domain", "subdomain", "points", "possible", "attempt_id", "quiz_title", "quiz_id",
            "started_at", "finished_at", "score", "max_score", "login"
        }
    with db.learner_records(trainer=True):
        assert quiz_records("Demo A", logins=[]) == []
        assert quiz_records("Demo A", logins=["a", "a", "c"]) == rows
        assert {r["login"] for r in quiz_records("Demo A", logins=roster)} == {"a", "b"}
        assert not quiz_records("Demo A", logins=["x' OR 1=1 --"])


def test_scope_and_current_invitation_on_every_call(roster, monkeypatch):
    current, owner = roster["a"]
    with pytest.raises(PermissionError):
        quiz_records("Demo A", logins=["a"])
    with db.learner_records(trainer=True), pytest.raises(PermissionError):
        learner_quiz_records(current, owner)
    with db.learner_records():
        _grade(owner)
        with pytest.raises(PermissionError):
            quiz_records("Demo A", logins=["a"])
        assert not learner_quiz_records(current, roster["b"][1])
        assert not learner_quiz_records(dict(current, continuation_only=True), owner)
        assert not learner_quiz_records(dict(current, cohort="Demo B"), owner)
        assert not learner_quiz_records(None, owner)
        assert learner_quiz_records(dict(current, activities=set()), owner)
        today = enrolment.today()
        monkeypatch.setattr(enrolment, "today", lambda: today + timedelta(days=5))
        assert not learner_quiz_records(current, owner)
        monkeypatch.setattr(enrolment, "today", lambda: today)
        enrolment.change_access(current["login"], current["revision"], "renew")
        assert not learner_quiz_records(current, owner)
        enrolment.change_access(current["login"], current["revision"] + 1, "disable")
        assert not learner_quiz_records(dict(current, revision=current["revision"] + 2), owner)
    with db.learner_records(trainer=True):
        assert quiz_records("Demo A", logins=["a"])


def test_only_active_drafts_no_grade_no_answers_no_orphan(roster):
    account, owner = roster["a"]
    with db.learner_records():
        quiz = {"quiz_title": "CDPO", "questions": [{"answer": "secret"}]}
        records.start_attempt(owner, 1, "Orphelin")
        draft = quiz_progress.begin(owner, "quiz:1", 1, quiz)
        item, = learner_quiz_records(account, owner)
        assert item["attempt_id"] == draft["attempt_id"]
        assert all(item[key] is None for key in ("finished_at", "points", "possible", "score", "max_score"))
        assert "secret" not in repr(item)
        assert not learner_quiz_records(dict(account, activities=set()), owner)
    with db.learner_records(trainer=True):
        assert quiz_records("Demo A", logins=["a"]) == [item]
    with db.learner_records():
        quiz_progress.restart(owner, draft["attempt_id"], 0)
        assert not learner_quiz_records(account, owner)


def test_read_only_even_before_first_attempt_and_no_draft_schema(roster, monkeypatch, tmp_path):
    with db.learner_records():
        path = db.get_sqlite_path()
        before = path.read_bytes()
        assert learner_quiz_records(*roster["a"]) == []
        assert path.read_bytes() == before
        _grade(roster["a"][1])
        before = path.read_bytes()
        assert learner_quiz_records(*roster["a"])
        assert path.read_bytes() == before
        monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "empty.sqlite"))
        assert learner_quiz_records(*roster["a"]) == []
        assert not db.get_sqlite_path().exists()


def test_no_denominator_fabricated_when_detail_not_reconcilable(roster):
    with db.learner_records():
        owner = roster["a"][1]
        attempt = _grade(owner)
        records.finish_attempt(attempt, 2, 4, 50, "niveau")
        row, = learner_quiz_records(*roster["a"])
        assert row["points"] == 2 and row["possible"] == 4
        assert not row["domain"] and not row["subdomain"]


@pytest.mark.skipif(not os.environ.get("QUIZ_ACCESS_TEST_DSN"), reason="requires disposable PostgreSQL")
def test_postgres_public_pilot_and_private_identity_are_never_combined(monkeypatch):
    """Run after the private-learner-records migrations in the test job."""
    monkeypatch.setenv("APP_DATABASE_MODE", "postgres")
    monkeypatch.setenv("DATABASE_URL", os.environ["QUIZ_ACCESS_TEST_DSN"])
    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "1")
    with db.get_connection() as conn:
        assert conn.execute("SELECT current_database() AS name").fetchone()["name"] == "quiz_access_ci"
        if not conn.execute("SELECT to_regclass('formation_stagiaires.learners') AS t").fetchone()["t"]:
            pytest.skip("run test_enrolment_postgres first to prepare the private invitations")
        if not conn.execute("SELECT to_regclass('formation_stagiaires.quiz_progress') AS t").fetchone()["t"]:
            conn.execute((Path(__file__).resolve().parents[1] / "deployment/quiz_progress.sql").read_text())
        for schema in ("formation_stagiaires", "formation_ecrite"):
            for name in ("anon", "authenticated"):
                assert not conn.execute("SELECT has_schema_privilege(%s,%s,'USAGE') AS ok",
                                        (name, schema)).fetchone()["ok"]
    records.init_learner_db.cache_clear()
    try:
        roster = _roster()
        pilot = records.create_or_get_learner("Même prénom", "a", "Demo A")
        _grade(pilot["id"])
        with db.learner_records():
            owner = roster["a"][1]
            _grade(owner)
            _grade(roster["b"][1])
            quiz_progress.begin(owner, "quiz:1", 1, {"quiz_title": "CDPO", "questions": [{}]})
            personal = learner_quiz_records(*roster["a"])
            assert len(personal) == 3 and sum(not row["finished_at"] for row in personal) == 1
        with db.learner_records(trainer=True):
            assert quiz_records("Demo A", logins=["a", "c"]) == personal
    finally:
        records.init_learner_db.cache_clear()
