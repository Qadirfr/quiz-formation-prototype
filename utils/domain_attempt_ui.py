"""Submit a validated training deck through the existing learner records and reports."""
import json

import streamlit as st

from utils import domain_player
from utils.interactive_scenarios import replay_path
from utils.learner_db import get_attempt_answers, get_learner_attempt, submit_graded_attempt
from utils.visual_hotspots import hit_zone


def run_attempt(quiz, attempt_id, learner, evaluator, recommend, report):
    player_slot = st.empty()
    workshop = domain_player.reader(quiz) == "atelier"
    with player_slot.container():
        if workshop:
            from utils import atelier_ui
            answers = atelier_ui.render(quiz, evaluator, attempt_id=attempt_id, learner_key=learner["id"])
        else:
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
    # Remove the pending component only after a successful submission and readback.
    player_slot.empty()
    if workshop:
        st.session_state.pop(atelier_ui.ATTEMPT, None)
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
    if kind == "fill_blank" and domain_player.workshop_mode(question) == "fill":
        if isinstance(value, dict):
            return [f"[{i}] {value.get(str(i), '')}" for i in range(1, len(value) + 1)]
        if isinstance(value, list):
            return [f"[{i}] {word}" for i, word in enumerate(value, 1)]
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
    mode = domain_player.workshop_mode(question)
    # A legacy domain snapshot also carries a complete marking graph. Show
    # a model answer on abstention without consulting or regrading today's quiz.
    if (not question.get("training_mode") and question.get("domain_player")
            and question.get("type") == "branching_scenario" and value == domain_player.UNKNOWN
            and domain_player.can_show_question(question)):
        mode = "scenario"
    if mode:
        if mode == "scenario" and not isinstance(value, dict):
            # Abstention has no visited path. Follow one full model answer
            # and include the context the learner did not see on that path.
            nodes = {n["id"]: n for n in question["scenario_nodes"]}
            current = question["scenario_start"]
            expected = []
            for index in range(1, len(nodes) + 1):
                node = nodes[current]
                best = max(node["choices"], key=lambda c: float(c["score"]))
                expected.append(f"{index}. {node['prompt']}\n→ {best['label']}")
                current = best["next"]
                if current == "END":
                    break
            return _answer_lines(question, value), expected
        if mode in ("multiple", "sort"):
            nodes = question["scenario_nodes"]
            if mode == "multiple":
                # The second branch omits the first choice, not necessarily a correct one.
                expected = [c["label"] for c in nodes[0]["choices"] if float(c["score"]) == 1]
            else:
                expected = [f"{n['prompt']} → {c['label']}" for n in nodes
                            for c in n["choices"] if float(c["score"]) == 1]
            if not isinstance(value, dict):
                return _answer_lines(question, value), expected
            history = replay_path(question, value.get("path"))["history"]
            chosen = [step["choice"]["label"] for step in history]
            if mode == "sort":
                chosen = [f"{step['node']['prompt']} → {label}" for step, label in zip(history, chosen)]
            return chosen, expected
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


def render_structured_correction(question, record):
    """Reuse the submitted workshop snapshot; never query or regrade the current quiz."""
    if not question.get("training_mode"):
        return False

    from html import escape
    from utils.atelier_feedback import selected_lines
    from utils.atelier_sections import correction_sections

    blocks = correction_sections(question)
    if not blocks or not domain_player.workshop_mode(question):
        return False
    answer = _read_answer(record.get("user_answer_json"))
    try:
        selected = selected_lines(question, answer)
    except (TypeError, ValueError, IndexError, KeyError, AttributeError):
        return False
    if not selected:
        return False
    colors = {"keyed": "#087766", "pitfall": "#ae600e", "practice": "#3366a3"}
    parts = []
    for block in [{"title": "Ta réponse", "body": "\n".join(selected), "kind": "selected"}, *blocks]:
        color = colors.get(block["kind"], "#486174")
        # No untrusted HTML, images or links from edited/imported corrections.
        parts.append(
            f'<section style="border-left:3px solid {color};padding:0 12px;margin:12px 0;overflow-wrap:anywhere;">'
            f'<strong style="color:{color}">{escape(block["title"])}</strong>'
            f'<div style="white-space:pre-line">{escape(block["body"])}</div></section>'
        )
    st.html("".join(parts))
    if question["type"] == "image_hotspots":
        from utils.visual_hotspots import render_visual_correction
        render_visual_correction(question, answer if isinstance(answer, dict) else {})
    if question.get("learning_objective"):
        st.text("Objectif pédagogique : " + str(question["learning_objective"]))
    if question.get("cognitive_level"):
        st.text("Compétence cognitive : " + str(question["cognitive_level"]))
    return True
