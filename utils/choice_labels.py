"""Edit displayed QCM choices while keeping the answer attached to its position."""

from utils.question_schema import normalize_text


_ABSTENTION = "Je ne sais pas encore"
_BOOLEAN_FEEDBACK = {"vrai": "VRAI", "true": "VRAI", "faux": "FAUX", "false": "FAUX"}


def _positions(question, is_pilot):
    options = question.get("options")
    if question.get("type") not in ("single_choice", "true_false"):
        return []
    if not isinstance(options, list) or not 2 <= len(options) <= 26:
        return []
    if not all(isinstance(value, str) for value in options):
        return []
    if is_pilot:
        # The CDPO player filters the legacy final option and provides its own
        # abstention button. Keep its saved position and spelling untouched.
        positions = [i for i, value in enumerate(options) if value.rstrip(".") != _ABSTENTION]
        if positions != list(range(len(positions))) or len(positions) < 2:
            return []
        return positions
    return list(range(len(options)))


def choice_labels(question, *, is_pilot=False):
    return [question["options"][i] for i in _positions(question, is_pilot)]


def _answer_position(question):
    options = question["options"]
    stored = question.get("correct_answer")
    answer = str(stored).strip() if stored is not None else ""
    upper_answer = answer.upper()
    if len(upper_answer) == 1 and "A" <= upper_answer <= "Z":
        index = ord(upper_answer) - ord("A")
        return index if index < len(options) else None
    key = normalize_text(answer)
    if not key:
        return None
    matches = [i for i, value in enumerate(options) if normalize_text(value) == key]
    if not matches and key in _BOOLEAN_FEEDBACK:
        # The generic player falls back to the French boolean answer text.
        target = _BOOLEAN_FEEDBACK[key].lower()
        matches = [i for i, value in enumerate(options) if normalize_text(value) == target]
    return matches[0] if len(matches) == 1 else None


def correct_choice_indices(question, *, is_pilot=False):
    positions = _positions(question, is_pilot)
    if not positions:
        return ()
    correct = _answer_position(question)
    return (positions.index(correct),) if correct in positions else ()


def with_choice_labels(question, labels, *, is_pilot=False):
    """Return a new question. A wording edit never changes which choice earns the point."""
    positions = _positions(question, is_pilot)
    if not isinstance(labels, (list, tuple)) or len(labels) != len(positions):
        raise ValueError("Conserve le nombre de propositions de la question.")
    options = list(question.get("options") or [])
    if list(labels) == [options[i] for i in positions]:
        return question
    if not all(isinstance(value, str) and normalize_text(value) for value in labels):
        raise ValueError("Renseigne le texte de chaque proposition.")
    normalized = [normalize_text(value) for value in labels]
    if len(set(normalized)) != len(normalized):
        raise ValueError("Chaque proposition doit avoir un texte distinct.")
    if is_pilot and normalize_text(_ABSTENTION) in normalized:
        raise ValueError("Le bouton « Je ne sais pas encore » est déjà prévu pour le stagiaire.")
    correct = _answer_position(question)
    if correct not in positions:
        raise ValueError("La bonne réponse enregistrée ne correspond pas à un choix unique.")

    updated = dict(question)
    feedbacks = question.get("feedbacks")
    if isinstance(feedbacks, dict) and ("VRAI" in feedbacks or "FAUX" in feedbacks):
        # Move old word-keyed feedback to the same positions, even if a new
        # option reuses the other option’s former wording.
        mapped = {key: value for key, value in feedbacks.items() if key not in ("VRAI", "FAUX")}
        for i, old in enumerate(options):
            boolean_key = _BOOLEAN_FEEDBACK.get(normalize_text(old))
            if boolean_key in feedbacks:
                mapped.setdefault(chr(ord("A") + i), feedbacks[boolean_key])
        updated["feedbacks"] = mapped
    for i, label in zip(positions, labels):
        options[i] = label.strip()
    updated["options"] = options
    if _answer_position(updated) != correct:
        new_key = options[correct]
        # A single letter is interpreted as a position by the quiz engine.
        if len(normalize_text(new_key)) == 1 and normalize_text(new_key).isalpha():
            new_key = chr(ord("A") + correct)
        updated["correct_answer"] = new_key
    return updated
