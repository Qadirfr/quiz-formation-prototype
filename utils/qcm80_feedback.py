"""Read-only correction for submitted exams. Never recompute a mark."""
import json
import re
import unicodedata


def _text(x):
    return x.strip() if isinstance(x, str) else ""


def _read(x):
    if isinstance(x, str) and x.startswith('"'):
        try:
            x = json.loads(x)
        except ValueError:
            pass
    return _text(x)


def _identity(text):
    # Ignore typographic differences, never numbers, operators or negation.
    return " ".join(unicodedata.normalize("NFC", text).casefold().replace("’", "'").split()).rstrip(".")


def _iso_day(q):
    return q.get("training_scope") == "ISO27001_LA" and q.get("iso_daily_v") == 1


def _iso_audit(q):
    return _iso_day(q) or (q.get("training_scope") == "ISO27001_LA" and q.get("iso_mock_v") == 1)


def iso_nonresponse_label(question, record):
    """Distinguish a deliberate ISO pass from a timed exam omission on the saved copy."""
    if (not isinstance(question, dict) or question.get("training_scope") != "ISO27001_LA"
            or question.get("type") != "single_choice" or record.get("is_correct") is not False):
        return None

    case_id = _text(question.get("case_id"))
    answer = record.get("user_answer_json")
    if not isinstance(answer, str):
        return None
    choice = _read(answer.strip())
    omitted = _identity(_text(record.get("selected_feedback"))) == "sans réponse"
    exam = (question.get("iso_mock_v") == 1
            or case_id.startswith(("ISO27001-LA-EBA-", "ISO27001-LA-EBB-"))
            or question.get("question_set_type") == "Examen blanc")
    # qcm80.grade stores the same internal marker as an explicit pass. Only
    # a confirmed omission in the exam context warrants the separate title.
    if exam:
        if omitted and (not choice or _identity(choice) == "je ne sais pas encore"):
            return "Sans réponse"
        return None

    # Ignore unrecognised snapshots and never reconstruct choices from the live quiz.
    practice = (_iso_day(question) or case_id.startswith(("ISO27001-LA-PRE-", "QA-ISO27001-LA-P20-"))
                or re.fullmatch(r"ISO27001-LA-J[1-4]-Q[0-9]{2}", case_id))
    if not practice or omitted or not choice:
        return None
    # Legacy positioning questions can store the letter of the pass option.
    from utils.choice_evaluation import resolve_answer_label_and_text
    options = question.get("options")
    if not isinstance(options, list):
        return None
    _, text = resolve_answer_label_and_text(choice, options)
    return "Abstention" if _identity(text) == "je ne sais pas encore" else None


def sections(question, record):
    """Use only the saved question and answers, preserving unknown formats."""
    q = question
    if not isinstance(q, dict) or q.get("type") != "single_choice" or q.get("training_mode"):
        return None
    opts, notes = q.get("options"), q.get("feedbacks")
    if not isinstance(opts, list) or len(opts) not in (3, 4) or not isinstance(notes, dict):
        return None
    keys = "ABCD"[:len(opts)]
    k = _read(record.get("correct_answer_json"))
    answer = _read(record.get("user_answer_json"))
    if (k not in list(keys) or k != q.get("correct_answer")
            or any(not _text(v) for v in opts) or not all(_text(notes.get(x)) for x in keys)):
        return None
    blank = not answer or (answer.rstrip(".") == "Je ne sais pas encore"
                           and (_iso_day(q) or _text(record.get("selected_feedback")).rstrip(".") == "Sans réponse"))
    if not blank and answer not in list(keys):
        return None
    if record.get("is_correct") not in (True, False) or bool(record["is_correct"]) != (answer == k):
        return None
    ref = _text(q.get("reference")) or _text(q.get("source_excerpt"))
    explanation = _text(record.get("explanation")) or _text(q.get("explanation"))
    reason = _text(record.get("correct_feedback")) or notes[k].strip()
    if q.get("qcm80_feedback_v") == 1:
        rule = explanation
    elif re.fullmatch(r"QA-CDPO-V5-S[12]-Q\d{2}", _text(q.get("question_id"))):
        # The previous edition stored the same rationale in three places.
        # Only strip a block when it is reproducible from the archived text.
        suffix = "\n\nRéférence · " + ref
        reason = reason.removesuffix(suffix).strip()
        original = "Réponse " + k + " — " + reason + "\n\n" + "\n\n".join(
            "Choix " + x + " — " + notes[x] for x in keys if x != k) + suffix
        if _identity(explanation) != _identity(original):
            return None
        rule = ""
    else:
        return None
    selected = "" if answer == k or blank else _text(record.get("selected_feedback")) or notes[answer]
    action = _text(record.get("remediation")) or _text(q.get("remediation"))
    seen = {_identity(v) for v in opts}
    def unique(s):
        s = _text(s)
        key = _identity(s)
        if not key or key in seen:
            return ""
        seen.add(key)
        return s
    reason, rule, error, ref, action = map(unique, [reason, rule, selected, ref, action])
    others = []
    for x in keys:
        if x not in (answer, k):
            note = unique(notes[x])
            if note:
                others.append(f"{x} · {opts[keys.index(x)]}\n{note}")
    return dict(reason=reason, error=error, rule=rule, reference=ref, action=action,
                others=others, blank=blank, chosen=("" if blank else answer+" · "+opts[keys.index(answer)]),
                expected=k+" · "+opts[keys.index(k)])


def _cue(q):
    return "Question de débrief" if _iso_audit(q) and not _iso_day(q) else ("Réflexe d’audit" if _iso_day(q) else "Réflexe DPO")


def booklet_explanation(question, record):
    data = sections(question, record)
    if not data:
        return ""
    return "\n".join(t for t in (data["reason"], data["rule"],
                                 "Votre choix · "+data["error"] if data["error"] else "",
                                 (_cue(question)+" · ")+data["action"] if data["action"] else "") if t)


def render(question, record):
    data = sections(question, record)
    if not data:
        return False
    import streamlit as st
    # Keep the existing success, error and information components.
    if record["is_correct"]:
        st.success("Bonne réponse · "+data["expected"])
    else:
        if data["blank"]:
            st.caption("Votre choix · Je ne sais pas encore" if _iso_day(question) and _read(record.get("user_answer_json")) else "Sans réponse")
        else:
            st.error("Votre choix · "+data["chosen"]+("\n\n"+data["error"] if data["error"] else ""))
        st.info("Réponse attendue · "+data["expected"])
    for part in ("reason", "rule"):
        if data[part]:
            st.write(data[part])
    if data["reference"]:
        st.caption("Référence · "+data["reference"])
    if data["action"]:
        st.write(("**"+_cue(question)+"** · ")+data["action"])
    if data["others"]:
        with st.expander("Pourquoi écarter les autres choix ?", expanded=False):
            for line in data["others"]:
                st.text(line)
    return True
