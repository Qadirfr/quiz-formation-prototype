"""Authenticated entry, entitlement and report contracts for resumable MCQs."""
import json
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from utils import database, domain_player, enrolment, learner_db, question_bank, quiz_progress, session_db


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


@pytest.fixture
def exam(monkeypatch, tmp_path, request):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "exam.sqlite"))
    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "true")
    for reset in (st.cache_resource.clear, database.init_quiz_history_db.cache_clear,
                  learner_db.init_learner_db.cache_clear, question_bank.init_question_bank_db.cache_clear,
                  session_db.init_session_db.cache_clear):
        reset()
        request.addfinalizer(reset)
    # No special quiz ID, no case_id, and a separate abstention as in the catalog.
    quiz = dict(quiz_title="CDPO – Examen blanc QCM", questions=[
        dict(type="single_choice", question=f"Question {i} ?", correct_answer="B",
             options=["Un", "Deux", "Trois", "Je ne sais pas encore."],
             explanation="Correction confidentielle") for i in range(1, 81)
    ])
    qid = database.save_quiz(quiz)
    today = enrolment.today()
    enrolment.cohort_settings("Essai", today, today, today, [f"quiz:{qid}"])
    codes = {name: enrolment.invite(name, name, "Essai") for name in ("alpha", "beta")}

    def login(name="alpha"):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=45)
        app.secrets = {}
        app.run()
        app.text_input(key="login_learner_email").input(name)
        app.text_input(key="login_learner_code").input(codes[name])
        click(app, "Entrer comme apprenant")
        return app
    return login, qid


def test_new_device_uses_original_quiz_then_exactly_one_final_score(exam, monkeypatch):
    login, qid = exam
    app = login()
    click(app, "Démarrer ce quiz")
    progress = app.session_state["_learner_progress"]
    aid, owner = progress["attempt_id"], progress["_owner"]
    args = json.loads(app.get("component_instance")[0].proto.json_args)
    assert len(args["questions"]) == 80
    assert all(q["options"] == ["Un", "Deux", "Trois"] for q in args["questions"])
    assert "correct_answer" not in json.dumps(args) and "confidentielle" not in json.dumps(args)
    response = {"0": {"unknown": False, "values": [1]}}
    quiz_progress.checkpoint(owner, aid, 0, response, 1)
    assert not learner_db.get_attempts_summary(completed_only=True)
    assert not learner_db.get_attempts_for_learner_email("alpha", completed_only=True)
    assert not any(b.label == "Reprendre" for b in login("beta").button)
    changed = database.load_quiz(qid)
    changed["questions"][0].update(question="Texte modifié ?", correct_answer="C")
    database.update_saved_quiz(qid, changed)
    app = login()
    assert not any(b.label == "Démarrer ce quiz" for b in app.button)
    click(app, "Reprendre")
    args = json.loads(app.get("component_instance")[0].proto.json_args)
    assert args["attempt_id"] == aid
    assert args["resume"]["entries"] == response and args["resume"]["position"] == 1
    assert "Texte modifi" not in json.dumps(args)
    # Simulate the player's already-validated native response map. The actual
    # decoding/validation (including abstention) is covered by test_resume_classic.
    monkeypatch.setattr(domain_player, "render", lambda *a, **kw: {
        i: ("B" if i <= 76 else "D") for i in range(1, 81)
    })
    app.run()
    assert not app.exception and len(app.error) == 4  # Four incorrect answers in the report.
    result, = learner_db.get_attempts_summary(completed_only=True)
    assert result["id"] == aid and result["score"] == 76 and result["max_score"] == 80
    assert len(learner_db.get_attempt_answers(aid)) == 80
    assert not quiz_progress.list_open_for_trainer()
    assert not any(b.label == "Reprendre" for b in login().button)
    assert database.load_quiz(qid) == changed


