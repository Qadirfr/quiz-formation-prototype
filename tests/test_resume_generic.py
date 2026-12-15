"""Resumable native questions, including a real learner flow on isolated SQLite."""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from utils import database, enrolment, learner_db, question_bank, quiz_progress, resume_generic, session_db


def _button(app, label):
    return next(button for button in app.button if button.label == label)


def _click(app, label):
    _button(app, label).click().run()
    assert not app.exception


@pytest.fixture
def login(monkeypatch, tmp_path, request):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "practice.sqlite"))
    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "1")
    for reset in (st.cache_resource.clear, database.init_quiz_history_db.cache_clear,
                  learner_db.init_learner_db.cache_clear, question_bank.init_question_bank_db.cache_clear,
                  session_db.init_session_db.cache_clear):
        reset()
        request.addfinalizer(reset)
    items = [dict(label="A", text="Alpha"), dict(label="B", text="Bravo")]
    quiz = dict(quiz_title="Entraînement mixte", questions=[
        dict(type="single_choice", question="Choix ?", options=["Un", "Deux", "Trois"],
             correct_answer="B", explanation="Correction confidentielle"),
        dict(type="priority_ranking", question="Classer", items=items, require_justification=False),
        dict(type="point_allocation", question="Budget", items=items, total_points=5,
             require_justification=False),
        dict(type="short_answer", question="Réponse libre", correct_answer="Exemple"),
    ])
    quiz_id = database.save_quiz(quiz)
    today = enrolment.today()
    enrolment.cohort_settings("Essai", today, today, today, [f"quiz:{quiz_id}"])
    code = enrolment.invite("Stagiaire", "mixte", "Essai")

    def connect():
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=45)
        app.secrets = {}
        app.run()
        app.text_input(key="login_learner_email").input("mixte")
        app.text_input(key="login_learner_code").input(code)
        _click(app, "Entrer comme apprenant")
        return app

    return connect


def test_generic_legacy_widgets_resume_on_a_new_device_then_submit(login):
    app = login()
    _click(app, "Démarrer ce quiz")
    p = app.session_state["_learner_progress"]
    attempt_id = p["attempt_id"]
    radio = next(r for r in app.radio if r.label == "Choisis une réponse")
    assert radio.value is None and not p["entries"]
    radio.set_value("B. Deux").run()
    _click(app, "Suivante")
    _click(app, "＋ Bravo")
    _click(app, "Suivante")
    app.slider[0].set_value(3).run()
    assert not learner_db.get_attempt_answers(attempt_id)
    _click(app, "Quitter et reprendre plus tard")

    app = login()
    _click(app, "Reprendre")
    p = app.session_state["_learner_progress"]
    assert p["attempt_id"] == attempt_id and p["position"] == 2
    assert [s.value for s in app.slider] == [3, 0]
    app.slider[1].set_value(2).run()
    _click(app, "Suivante")
    assert _button(app, "Valider mes réponses").disabled  # a priority card is still missing
    app.text_area[0].input("Exemple").run()
    revision = p["revision"]
    app.run()
    assert p["revision"] == revision
    assert all("Correction confidentielle" not in m.value for m in app.markdown)
    app = login()
    _click(app, "Reprendre")
    assert app.text_area[0].value == "Exemple"
    go = next(s for s in app.selectbox if s.label == "Question à afficher")
    go.select(0).run()
    assert next(r for r in app.radio if r.label == "Choisis une réponse").value == "B. Deux"
    _click(app, "Suivante")
    _click(app, "＋ Alpha")
    _click(app, "Suivante")
    _click(app, "Suivante")
    assert not learner_db.get_attempt_answers(attempt_id)
    _click(app, "Valider mes réponses")
    answers = learner_db.get_attempt_answers(attempt_id)
    assert len(answers) == 4 and answers[0]["is_correct"]
    assert "Exemple" in answers[3]["user_answer_json"]


def test_generic_save_failure_retry_clear_and_stale_device(login, monkeypatch):
    app = login()
    _click(app, "Démarrer ce quiz")
    go = next(s for s in app.selectbox if s.label == "Question à afficher")
    go.select(3).run()
    p = app.session_state["_learner_progress"]
    with monkeypatch.context() as m:
        def fail(*args):
            raise OSError("private detail")

        m.setattr(quiz_progress, "checkpoint", fail)
        app.text_area[0].input("Essai").run()
        assert app.error and "private detail" not in app.error[0].value
        assert not p["entries"]
    _click(app, "Réessayer la sauvegarde")
    assert p["entries"]["3"]["answer"] == "Essai"
    app.text_area[0].input("").run()
    assert not p["entries"]
    other = login()
    _click(other, "Reprendre")
    other.text_area[0].input("Version récente").run()
    app.text_area[0].input("Onglet périmé").run()
    assert any("changé ailleurs" in w.value for w in app.warning)
    _click(app, "Revenir au menu pour recharger la copie")
    _click(app, "Reprendre")
    assert app.text_area[0].value == "Version récente"


def test_only_native_field_state_crosses_device_boundaries(monkeypatch):
    state = {
        "attempt_8_question_x_visual": [{"x": 0.0, "y": 17.4}],
        "attempt_8_question_x_visual_last_click": "event",
        "attempt_8_question_x_words": {"placed": {1: 0}, "active": 2},
        "attempt_8_question_x_scenario": [{"node": "start", "choice": "C"}],
        "attempt_8_question_x_matching_cards": {"matches": {0: 1}, "chosen": 1},
        "attempt_8_question_x_matching_cards_left_0": True,
        "fill_blank_x_2": "Terme",
        "priority_ranking_x_1": "B",
        "short_answer_y": "Autre tentative",
        "login_learner_code": "Secret",
    }
    monkeypatch.setattr(st, "session_state", state)
    saved = resume_generic._capture(resume_generic._widget_names(8, "x"))
    assert set(saved) == {"visual", "words", "scenario", "matching_cards",
                          "fill_blank:2", "priority_ranking:1"}
    state.clear()
    saved["login_learner_code"] = "unexpected"
    resume_generic._restore(resume_generic._widget_names(8, "y"), saved, {})
    assert state["attempt_8_question_y_words"]["placed"] == {"1": 0}
    assert state["attempt_8_question_y_matching_cards"]["matches"] == {"0": 1}
    assert state["fill_blank_y_2"] == "Terme"
    assert "login_learner_code" not in state


def test_unavailable_illustration_does_not_clear_saved_points(monkeypatch):
    from unittest.mock import Mock
    from utils import resume_ui

    save = Mock()
    monkeypatch.setattr(resume_ui, "checkpoint", save)
    app = AppTest.from_string("""
import streamlit as st
from utils.resume_generic import render
from utils.interactive_lot2 import is_complete_decision

def image_error(*args, **kwargs):
    st.error("Illustration indisponible")
    return {"points": []}

render(st.session_state["copy"], 12, image_error, lambda q: True, is_complete_decision)
""")
    points = [{"x": 5.0, "y": 17.4}]
    question = dict(type="image_hotspots", hotspots=[dict(is_target=True)])
    app.session_state["copy"] = dict(
        attempt_id=7, position=0, quiz=dict(quiz_title="Image", questions=[question]),
        entries={"0": {"answer": {"points": points}, "fields": {"visual": points}}},
    )
    app.run()
    assert not app.exception and app.error
    save.assert_not_called()
