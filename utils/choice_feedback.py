"""Review the feedback attached to each choice of a generic QCM."""

from utils.choice_labels import choice_labels
from utils.question_schema import normalize_text


def _feedback_text(question, index, label):
    # Match the learner's lookup order, including older true/false imports.
    letter = chr(ord("A") + index)
    feedbacks = question.get("feedbacks")
    if isinstance(feedbacks, dict):
        if letter in feedbacks:
            return str(feedbacks[letter])
        word = normalize_text(label)
        alias = {"vrai": "VRAI", "true": "VRAI", "faux": "FAUX", "false": "FAUX"}.get(word)
        if alias in feedbacks:
            return str(feedbacks[alias])
    return str(question.get(f"feedback_{letter.lower()}") or "")


def render_choice_feedback(question, form_key, *, positions=None):
    import streamlit as st

    labels = choice_labels(question)
    values = [_feedback_text(question, i, label) for i, label in enumerate(labels)]
    if not labels or not (any(values) or question.get("feedbacks")):
        return None
    edits = {}
    with st.expander("Explications associées aux choix"):
        st.caption("Si tu changes la bonne réponse, vérifie aussi l’explication de chaque choix.")
        for visible, i in enumerate(positions if positions is not None else range(len(values))):
            value = values[i]
            letter = chr(ord("A") + visible)
            revised = st.text_area(f"Explication du choix {letter}", value=value, height=80,
                                   key=f"{form_key}_feedback_{i}")
            if revised != value:
                edits[i] = revised
    return edits or None


def with_choice_feedback(question, edits, *, original):
    if not edits:
        return question
    original_labels = choice_labels(original)
    if not isinstance(edits, dict) or not original_labels or len(choice_labels(question)) != len(original_labels):
        raise ValueError("Les explications doivent correspondre aux choix du QCM.")
    feedbacks = question.get("feedbacks")
    updated = dict(feedbacks) if isinstance(feedbacks, dict) else {}
    for i, value in edits.items():
        if type(i) is not int or not 0 <= i < len(original_labels) or not isinstance(value, str):
            raise ValueError("Cette explication ne correspond à aucun choix.")
        if value == _feedback_text(original, i, original_labels[i]):
            continue
        # A blank position explicitly overrides a historical word or feedback_a
        # fallback so the learner can receive the general correction instead.
        updated[chr(ord("A") + i)] = value if value.strip() else ""
    if updated == (feedbacks or {}):
        return question
    return {**question, "feedbacks": updated}