def test_closed_activity_cannot_be_resumed_until_reopened(exam):
    login, qid = exam
    app = login()
    click(app, "Démarrer ce quiz")
    aid = app.session_state["_learner_progress"]["attempt_id"]
    today = enrolment.today()

    def update(activities):
        revision = enrolment.cohorts()[0]["revision"]
        enrolment.cohort_settings("Essai", today, today, today, activities, revision)
        app.run()
        assert not app.exception

    update(["pre"])
    assert not app.get("component_instance") and not any(b.label == "Reprendre" for b in app.button)
    assert any(b.label == "Tester le pré-assessment CDPO" for b in app.button)
    update([f"quiz:{qid}"])
    click(app, "Reprendre")
    assert app.session_state["_learner_progress"]["attempt_id"] == aid


def test_disabled_and_missing_storage_do_not_start_hidden_attempt(exam, monkeypatch):
    login, _ = exam

    def unavailable(*a, **kw):
        raise RuntimeError("internal detail")

    monkeypatch.setattr(quiz_progress, "list_open", unavailable)
    app = login()
    assert app.error and "internal detail" not in app.error[0].value
    assert not any(b.label == "Démarrer ce quiz" for b in app.button)
    assert not learner_db.get_attempts_summary()
    monkeypatch.delenv("QUIZ_RESUME_ENABLED")
    app = login()
    assert not app.error and any(b.label == "Démarrer ce quiz" for b in app.button)
    assert "_learner_progress" not in app.session_state


def test_preassessment_as_catalog_item_keeps_its_own_access_grant(exam):
    from utils import cdpo_preassessment as pre

    login, qid = exam
    source = {"quiz_title": "CDPO – Pré-assessment", "questions": [
        dict(type="single_choice", case_id=case_id, domain="Test", subdomain="Sujet",
             question="Sélectionner ?", correct_answer="B", options=["Un", "Deux", "Trois"],
             explanation="Correction confidentielle", learning_objective="Appliquer",
             cognitive_level="Application", competency="Contrôle")
        for case_id in pre.CASE_IDS
    ]}
    database.update_saved_quiz(qid, source)
    app = login()
    click(app, "Démarrer ce quiz")
    progress = app.session_state["_learner_progress"]
    assert progress["activity"] == f"quiz:{qid}"
    assert progress["quiz"]["_pre_reader"] is True
    quiz_progress.checkpoint(progress["_owner"], progress["attempt_id"], 0,
                             {"0": {"unknown": False, "values": [1]}}, 1)
    app = login()
    click(app, "Reprendre")
    component, = app.get("component_instance")
    assert component.proto.component_name.endswith("cdpo_resume")
    args = json.loads(component.proto.json_args)
    assert len(args["questions"]) == 20 and args["resume"]["position"] == 1
    assert "confidentielle" not in component.proto.json_args
    assert all("key" not in q for q in args["questions"])


def test_switch_off_does_not_add_a_zero_grade_and_reactivation_keeps_draft(exam, monkeypatch):
    login, qid = exam
    app = login()
    click(app, "Démarrer ce quiz")
    progress = app.session_state["_learner_progress"]
    aid, owner = progress["attempt_id"], progress["_owner"]
    choice = {"0": {"unknown": False, "values": [1]}}
    quiz_progress.checkpoint(owner, aid, 0, choice, 1)

    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "0")
    app = login()
    assert not any(b.label == "Reprendre" for b in app.button)
    app.radio(key="learner_page_v21_4").set_value("Mes résultats et restitutions").run()
    assert not app.exception
    assert any("Aucun résultat enregistré" in w.value for w in app.warning)
    assert not any(r.key == "learner_results_view_v24" for r in app.radio)
    assert not learner_db.get_attempt_answers(aid)
    assert quiz_progress.load(owner, aid, f"quiz:{qid}")["entries"] == choice
    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "1")
    app = login()
    click(app, "Reprendre")
    saved = app.session_state["_learner_progress"]
    assert saved["attempt_id"] == aid and saved["entries"] == choice and saved["position"] == 1
