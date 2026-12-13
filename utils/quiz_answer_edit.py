"""Use the same marking rules for a trainer's preview and the saved quiz."""

from utils.choice_labels import with_choice_labels
from utils.choice_feedback import with_choice_feedback
from utils.mark_choices import choice_mark, with_choice_mark
from utils.mark_generic import with_generic_mark
from utils.mark_structured import with_structured_mark
from utils.pilot_response_fields import with_response_fields


def update_responses(question, *, pilot, labels=None, response_edits=None, answer_indices=None, feedback_edits=None):
    draft = question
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
            return with_structured_mark(draft, answer_indices, original=question)
        return with_generic_mark(draft, answer_indices)
    return draft
