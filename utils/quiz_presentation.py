"""Presentation shared by the saved-quiz editor and the learner view."""
from hashlib import sha256
from html import escape

import streamlit as st

from utils import cdpo_preassessment as cdpo
from utils.question_display import highlighted_markdown


def render_presentation_image(image):
    if not isinstance(image, dict):
        return
    source = image.get("data_url")
    if not isinstance(source, str) or not source.startswith((
        "data:image/webp;base64,", "data:image/jpeg;base64,", "data:image/png;base64,",
    )):
        return
    caption = escape(str(image.get("caption") or ""))
    alt = escape(str(image.get("alt") or ""))
    legend = f"<figcaption>{caption}</figcaption>" if caption else ""
    st.html(
        '<figure style="margin:0">'
        f'<img src="{escape(source)}" alt="{alt}" style="max-width:100%;height:auto">'
        f"{legend}</figure>"
    )


def render_question_preview(draft, *, quiz, render_generic, index, quiz_id=None, evaluator=None):
    from utils import domain_player

    pilot = cdpo.is_prepared_pilot(quiz)
    if pilot:
        cdpo.render_question_preview(draft, quiz=quiz)
    elif quiz_id == domain_player.ATELIER_ID:
        from utils import atelier_ui

        questions = list(quiz["questions"])
        questions[index - 1] = draft
        rehearsal = {**quiz, "questions": questions}
        if not domain_player.supports(rehearsal, quiz_id):
            st.warning("Un cas de cet atelier ne peut pas être affiché. Vérifie sa structure dans l’éditeur.")
            return
        # The draft is private to this preview. Never fall through to the generic scenario UI.
        return atelier_ui.render(rehearsal, evaluator, index=index - 1)
    elif domain_player.supports(quiz, quiz_id) and domain_player.can_show_question(draft):
        domain_player.render_preview(draft, quiz=quiz, index=index - 1)
    else:
        identity = f"{quiz.get('quiz_title', '')}/{index}/{draft.get('question', '')}"
        key = "editor_" + sha256(identity.encode("utf-8")).hexdigest()[:16]
        render_generic(draft, index, preview_key=key)
    if draft.get("explanation"):
        with st.expander("Aperçu de l’explication après la remise"):
            with st.container(key="quiz_text_editor_explanation"):
                explanation = draft["explanation"]
                if pilot:
                    explanation = highlighted_markdown(explanation, draft.get("display"))
                st.markdown(explanation)
