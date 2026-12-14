"""Use the same marking rules for a trainer's preview and the saved quiz."""

from utils.choice_labels import with_choice_labels
from utils.choice_feedback import with_choice_feedback
from utils.mark_choices import choice_mark, with_choice_mark
from utils.mark_generic import with_generic_mark
from utils.mark_structured import with_structured_mark
from utils.pilot_response_fields import with_response_fields
from utils.question_additions import apply_additions, new_correct_indices


def update_responses(question, *, pilot, labels=None, response_edits=None, answer_indices=None,
                     feedback_edits=None, additions=None, atelier=False):
    if atelier and not pilot and question.get("training_mode") in ("multiple", "sort"):
        from utils.atelier_editor import with_flat_controls
        if additions or labels or feedback_edits:
            raise ValueError("Utilise les contrôles de l’atelier pour modifier ces choix.")
        return with_flat_controls(question, response_edits, answer_indices)
    draft = question
    additions = additions or []
    if not isinstance(additions, (tuple, list)) or not all(
        isinstance(entry, (tuple, list)) and len(entry) == 2 and isinstance(entry[0], str)
        and isinstance(entry[1], dict) for entry in additions
    ):
        raise ValueError("Vérifie les éléments à ajouter à la question.")
    # The trainer can uncheck all old answers and mark just the new one.
    # Keep a valid intermediate key until those new choices exist.
    replacement = new_correct_indices(question, answer_indices, additions, pilot=pilot) if additions else []
    if replacement:
        if isinstance(answer_indices, dict):
            old_targets = [i for i, zone in enumerate(question["hotspots"]) if zone["is_target"]]
            answer_indices = {**answer_indices, "key": old_targets}
        else:
            answer_indices = None
    has_choice_key = choice_mark(question, pilot=pilot) is not None
    if answer_indices is not None and has_choice_key:
        draft = with_choice_mark(draft, answer_indices, pilot=pilot)
    if labels is not None:
        draft = with_choice_labels(draft, labels, is_pilot=pilot)
    if feedback_edits:
        if pilot:
            raise ValueError("Le pré-assessment utilise l’explication générale de la question.")
        draft = with_choice_feedback(draft, feedback_edits, original=question)
    if response_edits:
        if not pilot:
            raise ValueError("Ces libellés appartiennent au pré-assessment interactif.")
        draft = with_response_fields(draft, response_edits)
    if answer_indices is not None and not has_choice_key:
        if pilot:
            draft = with_structured_mark(draft, answer_indices, original=question)
        else:
            draft = with_generic_mark(draft, answer_indices)
    draft = apply_additions(draft, additions, pilot=pilot)
    if replacement:
        if has_choice_key:
            draft = with_choice_mark(draft, replacement, pilot=pilot)
        elif pilot:
            draft = with_structured_mark(draft, replacement)
        else:
            draft = with_generic_mark(draft, {"key": replacement})
    if atelier and not pilot:
        from utils.domain_player import can_show_question
        if not can_show_question(draft):
            raise ValueError("Cette modification empêcherait l’affichage interactif de l’atelier. "
                             "Vérifie les choix et la structure de la question avant de l’enregistrer.")
    return draft
