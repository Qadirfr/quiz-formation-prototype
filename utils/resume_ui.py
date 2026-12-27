"""Orchestration for private, resumable practice. No answer key leaves the server."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import time
import streamlit as st

from utils import cdpo_preassessment as cdpo, domain_player, qcm80, quiz_progress as db
from utils.learner_db import get_attempt_answers, get_learner_attempt, submit_graded_attempt

_ACTIVE = "_learner_progress"


def checkpoint(progress, learner_id, changes, position):
    """Update the local receipt only *after* the durable, versioned write."""
    revision = db.checkpoint(learner_id, progress["attempt_id"], progress["revision"], changes, position)
    for key, value in changes.items():
        if value is None:
            progress["entries"].pop(key, None)
        else:
            progress["entries"][key] = value
    progress.update(position=position, revision=revision, updated_at=datetime.now(timezone.utc).isoformat())


def _clear():
    from utils.atelier_ui import ATTEMPT
    for key in (_ACTIVE, ATTEMPT, "attempt_activity", "cdpo_pilot_attempt", "cdpo_attempt_questions"):
        st.session_state.pop(key, None)
    st.session_state.active_attempt_id = None
    st.session_state.active_quiz_for_test = None


def leave():
    _clear()
    st.rerun()


def _open(progress, learner_id):
    _clear()
    progress["_owner"] = learner_id
    st.session_state[_ACTIVE] = progress
    st.session_state.last_completed_attempt_id = None
    st.rerun()


def start(learner_id, activity, quiz_id, quiz):
    """Do not fall back to a volatile attempt if persistence is unavailable."""
    if not quiz or not quiz.get("questions"):
        st.warning("Ce questionnaire est vide ou indisponible.")
        return
    try:
        # Keep the actual draw; don't duplicate trainer edit history or contact metadata.
        snapshot = {k: v for k, v in quiz.items()
                    if k not in ("presentation_history", "learner_email", "_pre_reader")}
        # A trainer may grant the prepared pre-assessment alone, without the
        # separate "pre" shortcut. Preserve that exact catalog entitlement.
        if quiz_id is not None and cdpo.is_prepared_pilot(quiz):
            snapshot = {"_pre_reader": True, "questions": cdpo.questions(source=quiz)}
        snapshot["quiz_title"] = quiz.get("quiz_title") or "Quiz sans titre"
        if quiz_id is not None and qcm80.enabled() and qcm80.candidate(snapshot):
            progress = db.begin(learner_id, activity, quiz_id, snapshot, exam_minutes=qcm80.minutes())
        else:
            progress = db.begin(learner_id, activity, quiz_id, snapshot)
    except Exception:
        st.error("Impossible d’ouvrir une tentative sauvegardée. Réessaie dans quelques instants.")
        return
    _open(progress, learner_id)


def start_pre(learner_id):
    try:
        items = cdpo.questions()
    except cdpo.PilotUnavailable as exc:
        st.warning(str(exc))
        return
    start(learner_id, "pre", None, {"quiz_title": cdpo.TITLE, "questions": items})


def _when(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m à %H:%M")


def _draft_controls(learner_id, row):
    attempt, activity = row["attempt_id"], row["activity"]
    name = f"draft_{attempt}_{row['revision']}"
    with st.container(border=True):
        st.write(row["title"])
        st.caption(f"{row['count']} / {row['total']} réponses enregistrées · {_when(row['updated_at'])}")
        left, right = st.columns(2)
        resume = left.button("Reprendre", key=name + "_resume", type="primary")
        if row.get("deadline"):
            end = datetime.fromtimestamp(row["deadline"], timezone.utc)
            right.caption(f"Fin le {_when(end.isoformat())} (Paris) · Le temps continue de s’écouler.")
            restart = False
        else:
            restart = right.checkbox("Recommencer", key=name + "_reset")
        if restart:
            st.warning("Recommencer efface la progression de cet essai, pas tes bilans terminés.")
            if st.button("Confirmer l’abandon de cet essai", key=name + "_confirm"):
                db.restart(learner_id, attempt, row["revision"])
                st.session_state["_progress_reset"] = True
                st.rerun()
        if resume:
            progress = db.load(learner_id, attempt, activity)
            if not progress:
                raise db.Conflict()
            _open(progress, learner_id)


def menu(learner_id, activities, mode):
    """Only show current entitlements; never fetch every historical quiz snapshot."""
    allowed = {k for k in activities if k == "bank"} if mode == "Banque de questions" else {
        k for k in activities if k == "pre" or k.startswith("quiz:")
    }
    try:
        drafts = db.list_open(learner_id, allowed)
        if any(row.get("deadline") and row["deadline"] <= time.time() for row in drafts):
            if qcm80.expire_due(learner_id=learner_id):
                st.info("Temps écoulé. Ton bilan est disponible dans « Mes résultats et restitutions ».")
            drafts = db.list_open(learner_id, allowed)
        if st.session_state.pop("_progress_reset", False):
            st.info("Essai abandonné. Tu peux maintenant démarrer une nouvelle tentative.")
        if drafts:
            st.subheader("Reprendre un entraînement")
            for row in drafts:
                _draft_controls(learner_id, row)
        return {row["activity"] for row in drafts}
    except db.Conflict as exc:
        st.warning(str(exc))
    except Exception:
        st.error("Sauvegarde temporairement indisponible. Aucun nouvel essai n’a été lancé.")
    if st.button("Actualiser les tentatives"):
        st.rerun()
    return None


def trainer_overview():
    # An explicit request avoids one extra database read on unrelated trainer actions.
    if not st.toggle("Voir les entraînements en cours", key="show_quiz_progress"):
        return
    try:
        from utils import nav_scope
        scope = nav_scope.active()
        rows = db.list_open_for_trainer()
        if scope:
            groups, modules = set(nav_scope.selection()), nav_scope.catalogue()
            rows = [row for row in rows if row["group_name"] in groups
                    and nav_scope.classify([row["activity"]], modules) == scope]
    except Exception:
        st.warning("Le suivi des entraînements est temporairement indisponible.")
        return
    if not rows:
        st.caption("Aucun entraînement en cours avec sauvegarde.")
        return
    st.dataframe([{"Stagiaire": row["learner_name"], "Promotion": row["group_name"],
                   "Quiz": row["title"], "Réponses": f"{row['count']} / {row['total']}",
                   "Dernier enregistrement (Paris)": _when(row["updated_at"])} for row in rows],
                 hide_index=True, width="stretch")


def route(quiz):
    """Use end-of-quiz marking for plain MCQs of any length, including mock exams."""
    mode = domain_player.reader(quiz)
    if mode:
        return mode
    items = quiz["questions"]
    if items and all(q.get("type") in ("single_choice", "true_false")
                     and not q.get("training_mode") and domain_player.can_show_question(q)
                     for q in items):
        return "classic"
    return "generic"


def _player_copy(quiz):
    # The classic widget uses case IDs for deterministic display. IDs created for
    # plain imported MCQs are not propagated to the bank, report or saved quiz.
    return {**quiz, "questions": [
        q if q.get("case_id") else {**q, "case_id": f"position-{i}"}
        for i, q in enumerate(quiz["questions"], 1)]}


def _grade_native(questions, answers, evaluate, player, normalize):
    results = []
    for i, q in enumerate(questions, 1):
        choice = answers[i]
        outcome = domain_player.evaluate(q, choice, evaluate) if player else evaluate(q, choice)
        snapshot = {**q, "domain_player": True} if player else normalize(q)
        results.append(dict(
            question_index=i, question=snapshot, user_answer=choice,
            correct_answer=outcome["correct_answer"], is_correct=outcome["is_correct"],
            score=outcome["score"], scorable=outcome.get("scorable", True),
            selected_feedback=outcome.get("selected_feedback", ""),
            correct_feedback=outcome.get("correct_feedback", ""),
        ))
    return results


def _render(progress, learner_id, evaluate, normalize, generic):
    if progress["activity"] == "pre" or progress["quiz"].get("_pre_reader"):
        from utils import resume_pre
        return resume_pre.render(progress, learner_id)
    quiz = progress["quiz"]
    mode = route(quiz)
    if mode == "invalid":
        st.warning("L’atelier est en cours de vérification. Préviens ton formateur.")
        if st.button("Revenir aux entraînements"):
            leave()
        return None
    if mode == "atelier":
        from utils import atelier_ui
        answers = atelier_ui.render(quiz, evaluate, attempt_id=progress["attempt_id"],
                                    learner_key=learner_id, progress=progress)
    elif mode == "classic":
        answers = domain_player.render(_player_copy(quiz), progress["attempt_id"],
                                       learner_key=learner_id, progress=progress)
    else:
        from utils import resume_generic
        answers = resume_generic.render(progress, learner_id, *generic)
    if answers is None:
        return None
    return _grade_native(quiz["questions"], answers, evaluate, mode != "generic", normalize)


def run(learner_id, activities, evaluate, recommend, report, normalize, generic):
    """Called only after revalidating this learner's account and active dates."""
    progress = st.session_state.get(_ACTIVE)
    if not progress:
        return False
    if progress.get("_owner") != learner_id or progress["activity"] not in activities:
        _clear()
        return False
    slot = st.empty()
    with slot.container():
        # A failed submit can be retried without triggering the component twice.
        # Select the reader from the saved receipt: a rollout must never start
        # a clock retroactively, or turn a timed draft into untimed practice.
        timed = "exam" in progress
        if timed:
            from utils import qcm80_ui
            signal = qcm80_ui.render(progress, learner_id)
            if signal == "leave":
                leave()
                return True
            if signal != "finish":
                return True
        else:
            results = progress.get("_pending")
            if results is None:
                results = _render(progress, learner_id, evaluate, normalize, generic)
            if results is None:
                return True
            progress["_pending"] = results
        attempt_id = progress["attempt_id"]
        try:
            if timed:
                qcm80.finish(learner_id, attempt_id, progress["activity"])
            else:
                submit_graded_attempt(attempt_id, learner_id, progress["quiz"]["quiz_title"], results,
                                      recommend, revision=progress["revision"])
            attempt = get_learner_attempt(attempt_id, learner_id)
            details = get_attempt_answers(attempt_id)
        except db.Conflict as exc:
            st.warning(str(exc))
            if st.button("Revenir à la dernière sauvegarde"):
                leave()
            return True
        except Exception:
            st.error("Le bilan n’a pas pu être confirmé. Garde cet onglet ouvert.")
            if st.button("Réessayer l’enregistrement", key=f"retry_progress_{attempt_id}"):
                st.rerun()
            return True
    slot.empty()
    _clear()
    st.session_state.last_completed_attempt_id = attempt_id
    st.success("Quiz terminé. Tu retrouveras ce bilan dans « Mes résultats et restitutions ».")
    st.button("Revenir aux entraînements", key=f"finished_progress_{attempt_id}")
    report(attempt, details, show_learner=False)
    return True
