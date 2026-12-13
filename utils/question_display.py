"""Presentation settings shared by the trainer editor and question renderers."""

import re


_SIZES = {"auto": "Automatique", "compact": "Compacte", "standard": "Standard", "large": "Grande"}
_COLORS = {"yellow": "Jaune", "blue": "Bleu", "green": "Vert"}
_MARKDOWN_META = re.compile(r"([\\`*_{}\[\]()<>&|~!:$^#])")
# Leave source URLs, inline code and markup intact when a chosen term also occurs there.
_MARKDOWN_SYNTAX = re.compile(
    r"(`+)[\s\S]*?\1|\]\((?:\\.|[^()\\]|\([^()]*\))*\)"
    r"|(?:https?://|mailto:)\S+",
    re.IGNORECASE,
)
_MAX_TERMS = 30
_MAX_TERM_LENGTH = 256


def normalized_display(value, *, strict=False):
    """Canonical JSON. Imported questions may have absent or unrecognized settings."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        if strict:
            raise ValueError("Format des réglages d’affichage invalide.")
        return {}
    result = {}
    size = value.get("size", "auto")
    color = value.get("highlight_color", "yellow")
    if not isinstance(size, str) or size not in _SIZES:
        if strict:
            raise ValueError("Sélectionne une taille de texte proposée.")
    elif size != "auto":
        result["size"] = size
    if not isinstance(color, str) or color not in _COLORS:
        if strict:
            raise ValueError("Sélectionne une couleur de surlignage proposée.")
        color = "yellow"
    context = value.get("context", "")
    if isinstance(context, str) and context.strip():
        result["context"] = context.strip()
    elif strict and not isinstance(context, str):
        raise ValueError("Le contexte doit être du texte.")
    raw_terms = value.get("highlights", [])
    if not isinstance(raw_terms, list):
        if strict:
            raise ValueError("Renseigne un passage par ligne.")
        raw_terms = []
    terms = []
    seen = set()
    for raw in raw_terms:
        if not isinstance(raw, str) or len(raw.strip()) > _MAX_TERM_LENGTH:
            if strict:
                raise ValueError(f"Limite chaque passage à {_MAX_TERM_LENGTH} caractères.")
            continue
        term = raw.strip()
        if not term or term.casefold() in seen:
            continue
        if len(terms) == _MAX_TERMS:
            if strict:
                raise ValueError(f"Choisis au maximum {_MAX_TERMS} passages à surligner.")
            break
        seen.add(term.casefold())
        terms.append(term)
    if terms:
        result.update(highlights=terms, highlight_color=color)
    return result


def learner_display(value, texts):
    """Only send highlight terms actually present in pre-submission material."""
    display = normalized_display(value)
    if "highlights" not in display:
        return display
    visible = "\n".join([*texts, display.get("context", "")])
    terms = [term for term in display["highlights"] if re.search(re.escape(term), visible, re.IGNORECASE)]
    if terms:
        display["highlights"] = terms
    else:
        del display["highlights"], display["highlight_color"]
    return display


def highlighted_markdown(text, display):
    """Keep author Markdown around literal, safely escaped Streamlit highlights."""
    display = normalized_display(display)
    terms = sorted(display.get("highlights", []), key=len, reverse=True)
    if not terms:
        return text
    pattern = "|".join(re.escape(term) for term in terms)
    color = display["highlight_color"]

    def highlight(match):
        literal = _MARKDOWN_META.sub(r"\\\1", match.group())
        return f":{color}-background[{literal}]"

    pattern = re.compile(pattern, re.IGNORECASE)
    pieces = []
    start = 0
    for existing in _MARKDOWN_SYNTAX.finditer(text):
        pieces.append(pattern.sub(highlight, text[start:existing.start()]))
        pieces.append(existing.group())
        start = existing.end()
    pieces.append(pattern.sub(highlight, text[start:]))
    return "".join(pieces)


def with_correction_highlights(row):
    """Derive report text from the settings in the snapshot of this specific attempt."""
    snapshot = row.get("question_snapshot_json") or {}
    if not snapshot.get("cdpo_pilot") or not snapshot.get("display"):
        return row
    fields = ("explanation", "correct_feedback", "selected_feedback")
    return {**row, **{key: highlighted_markdown(row[key], snapshot["display"])
                      for key in fields if isinstance(row.get(key), str) and row[key]}}


def render_display_controls(question, key):
    import streamlit as st

    saved = normalized_display(question.get("display"))
    with st.expander("Mise en forme et lisibilité"):
        size = st.selectbox("Taille du texte", list(_SIZES), format_func=_SIZES.__getitem__,
                            index=list(_SIZES).index(saved.get("size", "auto")), key=key + "_size")
        context = st.text_area("Contexte à déplier", value=saved.get("context", ""), key=key + "_context",
                               help="Déplace ici les détails du cas. Garde la question dans « Énoncé ». "
                                    "Le stagiaire pourra ouvrir le contexte à la demande.")
        words = st.text_area("Passages à surligner (un par ligne)", value="\n".join(saved.get("highlights", [])),
                             help="Saisis les mots ou expressions tels qu’ils figurent dans ton texte.",
                             key=key + "_terms")
        color = st.selectbox("Couleur du surlignage", list(_COLORS), format_func=_COLORS.__getitem__,
                             index=list(_COLORS).index(saved.get("highlight_color", "yellow")), key=key + "_color")
    return {"size": size, "context": context, "highlights": words.splitlines(), "highlight_color": color}
