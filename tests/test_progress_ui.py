"""Exercise the actual Streamlit login shell. All identities and results are fictitious."""
from pathlib import Path
import json
import secrets

import pytest

from utils import database, db_runtime, enrolment, learner_db, question_bank, session_db, written_exam

PAGE = "Tableau de bord CDPO"


def _launch():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=60)
    app.secrets = {}
    app.run()
    assert not app.exception
    return app


def _click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def _nav(app, label):
    return next(r for r in app.radio if r.label == label)


def _data(app):
    assert not app.exception
    frames = app.get("component_instance")
    assert len(frames) == 1
    return json.loads(frames[0].proto.json_args)["payload"]


@pytest.fixture
def example(monkeypatch, tmp_path):
    import streamlit as st
    trainer = secrets.token_urlsafe(24)
    staff = secrets.token_urlsafe(24)
    for k, v in {
        "APP_DATABASE_MODE": "sqlite", "SQLITE_DB_PATH": str(tmp_path / "test.sqlite"),
        "QA_PROGRESS_V241": "1", "QA_PROGRESS_TEST_LOGINS": "demo-test",
        "QUIZ_TRAINER_PASSWORD": trainer, "QUIZ_RESUME_ENABLED": "0", "QCM80_ENABLED": "0",
    }.items():
        monkeypatch.setenv(k, v)
    st.cache_resource.clear()
    init = (database.init_quiz_history_db, learner_db.init_learner_db,
            question_bank.init_question_bank_db, session_db.init_session_db)
    for fn in init:
        fn.cache_clear()
    now = enrolment.today()
    enrolment.cohort_settings("CDPO", now, now, now, [])
    with written_exam._db(True) as run:
        qs = [{"number": 1, "domain": "Domaine 1", "title": "Compétence", "task": "Cas fictif", "points": 5}]
        run("INSERT INTO written_exams VALUES(?,?,?,?,?,?)",
            ("paper", "CDPO · Écrit", 180, written_exam.encode(qs), "[]", written_exam.digest(staff)))
    student = enrolment.invite("Adèle", "demo-person", "CDPO")
    enrolment.invite("Ben", "demo-b", "CDPO")
    enrolment.invite("Essai", "demo-test", "CDPO")
    account = enrolment.account("demo-person", code=student)
    with db_runtime.learner_records():
        learner = learner_db.create_or_get_learner("Adèle", "demo-person", "CDPO")
        a = learner_db.start_attempt(learner["id"], 888, "CDPO · Examen blanc QCM")
        learner_db.save_attempt_result(a, 1, dict(question="Private content", domain="D1",
            subdomain="Droits des personnes"), "secret-answer", "secret-key", True, 1)
        learner_db.finish_attempt(a, 1, 1, 100, "-")
    with written_exam._db(True) as run:
        run("""INSERT INTO written_copies(id,exam,login,token_hash,limits,state,answers,scratch,marks,
               submitted_at,published_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            ("private-id", "paper", account["login"],
             written_exam.digest(enrolment.written_token(account, "paper")), "[0]", "published",
             '{"1":"private draft"}', '{"1":"private scratch"}', '{"1":{"score":4,"comment":"private"}}',
             "2026-03-01T10:00:00Z", "2026-03-02T10:00:00Z"))
    yield trainer, student, staff, account
    st.cache_resource.clear()
    for fn in init:
        fn.cache_clear()


def test_integrated_role_boundary_and_code_lock(example):
    trainer, student, staff, account = example
    t = _launch()
    t.text_input(key="login_trainer_password").input(trainer)
    _click(t, "Entrer comme formateur")
    _nav(t, "Espace de travail").set_value(PAGE).run()
    locked = _data(t)
    assert locked["role"] == "trainer" and locked["writtenLocked"]
    assert [m["name"] for m in locked["people"]] == ["Adèle", "Ben"]
    assert [a["stage"] for a in locked["people"][0]["attempts"]] == [2]
    for code in ("wrong", staff):
        next(i for i in t.text_input if i.label == "Code formateur de l’épreuve").input(code)
        _click(t, "Déverrouiller")
        if code != staff:
            assert _data(t) == locked
    correct = _data(t)
    assert not correct["writtenLocked"]
    assert [a["score"] for a in correct["people"][0]["attempts"] if a["stage"] == 3] == [4]
    _click(t, "Verrouiller")
    assert _data(t) == locked
    t.multiselect[0].set_value([1, 2]).run()
    assert len(_data(t)["people"]) == 1
    t.checkbox[0].check().run()
    assert len(_data(t)["people"]) == 1 and not t.multiselect
    assert "Adèle" not in json.dumps(_data(t), ensure_ascii=False)
    t.checkbox[0].uncheck().run()
    assert len(_data(t)["people"]) == 1

    user = _launch()
    user.text_input(key="login_learner_email").input("demo-person")
    user.text_input(key="login_learner_code").input(student)
    _click(user, "Entrer comme apprenant")
    _nav(user, "Navigation").set_value(PAGE).run()
    personal = _data(user)
    assert personal["role"] == "learner" and personal["people"] == correct["people"][:1]
    raw = json.dumps([personal, correct])
    assert not any(key in raw for key in ["demo-", "secret-answer", "secret-key", "private",
                                             student, trainer, staff, account["paper_key"]])
    enrolment.change_access(account["login"], account["revision"], "disable")
    user.run()
    assert not user.get("component_instance") and user.text_input(key="login_learner_email")


def test_switch_off_does_not_replace_old_reports(example, monkeypatch):
    trainer, student, _, _ = example
    monkeypatch.setenv("QA_PROGRESS_V241", "0")
    t = _launch()
    t.text_input(key="login_trainer_password").input(trainer)
    _click(t, "Entrer comme formateur")
    assert PAGE not in _nav(t, "Espace de travail").options
    user = _launch()
    user.text_input(key="login_learner_email").input("demo-person")
    user.text_input(key="login_learner_code").input(student)
    _click(user, "Entrer comme apprenant")
    assert PAGE not in _nav(user, "Navigation").options
    assert any(h.value == "Mes résultats et restitutions" for h in user.subheader)
