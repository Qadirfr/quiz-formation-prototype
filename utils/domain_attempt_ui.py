"""Submit the Domaine 1 player through the existing learner records and reports."""
import json

import streamlit as st

from utils import domain_player
from utils.interactive_scenarios import replay_path
from utils.learner_db import get_attempt_answers, get_learner_attempt, submit_graded_attempt
from utils.visual_hotspots import hit_zone


def run_attempt(quiz, attempt_id, learner, evaluator, recommend, report):
    answers = domain_player.render(quiz, attempt_id, learner_key=learner["id"])
    if answers is None:
        return
    results = []
    for index, question in enumerate(quiz["questions"], 1):
        choice = answers[index]
        evaluation = domain_player.evaluate(question, choice, evaluator)
        results.append({
            "question_index": index,
            "question": {**question, "domain_player": True},
            "user_answer": choice,
            "correct_answer": evaluation["correct_answer"],
            "is_correct": evaluation["is_correct"],
            "score": evaluation["score"],
            "selected_feedback": evaluation.get("selected_feedback", ""),
            "correct_feedback": evaluation.get("correct_feedback", ""),
        })
    try:
        submit_graded_attempt(attempt_id, learner["id"], quiz["quiz_title"], results, recommend)
        attempt = get_learner_attempt(attempt_id, learner["id"])
        details = get_attempt_answers(attempt_id)
    except Exception:
        st.error("Le bilan n’a pas pu être affiché. Tes réponses sont conservées dans cet onglet.")
        st.button("Réessayer", key=f"domain_retry_{attempt_id}")
        return
    st.session_state.last_completed_attempt_id = attempt_id
    st.session_state.active_attempt_id = None
    st.session_state.active_quiz_for_test = None
    st.success("Quiz terminé. Tu retrouveras ce bilan dans « Mes résultats et restitutions ».")
    report(attempt, details, show_learner=False)


def _read_answer(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def _answer_lines(question, value):
    kind = question["type"]
    if isinstance(value, str) and kind in ("single_choice", "true_false"):
        for i, option in enumerate(question.get("options", [])):
            if value == chr(65 + i):
                return [str(option)]
    if isinstance(value, list) and kind == "ordering":
        items = question.get("ordering_items") or question.get("items") or []
        labels = {item["label"]: item["text"] for item in items if isinstance(item, dict)}
        return [f"{i}. {labels.get(key, key)}" for i, key in enumerate(value, 1)]
    if isinstance(value, dict) and kind == "image_hotspots":
        zones = question.get("hotspots") or []
        return [(hit_zone(point, zones) or {}).get("label", "En dehors des zones identifiées")
                for point in value.get("points", [])]
    if isinstance(value, dict):
        return [f"{left} → {right}" for left, right in value.items()]
    if isinstance(value, list):
        return [str(part) for part in value]
    return [str(value)] if value is not None else []


def _scenario_summary(question, value):
    if not isinstance(value, dict):
        return _answer_lines(question, value), []
    path = replay_path(question, value.get("path"))
    chosen, expected = [], []
    for index, step in enumerate(path["history"], 1):
        chosen.append(f"{index}. {step['choice']['label']}")
        choices = step["node"]["choices"]
        best = max(float(choice["score"]) for choice in choices)
        options = [choice["label"] for choice in choices if float(choice["score"]) == best]
        expected.append(f"{index}. " + " / ".join(options))
    return chosen, expected


def render_answer_summary(question, record):
    selected = _read_answer(record["user_answer_json"])
    if question["type"] == "branching_scenario":
        chosen, expected = _scenario_summary(question, selected)
    else:
        chosen = _answer_lines(question, selected)
        expected = _answer_lines(question, _read_answer(record["correct_answer_json"]))
    for title, lines in (("Ta réponse", chosen), ("Réponse attendue", expected)):
        if any(line.strip() for line in lines):
            st.markdown(f"**{title}**")
            for line in lines:
                st.text(line)
