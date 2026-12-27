"""One shared view for the workshop, question drafts and full trainer rehearsals.

The browser receives public prompts plus the corrections for locked cases only.
Only the final learner submission uses the existing, idempotent attempt writer.
"""
from hashlib import sha256
import json
import re
from pathlib import Path
from secrets import token_hex

import streamlit as st
import streamlit.components.v1 as components

from utils import question_ui
from utils import domain_player as player
from utils.atelier_feedback import feedback
from utils import decision_mode


WIDGET = Path(__file__).with_name("atelier_widget")
ATTEMPT = "_atelier_attempt"
REHEARSAL = "_atelier_rehearsal"
QUESTION = "_atelier_question"


# Original chapter titles describe the 40-case Domaine 1 sequence only.
_D1_CHAPTERS = (
    "Délimiter le traitement et les données utiles",
    "Choisir et justifier une base légale",
    "Contrôler les usages et les preuves",
    "Répondre aux personnes et vérifier les décisions",
)


def workshop_layout(quiz):
    """Use one public outline for navigation and reporting, regardless of record IDs."""
    questions = quiz["questions"]
    title = str(quiz.get("quiz_title") or "").strip()
    domains = {q["domain"].strip() for q in questions
               if isinstance(q.get("domain"), str) and q["domain"].strip()}
    question_domain = next(iter(domains)) if len(domains) == 1 else ""
    # A copied workshop may have a new quiz title but still retain the source
    # domain on its questions. Prefer explicit quiz-level metadata in that case.
    pattern = re.compile(r"\b(?:domaine|d)\s*0*(\d+)\b", re.IGNORECASE)
    domain, heading = "CDPO", title or question_domain or "CDPO"
    for label in (str(quiz.get("domain") or ""), title, question_domain):
        match = pattern.search(label)
        if not match:
            continue
        domain = f"Domaine {match[1]}"
        source = pattern.search(question_domain)
        if source and source[1] == match[1]:
            label, match = question_domain, source
        topic = label[match.end():].strip(" ·•—–-:|/")
        topic = re.split(r"\s*[—–·|]\s*atelier\b", topic, maxsplit=1, flags=re.IGNORECASE)[0]
        heading = "CDPO   /   " + domain + ("   •   " + topic if topic else "")
        break

    # No inferred subject labels for mixed sections or unfamiliar decks.
    n = len(questions)
    decision = decision_mode.has_decisions(quiz) or quiz.get("decision_workshop") is True
    if decision:
        scope = str(quiz.get("training_scope") or "CDPO")
        if domain == "CDPO":
            domain = scope
        heading = title or question_domain or scope
    original = not decision and domain == "Domaine 1" and n == 40 and len(domains) <= 1
    chapters = []
    for start in range(0, n, 10):
        end = min(start + 10, n)
        caption = f"Cas {start + 1} à {end}" if end > start + 1 else f"Cas {end}"
        if original:
            caption = _D1_CHAPTERS[start // 10]
        chapters.append({"title": caption, "start": start, "end": end})
    layout = {"heading": heading, "domain": domain, "chapters": chapters}
    if decision:
        layout["scope"] = scope
    return layout


def public_deck(questions, preview):
    shown = player.public_questions(questions)
    if preview:
        for q, view in zip(questions, shown):
            view.update(objective=q.get("learning_objective", ""),
                        source_id=q.get("source_bank_id", ""),
                        source_type=q.get("source_type", ""))
    return shown


def _validate_event(event, version, attempt_id):
    return (isinstance(event, dict) and event.get("version") == version
            and type(event.get("attempt_id")) is int and event["attempt_id"] == attempt_id
            and isinstance(event.get("request"), str) and 0 < len(event["request"]) <= 100)


def _mark(q, view, raw, evaluator):
    if not isinstance(raw, dict):
        raise ValueError("Vérifie ta réponse avant de la valider.")
    answer = {"unknown": raw.get("unknown"), "values": raw.get("values")}
    native = player._decode(q, view, answer)
    if view["mode"] == "image" and not answer["unknown"]:
        # Only the validated coordinates, not arbitrary fields sent with a point.
        answer["values"] = native["points"]
    result = player.evaluate(q, native, evaluator)
    mark = {**feedback(q, view, native, result), "answer": answer}
    if "decision" in q:
        extra = decision_mode.validate_response(q["decision"], raw.get("decision", {}), skipped=answer["unknown"])
        if not answer["unknown"]:
            answer["decision"] = extra
            mark["decision"] = decision_mode.describe(q["decision"], extra, result["is_correct"])
    elif "decision" in raw:
        raise ValueError("Cette question ne demande pas de justification.")
    return mark


def _first_open(marks, total, adding=None):
    return next((i for i in range(total) if i != adding and str(i) not in marks), total - 1)


def _restore(entries, questions, shown, evaluator):
    """Rebuild feedback once, only from the learner's committed answers."""
    if not isinstance(entries, dict):
        raise ValueError("Format des réponses incorrect.")
    marks = {}
    for key, raw in entries.items():
        i = int(key)
        if str(i) != key or not 0 <= i < len(questions):
            raise ValueError("Numéro de cas incorrect.")
        marks[key] = _mark(questions[i], shown[i], raw, evaluator)
    return marks


class _SaveError(Exception):
    pass


def _commit(progress, learner_key, key, answer, position):
    from utils.quiz_progress import Conflict
    from utils.resume_ui import checkpoint

    try:
        checkpoint(progress, learner_key, {key: answer}, position)
    except Conflict as exc:
        raise _SaveError("conflict") from exc
    except Exception as exc:
        raise _SaveError("retry") from exc


def process(event, state, questions, shown, evaluator, *, version, attempt_id, full_preview=False,
            progress=None, learner_key=None):
    """Apply one action. Always grade the locked server copy, never client feedback."""
    if not _validate_event(event, version, attempt_id):
        raise ValueError("L’atelier a changé. Rouvre la version actuelle.")
    marks = state["marks"]
    action = event.get("action")
    if progress is not None and attempt_id > 0:
        if progress["attempt_id"] != attempt_id or learner_key is None:
            raise ValueError("Tentative incorrecte.")
        if action == "leave":
            from utils.resume_ui import leave
            leave()
            return None
    if attempt_id == 0 and action == "close_preview":
        return True
    if attempt_id == 0 and action == "reset":
        marks.clear()
        return None
    if attempt_id > 0 and action == "finish":
        if len(marks) != len(questions):
            raise ValueError("Valide tous les cas avant d’enregistrer le bilan.")
        answers = {}
        for i, (q, view) in enumerate(zip(questions, shown)):
            raw = marks[str(i)]["answer"]
            answers[i + 1] = decision_mode.final_answer(q, raw, player._decode(q, view, raw))
        return answers
    i = event.get("index")
    if type(i) is not int or not 0 <= i < len(questions):
        raise ValueError("Sélectionne un cas de cet atelier.")
    # Only the trainer's saved rehearsal can request navigation to the
    # editor. The server supplies the question and never accepts a draft here.
    if action == "edit_question" and attempt_id == 0 and full_preview:
        return {"edit_index": i}
    if action != "mark":
        raise ValueError("Sélectionne un cas de cet atelier.")
    if str(i) in marks or (progress is not None and attempt_id > 0 and str(i) in progress["entries"]):
        # A retry cannot change an answer once its explanation has been shown.
        return None
    mark = _mark(questions[i], shown[i], event.get("answer"), evaluator)
    if progress is not None and attempt_id > 0:
        # No correction (or locked answer) until this one write is acknowledged.
        _commit(progress, learner_key, str(i), mark["answer"], _first_open(marks, len(questions), i))
        state["revision"] = progress["revision"]
    marks[str(i)] = mark
    return None


def render(quiz, evaluator, *, attempt_id=0, learner_key=None, index=None, progress=None):
    """A preview opens at an optional draft, in the same workshop layout."""
    preview = attempt_id == 0
    if preview:
        progress = None
    if progress is not None and (progress["attempt_id"] != attempt_id or learner_key is None):
        st.error("Cette progression ne correspond pas à la tentative ouverte.")
        return None
    full_preview = preview and index is None
    key = (QUESTION if index is not None else REHEARSAL) if preview else ATTEMPT
    questions = quiz["questions"]
    shown = public_deck(questions, preview)
    layout = workshop_layout(quiz)
    version = player.question_version(shown)
    # A change to a marking key in an editor draft invalidates its old feedback,
    # even if no visible prompt changed. The private digest stays on the server.
    identity = (attempt_id, learner_key, index, version, layout,
                sha256(json.dumps(questions, ensure_ascii=False, sort_keys=True).encode()).digest() if preview else None)
    revision = progress["revision"] if progress is not None else None
    previous = st.session_state.get(key, {})
    if previous.get("identity") != identity or previous.get("revision") != revision:
        marks = {}
        if progress is not None:
            try:
                marks = _restore(progress["entries"], questions, shown, evaluator)
            except (ValueError, KeyError, TypeError, IndexError):
                st.error("Impossible de relire la progression. Ne recommence pas le quiz : préviens ton formateur.")
                if st.button("Revenir aux quiz", key="atelier_reprise_retour"):
                    from utils.resume_ui import leave
                    leave()
                return None
        st.session_state[key] = dict(identity=identity, marks=marks, revision=revision,
                                     scope=token_hex(12), request="", error="")
    state = st.session_state[key]
    widget_key = "atelier_d1_" + state["scope"]
    event = state.get("pending") or st.session_state.get(widget_key)
    if event and isinstance(event, dict) and event.get("request") != state["request"]:
        state.pop("save_error", None)
        try:
            result = process(event, state, questions, shown, evaluator, version=version, attempt_id=attempt_id,
                             full_preview=full_preview, progress=progress, learner_key=learner_key)
        except _SaveError as exc:
            state["save_error"] = str(exc)
            state["error"] = ("La tentative a changé dans un autre onglet ou appareil. "
                              "Quitte et reprends l’atelier pour retrouver la version enregistrée."
                              if str(exc) == "conflict" else
                              "Enregistrement non confirmé. Ta réponse reste dans cet onglet.")
        except (ValueError, KeyError, TypeError, IndexError):
            state["error"] = "La réponse n’a pas été validée. Vérifie tes choix et réessaie."
        else:
            state["error"] = ""
            if result is not None:
                if preview:
                    st.session_state.pop(key, None)
                else:
                    # Keep the locked submission until SQL and report readback both succeed.
                    state["pending"] = event
                return result
        request = event.get("request")
        state["request"] = request if isinstance(request, str) and len(request) <= 100 else ""
    # Streamlit has a fixed toolbar. Leave room both on entry and when the
    # embedded view scrolls to the next case or its feedback.
    offset = "" if preview else ".stMain .block-container {padding-top: 4.25rem !important;}"
    st.html("<style>[data-testid='stMain'] {scroll-padding-top: 4.25rem;}" + offset + "</style>")
    component = components.declare_component("cdpo_atelier_d1", path=str(WIDGET))
    resume = {}
    if progress is not None:
        resume = dict(resumable=True, resume_at=_first_open(state["marks"], len(questions)),
                      save_error=state.get("save_error"))
    component(qa19=question_ui.identity(quiz), questions=shown, layout=layout, preview=preview, full_preview=full_preview,
              number=1 if index is None else index + 1, title=quiz.get("quiz_title", ""),
              marks=state["marks"], version=version, attempt_id=attempt_id, scope=state["scope"],
              request=state["request"], error=state["error"], key=widget_key, default=None, **resume)
    return None
