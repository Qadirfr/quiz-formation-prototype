"""Edit the same scoring information the prepared-quiz player actually reads."""

import copy

import pytest

from utils.interactive_scenarios import evaluate_scenario
from utils.mark_generic import generic_mark, with_generic_mark
from utils.scenario_templates import example_rows as scenario_rows, rows_to_scenario_quiz
from utils.visual_hotspots import evaluate_visual
from utils.visual_templates import example_rows as visual_rows, rows_to_visual_quiz


def test_change_branch_can_award_partial_credit_and_preserves_destinations():
    q = rows_to_scenario_quiz(scenario_rows())["questions"][0]
    state = generic_mark(q)
    unchanged = copy.deepcopy(q)
    key = state["key"].copy()
    key[0] = 0.25
    new = with_generic_mark(q, {"key": key})
    path = [{"node_id": "S1", "choice_id": "A"}, {"node_id": "S2", "choice_id": "A"}]
    assert evaluate_scenario(q, {"path": path})["score"] == 1
    assert evaluate_scenario(new, {"path": path})["score"] == 0.625
    assert q == unchanged
    assert with_generic_mark(q, {"key": state["key"]}) is q
    key[1] = float("nan")
    with pytest.raises(ValueError):
        with_generic_mark(q, {"key": key})


def test_change_target_and_its_feedback_without_moving_hotspot():
    q = rows_to_visual_quiz(visual_rows())["questions"][0]
    original = copy.deepcopy(q)
    state = generic_mark(q)
    i = next(i for i in range(len(state["options"])) if i not in state["key"])
    feedback = state["feedback"].copy()
    feedback[i] = "Zone retenue dans ce cas."
    new = with_generic_mark(q, {"key": [i], "feedback": feedback})
    zone = q["hotspots"][i]
    answer = {"points": [{"x": zone["x_pct"], "y": zone["y_pct"]}]}
    assert evaluate_visual(new, answer)["score"] == 1
    assert evaluate_visual(q, answer)["score"] == 0
    assert new["hotspots"][i]["feedback"] == feedback[i]
    assert q == original
    with pytest.raises(ValueError):
        with_generic_mark(q, {"key": []})


def test_change_fill_updates_structured_grading_and_keeps_other_holes_aliases():
    q = {"type": "fill_blank", "question": "Placer [...], puis [...].", "word_bank": ["A", "B", "C"],
         "blanks": [{"correct_answer": "A", "accepted_answers": ["A", "Une ancienne formulation"]},
                    {"correct_answer": "C", "accepted_answers": ["C", "Autre formulation"]}],
         "correct_answers": ["A", "C"], "correct_answer": "A | C"}
    state = generic_mark(q)
    assert with_generic_mark(q, {"key": state["key"], "aliases": state["aliases"]}) is q
    new = with_generic_mark(q, {"key": [1, 2]})
    assert new["correct_answers"] == ["B", "C"]
    assert new["blanks"][0] == {"correct_answer": "B", "accepted_answers": ["B"]}
    assert new["blanks"][1] == q["blanks"][1]
    with pytest.raises(ValueError):
        with_generic_mark(q, {"key": [1, 1]})


@pytest.mark.parametrize("q,expected", [
    ({"type": "matching", "pairs": [{"left": "A", "right": "1"}, {"left": "B", "right": "2"}]},
     {"A": "2", "B": "1"}),
    ({"type": "ordering", "ordering_items": [{"label": "A", "text": "Lire"}, {"label": "B", "text": "Signer"}],
      "correct_order": ["A", "B"]}, "B → A"),
])
def test_change_association_and_rank_uses_existing_options(q, expected):
    state = generic_mark(q)
    assert with_generic_mark(q, {"key": state["key"]}) is q
    assert with_generic_mark(q, {"key": [1, 0]})["correct_answer"] == expected
    with pytest.raises(ValueError):
        with_generic_mark(q, {"key": [1, 1]})


def test_generic_controls_submit_the_new_order_in_the_form():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_string("""
import streamlit as st
from utils.mark_generic_ui import render_generic_mark
q = {"type":"ordering","ordering_items":[{"label":"A","text":"Lire"},{"label":"B","text":"Signer"}],
     "correct_order":["A","B"]}
with st.form("questions"):
    value = render_generic_mark(q,"current")
    if st.form_submit_button("Enregistrer"):
        st.session_state["submitted"] = value
""").run()
    at.selectbox[0].set_value(1)
    at.selectbox[1].set_value(0)
    at.button[0].click().run()
    assert not at.exception
    assert at.session_state["submitted"] == {"key": [1, 0]}


def test_native_context_preserves_legacy_import_fields_and_media():
    from utils.generic_display_context import with_generic_context

    media = {"type": "image", "caption": "Plan"}
    context = {"label": "Observation", "description": "Pièce jointe", "media": media,
               "collapsible": False, "source": "Dossier"}
    original = {"question": "Quelle situation retenir ?", "case_study": context}
    assert with_generic_context(original, None) is original
    edits = {"text": "Pièce jointe", "collapsed": False}
    assert with_generic_context(original, edits) is original
    updated = with_generic_context(original, {"text": "Notes du dossier", "collapsed": True})
    assert updated["case_study"] == {**context, "description": "Notes du dossier",
                                     "collapsible": True, "expanded": False}
    assert original["case_study"]["description"] == "Pièce jointe"
    without_text = with_generic_context(updated, {"text": "", "collapsed": True})
    assert "description" not in without_text["case_study"]
    assert without_text["case_study"]["media"] == media
    assert with_generic_context({}, {"text": "", "collapsed": True}) == {}


def test_trainer_previews_and_saves_folded_context_using_the_native_player(monkeypatch, tmp_path, request):
    from pathlib import Path
    from secrets import token_urlsafe
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    from utils import database as db, learner_db, question_bank, session_db

    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "context.sqlite"))
    credential = token_urlsafe(24)
    monkeypatch.setenv("QUIZ_TRAINER_PASSWORD", credential)
    initializers = (db.init_quiz_history_db, learner_db.init_learner_db, session_db.init_session_db,
                    question_bank.init_question_bank_db)
    for initialize in initializers:
        initialize.cache_clear()
        request.addfinalizer(initialize.cache_clear)
    st.cache_resource.clear()
    request.addfinalizer(st.cache_resource.clear)
    question = {"type": "single_choice", "question": "Quel document retenir ?",
                "options": ["Le relevé", "Le registre"], "correct_answer": "B"}
    quiz_id = db.save_quiz({"questions": [question]}, title="Quiz de lecture")
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=45)
    at.secrets = {}
    at.run()
    at.text_input(key="login_trainer_password").input(credential)
    next(b for b in at.button if b.label == "Entrer comme formateur").click().run()
    assert not at.exception
    at.toggle(key=f"edit_quiz_{quiz_id}").set_value(True).run()
    context = "Le registre a été mis à jour hier."
    next(f for f in at.text_area if f.label == "Contexte repliable").input(context)
    next(b for b in at.button if b.label == "Aperçu stagiaire").click().run()
    assert not at.exception
    rendered = next(e for e in at.expander if e.label == "Lire le contexte")
    assert not rendered.proto.expanded
    assert any(item.value == context for item in rendered.markdown)
    assert db.load_quiz(quiz_id)["questions"] == [question]
    next(b for b in at.button if b.label == "Enregistrer pour les prochaines tentatives").click().run()
    assert not at.exception and not at.error
    saved = db.load_quiz(quiz_id)["questions"][0]
    assert saved == {**question, "context": {"title": "Lire le contexte", "text": context,
                                              "collapsible": True, "expanded": False}}
