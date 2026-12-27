"""Presentation shared by the saved-quiz editor and the learner view."""
from hashlib import sha256
from html import escape

import streamlit as st

from utils import question_ui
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
    from utils import domain_player, qcm80

    pilot = cdpo.is_prepared_pilot(quiz)
    # Classify the draft as a whole, not just the saved version of this question.
    questions = list(quiz.get("questions") or [])
    if not pilot and 1 <= index <= len(questions):
        questions[index - 1] = draft
    rehearsal = {**quiz, "questions": questions}
    reader = domain_player.reader(rehearsal)
    if pilot:
        cdpo.render_question_preview(draft, quiz=quiz)
    elif qcm80.enabled() and qcm80.candidate(rehearsal):
        if not qcm80.compatible(rehearsal):
            st.warning("Cette modification n’est pas compatible avec l’examen à trois ou quatre choix.")
            return
        from utils import qcm80_ui
        if qcm80_ui.preview(rehearsal, start=index-1):
            return True
    elif reader == "invalid":
        st.warning("Un cas de cet atelier ne peut pas être affiché. Vérifie sa structure dans l’éditeur.")
        return
    elif reader == "atelier":
        from utils import atelier_ui
        return atelier_ui.render(rehearsal, evaluator, index=index - 1)
    elif reader == "classic":
        domain_player.render_preview(draft, quiz=rehearsal, index=index - 1)
    else:
        identity = f"{quiz.get('quiz_title', '')}/{index}/{draft.get('question', '')}"
        key = "editor_" + sha256(identity.encode("utf-8")).hexdigest()[:16]
        question_ui.banner(rehearsal, index, key, preview=True)
        with question_ui.sheet(draft, key):
            if draft.get("type") in ("single_choice", "true_false"):
                st.session_state.setdefault(f"test_answer_{key}_{index}", None)
            render_generic(draft, index, preview_key=key)
    if draft.get("explanation"):
        with st.expander("Aperçu de l’explication après la remise"):
            with st.container(key="quiz_text_editor_explanation"):
                explanation = draft["explanation"]
                if pilot:
                    explanation = highlighted_markdown(explanation, draft.get("display"))
                st.markdown(explanation)
