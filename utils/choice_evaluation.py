"""Single-choice evaluation shared by the app and unattended QCM submissions."""

from typing import Any, Dict, List
import re
import unicodedata


def normalize_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_answer(value: Any) -> str:
    return normalize_text(value)


def option_label(index: int) -> str:
    return chr(65 + index)


def resolve_answer_label_and_text(answer: Any, options: List[str]) -> tuple[str, str]:
    answer_text = "" if answer is None else str(answer).strip()

    if len(answer_text) == 1 and answer_text.upper().isalpha():
        label = answer_text.upper()
        idx = ord(label) - 65
        if 0 <= idx < len(options):
            return label, str(options[idx])
        return label, ""

    normalized_answer = normalize_answer(answer_text)
    for idx, option in enumerate(options):
        if normalize_answer(option) == normalized_answer:
            return option_label(idx), str(option)

    if normalized_answer in ["vrai", "true"]:
        return "VRAI", "Vrai"
    if normalized_answer in ["faux", "false"]:
        return "FAUX", "Faux"

    return "", answer_text


def get_feedback_for_label(question: Dict[str, Any], label: str, text: str) -> str:
    feedbacks = question.get("feedbacks") or {}
    if not isinstance(feedbacks, dict):
        feedbacks = {}

    label_upper = label.upper() if label else ""
    text_upper = normalize_answer(text).upper()

    if label_upper in feedbacks:
        return str(feedbacks[label_upper])

    if text_upper in ["VRAI", "TRUE"] and "VRAI" in feedbacks:
        return str(feedbacks["VRAI"])
    if text_upper in ["FAUX", "FALSE"] and "FAUX" in feedbacks:
        return str(feedbacks["FAUX"])

    # Compatibilite avec des anciens imports qui auraient stocke feedback_a directement.
    if label_upper:
        direct_key = f"feedback_{label_upper.lower()}"
        if question.get(direct_key):
            return str(question.get(direct_key))

    return ""


def is_single_choice_correct(user_answer: str, correct_answer: str, options: List[str]) -> bool:
    ua = normalize_answer(user_answer)
    ca = normalize_answer(correct_answer)

    if not ua or not ca:
        return False

    if ua == ca:
        return True

    user_label, user_text = resolve_answer_label_and_text(user_answer, options)
    correct_label, correct_text = resolve_answer_label_and_text(correct_answer, options)

    if user_label and correct_label and user_label == correct_label:
        return True

    if correct_text and normalize_answer(user_text) == normalize_answer(correct_text):
        return True

    return False


def recommendation_from_percentage(percentage: float) -> str:
    if percentage < 50:
        return "Debutant"
    if percentage < 80:
        return "Intermediaire"
    return "Avance"


def evaluate_choice(question, user_answer, *, key_only=False):
    options = question.get("options") or []
    correct_answer = question.get("correct_answer", "")
    if key_only:
        # Validated multiple-choice keys are definitive. Text normalization
        # would conflate options such as "X < 10" and "X > 10".
        correct_answer = correct_answer.strip().upper()
        is_ok = user_answer == correct_answer
    else:
        is_ok = is_single_choice_correct(str(user_answer), str(correct_answer), options)
    user_label, user_text = resolve_answer_label_and_text(user_answer, options)
    correct_label, correct_text = resolve_answer_label_and_text(correct_answer, options)

    selected_feedback = get_feedback_for_label(question, user_label, user_text)
    correct_feedback = get_feedback_for_label(question, correct_label, correct_text)

    if not selected_feedback:
        selected_feedback = f"Réponse choisie : {user_text or user_answer}."
    if not correct_feedback:
        fallback = (f"Réponse attendue : {correct_text}" if key_only else
                    f"La bonne réponse est {correct_label or correct_answer}.")
        correct_feedback = question.get("explanation", "") or fallback

    return {
        "score": 1.0 if is_ok else 0.0,
        "is_correct": is_ok,
        "correct_answer": correct_answer,
        "selected_feedback": selected_feedback,
        "correct_feedback": correct_feedback,
    }
