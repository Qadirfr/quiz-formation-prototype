"""V24.4: review only on private demo cohorts, including the Streamlit editor."""
from datetime import timedelta
import secrets
import time

import pytest

from utils import cohort_tools as tools, db_runtime, enrolment, learner_db, quiz_progress, written_exam

LABELS = {
    "pre": "Pré-assessment", "bank": "Entraînement libre",
    "quiz:1": "Quiz · Domaine 1", "quiz:2": "Quiz · Domaine 2",
    "session:4": "Session dirigée · Cas", "written:n2": "Écrit · Examen rédactionnel",
    "written:old": "Écrit · Archive · Ancienne version",
}


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "demo.sqlite"))
    monkeypatch.setenv("QA_COHORT_V244", "1")
    now = enrolment.today()
    dates = now, now + timedelta(days=4), now + timedelta(days=30)
    enrolment.cohort_settings("A", *dates, ["pre", "quiz:1", "session:4", "written:n2", "written:old", "quiz:99"])
    return dates


@pytest.fixture
def staff(monkeypatch, local):
    monkeypatch.setattr(tools.st, "session_state", {"trainer_proof": secrets.token_hex()})
    with db_runtime.learner_records(trainer=True):
        yield local


def test_template_filter_and_approval(staff):
    original = enrolment.cohorts()[0]
    enrolment.invite("Demo", "a", "A")
    assert tools._filter(LABELS, "Écrits", "REDACTIONNEL") == ["written:n2"]
    selection = tools._template(original, LABELS)
    assert selection == {"quiz:1", "pre", "written:n2"}
    plan = tools.review(None, "B", staff, selection, LABELS)
    check = tools.impact(plan)
    with pytest.raises(ValueError):
        tools.save(plan, check, LABELS, False, False)
    assert enrolment.cohorts() == [original]
    tools.save(plan, check, LABELS, True, False)
    assert not enrolment.accounts("B")
    assert enrolment.cohorts()[0] == original
    assert tools._activities(enrolment.cohorts()[1]) == selection
    with pytest.raises(ValueError):
        tools.save(plan, check, LABELS, True, False)


def test_refuse_stale_review_and_invalid_selection(staff):
    original = enrolment.cohorts()[0]
    for name, dates, selection in [("A", staff, ["quiz:42"]), ("B", staff, ["pre"]),
                                   ("A", staff[::-1], ["pre"]), ("A", staff, tools._activities(original))]:
        with pytest.raises(ValueError):
            tools.review(original, name, dates, selection, LABELS)
    plan = tools.review(original, "A", staff, ["quiz:2"], LABELS)
    check = tools.impact(plan)
    with pytest.raises(ValueError):
        tools.save(plan, check, LABELS, True, False)
    with pytest.raises(ValueError):
        tools.save(plan, check, dict(LABELS, **{"quiz:2": "Différent"}), True, True)
    enrolment.invite("Demo", "a", "A")
    with pytest.raises(ValueError):
        tools.save(plan, check, LABELS, True, True)
    fresh = tools.impact(plan)
    enrolment.cohort_settings("A", *staff, ["pre"], original["revision"])
    with pytest.raises(ValueError):
        tools.save(plan, fresh, LABELS, True, True)
    assert tools._activities(enrolment.cohorts()[0]) == {"pre"}


def test_trainer_context_required(local, monkeypatch):
    plan = tools.review(None, "B", local, ["pre"], LABELS)
    with db_runtime.learner_records(), pytest.raises(PermissionError):
        tools.impact(plan)
    with db_runtime.learner_records(trainer=True):
        monkeypatch.setattr(tools.st, "session_state", {})
        with pytest.raises(PermissionError):
            tools.impact(plan)
        monkeypatch.setenv("QA_COHORT_V244", "0")
        monkeypatch.setattr(tools.st, "session_state", {"trainer_proof": secrets.token_hex()})
        with pytest.raises(PermissionError):
            tools.impact(plan)


def test_protect_timed_and_saved_work(staff, request):
    invitation = enrolment.invite("Demo", "a", "A")
    account = enrolment.account("a", code=invitation)
    learner_db.init_learner_db.cache_clear()
    request.addfinalizer(learner_db.init_learner_db.cache_clear)
    with db_runtime.learner_records():
        person = learner_db.create_or_get_learner("Demo", "a", "A")
        draft = quiz_progress.begin(person["id"], "quiz:1", 1, {"quiz_title": "QCM", "questions": [{}]})
    with written_exam._db(True) as run:
        run("INSERT INTO written_exams VALUES(?,?,?,?,?,?)",
            ("n2", "CDPO", 180, "[]", "[]", written_exam.digest(secrets.token_hex())))
        run("INSERT INTO written_copies (id,exam,login,token_hash,limits) VALUES (?,?,?,?,?)",
            ("copy", "n2", "a", written_exam.digest(enrolment.written_token(account, "n2")), "[]"))
        run("INSERT INTO written_copies (id,exam,login,token_hash,limits,version) VALUES (?,?,?,?,?,?)",
            ("other", "n2", "a", written_exam.digest(secrets.token_hex()), "[]", 1))
        run("INSERT INTO written_timing (copy_id,started_at,deadline) VALUES (?,?,?)",
            ("copy", time.time() - 3, time.time() + 1800))
    original = enrolment.cohorts()[0]
    plan = tools.review(original, "A", staff, [], LABELS)
    check = tools.impact(plan)
    assert check == tools.Impact(active=1, drafts=2, timed=1)
    with pytest.raises(ValueError, match="chronométrée"):
        tools.save(plan, check, LABELS, True, True)
    assert enrolment.cohorts()[0] == original
    only_quiz = tools.review(original, "A", staff, ["written:n2"], LABELS)
    check = tools.impact(only_quiz)
    assert check == tools.Impact(active=1, drafts=1, timed=0)
    tools.save(only_quiz, check, LABELS, True, True)
    with db_runtime.learner_records():
        assert quiz_progress.load(person["id"], draft["attempt_id"], "quiz:1") is not None
    with written_exam._db() as run:
        assert run("SELECT state FROM written_copies").fetchone()["state"] == "draft"


