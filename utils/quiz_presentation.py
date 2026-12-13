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


def render_question_preview(draft, *, quiz, render_generic, index):
    pilot = cdpo.is_prepared_pilot(quiz)
    if pilot:
        cdpo.render_question_preview(draft, quiz=quiz)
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
