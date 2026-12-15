"""Resumable native Streamlit questions (bank and mixed legacy quizzes).

Use the original widgets and answer types. Only the displayed question is
mounted. Its server-created field state is saved alongside the answer, since
a partial ranking, for example, loses empty slots in the grading format.
"""
from __future__ import annotations

import json
from secrets import token_hex

import streamlit as st


# Only these fields owned by render_test_question may cross a session boundary.
# In particular, never persist buttons, component events or arbitrary session keys.
_TEXT = (
    "generic_answer", "short_answer", "long_answer", "test_answer",
    "point_allocation_justification", "priority_ranking_justification",
    "fill_blank_fallback", "self_assessment_fallback", "ordering_fallback",
)
_GROUPS = ("matching", "point_allocation", "priority_ranking", "ordering",
           "fill_blank", "self_assessment")
_CARDS = ("words", "matching_cards", "ordering_cards", "priority_cards",
          "priority_justification", "budget_justification", "scenario", "visual")


def _widget_names(attempt_id, slot):
    """Map storage labels to names scoped to one isolated rendering of an attempt."""
    prefix = f"attempt_{attempt_id}_question_{slot}_"
    single = {name: f"{name}_{slot}" for name in _TEXT}
    single.update({name: prefix + name for name in _CARDS})
    groups = {name: f"{name}_{slot}_" for name in _GROUPS}
    groups["budget_slider"] = prefix + "budget_slider_"
    return single, groups


def _restore(names, fields, question):
    single, groups = names
    for label, value in fields.items():
        name, sep, suffix = label.partition(":")
        if sep and name in groups:
            key = groups[name] + suffix
        elif not sep and name in single:
            key = single[name]
        else:
            continue
        if key not in st.session_state:
            st.session_state[key] = value

    # A default radio selection is not evidence that the learner chose A.
    if question.get("type") in ("single_choice", "true_false"):
        st.session_state.setdefault(single["test_answer"], None)


def _capture(names):
    single, groups = names
    result = {name: st.session_state[key] for name, key in single.items()
              if key in st.session_state}
    for key in st.session_state:
        for name, prefix in groups.items():
            if key.startswith(prefix):
                result[name + ":" + key[len(prefix):]] = st.session_state[key]
                break
    # Match the JSON representation read back on another device (integer map
    # keys become strings). Also detach mutable widget state from saved entries.
    return json.loads(json.dumps(result, ensure_ascii=False))


def _answered(value):
    if isinstance(value, dict):
        return any(_answered(item) for item in value.values())
    if isinstance(value, str):
        return bool(value.strip())
    return bool(value)


def render(progress, learner_id, render_question, interactive, complete):
    """Yield the original 1-based answer map only on an explicit final submit."""
    from utils.quiz_progress import Conflict
    from utils.resume_ui import checkpoint, leave

    questions = progress["quiz"]["questions"]
    total = len(questions)
    position = progress["position"]
    number = position + 1
    question = questions[position]
    saved = progress["entries"]
    old = saved.get(str(position))
    # Never reattach widget state left in this tab when re-opening an attempt.
    scope = progress.setdefault("_generic_scope", "resume_" + token_hex(12))
    names = _widget_names(progress["attempt_id"], f"{scope}_{number}")

    st.subheader(progress["quiz"]["quiz_title"])
    target = st.selectbox("Question à afficher", range(total), index=position,
                          format_func=lambda i: f"Question {i + 1} sur {total}",
                          key=f"{scope}_nav_{position}")
    _restore(names, old["fields"] if old else {}, question)
    answer = render_question(question, number, attempt_id=progress["attempt_id"], preview_key=scope)
    fields = _capture(names)
    # A missing image, for example, makes the renderer return an empty answer.
    # An unmodified widget must never silently erase a saved response.
    if old and fields == old["fields"]:
        entry = old
    elif _answered(answer):
        entry = {"answer": answer, "fields": fields}
    else:
        entry = None

    previous, following = st.columns(2)
    if previous.button("Précédente", key=f"{scope}_prev_{position}", disabled=not position):
        target = position - 1
    if following.button("Suivante", key=f"{scope}_next_{position}", disabled=number == total):
        target = position + 1

    changes = {str(position): entry} if old != entry else {}
    if changes or target != position:
        try:
            checkpoint(progress, learner_id, changes, target)
        except Conflict:
            st.warning("Cette tentative a changé ailleurs. Ta dernière saisie n’a pas été enregistrée.")
            if st.button("Revenir au menu pour recharger la copie", key=scope + "_reload"):
                leave()
            return None
        except Exception:
            st.error("Sauvegarde impossible. Garde cet onglet ouvert : ta dernière modification "
                     "n’a pas été enregistrée.")
            if st.button("Réessayer la sauvegarde", key=scope + "_retry"):
                st.rerun()
            return None
        if target != position:
            st.rerun()

    saved = progress["entries"]
    status = f"Progression enregistrée · {len(saved)} sur {total} questions renseignées"
    if any((key in _TEXT and key != "test_answer") or key.endswith("_justification")
           or key.startswith("fill_blank:") for key in fields):
        status += " · Pour enregistrer un texte, clique en dehors du champ."
    st.caption(status)
    if st.button("Quitter et reprendre plus tard", key=scope + "_leave"):
        leave()
        return None

    if number != total:
        return None
    answers = {i + 1: saved.get(str(i), {}).get("answer", "") for i in range(total)}
    pending = [str(n) for n, item in enumerate(questions, 1)
               if interactive(item) and not complete(item, answers[n])]
    if pending:
        st.warning("Termine les exercices interactifs avant de valider : " + ", ".join(pending))
    elif len(saved) != total:
        st.warning("Questions sans réponse : " + ", ".join(
            str(i + 1) for i in range(total) if str(i) not in saved))
    if st.button("Valider mes réponses", type="primary", key=scope + "_submit",
                 disabled=bool(pending)) and not pending:
        return answers
    return None
