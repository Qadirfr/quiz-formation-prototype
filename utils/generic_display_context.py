"""Edit the optional context read by the native Streamlit quiz and report."""

import streamlit as st


_CONTEXT_FIELDS = ("context", "case_context", "case_study")
_TEXT_FIELDS = ("text", "content", "description")
_NEW_TITLE = "Lire le contexte"


def _read_context(question):
    field = next((name for name in _CONTEXT_FIELDS if question.get(name)), "context")
    source = question.get(field)
    if isinstance(source, dict):
        text_field = next((key for key in _TEXT_FIELDS if source.get(key)), "text")
        text = str(source.get(text_field) or "")
        collapsed = bool(source.get("collapsible", True)) and not source.get("expanded", False)
        return field, source, text_field, text, collapsed
    return field, source, "text", source if isinstance(source, str) else "", True


def render_generic_context(question, form_key):
    _, _, _, text, collapsed = _read_context(question)
    with st.expander("Mise en forme et lisibilité"):
        revised = st.text_area(
            "Contexte repliable", value=text, key=form_key + "_generic_context",
            help="Garde la question dans l’énoncé et déplace ici les précisions que le stagiaire peut ouvrir.",
        )
        fold = st.checkbox("Replier le contexte au démarrage", value=collapsed, key=form_key + "_generic_fold")
        st.caption("Dans l’énoncé et le contexte, écris `:small[texte]` pour réduire un passage, "
                   "`:blue-background[texte]` pour le surligner ou `**texte**` pour le mettre en gras.")
    if revised == text and fold == collapsed:
        return None
    return {"text": revised, "collapsed": fold}


def with_generic_context(question, edits):
    if edits is None:
        return question
    if (not isinstance(edits, dict) or set(edits) != {"text", "collapsed"}
            or not isinstance(edits["text"], str) or type(edits["collapsed"]) is not bool):
        raise ValueError("Vérifie le texte et l’affichage du contexte.")
    field, source, text_field, original, was_collapsed = _read_context(question)
    text = edits["text"]
    collapsed = edits["collapsed"]
    if text == original and collapsed == was_collapsed:
        return question
    if not text.strip() and not source:
        return question

    updated = dict(question)
    if isinstance(source, str) and collapsed and text.strip():
        updated[field] = text
        return updated

    context = dict(source) if isinstance(source, dict) else {}
    if not text.strip():
        # Emptying the editor removes every text fallback in this context so an
        # old description cannot suddenly replace the text the trainer cleared.
        for key in _TEXT_FIELDS:
            context.pop(key, None)
        metadata = set(context) - {"title", "expanded", "collapsible"}
        if not metadata and context.get("title") in (None, _NEW_TITLE, "Cas pratique / contexte"):
            updated.pop(field, None)
            return updated
    else:
        context[text_field] = text
    if not isinstance(source, dict):
        context["title"] = "Cas pratique / contexte" if isinstance(source, str) else _NEW_TITLE
    if collapsed != was_collapsed or not isinstance(source, dict):
        context.update(collapsible=True, expanded=not collapsed)
    updated[field] = context
    return updated
