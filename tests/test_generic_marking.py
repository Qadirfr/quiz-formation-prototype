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
