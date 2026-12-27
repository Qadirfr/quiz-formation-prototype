"""Presentation adapter for Streamlit and the four isolated quiz components.

No grading, training permissions, question selection, timer or storage logic here.
"""
from functools import lru_cache
from hashlib import sha256
from html import escape
from pathlib import Path
import re


_THEME = Path(__file__).with_name("question_theme")
_COURSES = {"CDPO": "CDPO", "ISO27001_LA": "ISO/IEC 27001 Lead Auditor"}
_ISO = re.compile(r"^ISO(?:/IEC)?\s*27001\s+(?:Lead Auditor|LA)\b", re.I)


def identity(quiz):
    """Only public heading information. Never serialize the quiz or the answer key."""
    title = str(quiz.get("quiz_title") or "").strip()
    scope = str(quiz.get("training_scope") or "").strip()
    if not scope:
        if _ISO.match(title):
            scope = "ISO27001_LA"
        elif re.match(r"^CDPO\b", title, re.I):
            scope = "CDPO"
        else:
            scope = str(quiz.get("module") or "").strip()
    course = _COURSES.get(scope.upper(), scope or "Quiz Formation")
    prefix = _ISO if course == _COURSES["ISO27001_LA"] else re.compile("^" + re.escape(course) + r"(?=\s|[·•:]|$)", re.I)
    short = prefix.sub("", title, count=1).lstrip(" ·•:–—-")
    short = re.sub(r"\s*[·•]\s*\d+ questions?(?:\s*[·•]\s*v\d+)?$", "", short, flags=re.I)
    return dict(course=course, title=short or title or "Questionnaire", total=len(quiz.get("questions") or []))


def pilot(total):
    return dict(course="CDPO", title="Pré-assessment", total=total)


@lru_cache(maxsize=1)
def _styles():
    return "<style>" + "\n".join((_THEME / name).read_text(encoding="utf-8")
                                   for name in ("qa19.css", "native.css")) + "</style>"


def styles():
    import streamlit as st
    st.html(_styles())


def section(name, scope):
    import streamlit as st
    tag = sha256(str(scope).encode("utf-8")).hexdigest()[:16]
    return st.container(key=f"qa19_{name}_{tag}")


def sheet(question, scope):
    options = question.get("options") or []
    unknown = (isinstance(options, (list, tuple)) and options and
               re.fullmatch(r"(?:[a-z][.)]\s*)?je ne sais pas(?: encore)?[.!]?",
                            str(options[-1]).strip(), re.I))
    return section("sheet_abstain" if unknown else "sheet", scope)


def banner(quiz, number, scope, *, jump=None, preview=False):
    """The gold bar shows position only. Keep the existing selector and its key."""
    import streamlit as st
    meta = identity(quiz)
    total = max(number, meta["total"], 1)
    label = escape(meta["course"]) + (" · Aperçu formateur" if preview else "")
    target = number - 1
    styles()
    with section("banner", scope):
        title, picker = st.columns([3, 1.15], vertical_alignment="center")
        with title:
            st.html(f'<div class="qa19-identity"><div class="qa19-course">{label}</div>'
                    f'<h2 class="qa19-title">{escape(meta["title"])}</h2></div>')
        with picker:
            if jump:
                target = jump()
            else:
                st.html(f'<span class="qa19-count">Question {number} sur {total}</span>')
        st.html(f'<progress class="qa19-progress" value="{number}" max="{total}" '
                f'aria-label="Position dans le questionnaire" aria-valuetext="Question {number} sur {total}"></progress>')
    return target