def ui():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_string(f"""
import streamlit as st
from utils import db_runtime, enrol_ui, enrolment
st.session_state.trainer_proof = "test"
with db_runtime.learner_records(trainer=True):
    from utils import cohort_tools
    cohort_tools.editor({{g['name']: g for g in enrolment.cohorts()}}, lambda: {LABELS!r})
""", default_timeout=20).run()


def click(app, caption):
    next(b for b in app.button if b.label == caption).click().run()
    assert not app.exception


def test_ui_add_without_losing_hidden_and_old_assignments(local):
    app = ui()
    assert not app.exception
    app.toggle[0].set_value(True).run()
    assert not app.exception
    app.radio[0].set_value("Quiz").run()
    app.text_input[-1].input("domaine 2").run()
    app.multiselect[0].select("quiz:2").run()
    click(app, "Vérifier avant enregistrement")
    assert not app.exception
    before = enrolment.cohorts()[0]
    assert before["revision"] == 1
    app.checkbox[0].check()
    click(app, "Confirmer et enregistrer")
    after = enrolment.cohorts()[0]
    assert after["revision"] == 2, [w.value for w in app.error]
    assert tools._activities(after) == tools._activities(before) | {"quiz:2"}


def test_ui_create_from_template(local):
    app = ui()
    app.selectbox[0].select("").run()
    assert not app.exception
    app.text_input[0].input("B").run()
    app.selectbox[1].select("A").run()
    click(app, "Ajouter les activités (3)")
    click(app, "Vérifier avant enregistrement")
    app.checkbox[0].check()
    click(app, "Confirmer et enregistrer")
    assert app.selectbox[0].value == "B"
    assert tools._activities(enrolment.cohorts()[1]) == {"pre", "quiz:1", "written:n2"}


def test_ui_no_silent_restriction(local):
    app = ui()
    app.toggle[0].set_value(True).run()
    app.multiselect[0].unselect("quiz:1").run()
    click(app, "Vérifier avant enregistrement")
    app.checkbox[0].check()
    click(app, "Confirmer et enregistrer")
    assert app.error and enrolment.cohorts()[0]["revision"] == 1
    app.multiselect[0].select("quiz:2").run()
    assert not app.checkbox
    click(app, "Vérifier avant enregistrement")
    app.checkbox[0].check()
    app.checkbox[1].check()
    click(app, "Confirmer et enregistrer")
    items = tools._activities(enrolment.cohorts()[0])
    assert "quiz:1" not in items and "quiz:2" in items and "quiz:99" in items


def test_private_postgres_cohort_guard(monkeypatch):
    """Only on the isolated loopback training DB after the existing CI migrations."""
    import os
    dsn = os.getenv("QUIZ_ACCESS_TEST_DSN")
    if not dsn:
        pytest.skip("requires a disposable PostgreSQL service")
    from psycopg.conninfo import conninfo_to_dict
    config = conninfo_to_dict(dsn)
    loopback = {"127.0.0.1", "::1"}
    assert config["host"] in loopback and config["dbname"] == "quiz_access_ci"
    assert not {"service", "hostaddr"} & config.keys()
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    monkeypatch.setenv("APP_DATABASE_MODE", "postgres")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setenv("QA_COHORT_V244", "1")
    monkeypatch.setattr(tools.st, "session_state", {"trainer_proof": secrets.token_hex()})
    with db_runtime.get_connection() as conn:
        assert conn.info.hostaddr in loopback and conn.info.dbname == "quiz_access_ci"
        for table in ("formation_ecrite.written_timing", "formation_stagiaires.quiz_progress"):
            if not conn.execute("SELECT to_regclass(%s) AS t", (table,)).fetchone()["t"]:
                pytest.skip("run the enrolment, quiz progress and written CI migrations first")
    key = "test-cohort-" + secrets.token_hex(8)
    now = enrolment.today()
    dates = now, now + timedelta(days=4), now + timedelta(days=30)
    enrolment.cohort_settings(key, *dates, ["pre"])
    enrolment.invite("Sample", key, key)
    with db_runtime.learner_records():
        person = learner_db.create_or_get_learner("Sample", key, key)
        draft = quiz_progress.begin(person["id"], "pre", None, {"quiz_title": "QCM", "questions": [{}]})
    with db_runtime.learner_records(trainer=True):
        group = next(row for row in enrolment.cohorts() if row["name"] == key)
        plan = tools.review(group, key, dates, [], LABELS)
        check = tools.impact(plan)
        assert check == tools.Impact(active=1, drafts=1, timed=0)
        tools.save(plan, check, LABELS, True, True)
    with db_runtime.learner_records():
        assert quiz_progress.load(person["id"], draft["attempt_id"], "pre") is not None
