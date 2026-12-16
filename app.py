from __future__ import annotations

import base64
import hashlib
import os
import math
import json
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional

import matplotlib.pyplot as plt
import streamlit as st
from utils import written_ui, enrolment, enrol_ui
from utils.db_runtime import get_setting, learner_records
import hmac

# Auto-refresh désactivé en V20.1 pour éviter les rafraîchissements permanents.
st_autorefresh = None

from utils.database import (
    delete_quiz,
    init_db,
    list_saved_quizzes,
    list_saved_quizzes_with_content,
    load_quiz,
    save_quiz,
)
from utils.interactive_templates import (
    example_rows as interactive_example_rows,
    interactive_csv_bytes,
    interactive_xlsx_bytes,
)
from utils.interactive_activities import (
    can_render_matching,
    can_render_ordering,
    render_matching_cards,
    render_ordering_cards,
)
from utils.interactive_lot2 import (
    can_render_word_bank,
    is_complete_decision,
    parse_word_bank,
    render_point_budget,
    render_priority_cards,
    render_word_bank_tokens,
    usable_word_bank,
)
from utils.interactive_scenarios import (
    evaluate_scenario, is_scenario_complete, render_scenario, validate_scenario,
)
from utils.scenario_templates import (
    example_rows as scenario_example_rows,
    rows_to_scenario_quiz, scenario_csv_bytes, scenario_xlsx_bytes,
)
from utils.visual_hotspots import (
    evaluate_visual, image_url as visual_image_url,
    render_hotspot_editor, render_visual, render_visual_correction,
    validate_visual_question, visual_complete,
)
from utils.visual_templates import (
    example_rows as visual_example_rows,
    rows_to_visual_quiz, visual_csv_bytes, visual_xlsx_bytes,
)
from utils.export_utils import quiz_to_csv_bytes, quiz_to_json_bytes, quiz_to_markdown, quiz_to_markdown_bytes
from utils.file_reader import clean_training_text, read_uploaded_file
from utils import cdpo_preassessment as cdpo
from utils import domain_player, quiz_progress, resume_ui
from utils.quiz_presentation import render_presentation_image
from utils.learner_db import (
    get_learner_attempt,
    start_or_resume_learner_attempt,
    submit_graded_attempt,
    create_or_get_learner,
    finish_attempt,
    get_attempt_answers,
    get_attempts_for_learner_email,
    get_attempts_summary,
    get_progress_answers_for_learner_email,
    init_learner_db,
    save_attempt_result,
    start_attempt,
)
from utils.quiz_agents import QuizConfig, analyze_training_content, orchestrate_quiz_generation
from utils.table_import import (
    read_quiz_table,
    rows_to_quiz,
    template_csv_bytes,
    template_json_bytes,
    validate_imported_quiz,
)
from utils.session_db import (
    create_training_session,
    generate_session_code,
    get_session_answer,
    get_session_live_stats,
    get_session_participant_summary,
    get_training_session,
    get_training_session_by_code,
    init_session_db,
    join_training_session,
    list_session_participants,
    list_training_sessions,
    save_session_answer,
    set_session_show_correction,
    update_session_position,
    update_session_status,
)
from utils.question_bank import (
    add_question_to_bank,
    add_quiz_to_bank,
    build_quiz_from_bank,
    get_question_bank_stats,
    get_question_bank_source_stats,
    init_question_bank_db,
    list_bank_difficulties,
    list_bank_domains,
    list_bank_question_set_types,
    list_bank_question_types,
    list_bank_sources,
    list_bank_subdomains,
    list_bank_training_scopes,
    list_question_bank_records_for_audit,
    build_safe_cdpo_migration_preview,
    apply_safe_cdpo_question_migration,
    build_cdpo_safe_review_preview,
    build_cdpo_completion_preview,
    build_cdpo_manual_review_preview,
    apply_cdpo_completion_patch,
    list_question_schema_migration_log,
    select_adaptive_questions,
    select_random_questions,
    select_random_questions_scoped,
)
from utils.question_schema import audit_action, classify_question, summarize_audit


st.set_page_config(
    page_title="Plateforme quiz local",
    page_icon="Q",
    layout="wide",
)












# --- V22.13 QA SERVICES CLEAN PATCH START ---
def apply_v22_13_qa_theme() -> None:
    st.markdown(
        """
<style>
:root {
    --qa-green-deep: #06472f;
    --qa-green-main: #126a47;
    --qa-green-mid: #227a55;
    --qa-green-light: #e6f5ec;
    --qa-green-mint: #f4fbf6;
    --qa-ivory: #fbfaf4;
    --qa-gold: #d8b15f;
    --qa-text: #20362b;
    --qa-muted: #607269;
    --qa-border: #cfe6d7;
    --qa-shadow: 0 14px 34px rgba(6, 71, 47, 0.08);
    --qa-soft-shadow: 0 8px 20px rgba(6, 71, 47, 0.06);
}

.stApp {
    background:
        radial-gradient(circle at top left, rgba(230,245,236,0.92), transparent 34rem),
        radial-gradient(circle at bottom right, rgba(244,251,246,0.92), transparent 30rem),
        linear-gradient(135deg, #ffffff 0%, var(--qa-ivory) 100%) !important;
    color: var(--qa-text);
}

[data-testid="stHeader"] {
    background: rgba(251,250,244,0.92) !important;
    border-bottom: 1px solid rgba(207,230,215,0.75);
    backdrop-filter: blur(10px);
}

.block-container {
    max-width: 1340px !important;
    padding-top: 1.2rem !important;
    padding-left: 1.6rem !important;
    padding-right: 1.6rem !important;
    padding-bottom: 3rem !important;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    display: block !important;
    visibility: visible !important;
    background:
        radial-gradient(circle at top, rgba(255,255,255,0.14), transparent 12rem),
        linear-gradient(180deg, #06472f 0%, #053821 100%) !important;
    border-right: 1px solid rgba(207,230,215,0.35) !important;
}

section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3,
section[data-testid="stSidebar"] h4,
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] li,
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
section[data-testid="stSidebar"] .stMarkdown {
    color: #f7fbf6 !important;
}

section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    color: #fff5d7 !important;
    text-shadow: 0 1px 1px rgba(0,0,0,0.18);
}

section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] label *,
section[data-testid="stSidebar"] [data-testid="stWidgetLabel"],
section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] *,
section[data-testid="stSidebar"] [data-testid="stSlider"] label,
section[data-testid="stSidebar"] [data-testid="stSlider"] label * {
    color: #eef8f1 !important;
    font-weight: 760 !important;
    opacity: 1 !important;
}

section[data-testid="stSidebar"] div[data-baseweb="select"] > div,
section[data-testid="stSidebar"] div[data-baseweb="input"] > div,
section[data-testid="stSidebar"] div[data-baseweb="textarea"] textarea,
section[data-testid="stSidebar"] input,
section[data-testid="stSidebar"] textarea {
    background: rgba(255,255,255,0.98) !important;
    border: 1px solid rgba(207,230,215,0.85) !important;
    border-radius: 14px !important;
    color: #20362b !important;
}

section[data-testid="stSidebar"] div[data-baseweb="select"] > div *,
section[data-testid="stSidebar"] div[data-baseweb="input"] > div *,
section[data-testid="stSidebar"] input *,
section[data-testid="stSidebar"] textarea * {
    color: #20362b !important;
}

section[data-testid="stSidebar"] [data-baseweb="tag"] {
    background: #e6f5ec !important;
    border: 1px solid #a8cbb7 !important;
    color: #06472f !important;
    border-radius: 999px !important;
}

section[data-testid="stSidebar"] [data-baseweb="tag"] *,
section[data-testid="stSidebar"] [data-baseweb="tag"] span {
    color: #06472f !important;
    font-weight: 760 !important;
}

section[data-testid="stSidebar"] div.stButton > button,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] {
    background: rgba(255,255,255,0.96) !important;
    border: 1px solid rgba(207,230,215,0.90) !important;
    color: #06472f !important;
    border-radius: 999px !important;
    box-shadow: 0 10px 22px rgba(0,0,0,0.14) !important;
    font-weight: 780 !important;
}

section[data-testid="stSidebar"] div.stButton > button *,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] * {
    color: #06472f !important;
    background: transparent !important;
}

section[data-testid="stSidebar"] [data-testid="stSlider"] * {
    color: #eef8f1 !important;
}

section[data-testid="stSidebar"] [data-testid="stSlider"] div[role="slider"] {
    background: #fff5d7 !important;
    border-color: #fff5d7 !important;
}

section[data-testid="stSidebar"] hr {
    border-color: rgba(255,255,255,0.18) !important;
}

/* Radio de navigation dans sidebar : lisible et utile */
section[data-testid="stSidebar"] div[role="radiogroup"] label {
    background: rgba(255,255,255,0.96) !important;
    border: 1px solid rgba(207,230,215,0.90) !important;
    border-radius: 18px !important;
    padding: 0.62rem 0.78rem !important;
    margin-bottom: 0.5rem !important;
    box-shadow: 0 10px 22px rgba(0,0,0,0.12) !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label *,
section[data-testid="stSidebar"] div[role="radiogroup"] label p,
section[data-testid="stSidebar"] div[role="radiogroup"] label span {
    color: #06472f !important;
    font-weight: 780 !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) {
    background: #fff5d7 !important;
    border-color: #d8b15f !important;
}

/* Titres */
h1, h2, h3 {
    color: var(--qa-green-deep) !important;
    letter-spacing: -0.025em;
}

h1 {
    font-size: clamp(2.5rem, 5vw, 4.5rem) !important;
    font-weight: 900 !important;
    line-height: 0.96 !important;
}

h2 { font-weight: 850 !important; }
h3 { font-weight: 800 !important; }

[data-testid="stCaptionContainer"] {
    color: var(--qa-muted) !important;
    font-size: 1.02rem !important;
}

[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li {
    color: var(--qa-text);
    line-height: 1.55;
}

[class*="st-key-quiz_text_"] [data-testid="stMarkdownContainer"] p,
[class*="st-key-quiz_text_"] [data-testid="stMarkdownContainer"] li {
    white-space: pre-wrap;
}

/* Containers */
[data-testid="stVerticalBlockBorderWrapper"] {
    border-color: var(--qa-border) !important;
    border-radius: 24px !important;
    background:
        radial-gradient(circle at top right, rgba(216,177,95,0.08), transparent 13rem),
        rgba(255,255,255,0.96) !important;
    box-shadow: var(--qa-shadow);
}

[data-testid="stExpander"] details {
    border-radius: 20px !important;
    border: 1px solid var(--qa-border) !important;
    background: rgba(255,255,255,0.96) !important;
    box-shadow: var(--qa-soft-shadow) !important;
    overflow: hidden;
}

[data-testid="stExpander"] summary {
    color: var(--qa-green-deep) !important;
    font-weight: 820 !important;
    padding: 0.95rem 1rem !important;
}

div[data-testid="stForm"] {
    border-radius: 22px !important;
    border: 1px solid var(--qa-border) !important;
    background: rgba(255,255,255,0.96) !important;
    box-shadow: var(--qa-soft-shadow);
    padding: 1rem !important;
}

/* Boutons */
div.stButton > button,
div.stDownloadButton > button,
button[data-testid="stBaseButton-secondary"] {
    border-radius: 999px !important;
    border: 1px solid var(--qa-border) !important;
    color: var(--qa-green-deep) !important;
    background: rgba(255,255,255,0.96) !important;
    font-weight: 760 !important;
    min-height: 2.65rem;
    box-shadow: var(--qa-soft-shadow);
    transition: all 0.16s ease-in-out;
}

div.stButton > button:hover,
div.stDownloadButton > button:hover,
button[data-testid="stBaseButton-secondary"]:hover {
    border-color: var(--qa-green-main) !important;
    color: var(--qa-green-deep) !important;
    transform: translateY(-1px);
    box-shadow: 0 12px 28px rgba(6,71,47,0.12);
}

div.stButton > button[kind="primary"],
div[data-testid="stButton"] button[kind="primary"],
button[data-testid="stBaseButton-primary"],
button[kind="primary"] {
    background: linear-gradient(135deg, var(--qa-green-deep), var(--qa-green-main)) !important;
    border-color: var(--qa-green-deep) !important;
    color: #ffffff !important;
    border-radius: 999px !important;
    box-shadow: 0 12px 26px rgba(6,71,47,0.20);
}

div.stButton > button[kind="primary"] *,
div[data-testid="stButton"] button[kind="primary"] *,
button[data-testid="stBaseButton-primary"] *,
button[kind="primary"] *,
div.stButton > button[kind="primary"] p,
div[data-testid="stButton"] button[kind="primary"] p,
button[data-testid="stBaseButton-primary"] p,
button[kind="primary"] p,
div.stButton > button[kind="primary"] span,
div[data-testid="stButton"] button[kind="primary"] span,
button[data-testid="stBaseButton-primary"] span,
button[kind="primary"] span {
    color: #ffffff !important;
    background: transparent !important;
}

div[data-baseweb="select"] > div,
div[data-baseweb="input"] > div,
textarea,
input {
    border-radius: 14px !important;
    border-color: var(--qa-border) !important;
    background-color: rgba(255,255,255,0.98) !important;
}

label, [data-testid="stWidgetLabel"] {
    color: var(--qa-green-deep) !important;
    font-weight: 760 !important;
}

div[role="radiogroup"] {
    gap: 0.35rem;
}

div[role="radiogroup"] label {
    border: 1px solid var(--qa-border);
    border-radius: 999px;
    padding: 0.48rem 0.72rem;
    background: rgba(255,255,255,0.92);
    box-shadow: 0 6px 16px rgba(6,71,47,0.04);
    transition: all 0.16s ease-in-out;
}

div[role="radiogroup"] label:has(input:checked) {
    border-color: var(--qa-green-main);
    background: var(--qa-green-light);
    box-shadow: 0 8px 20px rgba(6,71,47,0.08);
}

input[type="radio"] {
    accent-color: var(--qa-green-main) !important;
}

[data-testid="stMetric"] {
    background: rgba(255,255,255,0.96);
    border: 1px solid var(--qa-border);
    border-radius: 18px;
    padding: 0.78rem 0.9rem;
    box-shadow: var(--qa-soft-shadow);
}

[data-testid="stMetricValue"] {
    color: var(--qa-green-deep) !important;
    font-weight: 850 !important;
}

[data-testid="stAlert"] {
    border-radius: 18px !important;
    border: 1px solid var(--qa-border) !important;
    box-shadow: var(--qa-soft-shadow);
}

[data-testid="stProgress"] > div > div > div {
    background: linear-gradient(90deg, var(--qa-green-deep), var(--qa-green-main)) !important;
}

[data-testid="stDataFrame"],
[data-testid="stTable"] {
    border-radius: 18px;
    overflow: hidden;
    box-shadow: var(--qa-soft-shadow);
}

hr { border-color: rgba(207,230,215,0.78); }

div[data-baseweb="popover"] * {
    color: #20362b !important;
}

div[data-baseweb="menu"] {
    background: #ffffff !important;
    border: 1px solid #cfe6d7 !important;
}

div[data-baseweb="menu"] li,
div[data-baseweb="menu"] div {
    color: #20362b !important;
}

@media (max-width: 760px) {
    .block-container {
        padding-left: 1rem !important;
        padding-right: 1rem !important;
    }
    h1 { font-size: 2.4rem !important; }
}
</style>
        """,
        unsafe_allow_html=True,
    )


apply_v22_13_qa_theme()
# --- V22.13 QA SERVICES CLEAN PATCH END ---

def render_v22_13_login_home_intro() -> None:
    apply_v22_13_qa_theme()

    top_left, top_right = st.columns([0.72, 0.28])
    with top_left:
        st.title("Plateforme locale de quiz")
        st.caption("Choisis ton espace de connexion et retrouve tes parcours de formation.")
    with top_right:
        st.image("assets/qa_services_logo_v22_13.svg", width=230)

    hero_left, hero_right = st.columns([0.45, 0.55])
    with hero_left:
        with st.container(border=True):
            st.markdown("## QA Services")
            st.markdown("### Clarté • Pratique • Excellence")
            st.write(
                "Une plateforme d’entraînement pour structurer les apprentissages, "
                "mesurer la progression et accompagner la montée en compétence."
            )
            st.success("Progresser avec méthode, viser l’excellence.")
    with hero_right:
        with st.container(border=True):
            st.image("assets/qa_services_excellence_v22_13.svg", use_container_width=True)

    col_a, col_b, col_c = st.columns(3)
    with col_a:
        st.metric("Clarté", "Comprendre")
    with col_b:
        st.metric("Pratique", "S’entraîner")
    with col_c:
        st.metric("Excellence", "Maîtriser")

def render_v22_12_login_home() -> None:
    apply_v22_12_qa_services_theme()

    top_left, top_right = st.columns([0.72, 0.28])
    with top_left:
        render_v22_12_login_home()
        st.caption("Choisis ton espace de connexion et retrouve tes parcours de formation.")
    with top_right:
        st.image("assets/qa_services_logo_v22_12.svg", width=230)

    hero_left, hero_right = st.columns([0.45, 0.55])
    with hero_left:
        with st.container(border=True):
            st.markdown("## QA Services")
            st.markdown("### Clarté • Pratique • Excellence")
            st.write(
                "Une plateforme d’entraînement pour structurer les apprentissages, "
                "mesurer la progression et accompagner la montée en compétence."
            )
            st.success("Progresser avec méthode, viser l’excellence.")

    with hero_right:
        with st.container(border=True):
            st.image("assets/qa_services_excellence_v22_12.svg", use_container_width=True)

    col_a, col_b, col_c = st.columns(3)
    with col_a:
        st.metric("Clarté", "Comprendre")
    with col_b:
        st.metric("Pratique", "S’entraîner")
    with col_c:
        st.metric("Excellence", "Maîtriser")

@st.cache_resource(show_spinner=False)
def _v23_1_init_databases_once():
    init_db()
    init_learner_db()
    init_question_bank_db()
    init_session_db()
    return True

_v23_1_init_databases_once()

PILOT_CODE = (get_setting("QUIZ_LEARNER_CODE") or "").strip()


def trainer_key():
    configured = get_setting("QUIZ_TRAINER_PASSWORD")
    if configured:
        key = hashlib.sha256(configured.encode()).hexdigest()
        # Previously published sample passwords cannot grant access to the roster.
        if key not in ('ba488ebe2acfb2efdd80d910e804c7071c62ab40c621727ae9aa6aebb448d658', 'dcfe98de7bb077faf08add2459557b693c7deb629e1e08c9c6d561d816b8bff9'):
            return key
    return enrolment.owner_hash()


def init_state() -> None:
    defaults = {
        "quiz": None,
        "analysis": None,
        "source_text": "",
        "last_saved_id": None,
        "learner": None,
        "active_attempt_id": None,
        "active_quiz_for_test": None,
        "role": None,
        "last_completed_attempt_id": None,
        "active_directed_session_id": None,
        "active_directed_participant_id": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


init_state()

# Historic links can still point to the landing page. Identity only comes from a credential.
for old_param in ("learner_email", "learner_name", "learner_group", "role", "session_code"):
    if old_param in st.query_params:
        del st.query_params[old_param]





def logout() -> None:
    st.query_params.clear()
    st.session_state.clear()
    st.rerun()


def normalize_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_answer(value: Any) -> str:
    return normalize_text(value)


def parse_json_text(value: str) -> Any:
    try:
        return json.loads(value)
    except Exception:
        return value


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


def short_answer_matches(user_answer: Any, question: Dict[str, Any]) -> Optional[bool]:
    user_norm = normalize_answer(user_answer)
    correct_answer = question.get("correct_answer", "")
    correct_norm = normalize_answer(correct_answer)

    accepted = question.get("accepted_answers") or []
    if isinstance(accepted, str):
        accepted = [item.strip() for item in re.split(r"[|;]", accepted) if item.strip()]

    accepted_norms = [normalize_answer(item) for item in accepted]
    if correct_norm:
        accepted_norms.append(correct_norm)

    if not user_norm:
        return False

    if not accepted_norms:
        return None

    for accepted_norm in accepted_norms:
        if not accepted_norm:
            continue
        if user_norm == accepted_norm:
            return True
        if len(accepted_norm) >= 5 and (accepted_norm in user_norm or user_norm in accepted_norm):
            return True

    # Si une liste de reponses acceptees est fournie, on peut corriger automatiquement.
    if accepted:
        return False

    # Sinon, on ne sanctionne pas automatiquement une reponse courte.
    return None


ORDERING_TYPES = {
    "ordering",
    "order",
    "ordonnancement",
    "ordre",
    "ranking",
    "sequence",
    "sequencing",
    "classement",
}


def is_ordering_type(qtype: Any) -> bool:
    normalized = normalize_answer(qtype).replace(" ", "_")
    if normalized in ORDERING_TYPES:
        return True
    return any(
        token in normalized
        for token in ["ordering", "ordonn", "ordre", "classement", "sequence", "sequencing", "ranking"]
    )


def is_ordering_question(question: Dict[str, Any]) -> bool:
    qtype = normalize_answer(question.get("type", "")).replace(" ", "_")
    if qtype in {"priority_ranking", "point_allocation", "branching_scenario", "image_hotspots"}:
        return False
    if is_ordering_type(question.get("type", "")):
        return True

    text = normalize_answer(question.get("question", ""))
    cues = [
        "remettez dans l ordre",
        "remettre dans l ordre",
        "mettre dans l ordre",
        "mettez dans l ordre",
        "classez dans l ordre",
        "classer dans l ordre",
        "ordonner",
        "ordonnez",
        "ordre chronologique",
        "ordre correct",
        "ordre attendu",
    ]
    return any(cue in text for cue in cues)


POINT_ALLOCATION_TYPES = {
    "point_allocation",
    "allocation_points",
}


def is_point_allocation_question(question: Dict[str, Any]) -> bool:
    qtype = normalize_answer(question.get("type", "")).replace(" ", "_")
    return qtype in POINT_ALLOCATION_TYPES


PRIORITY_RANKING_TYPES = {
    "priority_ranking",
    "prioritization",
    "priorisation",
}


def is_priority_ranking_question(question: Dict[str, Any]) -> bool:
    qtype = normalize_answer(question.get("type", "")).replace(" ", "_")
    return qtype in PRIORITY_RANKING_TYPES


def is_long_answer_question(question: Dict[str, Any]) -> bool:
    qtype = normalize_answer(question.get("type", "")).replace(" ", "_")
    return qtype in {"long_answer", "essay", "essay_response", "open_answer"}


def extract_activity_items(question: Dict[str, Any]) -> List[Dict[str, str]]:
    raw_items = question.get("items") or []
    parsed: List[Dict[str, str]] = []

    if isinstance(raw_items, list):
        for idx, item in enumerate(raw_items):
            if isinstance(item, dict):
                label = str(item.get("label") or option_label(idx)).strip().upper()
                text = str(item.get("text") or item.get("value") or "").strip()
            else:
                label = option_label(idx)
                text = str(item).strip()
            if text:
                parsed.append({"label": label, "text": text})

    return parsed


def structured_activity_prompt_text(question: Dict[str, Any]) -> str:
    text = str(question.get("question") or "")
    marker = re.search(
        r"\s*chantiers?\s+à\s+prioriser\s*:",
        text,
        flags=re.IGNORECASE,
    )
    if marker:
        clean = text[:marker.start()].strip()
        if clean:
            return clean
    return text


SELF_ASSESSMENT_TYPES = {
    "self_assessment",
    "self_evaluation",
    "self_rating",
    "likert",
    "rating_scale",
    "scale",
}


def is_self_assessment_question(question: Dict[str, Any]) -> bool:
    qtype = normalize_answer(question.get("type", "")).replace(" ", "_")
    if qtype in {"branching_scenario", "image_hotspots"}:
        return False
    if qtype in SELF_ASSESSMENT_TYPES:
        return True

    text = normalize_answer(question.get("question", ""))
    cues = [
        "auto evaluez",
        "auto evaluation",
        "evaluez de 1 a 5 votre maitrise",
        "evaluez votre maitrise de 1 a 5",
        "notez de 1 a 5 votre maitrise",
        "situez votre niveau de 1 a 5",
    ]
    return any(cue in text for cue in cues)


def extract_self_assessment_items(question: Dict[str, Any]) -> List[Dict[str, str]]:
    raw_items = question.get("self_assessment_items") or question.get("items") or []
    parsed: List[Dict[str, str]] = []

    if isinstance(raw_items, list) and raw_items:
        for idx, item in enumerate(raw_items):
            if isinstance(item, dict):
                label = str(item.get("label") or option_label(idx)).strip().upper()
                text = str(item.get("text") or item.get("value") or "").strip()
            else:
                raw = str(item).strip()
                match = re.match(r"^\s*([A-Za-z])\s*[\.\)\-:]\s*(.+)$", raw)
                if match:
                    label, text = match.group(1).upper(), match.group(2).strip()
                else:
                    label, text = option_label(idx), raw
            if text:
                parsed.append({"label": label, "text": text})
        if parsed:
            return parsed

    options = question.get("options") or []
    if isinstance(options, list) and options:
        for idx, item in enumerate(options):
            raw = str(item).strip()
            match = re.match(r"^\s*([A-Za-z])\s*[\.\)\-:]\s*(.+)$", raw)
            if match:
                label, text = match.group(1).upper(), match.group(2).strip()
            else:
                label, text = option_label(idx), raw
            if text:
                parsed.append({"label": label, "text": text})
        if parsed:
            return parsed

    text = str(question.get("question") or "")
    marker_match = re.search(
        r"(?:éléments?|elements?)\s+propos(?:é|e)s?\s*:\s*(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if marker_match:
        chunks = [chunk.strip() for chunk in marker_match.group(1).split("|") if chunk.strip()]
        for idx, chunk in enumerate(chunks):
            match = re.match(r"^\s*([A-Za-z])\s*[\.\)\-:]\s*(.+)$", chunk)
            if match:
                parsed.append({"label": match.group(1).upper(), "text": match.group(2).strip()})
            else:
                parsed.append({"label": option_label(idx), "text": chunk})

    return parsed


def self_assessment_prompt_text(question: Dict[str, Any]) -> str:
    text = str(question.get("question") or "")
    marker_match = re.search(
        r"\s*(?:éléments?|elements?)\s+propos(?:é|e)s?\s*:",
        text,
        flags=re.IGNORECASE,
    )
    if marker_match:
        clean = text[:marker_match.start()].strip()
        if clean:
            return clean
    return text


FILL_BLANK_TYPES = {
    "fill_blank",
    "fill_in_blank",
    "fill_in_the_blank",
    "cloze",
    "texte_a_trous",
    "question_a_trous",
    "completion",
}


def is_fill_blank_question(question: Dict[str, Any]) -> bool:
    qtype = normalize_answer(question.get("type", "")).replace(" ", "_")
    if qtype in {"branching_scenario", "image_hotspots"}:
        return False
    if qtype in FILL_BLANK_TYPES:
        return True

    text = str(question.get("question") or "")
    return bool(re.search(r"\[\s*(?:\.\.\.|…+)\s*\]", text))


def fill_blank_count(question: Dict[str, Any]) -> int:
    text = str(question.get("question") or "")
    return len(re.findall(r"\[\s*(?:\.\.\.|…+)\s*\]", text))


def fill_blank_prompt_text(question: Dict[str, Any]) -> str:
    text = str(question.get("question") or "")
    counter = {"value": 0}

    def repl(_match: Any) -> str:
        counter["value"] += 1
        return f"**[{counter['value']}]**"

    return re.sub(r"\[\s*(?:\.\.\.|…+)\s*\]", repl, text)


def _split_fill_blank_answer(value: Any, count: int) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value]
    if isinstance(value, dict):
        result = []
        for index in range(1, count + 1):
            result.append(str(value.get(str(index), value.get(index, ""))).strip())
        return result

    text = str(value or "").strip()
    if not text:
        return []

    parts = [part.strip() for part in re.split(r"\s*[|;]\s*", text) if part.strip()]
    if len(parts) == count:
        return parts
    return [text]


def get_fill_blank_expected(
    question: Dict[str, Any],
    count: int,
) -> List[List[str]]:
    if count <= 0:
        return []

    structured = question.get("blanks")
    if isinstance(structured, list) and len(structured) == count:
        expected: List[List[str]] = []
        for item in structured:
            alternatives: List[str] = []
            if isinstance(item, dict):
                primary = item.get("correct_answer") or item.get("answer") or item.get("value")
                if primary:
                    alternatives.append(str(primary).strip())
                accepted = item.get("accepted_answers") or item.get("accepted") or []
                if isinstance(accepted, str):
                    accepted = [
                        part.strip()
                        for part in re.split(r"\s*[|;]\s*", accepted)
                        if part.strip()
                    ]
                if isinstance(accepted, list):
                    alternatives.extend(
                        str(part).strip() for part in accepted if str(part).strip()
                    )
            elif str(item).strip():
                alternatives.append(str(item).strip())
            expected.append(list(dict.fromkeys(alternatives)))
        if all(expected):
            return expected

    correct_answers = question.get("correct_answers")
    if isinstance(correct_answers, list) and len(correct_answers) == count:
        return [[str(item).strip()] for item in correct_answers if str(item).strip()]

    correct_parts = _split_fill_blank_answer(
        question.get("correct_answer", ""),
        count,
    )
    if len(correct_parts) == count:
        return [[part] for part in correct_parts]

    accepted = question.get("accepted_answers") or []
    if isinstance(accepted, list) and len(accepted) == count:
        return [[str(item).strip()] for item in accepted if str(item).strip()]

    return []


def evaluate_fill_blank(
    question: Dict[str, Any],
    user_answer: Any,
) -> Dict[str, Any]:
    count = fill_blank_count(question)
    given = _split_fill_blank_answer(user_answer, count)
    expected = get_fill_blank_expected(question, count)

    if count <= 0:
        return {
            "score": 0.0,
            "is_correct": None,
            "correct_answer": question.get("correct_answer", ""),
            "selected_feedback": "Question à trous enregistrée pour correction manuelle.",
            "correct_feedback": question.get("explanation", ""),
        }

    if len(given) < count:
        given = given + [""] * (count - len(given))

    if not expected or len(expected) != count:
        return {
            "score": 0.0,
            "is_correct": None,
            "correct_answer": question.get("correct_answer", ""),
            "selected_feedback": (
                "Réponses enregistrées. La correction de cette ancienne question à trous "
                "n’est pas assez structurée pour une correction automatique fiable."
            ),
            "correct_feedback": (
                question.get("explanation", "")
                or "Correction manuelle requise pour cette question."
            ),
        }

    correct_flags = []
    for index in range(count):
        user_norm = normalize_answer(given[index])
        alternatives = [
            normalize_answer(value)
            for value in expected[index]
            if normalize_answer(value)
        ]
        correct_flags.append(bool(user_norm) and user_norm in alternatives)

    correct_count = sum(1 for flag in correct_flags if flag)
    score = correct_count / count if count else 0.0
    is_ok = correct_count == count

    if is_ok:
        selected_feedback = "Tous les champs sont correctement complétés."
    else:
        errors = []
        for index, flag in enumerate(correct_flags, start=1):
            if not flag:
                expected_text = " / ".join(expected[index - 1])
                errors.append(
                    f"[{index}] attendu : {expected_text}"
                )
        selected_feedback = (
            f"{correct_count} trou(s) sur {count} correct(s). "
            + " ; ".join(errors)
        )

    correct_feedback = "Réponses attendues : " + " | ".join(
        f"[{index}] {' / '.join(values)}"
        for index, values in enumerate(expected, start=1)
    )
    explanation = question.get("explanation", "")
    if explanation:
        correct_feedback += f". {explanation}"

    return {
        "score": score,
        "is_correct": is_ok,
        "correct_answer": [
            values[0] if values else ""
            for values in expected
        ],
        "selected_feedback": selected_feedback,
        "correct_feedback": correct_feedback,
    }


def extract_ordering_items(question: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw_items = question.get("ordering_items") or question.get("items") or []
    parsed: List[Dict[str, Any]] = []

    if isinstance(raw_items, list) and raw_items:
        for idx, item in enumerate(raw_items):
            if isinstance(item, dict):
                label = str(item.get("label") or option_label(idx)).strip().upper()
                text = str(item.get("text") or item.get("value") or "").strip()
                explicit = bool(item.get("label"))
            else:
                raw = str(item).strip()
                match = re.match(r"^\s*([A-Za-z])\s*[\.\)\-:]\s*(.+)$", raw)
                if match:
                    label, text, explicit = match.group(1).upper(), match.group(2).strip(), True
                else:
                    label, text, explicit = option_label(idx), raw, False
            if text:
                parsed.append({"label": label, "text": text, "explicit_label": explicit})
        if parsed:
            return parsed

    options = question.get("options") or []
    if isinstance(options, list) and options:
        for idx, item in enumerate(options):
            raw = str(item).strip()
            match = re.match(r"^\s*([A-Za-z])\s*[\.\)\-:]\s*(.+)$", raw)
            if match:
                label, text, explicit = match.group(1).upper(), match.group(2).strip(), True
            else:
                label, text, explicit = option_label(idx), raw, False
            if text:
                parsed.append({"label": label, "text": text, "explicit_label": explicit})
        if parsed:
            return parsed

    text = str(question.get("question") or "")
    marker = re.search(
        r"(?:éléments?|elements?)\s+à\s+remettre\s+dans\s+l[’']?ordre\s*:\s*(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if marker:
        chunks = [chunk.strip() for chunk in marker.group(1).split("|") if chunk.strip()]
        for idx, chunk in enumerate(chunks):
            match = re.match(r"^\s*([A-Za-z])\s*[\.\)\-:]\s*(.+)$", chunk)
            if match:
                parsed.append({
                    "label": match.group(1).upper(),
                    "text": match.group(2).strip(),
                    "explicit_label": True,
                })
            else:
                parsed.append({
                    "label": option_label(idx),
                    "text": chunk,
                    "explicit_label": False,
                })

    return parsed


def ordering_prompt_text(question: Dict[str, Any]) -> str:
    text = str(question.get("question") or "")
    marker = re.search(
        r"\s*(?:éléments?|elements?)\s+à\s+remettre\s+dans\s+l[’']?ordre\s*:",
        text,
        flags=re.IGNORECASE,
    )
    if marker:
        clean = text[:marker.start()].strip()
        if clean:
            return clean
    return text


def normalize_ordering_answer(value: Any, valid_labels: List[str]) -> List[str]:
    valid = {str(label).upper() for label in valid_labels}

    if isinstance(value, list):
        return [str(item).strip().upper() for item in value if str(item).strip()]

    if isinstance(value, dict):
        ordered = []
        for key in sorted(value, key=lambda item: str(item)):
            item = str(value[key]).strip().upper()
            if item:
                ordered.append(item)
        return ordered

    text = str(value or "").strip().upper()
    if not text:
        return []

    compact = re.sub(r"[^A-Z]", "", text)
    if compact and all(ch in valid for ch in compact):
        return list(compact)

    tokens = [token.upper() for token in re.findall(r"[A-Za-z]", text)]
    return [token for token in tokens if token in valid]


def get_ordering_expected_labels(
    question: Dict[str, Any],
    items: List[Dict[str, Any]],
) -> List[str]:
    labels = [str(item.get("label") or "").upper() for item in items if item.get("label")]
    valid = set(labels)

    explicit_order = question.get("correct_order") or question.get("expected_order")
    if isinstance(explicit_order, list):
        parsed = [str(item).strip().upper() for item in explicit_order if str(item).strip()]
        if parsed and len(parsed) == len(labels) and set(parsed) == valid:
            return parsed

    correct_answer = question.get("correct_answer")
    parsed = normalize_ordering_answer(correct_answer, labels)
    if parsed and len(parsed) == len(labels) and set(parsed) == valid:
        return parsed

    # Compatibilité avec les anciennes questions d'ordonnancement :
    # les éléments étaient mélangés dans l'énoncé mais étiquetés A, B, C...
    # selon l'ordre attendu.
    expected_alphabet = [option_label(i) for i in range(len(labels))]
    if (
        labels
        and all(item.get("explicit_label") for item in items)
        and set(labels) == set(expected_alphabet)
        and "ordre" in normalize_answer(question.get("question", ""))
    ):
        return expected_alphabet

    return []


def format_ordering_sequence(
    labels: List[str],
    items: List[Dict[str, Any]],
) -> str:
    by_label = {
        str(item.get("label") or "").upper(): str(item.get("text") or "")
        for item in items
    }
    return " → ".join(
        f"{label}. {by_label.get(label, '')}".strip()
        for label in labels
    )


def evaluate_answer(question: Dict[str, Any], user_answer: Any) -> Dict[str, Any]:
    qtype = question.get("type", "")
    options = question.get("options") or []
    correct_answer = question.get("correct_answer", "")

    if qtype == "branching_scenario":
        return evaluate_scenario(question, user_answer)
    if qtype == "image_hotspots":
        return evaluate_visual(question, user_answer)

    if qtype in ["single_choice", "true_false"]:
        is_ok = is_single_choice_correct(str(user_answer), str(correct_answer), options)
        user_label, user_text = resolve_answer_label_and_text(user_answer, options)
        correct_label, correct_text = resolve_answer_label_and_text(correct_answer, options)

        selected_feedback = get_feedback_for_label(question, user_label, user_text)
        correct_feedback = get_feedback_for_label(question, correct_label, correct_text)

        if not selected_feedback:
            selected_feedback = f"Réponse choisie : {user_text or user_answer}."
        if not correct_feedback:
            correct_feedback = question.get("explanation", "") or f"La bonne réponse est {correct_label or correct_answer}."

        return {
            "score": 1.0 if is_ok else 0.0,
            "is_correct": is_ok,
            "correct_answer": correct_answer,
            "selected_feedback": selected_feedback,
            "correct_feedback": correct_feedback,
        }

    if is_fill_blank_question(question):
        return evaluate_fill_blank(question, user_answer)

    if is_point_allocation_question(question):
        given = user_answer if isinstance(user_answer, dict) else {}
        allocations = given.get("allocations") if isinstance(given, dict) else {}
        allocations = allocations if isinstance(allocations, dict) else {}
        expected_total = int(question.get("total_points") or 0)
        received_total = 0
        for value in allocations.values():
            try:
                received_total += int(value or 0)
            except Exception:
                pass

        if expected_total and received_total != expected_total:
            feedback = (
                f"Répartition enregistrée, mais le total est de {received_total} "
                f"au lieu de {expected_total}. La réponse reste à corriger."
            )
        else:
            feedback = (
                "Répartition et justification enregistrées. "
                "Cette réponse nécessite une correction différée."
            )

        return {
            "score": 0.0,
            "is_correct": None,
            "correct_answer": question.get("evaluation_criteria") or "",
            "selected_feedback": feedback,
            "correct_feedback": question.get("explanation", ""),
        }

    if is_priority_ranking_question(question):
        given = user_answer if isinstance(user_answer, dict) else {}
        ranking = given.get("ranking") if isinstance(given, dict) else []
        ranking = ranking if isinstance(ranking, list) else []
        unique_count = len(set(str(item) for item in ranking if str(item)))
        expected_count = len(extract_activity_items(question))
        mode = str(question.get("ranking_mode") or "rank_all")

        if mode == "rank_all" and expected_count and unique_count != expected_count:
            feedback = (
                f"Classement enregistré mais incomplet : {unique_count} élément(s) "
                f"sur {expected_count}. Cette réponse reste à corriger."
            )
        else:
            feedback = (
                "Classement et justification enregistrés. "
                "Cette réponse nécessite une correction différée."
            )

        return {
            "score": 0.0,
            "is_correct": None,
            "correct_answer": question.get("evaluation_criteria") or "",
            "selected_feedback": feedback,
            "correct_feedback": question.get("explanation", ""),
        }

    if is_long_answer_question(question):
        text_answer = str(user_answer or "").strip()
        return {
            "score": 0.0,
            "is_correct": None,
            "correct_answer": question.get("evaluation_criteria") or question.get("rubric") or "",
            "selected_feedback": (
                "Réponse rédigée enregistrée. Elle est en attente de correction."
                if text_answer
                else "Aucune réponse rédigée n'a été saisie."
            ),
            "correct_feedback": question.get("explanation", ""),
        }

    if is_self_assessment_question(question):
        items = extract_self_assessment_items(question)
        given = user_answer if isinstance(user_answer, dict) else {}
        answered = {
            str(key).upper(): value
            for key, value in given.items()
            if str(value).strip() not in ["", "0", "None"]
        }
        expected_count = len(items)
        complete = expected_count == 0 or len(answered) >= expected_count

        feedback = "Auto-évaluation enregistrée (non notée)."
        if not complete:
            feedback = (
                f"Auto-évaluation enregistrée : {len(answered)} dimension(s) renseignée(s) "
                f"sur {expected_count}. Cette question n’entre pas dans le score."
            )

        return {
            "score": 0.0,
            "is_correct": None,
            "scorable": False,
            "correct_answer": "",
            "selected_feedback": feedback,
            "correct_feedback": question.get("explanation", ""),
        }

    if is_ordering_question(question):
        items = extract_ordering_items(question)
        labels = [str(item.get("label") or "").upper() for item in items]
        expected = get_ordering_expected_labels(question, items)
        given = normalize_ordering_answer(user_answer, labels)

        if not items or not expected:
            return {
                "score": 0.0,
                "is_correct": None,
                "correct_answer": expected or correct_answer,
                "selected_feedback": (
                    "Réponse enregistrée. Cette question d’ordonnancement ne contient "
                    "pas encore une correction structurée exploitable automatiquement."
                ),
                "correct_feedback": (
                    question.get("explanation", "")
                    or "Correction manuelle requise pour cette ancienne question."
                ),
            }

        correct_positions = sum(
            1 for idx, label in enumerate(expected)
            if idx < len(given) and given[idx] == label
        )
        score = correct_positions / len(expected) if expected else 0.0
        is_complete = len(given) == len(expected) and len(set(given)) == len(expected)
        is_ok = is_complete and given == expected

        if not is_complete:
            selected_feedback = (
                "L’ordre doit utiliser chaque élément une seule fois. "
                f"Réponse reçue : {' → '.join(given) if given else 'aucune'}."
            )
        elif is_ok:
            selected_feedback = "Toutes les étapes sont dans le bon ordre."
        else:
            selected_feedback = (
                f"{correct_positions} position(s) sur {len(expected)} sont correctes."
            )

        expected_text = format_ordering_sequence(expected, items)
        explanation = question.get("explanation", "")
        correct_feedback = f"Ordre attendu : {expected_text}."
        if explanation:
            correct_feedback += f" {explanation}"

        return {
            "score": score,
            "is_correct": is_ok,
            "correct_answer": expected,
            "selected_feedback": selected_feedback,
            "correct_feedback": correct_feedback,
        }

    if qtype == "matching":
        pairs = question.get("pairs") or []
        expected = {p.get("left", ""): p.get("right", "") for p in pairs}
        given = user_answer if isinstance(user_answer, dict) else {}

        if not expected:
            return {
                "score": 0.0,
                "is_correct": False,
                "correct_answer": expected,
                "selected_feedback": "Aucune paire de correction n'a été trouvée.",
                "correct_feedback": question.get("explanation", ""),
            }

        correct_count = 0
        wrong_lines = []
        for left, right in expected.items():
            given_right = given.get(left, "")
            if normalize_answer(given_right) == normalize_answer(right):
                correct_count += 1
            else:
                wrong_lines.append(f"{left} : tu as choisi « {given_right} », la réponse attendue était « {right} ».")

        score = correct_count / len(expected)
        if wrong_lines:
            selected_feedback = " ".join(wrong_lines)
        else:
            selected_feedback = "Toutes les associations sont correctes."

        correct_feedback = "Correction attendue : " + "; ".join(
            f"{left} -> {right}" for left, right in expected.items()
        )

        return {
            "score": score,
            "is_correct": score == 1.0,
            "correct_answer": expected,
            "selected_feedback": selected_feedback,
            "correct_feedback": correct_feedback,
        }

    if qtype == "short_answer":
        match = short_answer_matches(user_answer, question)
        correct_feedback = question.get("explanation", "") or f"Réponse attendue : {correct_answer}"
        if match is True:
            return {
                "score": 1.0,
                "is_correct": True,
                "correct_answer": correct_answer,
                "selected_feedback": "Réponse acceptée.",
                "correct_feedback": correct_feedback,
            }
        if match is False:
            return {
                "score": 0.0,
                "is_correct": False,
                "correct_answer": correct_answer,
                "selected_feedback": "La réponse ne correspond pas aux réponses acceptées.",
                "correct_feedback": correct_feedback,
            }

        return {
            "score": 0.0,
            "is_correct": None,
            "correct_answer": correct_answer,
            "selected_feedback": "Réponse enregistrée, à corriger manuellement.",
            "correct_feedback": correct_feedback,
        }

    return {
        "score": 0.0,
        "is_correct": None,
        "correct_answer": correct_answer,
        "selected_feedback": (
            "Type de question non pris en charge automatiquement. "
            "La réponse est conservée pour correction manuelle et ne pénalise pas le score automatique."
        ),
        "correct_feedback": question.get("explanation", ""),
    }


def recommendation_from_percentage(percentage: float) -> str:
    if percentage < 50:
        return "Debutant"
    if percentage < 80:
        return "Intermediaire"
    return "Avance"


def build_config(
    provider: str,
    ollama_base_url: str,
    model_name: str,
    difficulty: str,
    question_types: List[str],
    number_of_questions: int,
    audience: str,
    assessment_goal: str,
    cognitive_focus: str,
) -> QuizConfig:
    return QuizConfig(
        provider=provider,
        ollama_base_url=ollama_base_url,
        model_name=model_name,
        difficulty=difficulty,
        question_types=question_types,
        number_of_questions=number_of_questions,
        audience=audience,
        assessment_goal=assessment_goal,
        cognitive_focus=cognitive_focus,
    )


def quality_label(score: int) -> str:
    if score >= 80:
        return "Bon"
    if score >= 70:
        return "Acceptable"
    return "A relire"


def status_label(is_correct: Optional[bool]) -> str:
    if is_correct is None:
        return "À corriger"
    if is_correct:
        return "Correct"
    return "Incorrect"


def compute_domain_summary(details: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    summary: Dict[str, Dict[str, Any]] = {}

    for answer in details:
        if answer.get("question_type") == "self_assessment":
            continue
        domain = answer.get("domain") or "Non classé"
        item = summary.setdefault(
            domain,
            {
                "score": 0.0,
                "max_score": 0.0,
                "manual_count": 0,
                "total_questions": 0,
                "incorrect_questions": [],
                "remediations": set(),
                "objectives": set(),
                "concepts": set(),
            },
        )

        item["total_questions"] += 1

        if answer.get("is_correct") is None:
            item["manual_count"] += 1
        else:
            item["score"] += float(answer.get("score") or 0)
            item["max_score"] += float(answer.get("max_points", 1))
            if not answer.get("is_correct"):
                item["incorrect_questions"].append(answer)

        remediation = (answer.get("remediation") or "").strip()
        if remediation and (answer.get("is_correct") is False):
            item["remediations"].add(remediation)

        objective = (answer.get("learning_objective") or "").strip()
        if objective:
            item["objectives"].add(objective)

        concept = (answer.get("concept_evaluated") or "").strip()
        if concept and (answer.get("is_correct") is False):
            item["concepts"].add(concept)

    for item in summary.values():
        if item["max_score"]:
            item["percentage"] = round((item["score"] / item["max_score"]) * 100, 1)
        else:
            item["percentage"] = 0.0
        item["remediations"] = sorted(item["remediations"])
        item["objectives"] = sorted(item["objectives"])
        item["concepts"] = sorted(item["concepts"])

    return summary


def compute_cognitive_summary(details: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    summary: Dict[str, Dict[str, Any]] = {}

    for answer in details:
        if answer.get("question_type") == "self_assessment":
            continue
        level = answer.get("cognitive_level") or "Non renseigné"
        item = summary.setdefault(level, {"score": 0.0, "max_score": 0.0, "manual_count": 0, "total_questions": 0})
        item["total_questions"] += 1

        if answer.get("is_correct") is None:
            item["manual_count"] += 1
        else:
            item["score"] += float(answer.get("score") or 0)
            item["max_score"] += float(answer.get("max_points", 1))

    for item in summary.values():
        if item["max_score"]:
            item["percentage"] = round((item["score"] / item["max_score"]) * 100, 1)
        else:
            item["percentage"] = 0.0

    return summary


def infer_assessment_type(title: str) -> str:
    normalized = normalize_answer(title)

    if any(token in normalized for token in [
        "pre assessment",
        "preassessment",
        "pre test",
        "pretest",
        "diagnostic",
        "positionnement",
    ]):
        return "Pré-assessment"

    if any(token in normalized for token in [
        "examen final",
        "final exam",
        "evaluation finale",
        "évaluation finale",
    ]):
        return "Examen final"

    if any(token in normalized for token in [
        "examen blanc",
        "mock exam",
        "mock",
    ]):
        return "Examen blanc"

    if any(token in normalized for token in [
        "sommative",
        "summative",
    ]):
        return "Évaluation sommative"

    if any(token in normalized for token in [
        "quiz",
        "entrainement",
        "entraînement",
        "formatif",
        "formative",
        "training",
    ]):
        return "Entraînement / formatif"

    if "final" in normalized:
        return "Examen final"

    return "Autre"


def _progress_aggregate(
    rows: List[Dict[str, Any]],
    dimension: str,
) -> List[Dict[str, Any]]:
    groups: Dict[Any, Dict[str, Any]] = {}

    for row in rows:
        if row.get("question_type") == "self_assessment":
            continue
        if dimension == "subdomain":
            domain = (row.get("domain") or "Non classé").strip()
            subdomain = (row.get("subdomain") or "Non renseigné").strip()
            key = (domain, subdomain)
        else:
            key = (row.get(dimension) or "Non renseigné").strip()

        item = groups.setdefault(
            key,
            {
                "score": 0.0,
                "max_score": 0.0,
                "questions": 0,
                "manual": 0,
            },
        )
        item["questions"] += 1

        if row.get("is_correct") is None:
            item["manual"] += 1
        else:
            item["score"] += float(row.get("score") or 0)
            item["max_score"] += float(row.get("max_points", 1))

    result = []
    for key, data in groups.items():
        pct = (
            round((data["score"] / data["max_score"]) * 100, 1)
            if data["max_score"]
            else 0.0
        )
        if dimension == "subdomain":
            domain, subdomain = key
            result.append({
                "Domaine": domain,
                "Sous-domaine": subdomain,
                "Réussite": f"{pct}%",
                "Questions": data["questions"],
                "À corriger": data["manual"],
                "_pct": pct,
            })
        else:
            result.append({
                "Libellé": key,
                "Réussite": f"{pct}%",
                "Questions": data["questions"],
                "À corriger": data["manual"],
                "_pct": pct,
            })

    result.sort(key=lambda item: item.get("_pct", 0))
    return result


def render_global_progress(
    attempts: List[Dict[str, Any]],
    progress_rows: List[Dict[str, Any]],
) -> None:
    if not attempts:
        st.info("Aucune tentative terminée à synthétiser.")
        return

    chronological = list(reversed(attempts))
    assessment_types = []
    for attempt in chronological:
        kind = infer_assessment_type(attempt.get("quiz_title", ""))
        if kind not in assessment_types:
            assessment_types.append(kind)

    selected_types = st.multiselect(
        "Types d’évaluation inclus dans la vue globale",
        options=assessment_types,
        default=assessment_types,
        key="learner_global_assessment_types",
    )

    filtered_attempts = [
        attempt
        for attempt in chronological
        if infer_assessment_type(attempt.get("quiz_title", "")) in selected_types
    ]
    attempt_ids = {attempt.get("id") for attempt in filtered_attempts}
    filtered_rows = [
        row for row in progress_rows if row.get("attempt_id") in attempt_ids
    ]

    st.caption(
        "Pour les anciennes tentatives, le type d’évaluation est déduit du titre. "
        "Nous ajouterons ensuite une classification explicite dans les quiz."
    )

    if not filtered_attempts:
        st.warning("Aucune tentative ne correspond aux types sélectionnés.")
        return

    # La vue globale reprend les mêmes indicateurs que la vue par tentative,
    # mais calculés sur l'ensemble des réponses des évaluations sélectionnées.
    global_domain_summary = compute_domain_summary(filtered_rows)
    global_cognitive_summary = compute_cognitive_summary(filtered_rows)
    global_improvement_plan = build_improvement_plan(
        global_domain_summary,
        global_cognitive_summary,
    )

    global_score = sum(
        float(row.get("score") or 0)
        for row in filtered_rows
        if row.get("is_correct") is not None
    )
    global_max_score = float(sum(
        float(row.get("max_points", 1))
        for row in filtered_rows
        if row.get("is_correct") is not None
    ))
    global_manual_count = sum(
        1
        for row in filtered_rows
        if row.get("is_correct") is None
        and row.get("question_type") != "self_assessment"
    )
    global_percentage = (
        round((global_score / global_max_score) * 100, 1)
        if global_max_score
        else 0.0
    )
    global_recommended_level = recommendation_from_percentage(global_percentage)

    st.markdown("### Synthèse visuelle")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Score global", f"{global_percentage}%")
    col2.metric("Niveau conseillé", global_recommended_level)
    col3.metric(
        "Score",
        f"{round(global_score, 2)} / {round(global_max_score, 2)}",
    )
    col4.metric("À corriger", global_manual_count)

    st.progress(min(max(global_percentage / 100, 0), 1))
    st.write(
        f"**Parcours :** {len(filtered_attempts)} tentative(s) sélectionnée(s)"
    )
    st.caption(
        "Le score global rapporte les points obtenus aux points possibles sur les évaluations sélectionnées."
    )

    st.markdown("### Visualisation des résultats")
    chart_col1, chart_col2 = st.columns(2)

    with chart_col1:
        st.markdown("#### Répartition des points obtenus")
        render_pie_chart(global_domain_summary)

    with chart_col2:
        st.markdown("#### Radar par domaine")
        render_radar_chart(global_domain_summary)

    st.markdown("#### Compétences cognitives")
    render_cognitive_bar_chart(global_cognitive_summary)

    st.markdown("### Résultat par domaine")
    render_domain_table(global_domain_summary)

    st.markdown("### Pistes de travail personnalisées")
    for item in global_improvement_plan:
        st.warning(item)

    first_score = float(filtered_attempts[0].get("percentage") or 0)
    last_score = float(filtered_attempts[-1].get("percentage") or 0)
    best_score = max(float(item.get("percentage") or 0) for item in filtered_attempts)
    delta = round(last_score - first_score, 1)

    st.markdown("### Progression dans le temps")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Tentatives", len(filtered_attempts))
    m2.metric("Premier score", f"{round(first_score, 1)}%")
    m3.metric("Dernier score", f"{round(last_score, 1)}%", delta=f"{delta:+.1f} pts")
    m4.metric("Meilleur score", f"{round(best_score, 1)}%")

    x_values = list(range(1, len(filtered_attempts) + 1))
    y_values = [float(item.get("percentage") or 0) for item in filtered_attempts]

    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(x_values, y_values, marker="o", linewidth=2)
    ax.set_ylim(0, 100)
    ax.set_xlabel("Tentative")
    ax.set_ylabel("Score (%)")
    ax.set_xticks(x_values)
    ax.grid(axis="y", alpha=0.25)
    st.pyplot(fig)
    plt.close(fig)

    journey_rows = []
    for index, attempt in enumerate(filtered_attempts, start=1):
        journey_rows.append({
            "#": index,
            "Date": str(attempt.get("created_at") or ""),
            "Type": infer_assessment_type(attempt.get("quiz_title", "")),
            "Évaluation": attempt.get("quiz_title", ""),
            "Score": f"{round(float(attempt.get('percentage') or 0), 1)}%",
        })
    st.dataframe(journey_rows, width="stretch", hide_index=True)

    st.markdown("### Résultat par sous-domaine")
    subdomain_rows = _progress_aggregate(filtered_rows, "subdomain")
    if subdomain_rows:
        visible_subdomain_rows = [
            {k: v for k, v in row.items() if k != "_pct"}
            for row in subdomain_rows
        ]
        st.dataframe(visible_subdomain_rows, width="stretch", hide_index=True)
    else:
        st.info("Aucune donnée de sous-domaine disponible.")

    domain_names = sorted({
        (row.get("domain") or "Non classé").strip()
        for row in filtered_rows
        if (row.get("domain") or "").strip()
    })

    if domain_names:
        st.markdown("### Évolution d’un domaine")
        selected_domain = st.selectbox(
            "Domaine à suivre dans le temps",
            options=domain_names,
            key="learner_global_domain_follow",
        )

        domain_points = []
        for index, attempt in enumerate(filtered_attempts, start=1):
            rows_for_attempt = [
                row
                for row in filtered_rows
                if row.get("attempt_id") == attempt.get("id")
                and (row.get("domain") or "Non classé").strip() == selected_domain
                and row.get("is_correct") is not None
            ]
            if not rows_for_attempt:
                continue
            score = sum(float(row.get("score") or 0) for row in rows_for_attempt)
            pct = round((score / sum(r.get("max_points", 1) for r in rows_for_attempt)) * 100, 1)
            domain_points.append((index, pct, attempt.get("quiz_title", "")))

        if domain_points:
            fig_domain, ax_domain = plt.subplots(figsize=(9, 4))
            ax_domain.plot(
                [point[0] for point in domain_points],
                [point[1] for point in domain_points],
                marker="o",
                linewidth=2,
            )
            ax_domain.set_ylim(0, 100)
            ax_domain.set_xlabel("Tentative")
            ax_domain.set_ylabel("Réussite du domaine (%)")
            ax_domain.set_title(selected_domain)
            ax_domain.set_xticks([point[0] for point in domain_points])
            ax_domain.grid(axis="y", alpha=0.25)
            st.pyplot(fig_domain)
            plt.close(fig_domain)
        else:
            st.info("Pas encore assez de données pour suivre ce domaine dans le temps.")


def build_improvement_plan(domain_summary: Dict[str, Dict[str, Any]], cognitive_summary: Dict[str, Dict[str, Any]]) -> List[str]:
    plan = []

    weak_domains = [
        (domain, data)
        for domain, data in domain_summary.items()
        if data.get("max_score", 0) > 0 and data.get("percentage", 0) < 80
    ]
    weak_domains.sort(key=lambda kv: (kv[1].get("percentage", 0), -kv[1].get("total_questions", 0)))

    for domain, data in weak_domains[:3]:
        pct = data.get("percentage", 0)
        if pct < 50:
            prefix = "Priorité forte"
            action = "reprendre les bases avec une fiche de synthèse, puis refaire un quiz court ciblé."
        elif pct < 70:
            prefix = "À consolider"
            action = "revoir les erreurs, refaire des questions d'entraînement et vérifier les notions confondues."
        else:
            prefix = "Consolidation légère"
            action = "faire quelques questions supplémentaires pour stabiliser les acquis."

        concepts = ", ".join(data.get("concepts", [])[:3])
        if concepts:
            concept_text = f" Notions à reprendre : {concepts}."
        else:
            concept_text = ""

        if data.get("remediations"):
            remediation = " ".join(data["remediations"][:2])
        else:
            remediation = action

        plan.append(f"{prefix} — {domain} : {pct}% de réussite. {remediation}{concept_text}")

    weak_cognitive = [
        (level, data)
        for level, data in cognitive_summary.items()
        if data.get("max_score", 0) > 0 and data.get("percentage", 0) < 70
    ]
    weak_cognitive.sort(key=lambda kv: kv[1].get("percentage", 0))

    if weak_cognitive:
        level, data = weak_cognitive[0]
        plan.append(
            f"Compétence cognitive à travailler — {level} : {data.get('percentage', 0)}%. "
            "Prévoir des exercices plus guidés sur ce niveau avant de passer au niveau supérieur."
        )

    if not plan:
        plan.append("Aucun domaine prioritaire détecté sur les questions corrigées automatiquement. Prévoir un entraînement d'entretien pour maintenir le niveau.")

    return plan


def _chart_labels_values(summary: Dict[str, Dict[str, Any]]) -> tuple[List[str], List[float]]:
    labels = []
    values = []
    for label, data in summary.items():
        if data.get("max_score", 0) > 0:
            labels.append(label)
            values.append(float(data.get("percentage", 0)))
    return labels, values


def render_pie_chart(domain_summary: Dict[str, Dict[str, Any]]) -> None:
    labels, values = _chart_labels_values(domain_summary)
    if not labels:
        st.info("Camembert indisponible : aucun domaine corrigé automatiquement.")
        return

    # Le camembert représente la part relative des points obtenus par domaine.
    point_labels = []
    point_values = []
    for label, data in domain_summary.items():
        if data.get("score", 0) > 0:
            point_labels.append(label)
            point_values.append(float(data.get("score", 0)))

    if not point_values:
        point_labels = labels
        point_values = [1 for _ in labels]

    fig, ax = plt.subplots(figsize=(4.8, 4.8))
    ax.pie(point_values, labels=point_labels, autopct="%1.0f%%", startangle=90)
    ax.axis("equal")
    st.pyplot(fig)


def render_radar_chart(domain_summary: Dict[str, Dict[str, Any]]) -> None:
    labels, values = _chart_labels_values(domain_summary)
    if len(labels) < 2:
        st.info("Radar indisponible : il faut au moins 2 domaines renseignés.")
        return

    angles = [n / float(len(labels)) * 2 * math.pi for n in range(len(labels))]
    values_closed = values + values[:1]
    angles_closed = angles + angles[:1]

    fig = plt.figure(figsize=(5.8, 5.8))
    ax = plt.subplot(111, polar=True)
    ax.plot(angles_closed, values_closed, linewidth=2)
    ax.fill(angles_closed, values_closed, alpha=0.15)
    ax.set_xticks(angles)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 100)
    ax.set_yticks([20, 40, 60, 80, 100])
    ax.set_yticklabels(["20", "40", "60", "80", "100"])
    st.pyplot(fig)


def render_cognitive_bar_chart(cognitive_summary: Dict[str, Dict[str, Any]]) -> None:
    labels, values = _chart_labels_values(cognitive_summary)
    if not labels:
        st.info("Graphique cognitif indisponible : aucun niveau cognitif corrigé automatiquement.")
        return

    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.bar(labels, values)
    ax.set_ylim(0, 100)
    ax.set_ylabel("Réussite (%)")
    ax.set_xlabel("Compétence cognitive")
    ax.set_title("Résultat par compétence cognitive")
    for index, value in enumerate(values):
        ax.text(index, min(value + 2, 100), f"{value:.0f}%", ha="center")
    plt.xticks(rotation=20, ha="right")
    st.pyplot(fig)


def render_domain_table(domain_summary: Dict[str, Dict[str, Any]]) -> None:
    rows = []
    for domain, data in sorted(domain_summary.items(), key=lambda kv: kv[1].get("percentage", 0)):
        rows.append(
            {
                "Domaine": domain,
                "Réussite": f"{data.get('percentage', 0)}%",
                "Score": f"{round(data.get('score', 0), 2)} / {round(data.get('max_score', 0), 2)}",
                "Questions": data.get("total_questions", 0),
                "À corriger": data.get("manual_count", 0),
            }
        )

    if rows:
        st.dataframe(rows, width="stretch", hide_index=True)
    else:
        st.info("Aucun domaine exploitable.")


def render_attempt_report(attempt: Dict[str, Any], details: List[Dict[str, Any]], show_learner: bool = True) -> None:
    percentage = round(float(attempt.get("percentage") or 0), 1)
    recommended_level = attempt.get("recommended_level") or recommendation_from_percentage(percentage)
    score = round(float(attempt.get("score") or 0), 2)
    max_score = round(float(attempt.get("max_score") or 0), 2)

    domain_summary = compute_domain_summary(details)
    cognitive_summary = compute_cognitive_summary(details)
    improvement_plan = build_improvement_plan(domain_summary, cognitive_summary)

    st.markdown("### Synthèse visuelle")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Score global", f"{percentage}%")
    col2.metric("Niveau conseillé", recommended_level)
    col3.metric("Score", f"{score} / {max_score}")
    col4.metric("À corriger", attempt.get("manual_count") or 0)

    st.progress(min(max(percentage / 100, 0), 1))

    if show_learner:
        st.write(f"**Apprenant :** {attempt.get('learner_name', '')} ({attempt.get('learner_email', '')})")
        st.write(f"**Groupe :** {attempt.get('group_name') or '-'}")

    st.write(f"**Quiz :** {attempt.get('quiz_title', '')}")

    st.markdown("### Visualisation des résultats")
    chart_col1, chart_col2 = st.columns(2)

    with chart_col1:
        st.markdown("#### Répartition des points obtenus")
        render_pie_chart(domain_summary)

    with chart_col2:
        st.markdown("#### Radar par domaine")
        render_radar_chart(domain_summary)

    st.markdown("#### Compétences cognitives")
    render_cognitive_bar_chart(cognitive_summary)

    st.markdown("### Résultat par domaine")
    render_domain_table(domain_summary)

    st.markdown("### Pistes de travail personnalisées")
    for item in improvement_plan:
        st.warning(item)

    self_assessment_answers = [
        answer for answer in details
        if answer.get("question_type") == "self_assessment"
    ]
    if self_assessment_answers:
        st.markdown("### Auto-évaluation (non notée)")
        for answer in self_assessment_answers:
            values = parse_json_text(answer.get("user_answer_json") or "")
            with st.expander(
                f"Q{answer['question_index']} — Auto-évaluation — "
                f"{answer.get('domain') or 'Non classé'}",
                expanded=False,
            ), st.container(key=f"quiz_text_self_{attempt['id']}_{answer['question_index']}"):
                render_presentation_image((answer.get("question_snapshot_json") or {}).get("presentation_image"))
                st.write(answer.get("question_text", ""))
                if isinstance(values, dict) and values:
                    for key, value in values.items():
                        st.write(f"**{key}** : {value}/5")
                else:
                    st.caption(f"Réponse : {answer.get('user_answer_json') or '-'}")
                st.info("Cette question mesure votre perception de maîtrise et n’entre pas dans le score.")

    st.markdown("### Réponses détaillées")
    for answer in details:
        if answer.get("question_type") == "self_assessment":
            continue
        ok = answer.get("is_correct")
        label = status_label(ok)

        if ok is True:
            box = st.success
        elif ok is False:
            box = st.error
        else:
            box = st.warning

        with st.expander(
            f"Q{answer['question_index']} — {label} — {answer.get('domain') or 'Non classé'} — score {round(float(answer.get('score') or 0), 2)}",
            expanded=ok is False,
        ), st.container(key=f"quiz_text_report_{attempt['id']}_{answer['question_index']}"):
            snapshot = answer.get("question_snapshot_json") or {}
            render_question_context_and_media(snapshot)
            st.write(answer["question_text"])
            if snapshot.get("cdpo_pilot"):
                case_id = snapshot.get("case_id")
                if snapshot.get("image_alt") and case_id in cdpo.CASE_IDS:
                    st.image(str(cdpo.WIDGET / "images" / f"{case_id}.png"), caption=snapshot["image_alt"])
                for label, field in (("Ta réponse", "user_answer_json"), ("Réponse attendue", "correct_answer_json")):
                    st.markdown(f"**{label}**")
                    for line in parse_json_text(answer[field]):
                        st.text(line)
                if snapshot.get("source_excerpt"):
                    st.caption(snapshot["source_excerpt"])
            elif snapshot.get("domain_player") or domain_player.workshop_mode(snapshot):
                from utils.domain_attempt_ui import render_answer_summary, render_structured_correction
                if render_structured_correction(snapshot, answer):
                    # The complete saved correction already includes the key,
                    # skill and revision advice. Never append generic feedback.
                    continue
                render_answer_summary(snapshot, answer)
            else:
                st.caption(f"Réponse apprenant : {answer['user_answer_json']}")
                st.caption(f"Correction : {answer['correct_answer_json']}")

            if ok is False:
                box(answer.get("selected_feedback") or "La réponse choisie n'est pas la réponse attendue.")
                st.info(answer.get("correct_feedback") or answer.get("explanation") or "Aucune explication détaillée disponible.")
            elif ok is True:
                box(answer.get("correct_feedback") or answer.get("explanation") or "Bonne réponse.")
            else:
                box(answer.get("selected_feedback") or "Réponse à corriger manuellement.")
                st.info(answer.get("correct_feedback") or answer.get("explanation") or "Aucune correction automatique disponible.")

            # A choice-specific message may accompany the trainer’s general explanation.
            explanation = answer.get("explanation") or ""
            feedback = answer.get("correct_feedback") or ""
            if explanation and feedback and explanation not in feedback:
                st.markdown(explanation)

            if snapshot.get("type") == "image_hotspots":
                raw_answer = answer.get("user_answer_json") or "{}"
                selected_points = (
                    parse_json_text(raw_answer) if isinstance(raw_answer, str)
                    else raw_answer
                )
                render_visual_correction(
                    snapshot,
                    selected_points if isinstance(selected_points, dict) else {"points": []},
                )

            if answer.get("learning_objective"):
                st.write(f"**Objectif pédagogique :** {answer['learning_objective']}")
            if answer.get("cognitive_level"):
                st.write(f"**Compétence cognitive :** {answer['cognitive_level']}")
            if answer.get("competency"):
                st.write(f"**Compétence évaluée :** {answer['competency']}")
            if answer.get("remediation"):
                st.write(f"**Piste de révision :** {answer['remediation']}")

def login_screen() -> None:
    render_v22_13_login_home_intro()

    if st.query_params.get("epreuve") == "ecrit":
        st.subheader("Examen écrit CDPO")
        st.caption("Utilise ton identifiant et ton code d’invitation. Les écrits de ta promotion apparaîtront dans « Examen écrit ».")
    pilot_link = st.query_params.get("pilote") == "cdpo"
    if pilot_link:
        st.subheader("CDPO Pre-assessment · Test apprenant")
        st.caption(f"{len(cdpo.CASE_IDS)} questions · 30 minutes indicatives. "
                   "Connecte-toi puis sélectionne « Tester le pré-assessment CDPO » dans « Quiz préparé ».")

    col_learner, col_trainer = st.columns(2)

    with col_learner:
        st.subheader("Accès apprenant")
        with st.form("learner_invitation", clear_on_submit=True):
            login = st.text_input("Email ou identifiant", key="login_learner_email")
            code = st.text_input("Code personnel de l’invitation", type="password", key="login_learner_code")
            enter = st.form_submit_button("Entrer comme apprenant", type="primary")
        if enter:
            account = enrolment.account(login, code=code)
            if account:
                with learner_records():
                    st.session_state.learner = create_or_get_learner(account["name"], account["login"], account["cohort"])
                st.session_state.enrol_revision = account["revision"]
                st.session_state.role = "learner"
                st.rerun()
            else:
                st.error("Accès indisponible. Vérifie ton identifiant et ton code auprès du formateur.")
        if PILOT_CODE:
            with st.expander("Accès d’essai · compte pilote", expanded=pilot_link):
                st.caption("Utilise le code de démonstration fourni par le formateur.")
                with st.form("pilot_login", clear_on_submit=True):
                    shared = st.text_input("Code d’accès au pilote", type="password")
                    test = st.form_submit_button("Entrer dans le pilote")
                if test:
                    if hmac.compare_digest(shared.strip().encode(), PILOT_CODE.encode()):
                        st.session_state.learner = create_or_get_learner("Pilote", enrolment.PILOT, "TEST-CDPO")
                        st.session_state.pilot_authenticated = True
                        st.session_state.role = "learner"
                        st.rerun()
                    else:
                        st.error("Code d’accès au pilote incorrect.")
        elif pilot_link:
            st.info("L’accès de démonstration est fermé. Utilise ton invitation personnelle.")

    with col_trainer:
        st.subheader("Accès formateur")
        st.info("Le formateur voit la création, l’import, l’historique et les résultats.")

        trainer_password = st.text_input("Mot de passe formateur", type="password", key="login_trainer_password")

        if st.button("Entrer comme formateur", width="stretch"):
            proof = hashlib.sha256(trainer_password.encode()).hexdigest()
            if trainer_password and hmac.compare_digest(proof, trainer_key()):
                st.session_state.trainer_proof = proof
                st.session_state.role = "trainer"
                st.rerun()
            else:
                st.error("Mot de passe formateur incorrect.")

def render_analysis(analysis: Dict[str, Any]) -> None:
    if not analysis:
        st.info("Aucune analyse pédagogique disponible.")
        return

    if analysis.get("error"):
        st.error(analysis.get("error"))
        return

    st.markdown("### Objectif pédagogique détecté")
    st.info(analysis.get("training_goal", ""))

    concepts = analysis.get("key_concepts") or []
    st.markdown("### Notions clés")
    if not concepts:
        st.warning("Aucune notion clé détectée.")
    else:
        for i, concept in enumerate(concepts, start=1):
            with st.expander(f"Notion {i} - {concept.get('concept', '')}", expanded=i <= 3):
                st.write(f"**Définition :** {concept.get('definition', '')}")
                st.write(f"**Importance :** {concept.get('importance', '')}/5")
                st.write(f"**Angle de question :** {concept.get('question_angle', '')}")
                if concept.get("source_excerpt"):
                    st.caption(f"Extrait source : {concept.get('source_excerpt')}")


def _media_items(raw_media: Any) -> List[Dict[str, Any]]:
    if not raw_media:
        return []

    if isinstance(raw_media, str):
        return [{"type": "image", "url": raw_media}]

    if isinstance(raw_media, dict):
        return [raw_media]

    if isinstance(raw_media, list):
        items = []
        for item in raw_media:
            if isinstance(item, str):
                items.append({"type": "image", "url": item})
            elif isinstance(item, dict):
                items.append(item)
        return items

    return []


def render_question_media(raw_media: Any) -> None:
    for media in _media_items(raw_media):
        media_type = normalize_answer(
            media.get("type")
            or media.get("media_type")
            or "image"
        ).replace(" ", "_")
        source = (
            media.get("url")
            or media.get("path")
            or media.get("source")
            or media.get("src")
            or ""
        )
        caption = media.get("caption") or media.get("title") or ""
        alt_text = media.get("alt_text") or media.get("alt") or ""

        if not source:
            continue

        if media_type in {"image", "illustration", "diagram", "schema"}:
            try:
                st.image(
                    source,
                    caption=caption or alt_text or None,
                    use_container_width=True,
                )
                if alt_text and alt_text != caption:
                    st.caption(f"Description : {alt_text}")
            except Exception:
                st.warning("Le média associé à cette question n'a pas pu être affiché.")
        else:
            label = caption or "Ouvrir le document associé"
            try:
                st.link_button(label, source)
            except Exception:
                st.caption(f"{label} : {source}")


def render_question_context_and_media(question: Dict[str, Any]) -> None:
    if not isinstance(question, dict):
        return

    context = (
        question.get("context")
        or question.get("case_context")
        or question.get("case_study")
    )
    top_media = question.get("media")
    if not top_media and question.get("image_url"):
        top_media = {
            "type": "image",
            "url": question.get("image_url"),
            "caption": question.get("image_caption") or "",
            "alt_text": question.get("image_alt_text") or "",
        }

    if context:
        if isinstance(context, str):
            context = {
                "title": "Cas pratique / contexte",
                "text": context,
                "collapsible": True,
            }

        if isinstance(context, dict):
            title = str(
                context.get("title")
                or context.get("label")
                or "Cas pratique / contexte"
            ).strip()
            text = str(
                context.get("text")
                or context.get("content")
                or context.get("description")
                or ""
            ).strip()
            collapsible = bool(context.get("collapsible", True))
            expanded = bool(context.get("expanded", False))
            context_media = context.get("media")

            if collapsible:
                with st.expander(title, expanded=expanded):
                    if text:
                        st.markdown(text)
                    render_question_media(context_media)
            else:
                st.markdown(f"#### {title}")
                if text:
                    st.markdown(text)
                render_question_media(context_media)

    if question.get("type") != "image_hotspots":
        render_question_media(top_media)
    render_presentation_image(question.get("presentation_image"))


def render_creator_question(question: Dict[str, Any], index: int) -> None:
    qtype = question.get("type", "")
    score = int(question.get("quality_score") or 0)

    with st.expander(f"Question {index} — {qtype} — score {score}/100 ({quality_label(score)})", expanded=True):
        col_meta1, col_meta2, col_meta3 = st.columns(3)
        col_meta1.markdown(f"**Niveau :** {question.get('difficulty', '')}")
        col_meta2.markdown(f"**Cognitif :** {question.get('cognitive_level', '')}")
        col_meta3.markdown(f"**Domaine :** {question.get('domain', 'Non classé')}")

        st.markdown(f"**Compétence évaluée :** {question.get('competency', '')}")
        st.markdown(f"**Notion évaluée :** {question.get('concept_evaluated', '')}")
        render_question_context_and_media(question)
        st.markdown(question.get("question", ""))

        pairs = question.get("pairs") or []
        options = question.get("options") or []

        if qtype == "image_hotspots":
            st.markdown("**Repérage sur image — correction formateur**")
            st.caption("Les zones vertes sont les anomalies attendues.")
            render_visual_correction(question, {"points": []})
            for zone in question.get("hotspots") or []:
                st.write(
                    f"{zone.get('id')}. {zone.get('label')} "
                    f"({'attendu' if zone.get('is_target') else 'leurre'})"
                )
        elif qtype == "branching_scenario":
            st.markdown("**Scénario à décisions successives**")
            st.caption(
                f"{len(question.get('scenario_nodes') or [])} étapes possibles. "
                "Le chemin dépend des décisions de l'apprenant."
            )
            for node in question.get("scenario_nodes") or []:
                st.markdown(f"**{node.get('id')} — {node.get('prompt')}**")
                for choice in node.get("choices") or []:
                    st.write(
                        f"{choice.get('id')}. {choice.get('label')} "
                        f"→ {choice.get('next')} — score {choice.get('score')}"
                    )
                    st.caption("Conséquence : " + str(choice.get("consequence") or ""))
        elif is_point_allocation_question(question):
            items = extract_activity_items(question)
            st.markdown("**Répartition de points**")
            st.caption(
                f"Total à répartir : {question.get('total_points') or 'non défini'}"
            )
            for item in items:
                st.write(f"{item.get('label')}. {item.get('text')}")
            if question.get("require_justification", True):
                st.caption("Une justification de l'arbitrage est demandée.")
        elif is_priority_ranking_question(question):
            items = extract_activity_items(question)
            st.markdown("**Priorisation**")
            mode = question.get("ranking_mode") or "non défini"
            st.caption(f"Mode : {mode}")
            for item in items:
                st.write(f"{item.get('label')}. {item.get('text')}")
            if question.get("require_justification", True):
                st.caption("Une justification de l'arbitrage est demandée.")
        elif is_long_answer_question(question):
            st.markdown("**Réponse rédigée — correction différée**")
            criteria = question.get("evaluation_criteria") or question.get("rubric") or []
            if criteria:
                st.caption("Critères d'évaluation :")
                if isinstance(criteria, list):
                    for criterion in criteria:
                        st.write(f"- {criterion}")
                else:
                    st.write(criteria)
        elif is_fill_blank_question(question):
            count = fill_blank_count(question)
            st.markdown(fill_blank_prompt_text(question))
            st.caption(f"{count} champ(s) à compléter.")
            if question.get("word_bank"):
                st.caption(
                    "Étiquettes : "
                    + " · ".join(parse_word_bank(question.get("word_bank")))
                )
            expected = get_fill_blank_expected(question, count)
            if expected and len(expected) == count:
                st.success(
                    "Réponses attendues : "
                    + " | ".join(
                        f"[{idx}] {' / '.join(values)}"
                        for idx, values in enumerate(expected, start=1)
                    )
                )
            else:
                st.warning("Correction structurée indisponible : contrôle manuel nécessaire.")
        elif is_ordering_question(question):
            items = extract_ordering_items(question)
            expected = get_ordering_expected_labels(question, items)
            if items:
                st.markdown("**Éléments à ordonner**")
                for item in items:
                    st.write(f"{item.get('label')}. {item.get('text')}")
            if expected:
                st.success(f"Ordre attendu : {format_ordering_sequence(expected, items)}")
            else:
                st.warning("Ordre attendu non structuré : correction manuelle nécessaire.")
        elif qtype == "matching" and pairs:
            col_left, col_right = st.columns(2)
            with col_left:
                st.markdown("**Colonne A**")
                for pair_index, pair in enumerate(pairs, start=1):
                    st.write(f"{pair_index}. {pair.get('left', '')}")
            with col_right:
                st.markdown("**Colonne B**")
                for pair_index, pair in enumerate(pairs, start=1):
                    label = chr(64 + pair_index)
                    st.write(f"{label}. {pair.get('right', '')}")

            st.markdown("**Correction**")
            for pair in pairs:
                st.success(f"{pair.get('left', '')} -> {pair.get('right', '')}")
        else:
            feedbacks = question.get("feedbacks") or {}
            for option_index, option in enumerate(options):
                label = chr(65 + option_index)
                st.write(f"{label}. {option}")
                if feedbacks.get(label):
                    st.caption(f"Feedback {label} : {feedbacks[label]}")

            st.success(f"Réponse correcte : {question.get('correct_answer', '')}")

        st.write(f"**Explication :** {question.get('explanation', '')}")
        if question.get("remediation"):
            st.write(f"**Piste de révision :** {question.get('remediation')}")
        if question.get("source_excerpt"):
            st.caption(f"Extrait source : {question.get('source_excerpt')}")


def has_interactive_card_activity(question: Dict[str, Any]) -> bool:
    """Question widgets requiring immediate reruns cannot be nested in st.form."""
    if question.get("type") in {"branching_scenario", "image_hotspots"}:
        return True
    if is_priority_ranking_question(question):
        return can_render_ordering(extract_activity_items(question))
    if is_point_allocation_question(question):
        return (
            can_render_ordering(extract_activity_items(question))
            and int(question.get("total_points") or 0) > 0
        )
    if is_fill_blank_question(question):
        return can_render_word_bank(question, fill_blank_count(question))
    if is_ordering_question(question):
        return can_render_ordering(extract_ordering_items(question))
    if question.get("type") == "matching":
        return can_render_matching(question.get("pairs") or [])
    return False


def render_interactive_preview(question: Dict[str, Any], preview_key: str) -> None:
    """Trainer-only passation preview without any writes to the question bank."""
    st.caption(
        f"Formation : {question.get('training_scope') or '-'} · "
        f"Domaine : {question.get('domain') or '-'} · "
        f"Sous-domaine : {question.get('subdomain') or '-'}"
    )
    render_question_context_and_media(question)
    if question.get("type") == "image_hotspots":
        st.markdown(question.get("question") or "")
        answer = render_visual(question, f"{preview_key}_visual")
        is_complete = visual_complete(question, answer)
    elif question.get("type") == "branching_scenario":
        st.markdown(question.get("question") or "")
        answer = render_scenario(question, f"{preview_key}_scenario")
        is_complete = is_scenario_complete(question, answer)
    elif is_priority_ranking_question(question):
        st.markdown(structured_activity_prompt_text(question))
        answer = render_priority_cards(
            question, extract_activity_items(question), f"{preview_key}_priority"
        )
        is_complete = is_complete_decision(question, answer)
    elif is_point_allocation_question(question):
        st.markdown(structured_activity_prompt_text(question))
        answer = render_point_budget(
            question, extract_activity_items(question), f"{preview_key}_budget"
        )
        is_complete = is_complete_decision(question, answer)
    elif is_fill_blank_question(question) and can_render_word_bank(
        question, fill_blank_count(question)
    ):
        st.markdown(fill_blank_prompt_text(question))
        answer = render_word_bank_tokens(
            parse_word_bank(question.get("word_bank")),
            fill_blank_count(question),
            f"{preview_key}_words",
        )
        is_complete = is_complete_decision(question, answer)
    elif is_ordering_question(question):
        st.markdown(ordering_prompt_text(question))
        items = extract_ordering_items(question)
        answer = render_ordering_cards(items, f"{preview_key}_cards")
        is_complete = len(answer) == len(items)
    elif question.get("type") == "matching":
        st.markdown(question.get("question") or "")
        pairs = question.get("pairs") or []
        answer = render_matching_cards(pairs, f"{preview_key}_cards")
        is_complete = len(answer) == len(pairs)
    else:
        st.info("Cette question n'a pas encore de prévisualisation interactive.")
        return

    st.caption("Aucune réponse de cet aperçu n'est enregistrée dans la base.")
    if st.button(
        "Voir la correction de cet essai",
        key=f"{preview_key}_validate",
        disabled=not is_complete,
        type="primary",
    ):
        st.session_state[f"{preview_key}_result"] = {
            "answer": answer,
            "evaluation": evaluate_answer(question, answer),
        }

    prior = st.session_state.get(f"{preview_key}_result")
    if prior and prior.get("answer") == answer:
        result = prior["evaluation"]
        score = round(float(result.get("score") or 0) * 100)
        if result.get("is_correct") is True:
            st.success(f"Réponse correcte · {score} %")
        elif result.get("is_correct") is False:
            st.warning(f"Résultat de l'essai : {score} % des éléments corrects")
        else:
            st.info("Arbitrage enregistré pour cet essai : correction pédagogique différée.")
        if result.get("selected_feedback"):
            st.write(result["selected_feedback"])
        if result.get("correct_feedback"):
            st.info(result["correct_feedback"])
        if question.get("type") == "image_hotspots":
            render_visual_correction(question, answer)
        if question.get("remediation"):
            st.caption(f"Piste de révision : {question['remediation']}")


def render_test_question(
    question: Dict[str, Any], index: int, attempt_id: Optional[int] = None,
    *, preview_key: Optional[str] = None,
) -> Any:
    qtype = question.get("type", "")
    st.markdown(f"### Question {index}")
    widget_index = f"{preview_key}_{index}" if preview_key else index
    with st.container(key=f"quiz_text_{attempt_id or 'preview'}_{widget_index}"):
        render_question_context_and_media(question)
        if is_point_allocation_question(question) or is_priority_ranking_question(question):
            st.markdown(structured_activity_prompt_text(question))
        elif is_fill_blank_question(question):
            st.markdown(fill_blank_prompt_text(question))
        elif is_self_assessment_question(question):
            st.markdown(self_assessment_prompt_text(question))
        elif is_ordering_question(question):
            st.markdown(ordering_prompt_text(question))
        else:
            st.markdown(question.get("question", ""))

    options = question.get("options") or []
    pairs = question.get("pairs") or []

    if qtype == "image_hotspots":
        return render_visual(
            question, f"attempt_{attempt_id or 'preview'}_question_{widget_index}_visual"
        )

    if qtype == "branching_scenario":
        return render_scenario(
            question, f"attempt_{attempt_id or 'preview'}_question_{widget_index}_scenario"
        )

    if is_priority_ranking_question(question) and can_render_ordering(
        extract_activity_items(question)
    ):
        return render_priority_cards(
            question,
            extract_activity_items(question),
            f"attempt_{attempt_id or 'preview'}_question_{widget_index}_priority",
        )

    if is_point_allocation_question(question) and has_interactive_card_activity(question):
        return render_point_budget(
            question,
            extract_activity_items(question),
            f"attempt_{attempt_id or 'preview'}_question_{widget_index}_budget",
        )

    if is_fill_blank_question(question) and can_render_word_bank(
        question, fill_blank_count(question)
    ):
        return render_word_bank_tokens(
            parse_word_bank(question.get("word_bank")),
            fill_blank_count(question),
            f"attempt_{attempt_id or 'preview'}_question_{widget_index}_words",
        )

    if is_point_allocation_question(question):
        items = extract_activity_items(question)
        total_points = int(question.get("total_points") or 0)
        st.caption(
            f"Répartis exactement {total_points} point(s) entre les critères ci-dessous."
        )
        allocations = {}
        for item in items:
            allocations[str(item.get("label") or "").upper()] = st.number_input(
                f"{item.get('label')}. {item.get('text')}",
                min_value=0,
                max_value=max(total_points, 0),
                value=0,
                step=1,
                key=f"point_allocation_{widget_index}_{item.get('label')}",
            )
        used = sum(int(value or 0) for value in allocations.values())
        if total_points:
            st.caption(f"Total réparti : {used} / {total_points}")
        justification = st.text_area(
            "Justifie ton arbitrage",
            key=f"point_allocation_justification_{widget_index}",
            height=150,
        )
        return {
            "allocations": allocations,
            "justification": justification,
            "total": used,
        }

    if is_priority_ranking_question(question):
        items = extract_activity_items(question)
        labels = [str(item.get("label") or "").upper() for item in items]
        display = {
            str(item.get("label") or "").upper():
            f"{str(item.get('label') or '').upper()}. {item.get('text', '')}"
            for item in items
        }
        mode = str(question.get("ranking_mode") or "rank_all")
        positions = len(items)
        if mode == "top_n":
            positions = min(int(question.get("top_n") or len(items)), len(items))
        st.caption(
            "Classe les éléments du plus prioritaire au moins prioritaire."
            if mode == "rank_all"
            else f"Sélectionne et classe les {positions} priorités principales."
        )
        ranking = []
        for position_index in range(positions):
            selected = st.selectbox(
                f"Priorité {position_index + 1}",
                options=[""] + labels,
                format_func=lambda value, mapping=display: (
                    "Choisir…" if not value else mapping.get(value, value)
                ),
                key=f"priority_ranking_{widget_index}_{position_index}",
            )
            if selected:
                ranking.append(selected)
        justification = st.text_area(
            "Justifie ton arbitrage",
            key=f"priority_ranking_justification_{widget_index}",
            height=150,
        )
        return {
            "ranking": ranking,
            "justification": justification,
        }

    if is_long_answer_question(question):
        max_words = int(question.get("max_words") or 0)
        response = st.text_area(
            "Votre réponse rédigée",
            key=f"long_answer_{widget_index}",
            height=280,
            placeholder="Rédigez votre réponse de manière structurée...",
        )
        word_count = len(response.split())
        if max_words:
            st.caption(f"{word_count} / {max_words} mot(s)")
            if word_count > max_words:
                st.warning("La réponse dépasse la longueur indicative prévue.")
        else:
            st.caption(f"{word_count} mot(s)")
        return response

    if is_fill_blank_question(question):
        count = fill_blank_count(question)
        if count <= 0:
            return st.text_input(
                "Ta réponse",
                key=f"fill_blank_fallback_{widget_index}",
            )

        st.caption(
            "Complète chaque champ correspondant au numéro affiché dans la phrase."
        )
        answers = {}
        for blank_index in range(1, count + 1):
            answers[str(blank_index)] = st.text_input(
                f"Réponse [{blank_index}]",
                key=f"fill_blank_{widget_index}_{blank_index}",
            )
        return answers

    if is_self_assessment_question(question):
        items = extract_self_assessment_items(question)
        if not items:
            st.warning(
                "Cette auto-évaluation ne contient pas encore de dimensions structurées."
            )
            return st.text_input(
                "Votre auto-évaluation",
                key=f"self_assessment_fallback_{widget_index}",
            )

        st.caption(
            "Pour chaque dimension : 1 = maîtrise très faible · 2 = faible · "
            "3 = intermédiaire · 4 = bonne · 5 = très bonne."
        )
        answers = {}
        labels = {
            0: "Choisir…",
            1: "1 — Très faible",
            2: "2 — Faible",
            3: "3 — Intermédiaire",
            4: "4 — Bonne",
            5: "5 — Très bonne",
        }
        for item in items:
            value = st.selectbox(
                f"{item.get('label')}. {item.get('text')}",
                options=[0, 1, 2, 3, 4, 5],
                format_func=lambda v, mapping=labels: mapping[v],
                key=f"self_assessment_{widget_index}_{item.get('label')}",
            )
            if value:
                answers[str(item.get("label") or "").upper()] = value
        return answers

    if is_ordering_question(question):
        items = extract_ordering_items(question)
        if not items:
            st.warning(
                "Cette ancienne question d’ordonnancement ne contient pas encore "
                "d’éléments structurés. Saisis l’ordre attendu avec les lettres."
            )
            return st.text_input(
                "Ton ordre (exemple : ABCDE)",
                key=f"ordering_fallback_{widget_index}",
            )

        if can_render_ordering(items):
            return render_ordering_cards(
                items, f"attempt_{attempt_id or 'preview'}_question_{widget_index}_ordering_cards"
            )

        labels = [str(item.get("label") or "").upper() for item in items]
        display = {
            str(item.get("label") or "").upper():
            f"{str(item.get('label') or '').upper()}. {item.get('text', '')}"
            for item in items
        }
        st.caption("Place chaque élément une seule fois, du premier au dernier.")
        answer = []
        for position in range(len(items)):
            selected = st.selectbox(
                f"{position + 1}e position",
                options=[""] + labels,
                format_func=lambda value, mapping=display: (
                    "Choisir…" if not value else mapping.get(value, value)
                ),
                key=f"ordering_{widget_index}_{position}",
            )
            if selected:
                answer.append(selected)
        return answer

    if qtype in ["single_choice", "true_false"]:
        display_options = [f"{option_label(i)}. {option}" for i, option in enumerate(options)]
        selected = st.radio(
            "Choisis une réponse",
            options=display_options,
            key=f"test_answer_{widget_index}",
        )
        if selected:
            return selected.split(".", 1)[0].strip()
        return ""

    if qtype == "matching" and pairs:
        if can_render_matching(pairs):
            return render_matching_cards(
                pairs, f"attempt_{attempt_id or 'preview'}_question_{widget_index}_matching_cards"
            )
        right_options = [p.get("right", "") for p in pairs]
        given = {}
        for pair in pairs:
            left = pair.get("left", "")
            given[left] = st.selectbox(
                f"Associer : {left}",
                options=[""] + right_options,
                key=f"matching_{widget_index}_{left}",
            )
        return given

    if qtype == "short_answer":
        return st.text_area("Ta réponse", key=f"short_answer_{widget_index}", height=120)

    return st.text_input("Ta réponse", key=f"generic_answer_{widget_index}")


def render_session_question(
    question: Dict[str, Any],
    index: int,
    session_id: int,
    participant_id: Optional[int] = None,
) -> Any:
    qtype = question.get("type", "")
    st.markdown(f"### Question {index}")
    render_question_context_and_media(question)
    if is_point_allocation_question(question) or is_priority_ranking_question(question):
        st.markdown(structured_activity_prompt_text(question))
    elif is_fill_blank_question(question):
        st.markdown(fill_blank_prompt_text(question))
    elif is_self_assessment_question(question):
        st.markdown(self_assessment_prompt_text(question))
    elif is_ordering_question(question):
        st.markdown(ordering_prompt_text(question))
    else:
        st.markdown(question.get("question", ""))

    options = question.get("options") or []
    pairs = question.get("pairs") or []
    prefix = f"session_{session_id}_{index}"
    lot2_key = f"session_{session_id}_participant_{participant_id or 'preview'}_question_{index}"

    if qtype == "image_hotspots":
        return render_visual(question, f"{lot2_key}_visual")

    if qtype == "branching_scenario":
        return render_scenario(question, f"{lot2_key}_scenario")

    if is_priority_ranking_question(question) and can_render_ordering(
        extract_activity_items(question)
    ):
        return render_priority_cards(
            question, extract_activity_items(question), f"{lot2_key}_priority"
        )

    if is_point_allocation_question(question) and has_interactive_card_activity(question):
        return render_point_budget(
            question, extract_activity_items(question), f"{lot2_key}_budget"
        )

    if is_fill_blank_question(question) and can_render_word_bank(
        question, fill_blank_count(question)
    ):
        return render_word_bank_tokens(
            parse_word_bank(question.get("word_bank")),
            fill_blank_count(question),
            f"{lot2_key}_words",
        )

    if is_point_allocation_question(question):
        items = extract_activity_items(question)
        total_points = int(question.get("total_points") or 0)
        allocations = {}
        st.caption(
            f"Répartis exactement {total_points} point(s) entre les critères ci-dessous."
        )
        for item in items:
            allocations[str(item.get("label") or "").upper()] = st.number_input(
                f"{item.get('label')}. {item.get('text')}",
                min_value=0,
                max_value=max(total_points, 0),
                value=0,
                step=1,
                key=f"{prefix}_point_allocation_{item.get('label')}",
            )
        used = sum(int(value or 0) for value in allocations.values())
        if total_points:
            st.caption(f"Total réparti : {used} / {total_points}")
        justification = st.text_area(
            "Justifie ton arbitrage",
            key=f"{prefix}_point_allocation_justification",
            height=150,
        )
        return {
            "allocations": allocations,
            "justification": justification,
            "total": used,
        }

    if is_priority_ranking_question(question):
        items = extract_activity_items(question)
        labels = [str(item.get("label") or "").upper() for item in items]
        display = {
            str(item.get("label") or "").upper():
            f"{str(item.get('label') or '').upper()}. {item.get('text', '')}"
            for item in items
        }
        mode = str(question.get("ranking_mode") or "rank_all")
        positions = len(items)
        if mode == "top_n":
            positions = min(int(question.get("top_n") or len(items)), len(items))
        ranking = []
        for position_index in range(positions):
            selected = st.selectbox(
                f"Priorité {position_index + 1}",
                options=[""] + labels,
                format_func=lambda value, mapping=display: (
                    "Choisir…" if not value else mapping.get(value, value)
                ),
                key=f"{prefix}_priority_ranking_{position_index}",
            )
            if selected:
                ranking.append(selected)
        justification = st.text_area(
            "Justifie ton arbitrage",
            key=f"{prefix}_priority_ranking_justification",
            height=150,
        )
        return {
            "ranking": ranking,
            "justification": justification,
        }

    if is_long_answer_question(question):
        response = st.text_area(
            "Votre réponse rédigée",
            key=f"{prefix}_long_answer",
            height=280,
            placeholder="Rédigez votre réponse de manière structurée...",
        )
        st.caption(f"{len(response.split())} mot(s)")
        return response

    if is_fill_blank_question(question):
        count = fill_blank_count(question)
        if count <= 0:
            return st.text_input(
                "Ta réponse",
                key=f"{prefix}_fill_blank_fallback",
            )

        st.caption(
            "Complète chaque champ correspondant au numéro affiché dans la phrase."
        )
        answers = {}
        for blank_index in range(1, count + 1):
            answers[str(blank_index)] = st.text_input(
                f"Réponse [{blank_index}]",
                key=f"{prefix}_fill_blank_{blank_index}",
            )
        return answers

    if is_self_assessment_question(question):
        items = extract_self_assessment_items(question)
        if not items:
            return st.text_input(
                "Votre auto-évaluation",
                key=f"{prefix}_self_assessment_fallback",
            )
        st.caption(
            "Pour chaque dimension : 1 = maîtrise très faible · 2 = faible · "
            "3 = intermédiaire · 4 = bonne · 5 = très bonne."
        )
        answers = {}
        labels = {
            0: "Choisir…",
            1: "1 — Très faible",
            2: "2 — Faible",
            3: "3 — Intermédiaire",
            4: "4 — Bonne",
            5: "5 — Très bonne",
        }
        for item in items:
            value = st.selectbox(
                f"{item.get('label')}. {item.get('text')}",
                options=[0, 1, 2, 3, 4, 5],
                format_func=lambda v, mapping=labels: mapping[v],
                key=f"{prefix}_self_assessment_{item.get('label')}",
            )
            if value:
                answers[str(item.get("label") or "").upper()] = value
        return answers

    if is_ordering_question(question):
        items = extract_ordering_items(question)
        if not items:
            return st.text_input(
                "Ton ordre (exemple : ABCDE)",
                key=f"{prefix}_ordering_fallback",
            )
        if can_render_ordering(items):
            return render_ordering_cards(
                items,
                f"session_{session_id}_participant_{participant_id or 'unknown'}_question_{index}_ordering_cards",
            )
        labels = [str(item.get("label") or "").upper() for item in items]
        display = {
            str(item.get("label") or "").upper():
            f"{str(item.get('label') or '').upper()}. {item.get('text', '')}"
            for item in items
        }
        st.caption("Place chaque élément une seule fois, du premier au dernier.")
        answer = []
        for position in range(len(items)):
            selected = st.selectbox(
                f"{position + 1}e position",
                options=[""] + labels,
                format_func=lambda value, mapping=display: (
                    "Choisir…" if not value else mapping.get(value, value)
                ),
                key=f"{prefix}_ordering_{position}",
            )
            if selected:
                answer.append(selected)
        return answer

    if qtype in ["single_choice", "true_false"]:
        display_options = [f"{option_label(i)}. {option}" for i, option in enumerate(options)]
        selected = st.radio("Choisis une réponse", options=display_options, key=f"{prefix}_answer")
        if selected:
            return selected.split(".", 1)[0].strip()
        return ""

    if qtype == "matching" and pairs:
        if can_render_matching(pairs):
            return render_matching_cards(
                pairs,
                f"session_{session_id}_participant_{participant_id or 'unknown'}_question_{index}_matching_cards",
            )
        right_options = [p.get("right", "") for p in pairs]
        given = {}
        for pair in pairs:
            left = pair.get("left", "")
            given[left] = st.selectbox(
                f"Associer : {left}",
                options=[""] + right_options,
                key=f"{prefix}_matching_{left}",
            )
        return given

    if qtype == "short_answer":
        return st.text_area("Ta réponse", key=f"{prefix}_short_answer", height=120)

    return st.text_input("Ta réponse", key=f"{prefix}_generic_answer")


def render_session_correction(answer: Dict[str, Any], question: Dict[str, Any]) -> None:
    if not answer:
        return

    if answer.get("is_correct") is True:
        st.success(answer.get("correct_feedback") or question.get("explanation", "") or "Bonne réponse.")
    elif answer.get("is_correct") is False:
        st.error(answer.get("selected_feedback") or "La réponse choisie n'est pas correcte.")
        st.info(answer.get("correct_feedback") or question.get("explanation", "") or "Correction indisponible.")
    else:
        st.warning(answer.get("selected_feedback") or "Réponse enregistrée, à corriger manuellement.")
        st.info(answer.get("correct_feedback") or question.get("explanation", "") or "Correction indisponible.")
    if question.get("type") == "image_hotspots":
        raw_answer = answer.get("user_answer_json") or answer.get("user_answer") or {}
        selected_points = (
            parse_json_text(raw_answer) if isinstance(raw_answer, str)
            else raw_answer
        )
        render_visual_correction(
            question,
            selected_points if isinstance(selected_points, dict) else {"points": []},
        )

def _manual_lines(value: str) -> List[str]:
    return [
        line.strip()
        for line in str(value or "").splitlines()
        if line.strip()
    ]


def _manual_lettered_items(lines: List[str]) -> List[Dict[str, str]]:
    return [
        {"label": option_label(index), "text": text}
        for index, text in enumerate(lines)
        if text
    ]


def _manual_pairs(value: str) -> List[Dict[str, str]]:
    pairs = []
    for line in _manual_lines(value):
        if "=>" not in line:
            continue
        left, right = line.split("=>", 1)
        left = left.strip()
        right = right.strip()
        if left and right:
            pairs.append({"left": left, "right": right})
    return pairs


def _manual_image_data_url(uploaded_file: Any) -> str:
    if uploaded_file is None:
        return ""
    raw = uploaded_file.getvalue()
    if not raw:
        return ""
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError(
            "Image trop volumineuse pour un stockage intégré. "
            "Utilise une image de moins de 2 Mo ou une URL."
        )
    mime = getattr(uploaded_file, "type", None) or "image/png"
    encoded = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _manual_type_label(value: str) -> str:
    labels = {
        "single_choice": "QCM — choix unique",
        "true_false": "Vrai / Faux",
        "matching": "Appariement",
        "ordering": "Ordonnancement",
        "fill_blank": "Question à trous",
        "self_assessment": "Auto-positionnement",
        "point_allocation": "Répartition de points",
        "priority_ranking": "Priorisation / classement",
        "branching_scenario": "Scénario à décisions successives",
        "image_hotspots": "Analyse visuelle — zones cliquables",
        "short_answer": "Réponse libre courte",
        "long_answer": "Réponse rédigée longue",
    }
    return labels.get(value, value)


def render_manual_scenario_editor() -> Dict[str, Any]:
    """Guide trainers through three or more genuine decision branches."""
    sample = rows_to_scenario_quiz(scenario_example_rows())["questions"][0]
    sample_nodes = sample["scenario_nodes"]
    st.caption(
        "Un scénario se compose de plusieurs étapes. Chaque choix conduit "
        "à une autre étape ou termine le parcours. La conséquence apparaît "
        "immédiatement, le score et la correction seulement à la fin."
    )
    count = int(st.number_input(
        "Nombre d'étapes possibles dans le scénario",
        min_value=2, max_value=8, value=3, step=1,
        key="manual_scenario_node_count",
    ))
    ids = [f"S{i}" for i in range(1, count + 1)]
    nodes = []
    for index, nid in enumerate(ids):
        example_node = sample_nodes[index] if index < len(sample_nodes) else {}
        with st.expander(
            f"Étape {nid} — situation et décisions", expanded=index == 0
        ):
            prompt = st.text_area(
                "Situation présentée à l'apprenti",
                value=str(example_node.get("prompt") or ""),
                height=100,
                key=f"manual_scenario_{nid}_prompt",
            )
            number_of_choices = int(st.number_input(
                f"Nombre de décisions possibles à {nid}",
                min_value=2, max_value=4, value=2, step=1,
                key=f"manual_scenario_{nid}_choice_count",
            ))
            choices = []
            for choice_index in range(number_of_choices):
                cid = chr(65 + choice_index)
                example_choices = example_node.get("choices") or []
                example_choice = (
                    example_choices[choice_index]
                    if choice_index < len(example_choices) else {}
                )
                st.markdown(f"**Décision {cid}**")
                label = st.text_input(
                    f"Action proposée — {nid}/{cid}",
                    value=str(example_choice.get("label") or ""),
                    key=f"manual_scenario_{nid}_{cid}_label",
                )
                targets = ["END"] + [value for value in ids if value != nid]
                example_target = str(example_choice.get("next") or "END")
                target = st.selectbox(
                    f"Si l'apprenti choisit {cid}, où va-t-il ?",
                    options=targets,
                    index=targets.index(example_target) if example_target in targets else 0,
                    format_func=lambda value: (
                        "Terminer le scénario" if value == "END" else f"Continuer à {value}"
                    ),
                    key=f"manual_scenario_{nid}_{cid}_next",
                )
                consequence = st.text_area(
                    f"Conséquence visible après {nid}/{cid}",
                    value=str(example_choice.get("consequence") or ""),
                    height=75,
                    key=f"manual_scenario_{nid}_{cid}_consequence",
                )
                default_score = int(round(float(example_choice.get("score") or 0) * 100))
                score = st.slider(
                    f"Pertinence pédagogique de cette décision — {nid}/{cid} (%)",
                    0, 100, default_score, 5,
                    key=f"manual_scenario_{nid}_{cid}_score",
                ) / 100.0
                rationale = st.text_area(
                    f"Explication de correction — {nid}/{cid}",
                    value=str(example_choice.get("rationale") or ""),
                    height=70,
                    key=f"manual_scenario_{nid}_{cid}_rationale",
                )
                choices.append({
                    "id": cid, "label": label, "next": target,
                    "consequence": consequence, "score": score,
                    "rationale": rationale,
                })
            nodes.append({"id": nid, "prompt": prompt, "choices": choices})
    st.caption(
        "Le contrôle refusera les étapes inaccessibles, les boucles et les destinations "
        "inexistantes. Une question peut comporter plusieurs chemins de durée différente."
    )
    return {
        "scenario_start": "S1",
        "scenario_nodes": nodes,
    }


def trainer_app() -> None:
    st.title("Espace formateur")
    st.caption("Création, import enrichi, sauvegarde, restitutions, résultats et exports.")

    with st.sidebar:
        st.success("Connecté : formateur")
        st.button("Se déconnecter", on_click=logout, width="stretch")

        space = st.radio("Espace de travail", ["Formation", "Mes stagiaires", "Copies à corriger"])

    if space == "Mes stagiaires":
        enrol_ui.trainer()
        return

    if space == "Copies à corriger":
        written_ui.trainer()
        return

    with st.sidebar:
        st.header("Paramètres créateur")
        provider = st.selectbox("Moteur de génération", ["Mode demo sans IA", "Ollama local"])

        model_name = "gemma3:1b"
        ollama_base_url = "http://localhost:11434"
        if provider == "Ollama local":
            model_name = st.text_input("Modèle Ollama", value="gemma3:1b")
            ollama_base_url = st.text_input("URL Ollama", value="http://localhost:11434")

        difficulty = st.selectbox("Niveau", ["Debutant", "Intermediaire", "Avance"])
        cognitive_focus = st.selectbox(
            "Compétence cognitive visée",
            ["Memorisation", "Comprehension", "Application", "Analyse", "Mixte"],
            index=1,
        )
        number_of_questions = st.slider("Nombre de questions", min_value=3, max_value=30, value=5)
        question_types = st.multiselect(
            "Types de questions",
            [
                "QCM - une seule bonne reponse",
                "Vrai / Faux",
                "Question courte",
                "Rapprochement d'idees",
            ],
            default=["QCM - une seule bonne reponse"],
        )
        audience = st.text_input("Public cible", value="apprenants en formation professionnelle")
        assessment_goal = st.text_area(
            "Objectif pédagogique",
            value="",
            height=100,
            placeholder="Exemple : vérifier que l'apprenant sait appliquer une notion à une situation concrète.",
        )

    tab_input, tab_manual, tab_analysis, tab_quiz, tab_results, tab_history, tab_export, tab_bank, tab_sessions, tab_settings = st.tabs([
        "1. Source",
        "2. Création manuelle",
        "3. Analyse pédagogique",
        "4. Quiz créateur",
        "5. Résultats",
        "6. Historique quiz",
        "7. Export",
        "8. Banque de questions",
        "9. Sessions",
        "Paramètres accès",
    ])

    with tab_input:
        st.subheader("Importer ou coller un support de formation")

        with st.expander(
            "Lot 4 — Analyse visuelle · cliquer sur les zones d'une image",
            expanded=False,
        ):
            st.write(
                "Teste le repérage directement sur une image. Les points sont "
                "mémorisés pendant cet essai seulement, sans écriture en base."
            )
            visual_questions = rows_to_visual_quiz(
                visual_example_rows(), filename="exemples_analyse_visuelle.xlsx"
            )["questions"]
            visual_index = st.selectbox(
                "Choisir un exercice visuel",
                options=list(range(len(visual_questions))),
                format_func=lambda i: (
                    f"{visual_questions[i].get('domain')} — "
                    f"{visual_questions[i].get('question')}"
                ),
                key="trainer_visual_demo_index",
            )
            render_interactive_preview(
                visual_questions[visual_index],
                f"trainer_visual_demo_{visual_index}",
            )
            vc1, vc2 = st.columns(2)
            with vc1:
                st.download_button(
                    "Télécharger le modèle Excel — zones cliquables",
                    data=visual_xlsx_bytes(),
                    file_name="modele_analyse_visuelle_zones.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="trainer_visual_model_xlsx",
                    width="stretch",
                )
            with vc2:
                st.download_button(
                    "Télécharger le modèle CSV — zones cliquables",
                    data=visual_csv_bytes(),
                    file_name="modele_analyse_visuelle_zones.csv",
                    mime="text/csv",
                    key="trainer_visual_model_csv",
                    width="stretch",
                )
            st.caption(
                "Une ligne du modèle représente une zone. Plusieurs lignes "
                "portant le même visual_id constituent un exercice. "
                "L'import industriel existant les ajoute ensuite à la banque."
            )

        with st.expander(
            "Lot 3 — Scénarios à décisions successives · aperçu apprenti sans enregistrer",
            expanded=False,
        ):
            st.write(
                "Choisis un cas. Tes décisions modifient réellement la suite "
                "de l'histoire. Les conséquences apparaissent à chaque étape. "
                "L'aperçu n'enregistre aucune donnée dans Supabase."
            )
            sample_scenarios = rows_to_scenario_quiz(
                scenario_example_rows(), filename="scenarios_exemples.xlsx"
            )["questions"]
            scenario_index = st.selectbox(
                "Choisir une mise en situation",
                options=list(range(len(sample_scenarios))),
                format_func=lambda i: (
                    f"{sample_scenarios[i].get('domain')} — "
                    f"{sample_scenarios[i].get('question')}"
                ),
                key="trainer_scenario_demo_index",
            )
            render_interactive_preview(
                sample_scenarios[scenario_index],
                f"trainer_scenario_demo_{scenario_index}",
            )
            c1, c2 = st.columns(2)
            with c1:
                st.download_button(
                    "Télécharger le modèle Excel — scénarios",
                    data=scenario_xlsx_bytes(),
                    file_name="modele_scenarios_embranchements.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="trainer_scenario_model_xlsx",
                    width="stretch",
                )
            with c2:
                st.download_button(
                    "Télécharger le modèle CSV — scénarios",
                    data=scenario_csv_bytes(),
                    file_name="modele_scenarios_embranchements.csv",
                    mime="text/csv",
                    key="trainer_scenario_model_csv",
                    width="stretch",
                )
            st.caption(
                "Une ligne du modèle correspond à une décision. "
                "Plusieurs lignes ayant le même scenario_id forment un scénario. "
                "Pour alimenter la banque, utilise l'import industriel juste en dessous."
            )

        with st.expander(
            "Ateliers interactifs — lots 1 et 2 · aperçu apprenti sans enregistrer",
            expanded=False,
        ):
            st.write(
                "Teste un exercice avec les cartes avant de l'importer dans la banque. "
                "Cet aperçu ne crée ni quiz ni résultats apprenants."
            )
            demo_quiz = rows_to_quiz(
                interactive_example_rows(), filename="ateliers_lots_1_2_exemples.xlsx"
            )
            demo_questions = demo_quiz.get("questions") or []
            demo_index = st.selectbox(
                "Choisir un exercice",
                options=list(range(len(demo_questions))),
                format_func=lambda i, questions=demo_questions: (
                    f"{i + 1}. {questions[i].get('type')} — "
                    f"{questions[i].get('domain')} : "
                    f"{questions[i].get('question')}"
                ),
                key="trainer_interactive_demo_choice",
            )
            demo_question = demo_questions[demo_index]
            render_interactive_preview(
                demo_question, f"trainer_interactive_demo_{demo_index}"
            )

        with st.expander(
            "Import industriel — CSV / Excel / JSON",
            expanded=True,
        ):
            st.markdown(
                "Importe un lot de questions enrichies avec les mêmes possibilités que la création manuelle : "
                "cas pratique, image, QCM, réponse libre, priorisation, ordonnancement, etc. "
                "Le fichier est contrôlé avant ajout."
            )

            with st.expander("Comment remplir un cas pratique dans le CSV ?", expanded=True):
                st.markdown(
                    """
**Principe : une ligne = une question.**  
Pour plusieurs questions basées sur le même exposé, utilise le même **`case_id`**.

- `case_id` : identifiant commun du cas, par exemple `CAS-RGPD-001`.
- `context_title` : titre du cas.
- `context_text` : exposé complet. Tu peux le renseigner uniquement sur la première ligne du cas.
- `context_collapsible` : `true` pour afficher le cas dans un volet ouvrir/fermer.
- `option_a` à `option_f` : propositions du QCM.
- `correct_answer` : lettre de la bonne réponse (`A`, `B`, `C`...).
- `feedback_a` à `feedback_f` : explication spécifique à chaque proposition.
- `explanation` : correction générale affichée après la réponse.
- `remediation` : piste de révision.
- `source_excerpt` : référence au support, à la norme ou au texte source.

**Exemple :** la première ligne porte `case_id = CAS-RGPD-001` + tout l'exposé.  
Les lignes suivantes utilisent seulement `case_id = CAS-RGPD-001` : l'application reprend automatiquement le même exposé.

Pour une image, renseigne `media_url`, puis éventuellement `media_caption` et `media_alt_text`.
                    """
                )

                st.dataframe(
                    [
                        {
                            "Colonne": "case_id",
                            "Exemple": "CAS-RGPD-001",
                            "Rôle": "Relie plusieurs questions au même cas",
                        },
                        {
                            "Colonne": "context_text",
                            "Exemple": "Une clinique découvre...",
                            "Rôle": "Exposé / scénario",
                        },
                        {
                            "Colonne": "question",
                            "Exemple": "Quelle action faut-il réaliser en premier ?",
                            "Rôle": "Question posée",
                        },
                        {
                            "Colonne": "option_a ... option_d",
                            "Exemple": "Notifier la CNIL / Ignorer / ...",
                            "Rôle": "Propositions",
                        },
                        {
                            "Colonne": "correct_answer",
                            "Exemple": "A",
                            "Rôle": "Bonne réponse",
                        },
                        {
                            "Colonne": "feedback_a ... feedback_d",
                            "Exemple": "Correct car... / Incorrect car...",
                            "Rôle": "Explication par proposition",
                        },
                        {
                            "Colonne": "explanation",
                            "Exemple": "La réponse A est attendue car...",
                            "Rôle": "Correction générale",
                        },
                    ],
                    width="stretch",
                    hide_index=True,
                )

            st.markdown("#### Modèles d'import des exercices interactifs")
            st.caption(
                "Lot 4 : le modèle spécifique aux zones visuelles est téléchargeable "
                "depuis la démonstration plus haut. Il est compatible avec le même import."
            )
            st.caption("Pour les scénarios à embranchements, utilise le modèle spécifique du lot 3 dans l'aperçu ci-dessus. Les modèles ci-dessous concernent les lots 1 et 2.")
            st.markdown("**Lots 1 et 2 — cartes et étiquettes**")
            st.caption(
                "Une ligne = une question. Remplis domain, subdomain, type, question, "
                "item_1... et correct_order pour un classement, ou pair_1_left/right... "
                "pour un appariement. Conserve les noms des colonnes."
            )
            int1, int2 = st.columns(2)
            with int1:
                st.download_button(
                    "Télécharger le modèle Excel — lots 1 et 2",
                    data=interactive_xlsx_bytes(),
                    file_name="modele_ateliers_interactifs_lots_1_2.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="download_interactive_xlsx",
                    width="stretch",
                )
            with int2:
                st.download_button(
                    "Télécharger le modèle CSV — lots 1 et 2",
                    data=interactive_csv_bytes(),
                    file_name="modele_ateliers_interactifs_lots_1_2.csv",
                    mime="text/csv",
                    key="download_interactive_csv",
                    width="stretch",
                )
            st.caption(
                "Les modèles contiennent neuf exemples (dont le lot 2). Remplace-les ou ajoute autant "
                "de lignes que nécessaire. Le même import industriel V23 est utilisé."
            )

            tpl1, tpl2 = st.columns(2)
            with tpl1:
                st.download_button(
                    "Télécharger le modèle CSV enrichi",
                    data=template_csv_bytes(),
                    file_name="modele_import_industriel_quiz.csv",
                    mime="text/csv",
                    width="stretch",
                )
            with tpl2:
                st.download_button(
                    "Télécharger le modèle JSON enrichi",
                    data=template_json_bytes(),
                    file_name="modele_import_industriel_quiz.json",
                    mime="application/json",
                    width="stretch",
                )

            st.caption(
                "Excel XLSX est également accepté : utilise les mêmes colonnes que le modèle CSV."
            )

            structured_file = st.file_uploader(
                "Fichier de questions à importer",
                type=["csv", "xlsx", "json"],
                key="structured_quiz_file",
            )
            uploaded_fingerprint = (
                hashlib.sha256(structured_file.getvalue()).hexdigest()
                if structured_file is not None else None
            )

            if st.button(
                "Analyser le fichier",
                width="stretch",
                key="analyze_structured_import",
            ):
                if structured_file is None:
                    st.warning("Ajoute d'abord un fichier CSV, XLSX ou JSON.")
                else:
                    try:
                        imported_quiz = read_quiz_table(structured_file)
                        import_report = validate_imported_quiz(imported_quiz)
                        st.session_state.industrial_import_quiz = imported_quiz
                        st.session_state.industrial_import_report = import_report
                        st.session_state.industrial_import_fingerprint = uploaded_fingerprint
                    except Exception as exc:
                        st.session_state.industrial_import_quiz = None
                        st.session_state.industrial_import_report = None
                        st.session_state.industrial_import_fingerprint = None
                        st.error(f"Import impossible : {exc}")

            import_is_current = (
                uploaded_fingerprint is not None
                and uploaded_fingerprint == st.session_state.get(
                    "industrial_import_fingerprint"
                )
            )
            imported_quiz = (
                st.session_state.get("industrial_import_quiz") if import_is_current else None
            )
            import_report = (
                st.session_state.get("industrial_import_report") if import_is_current else None
            )

            if imported_quiz and import_report:
                m1, m2, m3 = st.columns(3)
                m1.metric("Questions détectées", import_report.get("question_count", 0))
                m2.metric("Erreurs bloquantes", import_report.get("error_count", 0))
                m3.metric("Avertissements", import_report.get("warning_count", 0))

                if import_report.get("valid"):
                    st.success(
                        "Structure valide : le lot peut être chargé dans Quiz créateur "
                        "ou ajouté directement à la banque."
                    )
                else:
                    st.error(
                        "Le fichier contient des erreurs bloquantes. Corrige-les avant l'import."
                    )

                with st.expander("Voir le rapport de contrôle", expanded=not import_report.get("valid")):
                    errors = import_report.get("errors") or []
                    warnings = import_report.get("warnings") or []
                    if errors:
                        st.markdown("**Erreurs**")
                        for item in errors:
                            st.error(item)
                    if warnings:
                        st.markdown("**Avertissements**")
                        for item in warnings:
                            st.warning(item)
                    if not errors and not warnings:
                        st.success("Aucune anomalie détectée.")

                    report_rows = []
                    for row in import_report.get("questions") or []:
                        report_rows.append({
                            "Q": row.get("index"),
                            "Type": row.get("type"),
                            "Domaine": row.get("domain"),
                            "Question": row.get("question"),
                            "Erreurs": " | ".join(row.get("errors") or []),
                            "Avertissements": " | ".join(row.get("warnings") or []),
                        })
                    if report_rows:
                        st.dataframe(
                            report_rows,
                            width="stretch",
                            hide_index=True,
                        )

                if import_report.get("valid"):
                    interactive_candidates = [
                        (i, question)
                        for i, question in enumerate(imported_quiz.get("questions") or [])
                        if has_interactive_card_activity(question)
                    ]
                    if interactive_candidates:
                        st.markdown("#### Prévisualiser un atelier importé — sans enregistrer")
                        candidate_indices = [i for i, _ in interactive_candidates]
                        preview_index = st.selectbox(
                            "Question à tester comme apprenti",
                            options=candidate_indices,
                            format_func=lambda i, questions=imported_quiz["questions"]: (
                                f"Q{i + 1} — {questions[i].get('type')} — "
                                f"{questions[i].get('question')}"
                            ),
                            key="import_interactive_preview_index",
                        )
                        question = imported_quiz["questions"][preview_index]
                        preview_hash = hashlib.sha256(
                            json.dumps(
                                question, ensure_ascii=False, sort_keys=True, default=str
                            ).encode("utf-8")
                        ).hexdigest()[:12]
                        render_interactive_preview(
                            question, f"import_cards_{preview_index}_{preview_hash}"
                        )

                    act1, act2 = st.columns(2)
                    with act1:
                        if st.button(
                            "Charger dans Quiz créateur",
                            type="primary",
                            width="stretch",
                            key="load_industrial_import_quiz",
                        ):
                            st.session_state.quiz = imported_quiz
                            st.session_state.analysis = imported_quiz.get("analysis")
                            st.session_state.last_saved_id = None
                            st.success(
                                f"Quiz chargé : {len(imported_quiz.get('questions', []))} question(s)."
                            )
                    with act2:
                        if st.button(
                            "Ajouter directement à la banque",
                            width="stretch",
                            key="add_industrial_import_to_bank",
                        ):
                            result = add_quiz_to_bank(imported_quiz)
                            st.success(
                                f"Ajout terminé : {result['added']} nouvelle(s) question(s), "
                                f"{result['ignored']} doublon(s) ou question(s) ignorée(s)."
                            )

        uploaded_file = st.file_uploader(
            "Ou importe un support de formation pour générer un quiz",
            type=["txt", "md", "docx", "pdf"],
        )

        uploaded_text = ""
        if uploaded_file is not None:
            try:
                uploaded_text = read_uploaded_file(uploaded_file)
                st.success(f"Fichier importé : {uploaded_file.name}")
            except Exception as exc:
                st.error(str(exc))

        pasted_text = st.text_area(
            "Ou colle ton contenu ici",
            value=uploaded_text or st.session_state.source_text,
            height=260,
            placeholder="Colle ici le contenu de ta formation...",
        )

        source_text = clean_training_text(pasted_text)
        st.session_state.source_text = source_text

        col_a, col_b, col_c = st.columns([1, 1, 2])
        with col_a:
            analyze = st.button("Analyser le support", width="stretch")
        with col_b:
            generate = st.button("Générer le quiz", type="primary", width="stretch")
        with col_c:
            st.info(f"Volume détecté : {len(source_text.split())} mots")

        if analyze:
            if not source_text:
                st.warning("Ajoute d'abord un contenu de formation.")
            else:
                config = build_config(
                    provider, ollama_base_url, model_name, difficulty, question_types,
                    number_of_questions, audience, assessment_goal, cognitive_focus
                )
                with st.spinner("Analyse pédagogique en cours..."):
                    st.session_state.analysis = analyze_training_content(source_text, config)
                st.success("Analyse terminée.")

        if generate:
            st.session_state.last_saved_id = None
            if not source_text:
                st.warning("Ajoute d'abord un contenu de formation.")
            elif not question_types:
                st.warning("Choisis au moins un type de question.")
            else:
                config = build_config(
                    provider, ollama_base_url, model_name, difficulty, question_types,
                    number_of_questions, audience, assessment_goal, cognitive_focus
                )
                with st.spinner("Analyse puis génération du quiz en cours..."):
                    if not st.session_state.analysis or st.session_state.analysis.get("error"):
                        st.session_state.analysis = analyze_training_content(source_text, config)
                    result = orchestrate_quiz_generation(source_text, config, st.session_state.analysis)
                    st.session_state.quiz = result

                if result.get("error"):
                    st.error("La génération a échoué.")
                    st.info(result.get("hint", "Vérifie les paramètres puis réessaie."))
                else:
                    st.success("Quiz généré avec contrôle qualité.")

    with tab_manual:
        st.subheader("Création manuelle enrichie")
        st.caption(
            "Crée une question complète sans CSV : cas pratique repliable, image ou illustration, "
            "QCM, réponse libre, priorisation, ordonnancement, appariement, etc. "
            "Tu peux ensuite l'ajouter au brouillon de quiz ou directement à la banque."
        )

        manual_title = st.text_input(
            "Titre du quiz / série",
            value=st.session_state.get("manual_quiz_title", "Quiz manuel CDPO"),
            key="manual_quiz_title",
        )

        meta1, meta2, meta3 = st.columns(3)
        with meta1:
            manual_training_scope = st.selectbox(
                "Formation",
                [
                    "CDPO", "SSI", "Audit SI", "Audit IA", "Conformité",
                    "Contrôle interne", "Naturalisation civique", "Autre",
                ],
                index=0,
                key="manual_training_scope",
            )
            if manual_training_scope == "Autre":
                manual_training_scope = st.text_input(
                    "Nom de la formation",
                    key="manual_training_scope_other",
                ).strip() or "Autre"
        with meta2:
            manual_set_type = st.selectbox(
                "Type de série",
                [
                    "Banque autonome",
                    "Pré-assessment",
                    "Entraînement par domaine",
                    "Renforcement sous-domaines",
                    "Examen blanc",
                    "Autre",
                ],
                index=0,
                key="manual_question_set_type",
            )
            if manual_set_type == "Autre":
                manual_set_type = st.text_input(
                    "Nom du type de série",
                    key="manual_question_set_type_other",
                ).strip() or "Autre"
        with meta3:
            manual_type = st.selectbox(
                "Type de question",
                [
                    "single_choice",
                    "true_false",
                    "short_answer",
                    "long_answer",
                    "priority_ranking",
                    "point_allocation",
                    "ordering",
                    "matching",
                    "fill_blank",
                    "self_assessment",
                    "branching_scenario",
                    "image_hotspots",
                ],
                format_func=_manual_type_label,
                key="manual_question_type",
            )

        tax1, tax2, tax3 = st.columns(3)
        with tax1:
            manual_domain = st.text_input(
                "Domaine",
                value="",
                placeholder="Exemple : Fonction DPO",
                key="manual_domain",
            )
        with tax2:
            manual_subdomain = st.text_input(
                "Sous-domaine",
                value="",
                placeholder="Exemple : Indépendance et missions",
                key="manual_subdomain",
            )
        with tax3:
            manual_difficulty = st.selectbox(
                "Difficulté",
                ["Debutant", "Intermediaire", "Avance"],
                index=1,
                key="manual_difficulty",
            )

        tax4, tax5 = st.columns(2)
        with tax4:
            manual_cognitive = st.selectbox(
                "Niveau cognitif",
                ["Memorisation", "Comprehension", "Application", "Analyse", "Evaluation"],
                index=2,
                key="manual_cognitive",
            )
        with tax5:
            manual_learning_objective = st.text_input(
                "Objectif pédagogique",
                value="",
                placeholder="Ce que l'apprenant doit démontrer",
                key="manual_learning_objective",
            )

        manual_competency = st.text_input(
            "Compétence évaluée",
            value="",
            key="manual_competency",
        )
        manual_concept = st.text_input(
            "Notion évaluée",
            value="",
            key="manual_concept",
        )

        st.markdown("#### Contexte / cas pratique")
        manual_has_context = st.checkbox(
            "Ajouter un exposé ou cas pratique repliable",
            value=False,
            key="manual_has_context",
        )
        manual_context_title = ""
        manual_context_text = ""
        manual_context_collapsible = True
        manual_context_expanded = False
        if manual_has_context:
            manual_context_title = st.text_input(
                "Titre du cas",
                value="Cas pratique / contexte",
                key="manual_context_title",
            )
            manual_context_text = st.text_area(
                "Exposé du cas",
                height=220,
                placeholder=(
                    "Décris ici la situation, les faits utiles, les contraintes et les éléments "
                    "que l'apprenant devra analyser."
                ),
                key="manual_context_text",
            )
            cx1, cx2 = st.columns(2)
            with cx1:
                manual_context_collapsible = st.checkbox(
                    "Permettre ouvrir / fermer le cas",
                    value=True,
                    key="manual_context_collapsible",
                )
            with cx2:
                manual_context_expanded = st.checkbox(
                    "Cas ouvert par défaut",
                    value=False,
                    key="manual_context_expanded",
                )

        st.markdown("#### Illustration / média")
        manual_media_mode = st.radio(
            "Ajouter une illustration",
            ["Aucune", "URL", "Téléverser une image"],
            horizontal=True,
            key="manual_media_mode",
        )
        manual_media_url = ""
        manual_media_upload = None
        manual_media_caption = ""
        manual_media_alt = ""
        if manual_media_mode == "URL":
            manual_media_url = st.text_input(
                "URL de l'image ou du média",
                value="",
                key="manual_media_url",
            )
        elif manual_media_mode == "Téléverser une image":
            manual_media_upload = st.file_uploader(
                "Image (PNG, JPG, JPEG, WEBP — 2 Mo max)",
                type=["png", "jpg", "jpeg", "webp"],
                key="manual_media_upload",
            )
        if manual_media_mode != "Aucune":
            med1, med2 = st.columns(2)
            with med1:
                manual_media_caption = st.text_input(
                    "Légende",
                    value="",
                    key="manual_media_caption",
                )
            with med2:
                manual_media_alt = st.text_input(
                    "Texte alternatif",
                    value="",
                    key="manual_media_alt",
                )

        st.markdown("#### Question")
        manual_question_text = st.text_area(
            "Énoncé / consigne",
            height=130,
            placeholder="Rédige la question ou la consigne...",
            key="manual_question_text",
        )

        type_payload: Dict[str, Any] = {}

        if manual_type == "single_choice":
            option_lines = st.text_area(
                "Options — une par ligne",
                height=150,
                placeholder="Option A\nOption B\nOption C\nOption D",
                key="manual_single_options",
            )
            correct_letter = st.text_input(
                "Bonne réponse — lettre",
                value="A",
                key="manual_single_correct",
            ).strip().upper()
            type_payload["options"] = _manual_lines(option_lines)
            type_payload["correct_answer"] = correct_letter

        elif manual_type == "true_false":
            type_payload["options"] = ["Vrai", "Faux"]
            type_payload["correct_answer"] = st.selectbox(
                "Bonne réponse",
                ["Vrai", "Faux"],
                key="manual_true_false_correct",
            )

        elif manual_type == "short_answer":
            accepted = st.text_area(
                "Réponses acceptées — facultatif, une par ligne",
                height=110,
                help="Laisse vide si la réponse doit être relue manuellement.",
                key="manual_short_accepted",
            )
            max_words = st.number_input(
                "Nombre maximal de mots — 0 = pas de limite",
                min_value=0,
                max_value=500,
                value=0,
                step=1,
                key="manual_short_max_words",
            )
            type_payload["accepted_answers"] = _manual_lines(accepted)
            if max_words:
                type_payload["max_words"] = int(max_words)

        elif manual_type == "long_answer":
            criteria = st.text_area(
                "Critères d'évaluation — un par ligne",
                height=150,
                placeholder=(
                    "Identifier les éléments clés\n"
                    "Justifier le raisonnement\n"
                    "Proposer une réponse opérationnelle"
                ),
                key="manual_long_criteria",
            )
            la1, la2 = st.columns(2)
            with la1:
                max_points = st.number_input(
                    "Barème maximal — 0 = non défini",
                    min_value=0.0,
                    max_value=100.0,
                    value=10.0,
                    step=1.0,
                    key="manual_long_max_points",
                )
            with la2:
                max_words = st.number_input(
                    "Nombre maximal de mots — 0 = pas de limite",
                    min_value=0,
                    max_value=5000,
                    value=0,
                    step=10,
                    key="manual_long_max_words",
                )
            type_payload["evaluation_criteria"] = _manual_lines(criteria)
            if max_points:
                type_payload["max_points"] = float(max_points)
            if max_words:
                type_payload["max_words"] = int(max_words)

        elif manual_type in {"priority_ranking", "point_allocation", "ordering", "self_assessment"}:
            item_lines = st.text_area(
                "Éléments — un par ligne",
                height=160,
                placeholder="Élément 1\nÉlément 2\nÉlément 3\nÉlément 4",
                key=f"manual_items_{manual_type}",
            )
            items = _manual_lettered_items(_manual_lines(item_lines))
            type_payload["items"] = items

            if manual_type == "priority_ranking":
                mode = st.selectbox(
                    "Mode de priorisation",
                    ["rank_all", "top_n"],
                    format_func=lambda value: (
                        "Classer tous les éléments"
                        if value == "rank_all"
                        else "Sélectionner et classer un Top N"
                    ),
                    key="manual_ranking_mode",
                )
                type_payload["ranking_mode"] = mode
                if mode == "top_n":
                    type_payload["top_n"] = int(
                        st.number_input(
                            "Nombre de priorités à retenir",
                            min_value=1,
                            max_value=20,
                            value=3,
                            step=1,
                            key="manual_ranking_top_n",
                        )
                    )
                type_payload["require_justification"] = st.checkbox(
                    "Demander une justification",
                    value=True,
                    key="manual_ranking_justification",
                )

            elif manual_type == "point_allocation":
                type_payload["total_points"] = int(
                    st.number_input(
                        "Total de points à répartir",
                        min_value=1,
                        max_value=1000,
                        value=100,
                        step=1,
                        key="manual_allocation_total",
                    )
                )
                type_payload["require_justification"] = st.checkbox(
                    "Demander une justification",
                    value=True,
                    key="manual_allocation_justification",
                )

            elif manual_type == "ordering":
                st.caption(
                    "En mode apprenant, les éléments apparaissent sous forme de cartes "
                    "à classer, déplacer ou retirer. L'ordre attendu doit citer "
                    "chaque lettre exactement une fois."
                )
                type_payload["correct_order"] = list(
                    "".join(
                        ch
                        for ch in st.text_input(
                            "Ordre attendu — exemple : CABDE",
                            value="",
                            key="manual_ordering_correct",
                        ).upper()
                        if ch.isalpha()
                    )
                )

            elif manual_type == "self_assessment":
                sc1, sc2 = st.columns(2)
                with sc1:
                    type_payload["scale_min"] = int(
                        st.number_input(
                            "Minimum de l'échelle",
                            min_value=0,
                            max_value=9,
                            value=1,
                            key="manual_self_min",
                        )
                    )
                with sc2:
                    type_payload["scale_max"] = int(
                        st.number_input(
                            "Maximum de l'échelle",
                            min_value=1,
                            max_value=10,
                            value=5,
                            key="manual_self_max",
                        )
                    )

        elif manual_type == "matching":
            st.caption(
                "En mode apprenant, les associations se construisent en sélectionnant "
                "deux cartes successives. Prévois au moins deux paires et des termes "
                "distincts dans la colonne de gauche."
            )
            pair_lines = st.text_area(
                "Associations — une ligne par paire, format gauche => droite",
                height=180,
                placeholder="Responsable => Définit les finalités\nSous-traitant => Agit sur instruction",
                key="manual_matching_pairs",
            )
            type_payload["pairs"] = _manual_pairs(pair_lines)
            type_payload["correct_answer"] = "Voir les paires de correction."

        elif manual_type == "branching_scenario":
            type_payload.update(render_manual_scenario_editor())

        elif manual_type == "image_hotspots":
            st.caption(
                "Téléverse une image (ou indique une URL HTTPS) dans la section "
                "Illustration ci-dessus. Clique sur l'image pour ajouter les "
                "anomalies à identifier et les éventuels leurres."
            )
            visual_src = ""
            if manual_media_mode == "URL":
                visual_src = manual_media_url.strip()
            elif manual_media_mode == "Téléverser une image" and manual_media_upload is not None:
                try:
                    visual_src = _manual_image_data_url(manual_media_upload)
                except ValueError as exc:
                    st.error(str(exc))
            if visual_src:
                source_id = hashlib.sha256(visual_src.encode("utf-8")).hexdigest()[:12]
                type_payload["hotspots"] = render_hotspot_editor(
                    visual_src, f"manual_visual_zones_{source_id}"
                )
            else:
                st.info("Choisis d'abord une illustration dans la rubrique Média.")
                type_payload["hotspots"] = []

        elif manual_type == "fill_blank":
            st.caption(
                "Utilise [...] pour chaque trou. Tu peux proposer des étiquettes "
                "cliquables ou conserver la saisie libre."
            )
            blank_answers = st.text_area(
                "Réponses attendues — une par trou",
                height=120,
                key="manual_fill_answers",
            )
            type_payload["correct_answers"] = _manual_lines(blank_answers)
            word_bank_text = st.text_area(
                "Étiquettes proposées — une par ligne (facultatif)",
                height=140,
                placeholder="risque\ncontrôle\npreuve\naudit",
                key="manual_fill_word_bank",
            )
            if word_bank_text.strip():
                type_payload["word_bank"] = _manual_lines(word_bank_text)
                st.caption(
                    "Prévois une étiquette pour chaque réponse attendue, "
                    "avec des distracteurs si tu le souhaites."
                )

        st.markdown("#### Correction et traçabilité")
        corr1, corr2 = st.columns(2)
        with corr1:
            manual_explanation = st.text_area(
                "Explication / correction",
                height=120,
                key="manual_explanation",
            )
            manual_remediation = st.text_area(
                "Piste de révision / remédiation",
                height=100,
                key="manual_remediation",
            )
        with corr2:
            manual_source_excerpt = st.text_area(
                "Source / référence / extrait",
                height=120,
                key="manual_source_excerpt",
            )
            manual_quality_notes = st.text_area(
                "Notes qualité / commentaires formateur",
                height=100,
                key="manual_quality_notes",
            )

        if st.button(
            "Prévisualiser / préparer cette question",
            type="primary",
            width="stretch",
            key="manual_prepare_question",
        ):
            try:
                if not manual_question_text.strip():
                    raise ValueError("L'énoncé de la question est obligatoire.")

                if manual_type == "single_choice":
                    if len(type_payload.get("options") or []) < 2:
                        raise ValueError("Ajoute au moins deux options.")
                    if not type_payload.get("correct_answer"):
                        raise ValueError("Renseigne la bonne réponse.")

                if manual_type == "matching":
                    if not can_render_matching(type_payload.get("pairs") or []):
                        raise ValueError(
                            "Ajoute au moins deux paires complètes et utilise "
                            "des termes distincts dans chaque colonne."
                        )

                if manual_type in {
                    "priority_ranking",
                    "point_allocation",
                    "ordering",
                    "self_assessment",
                } and not type_payload.get("items"):
                    raise ValueError("Ajoute au moins un élément structuré.")
                if manual_type in {"priority_ranking", "point_allocation"}:
                    items_for_decision = type_payload.get("items") or []
                    if not can_render_ordering(items_for_decision):
                        raise ValueError(
                            "Ajoute au moins deux éléments distincts pour "
                            "un arbitrage interactif."
                        )
                if manual_type == "priority_ranking" and (
                    type_payload.get("ranking_mode") == "top_n"
                ) and (
                    int(type_payload.get("top_n") or 0) >
                    len(type_payload.get("items") or [])
                ):
                    raise ValueError("Le Top N ne peut pas dépasser le nombre d'éléments.")

                if manual_type == "ordering":
                    item_labels = [
                        str(item.get("label") or "").upper()
                        for item in type_payload.get("items") or []
                    ]
                    expected_labels = type_payload.get("correct_order") or []
                    if (
                        not can_render_ordering(type_payload.get("items") or [])
                        or len(expected_labels) != len(item_labels)
                        or len(set(expected_labels)) != len(item_labels)
                        or set(expected_labels) != set(item_labels)
                    ):
                        raise ValueError(
                            "L'ordre attendu doit contenir chaque lettre une "
                            "seule fois et couvrir tous les éléments."
                        )

                if manual_type == "fill_blank":
                    blanks = len(
                        re.findall(
                            r"\[\s*(?:\.\.\.|…+)\s*\]",
                            manual_question_text,
                        )
                    )
                    answers = type_payload.get("correct_answers") or []
                    if blanks == 0:
                        raise ValueError("Ajoute au moins un marqueur [...] dans l'énoncé.")
                    if len(answers) != blanks:
                        raise ValueError(
                            f"{blanks} trou(s) détecté(s) mais {len(answers)} réponse(s) renseignée(s)."
                        )
                    if type_payload.get("word_bank") and not usable_word_bank(
                        type_payload["word_bank"], answers
                    ):
                        raise ValueError(
                            "Les étiquettes doivent inclure chaque réponse attendue "
                            "autant de fois que nécessaire."
                        )

                if manual_type == "branching_scenario":
                    scenario_issues = validate_scenario(type_payload)
                    if scenario_issues:
                        raise ValueError(" / ".join(scenario_issues[:4]))

                if manual_type == "long_answer" and not type_payload.get("evaluation_criteria"):
                    raise ValueError(
                        "Ajoute au moins un critère d'évaluation pour une réponse longue."
                    )

                media_payload = None
                if manual_media_mode == "URL" and manual_media_url.strip():
                    media_payload = {
                        "type": "image",
                        "url": manual_media_url.strip(),
                        "caption": manual_media_caption.strip(),
                        "alt_text": manual_media_alt.strip(),
                    }
                elif manual_media_mode == "Téléverser une image":
                    data_url = _manual_image_data_url(manual_media_upload)
                    if data_url:
                        media_payload = {
                            "type": "image",
                            "url": data_url,
                            "caption": manual_media_caption.strip(),
                            "alt_text": manual_media_alt.strip(),
                        }

                question_payload: Dict[str, Any] = {
                    "type": manual_type,
                    "schema_version": 2,
                    "schema_type_locked": True,
                    "schema_type_source": "manual_creation",
                    "training_scope": manual_training_scope,
                    "question_set_type": manual_set_type,
                    "domain": manual_domain.strip() or "Non classé",
                    "subdomain": manual_subdomain.strip(),
                    "difficulty": manual_difficulty,
                    "cognitive_level": manual_cognitive,
                    "learning_objective": manual_learning_objective.strip(),
                    "competency": manual_competency.strip(),
                    "concept_evaluated": manual_concept.strip(),
                    "question": manual_question_text.strip(),
                    "explanation": manual_explanation.strip(),
                    "source_excerpt": manual_source_excerpt.strip(),
                    "remediation": manual_remediation.strip(),
                    "quality_notes": manual_quality_notes.strip(),
                    "quality_score": 100,
                }
                question_payload.update(type_payload)

                if manual_has_context and manual_context_text.strip():
                    question_payload["context"] = {
                        "title": manual_context_title.strip() or "Cas pratique / contexte",
                        "text": manual_context_text.strip(),
                        "collapsible": bool(manual_context_collapsible),
                        "expanded": bool(manual_context_expanded),
                    }

                if media_payload:
                    question_payload["media"] = media_payload
                if manual_type == "image_hotspots":
                    issues = validate_visual_question(question_payload)
                    if issues:
                        raise ValueError(" / ".join(issues[:4]))

                st.session_state.manual_question_preview = question_payload
                st.success("Question préparée. Contrôle l'aperçu avant de l'ajouter.")
            except Exception as exc:
                st.error(f"Question non préparée : {exc}")

        manual_preview = st.session_state.get("manual_question_preview")
        if manual_preview:
            st.markdown("---")
            st.markdown("### Aperçu avant ajout")
            render_creator_question(manual_preview, 1)
            if has_interactive_card_activity(manual_preview):
                with st.expander("Tester cette question comme un apprenti", expanded=False):
                    manual_hash = hashlib.sha256(
                        json.dumps(
                            manual_preview, ensure_ascii=False, sort_keys=True, default=str
                        ).encode("utf-8")
                    ).hexdigest()[:12]
                    render_interactive_preview(
                        manual_preview, f"manual_preview_{manual_hash}"
                    )

            add1, add2 = st.columns(2)
            with add1:
                if st.button(
                    "Ajouter au brouillon de quiz",
                    width="stretch",
                    key="manual_add_to_draft",
                ):
                    draft = list(
                        st.session_state.get("manual_quiz_questions") or []
                    )
                    draft.append(dict(manual_preview))
                    st.session_state.manual_quiz_questions = draft
                    st.success(
                        f"Question ajoutée au brouillon : {len(draft)} question(s)."
                    )

            with add2:
                if st.button(
                    "Ajouter directement à la banque",
                    type="primary",
                    width="stretch",
                    key="manual_add_to_bank",
                ):
                    added = add_question_to_bank(
                        manual_preview,
                        source_quiz_title=manual_title.strip() or "Quiz manuel",
                    )
                    if added:
                        st.success("Question ajoutée à la banque.")
                    else:
                        st.warning(
                            "Question non ajoutée : doublon probable ou question invalide."
                        )

        draft_questions = list(
            st.session_state.get("manual_quiz_questions") or []
        )
        st.markdown("---")
        st.markdown(
            f"### Brouillon manuel — {len(draft_questions)} question(s)"
        )
        if draft_questions:
            for idx, q in enumerate(draft_questions, start=1):
                st.caption(
                    f"Q{idx} — {_manual_type_label(q.get('type', ''))} — "
                    f"{(q.get('question') or '')[:120]}"
                )

            dq1, dq2 = st.columns(2)
            with dq1:
                if st.button(
                    "Charger ce brouillon dans Quiz créateur",
                    type="primary",
                    width="stretch",
                    key="manual_load_draft_quiz",
                ):
                    st.session_state.quiz = {
                        "quiz_title": manual_title.strip() or "Quiz manuel",
                        "analysis_summary": {
                            "source": "Création manuelle",
                            "question_count": len(draft_questions),
                        },
                        "questions": draft_questions,
                        "quality_summary": {
                            "average_score": 100,
                            "low_quality_count": 0,
                            "warning": (
                                "Questions créées et validées manuellement par le formateur."
                            ),
                        },
                        "note": "Quiz construit manuellement.",
                    }
                    st.session_state.last_saved_id = None
                    st.success(
                        "Brouillon chargé. Ouvre l'onglet Quiz créateur pour l'enregistrer ou l'exporter."
                    )

            with dq2:
                if st.button(
                    "Vider le brouillon manuel",
                    width="stretch",
                    key="manual_clear_draft",
                ):
                    st.session_state.manual_quiz_questions = []
                    st.session_state.manual_question_preview = None
                    st.rerun()
        else:
            st.info(
                "Le brouillon est vide. Prépare une question puis ajoute-la au brouillon."
            )

    with tab_analysis:
        st.subheader("Analyse pédagogique du support")
        render_analysis(st.session_state.analysis)

    with tab_quiz:
        st.subheader("Quiz créateur")
        quiz = st.session_state.quiz

        if not quiz:
            st.info("Aucun quiz généré, importé ou chargé pour le moment.")
        elif quiz.get("error"):
            st.error(quiz.get("error"))
            st.info(quiz.get("hint", ""))
        else:
            st.markdown(f"### {quiz.get('quiz_title', 'Quiz')}")
            if quiz.get("note"):
                st.warning(quiz["note"])

            quality = quiz.get("quality_summary") or {}
            if quality:
                col_q1, col_q2 = st.columns(2)
                with col_q1:
                    st.metric("Score qualité moyen", quality.get("average_score", 0))
                with col_q2:
                    st.metric("Questions sous 70", quality.get("low_quality_count", 0))
                st.info(quality.get("warning", ""))

            with st.expander("Enregistrer ce quiz dans l'historique local", expanded=True):
                default_title = quiz.get("quiz_title", "Quiz sans titre")
                save_title = st.text_input("Titre du quiz", value=default_title, key="save_title")
                save_module = st.text_input("Module / formation", value="", key="save_module")

                if st.button("Enregistrer le quiz", type="primary", width="stretch"):
                    saved_id = save_quiz(
                        quiz=quiz,
                        title=save_title,
                        module=save_module,
                        difficulty=difficulty,
                        source_preview=st.session_state.source_text,
                    )
                    st.session_state.last_saved_id = saved_id
                    st.success(f"Quiz enregistré dans l'historique local. ID : {saved_id}")

                if st.session_state.last_saved_id:
                    st.info(f"Dernière sauvegarde : ID {st.session_state.last_saved_id}")

            questions = quiz.get("questions", [])
            st.markdown(f"### Aperçu des questions ({len(questions)} au total)")
            st.info(
                "Pour éviter de ralentir l'application, seules les premières questions sont affichées. "
                "Le quiz complet est bien enregistré et utilisable côté apprenant."
            )

            max_preview = len(questions)
            default_preview = min(10, max_preview)
            preview_count = st.number_input(
                "Nombre de questions à afficher dans l'aperçu",
                min_value=0,
                max_value=max_preview,
                value=default_preview,
                step=5,
                key="creator_preview_count",
            )

            if preview_count == 0:
                st.caption("Aucune question affichée dans l'aperçu.")
            else:
                for index, question in enumerate(questions[:preview_count], start=1):
                    render_creator_question(question, index)

                if len(questions) > preview_count:
                    st.caption(
                        f"{len(questions) - preview_count} question(s) masquée(s) dans l'aperçu "
                        "pour préserver la fluidité."
                    )

    with tab_results:
        st.subheader("Résultats des apprenants")
        if quiz_progress.enabled():
            resume_ui.trainer_overview()
        attempts = get_attempts_summary(limit=200, completed_only=True)

        if not attempts:
            st.info("Aucun résultat enregistré pour le moment.")
        else:
            labels = [
                f"{attempt['created_at']} | {attempt['learner_name']} | "
                f"{attempt['quiz_title']} | {attempt['percentage']}% | "
                f"niveau conseillé : {attempt.get('recommended_level') or '-'}"
                for attempt in attempts
            ]

            selected_attempt_index = st.selectbox(
                "Choisir une tentative à afficher",
                options=list(range(len(attempts))),
                format_func=labels.__getitem__,
                key="trainer_result_attempt_select",
            )

            selected_attempt = attempts[selected_attempt_index]
            details = get_attempt_answers(selected_attempt["id"])
            render_attempt_report(selected_attempt, details, show_learner=True)

    with tab_history:
        st.subheader("Historique local des quiz")
        saved_quizzes = list_saved_quizzes()

        if not saved_quizzes:
            st.info("Aucun quiz enregistré pour le moment.")
        else:
            labels = []
            for row in saved_quizzes:
                module = f" | {row['module']}" if row.get("module") else ""
                labels.append(
                    f"#{row['id']} | {row['created_at']} | {row['title']}{module} | {row['question_count']} questions"
                )

            selected_index = st.selectbox(
                "Quiz sauvegardés",
                options=list(range(len(saved_quizzes))),
                format_func=labels.__getitem__,
            )
            selected = saved_quizzes[selected_index]

            from utils.quiz_editor_ui import render_editor
            render_editor(selected["id"], render_test_question, evaluator=evaluate_answer)

            col_load, col_delete = st.columns(2)
            with col_load:
                if st.button("Charger ce quiz", width="stretch"):
                    loaded = load_quiz(selected["id"])
                    if loaded is None:
                        st.error("Quiz introuvable.")
                    else:
                        st.session_state.quiz = loaded
                        st.session_state.analysis = loaded.get("analysis")
                        st.session_state.last_saved_id = selected["id"]
                        st.success("Quiz chargé.")

            with col_delete:
                if st.button("Supprimer ce quiz", width="stretch"):
                    delete_quiz(selected["id"])
                    st.success("Quiz supprimé de l'historique.")
                    st.rerun()

            st.markdown("### Détails")
            st.write(f"**Titre :** {selected['title']}")
            st.write(f"**Module :** {selected.get('module') or '-'}")
            st.write(f"**Niveau :** {selected.get('difficulty') or '-'}")
            st.write(f"**Questions :** {selected['question_count']}")
            st.write(f"**Date :** {selected['created_at']}")

    with tab_export:
        st.subheader("Exporter")
        quiz = st.session_state.quiz

        if not quiz:
            st.info("Génère, importe ou charge d'abord un quiz.")
        elif quiz.get("error"):
            st.warning("Aucun quiz exportable : la génération a échoué.")
        else:
            col1, col2, col3 = st.columns(3)
            with col1:
                st.download_button(
                    "Télécharger JSON",
                    data=quiz_to_json_bytes(quiz),
                    file_name="quiz.json",
                    mime="application/json",
                    width="stretch",
                )
            with col2:
                st.download_button(
                    "Télécharger CSV",
                    data=quiz_to_csv_bytes(quiz),
                    file_name="quiz.csv",
                    mime="text/csv",
                    width="stretch",
                )
            with col3:
                st.download_button(
                    "Télécharger Markdown",
                    data=quiz_to_markdown_bytes(quiz),
                    file_name="quiz.md",
                    mime="text/markdown",
                    width="stretch",
                )

            st.markdown("### Aperçu Markdown")
            st.code(quiz_to_markdown(quiz), language="markdown")


    with tab_bank:
        st.subheader("Banque de questions")
        st.caption("Cette banque sert à constituer des examens aléatoires ou ciblés à partir de toutes les questions validées.")

        with st.expander("Audit global du schéma des questions (lecture seule)", expanded=False):
            st.caption(
                "Analyse la banque de questions ET les quiz sauvegardés sans modifier aucune donnée. "
                "L'objectif est d'identifier les types mal déclarés, les questions ambiguës "
                "et les structures incomplètes avant toute migration."
            )

            audit_scope = st.radio(
                "Périmètre de l'audit",
                ["CDPO actif", "Toute la base"],
                horizontal=True,
                key="schema_audit_scope",
            )
            audit_include_inactive = audit_scope == "Toute la base"

            if audit_scope == "CDPO actif":
                st.info(
                    "Mode recommandé : seules les questions actives CDPO et les quiz "
                    "sauvegardés CDPO sont pris en compte pour préparer la migration."
                )
            else:
                st.warning(
                    "Toute la base inclut aussi l'ancienne banque civique inactive. "
                    "Ce mode sert au diagnostic historique, pas à la migration CDPO."
                )

            if st.button(
                "Lancer l'audit complet",
                key="run_question_schema_audit",
                width="stretch",
            ):
                with st.spinner("Audit des questions en cours..."):
                    bank_records = list_question_bank_records_for_audit(
                        include_inactive=audit_include_inactive,
                        limit=5000,
                    )
                    saved_records = list_saved_quizzes_with_content(limit=500)

                    audit_rows = []

                    for row in bank_records:
                        if audit_scope == "CDPO actif":
                            if not bool(row.get("is_active")):
                                continue
                            if str(row.get("training_scope") or "").strip().upper() != "CDPO":
                                continue

                        question = row.get("question_json") or {}
                        audit = classify_question(question)
                        issues = list(audit.get("issues") or [])

                        db_type = str(row.get("question_type") or "")
                        detected_type = audit.get("detected_type") or "unknown"
                        if db_type and db_type != detected_type:
                            conflict = f"db_type_conflict:{db_type}->{detected_type}"
                            if conflict not in issues:
                                issues.append(conflict)

                        audit_rows.append({
                            "source_kind": "Banque",
                            "source_id": row.get("id"),
                            "source_title": row.get("source_quiz_title") or "",
                            "question_index": "",
                            "active": bool(row.get("is_active")),
                            "training_scope": row.get("training_scope") or "",
                            "question_set_type": row.get("question_set_type") or "",
                            "domain": row.get("domain") or "",
                            "subdomain": row.get("subdomain") or "",
                            "declared_type": audit.get("declared_type") or db_type,
                            "detected_type": detected_type,
                            "confidence": audit.get("confidence") or "",
                            "needs_review": (
                                bool(audit.get("needs_review"))
                                or bool(issues)
                            ),
                            "issues": issues,
                            "question_preview": audit.get("question_preview") or "",
                            "suggested_patch": audit.get("suggested_patch") or {},
                        })

                    for quiz_row in saved_records:
                        quiz = quiz_row.get("quiz_json") or {}
                        questions = quiz.get("questions") or []

                        if audit_scope == "CDPO actif":
                            title_is_cdpo = "CDPO" in str(quiz_row.get("title") or "").upper()
                            has_cdpo_question = any(
                                isinstance(q, dict)
                                and str(q.get("training_scope") or "").strip().upper() == "CDPO"
                                for q in questions
                            )
                            if not (title_is_cdpo or has_cdpo_question):
                                continue
                        for index, question in enumerate(questions, start=1):
                            if not isinstance(question, dict):
                                audit_rows.append({
                                    "source_kind": "Quiz sauvegardé",
                                    "source_id": quiz_row.get("id"),
                                    "source_title": quiz_row.get("title") or "",
                                    "question_index": index,
                                    "active": True,
                                    "training_scope": "",
                                    "question_set_type": "",
                                    "domain": "",
                                    "subdomain": "",
                                    "declared_type": "",
                                    "detected_type": "unknown",
                                    "confidence": "low",
                                    "needs_review": True,
                                    "issues": ["question_payload_not_object"],
                                    "question_preview": str(question)[:240],
                                    "suggested_patch": {},
                                })
                                continue

                            audit = classify_question(question)
                            audit_rows.append({
                                "source_kind": "Quiz sauvegardé",
                                "source_id": quiz_row.get("id"),
                                "source_title": quiz_row.get("title") or "",
                                "question_index": index,
                                "active": True,
                                "training_scope": question.get("training_scope") or "",
                                "question_set_type": question.get("question_set_type") or "",
                                "domain": question.get("domain") or question.get("domaine") or "",
                                "subdomain": question.get("subdomain") or question.get("sous_domaine") or "",
                                "declared_type": audit.get("declared_type") or "",
                                "detected_type": audit.get("detected_type") or "unknown",
                                "confidence": audit.get("confidence") or "",
                                "needs_review": bool(audit.get("needs_review")),
                                "issues": audit.get("issues") or [],
                                "question_preview": audit.get("question_preview") or "",
                                "suggested_patch": audit.get("suggested_patch") or {},
                            })

                    summary = summarize_audit(audit_rows)
                    reviewed_rows = [
                        row for row in audit_rows if row.get("needs_review")
                    ]
                    action_counts = {}
                    for row in reviewed_rows:
                        action = audit_action(row)
                        action_counts[action] = action_counts.get(action, 0) + 1

                    st.session_state.question_schema_audit = {
                        "rows": audit_rows,
                        "summary": summary,
                        "action_counts": action_counts,
                        "scope": audit_scope,
                        "bank_count": len([
                            row for row in bank_records
                            if audit_scope == "Toute la base"
                            or (
                                bool(row.get("is_active"))
                                and str(row.get("training_scope") or "").strip().upper() == "CDPO"
                            )
                        ]),
                        "saved_quiz_count": len(saved_records),
                        "saved_question_count": sum(
                            len((row.get("quiz_json") or {}).get("questions") or [])
                            for row in saved_records
                        ),
                    }

            audit_result = st.session_state.get("question_schema_audit")
            if audit_result:
                rows = audit_result.get("rows") or []
                summary = audit_result.get("summary") or {}

                st.success(
                    "Audit terminé en lecture seule : aucune question n'a été modifiée."
                )

                st.caption(
                    f"Périmètre : {audit_result.get('scope') or 'non précisé'}"
                )

                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Occurrences auditées", summary.get("total", 0))
                m2.metric("Banque", audit_result.get("bank_count", 0))
                m3.metric(
                    "Questions dans quiz sauvegardés",
                    audit_result.get("saved_question_count", 0),
                )
                m4.metric("À revoir", summary.get("review_count", 0))

                action_counts = audit_result.get("action_counts") or {}
                st.markdown("#### Triage avant migration")
                t1, t2, t3 = st.columns(3)
                t1.metric(
                    "Vert — candidat sûr",
                    action_counts.get("safe_candidate", 0),
                    help="Détection forte et structure suffisante. Rien n'est encore modifié.",
                )
                t2.metric(
                    "Orange — à compléter",
                    action_counts.get("needs_completion", 0),
                    help="Le type est identifiable mais une donnée manque avant migration.",
                )
                t3.metric(
                    "Rouge — revue humaine",
                    action_counts.get("manual_review", 0),
                    help="Question ambiguë ou confiance insuffisante : aucune correction automatique.",
                )

                st.markdown("#### Répartition détectée par type")
                type_rows = [
                    {"Type canonique": key, "Nombre": value}
                    for key, value in sorted(
                        (summary.get("by_type") or {}).items(),
                        key=lambda item: (-item[1], item[0]),
                    )
                ]
                st.dataframe(type_rows, width="stretch", hide_index=True)

                issue_counts = summary.get("by_issue") or {}
                if issue_counts:
                    st.markdown("#### Anomalies détectées")
                    issue_rows = [
                        {"Anomalie": key, "Nombre": value}
                        for key, value in sorted(
                            issue_counts.items(),
                            key=lambda item: (-item[1], item[0]),
                        )
                    ]
                    st.dataframe(issue_rows, width="stretch", hide_index=True)

                review_only = st.checkbox(
                    "Afficher uniquement les questions à revoir",
                    value=True,
                    key="schema_audit_review_only",
                )
                source_filter = st.selectbox(
                    "Source",
                    ["Toutes", "Banque", "Quiz sauvegardé"],
                    key="schema_audit_source_filter",
                )

                visible_rows = []
                for row in rows:
                    if review_only and not row.get("needs_review"):
                        continue
                    if source_filter != "Toutes" and row.get("source_kind") != source_filter:
                        continue

                    visible_rows.append({
                        "Source": row.get("source_kind"),
                        "ID": row.get("source_id"),
                        "Quiz source": row.get("source_title"),
                        "Q": row.get("question_index"),
                        "Active": row.get("active"),
                        "Formation": row.get("training_scope"),
                        "Domaine": row.get("domain"),
                        "Sous-domaine": row.get("subdomain"),
                        "Type actuel": row.get("declared_type"),
                        "Type détecté": row.get("detected_type"),
                        "Confiance": row.get("confidence"),
                        "Triage": {
                            "safe_candidate": "Vert",
                            "needs_completion": "Orange",
                            "manual_review": "Rouge",
                        }.get(audit_action(row), "Rouge"),
                        "Anomalies": " | ".join(row.get("issues") or []),
                        "Question": row.get("question_preview"),
                    })

                st.markdown(
                    f"#### Détail ({len(visible_rows)} occurrence(s) affichée(s))"
                )
                st.dataframe(
                    visible_rows,
                    width="stretch",
                    hide_index=True,
                )

                st.download_button(
                    "Télécharger le rapport d'audit JSON",
                    data=json.dumps(audit_result, ensure_ascii=False, indent=2, default=str),
                    file_name="audit_schema_questions_v2.json",
                    mime="application/json",
                    width="stretch",
                )

                if audit_result.get("scope") == "CDPO actif":
                    st.markdown("---")
                    st.markdown("### Migration sûre — banque CDPO uniquement")
                    st.caption(
                        "Cette étape ne touche ni aux quiz sauvegardés, ni aux questions "
                        "orange/rouges, ni à la banque civique. La migration crée un journal "
                        "avant/après en base avant toute modification."
                    )

                    if st.button(
                        "Prévisualiser la migration sûre",
                        key="preview_safe_cdpo_schema_migration",
                        width="stretch",
                    ):
                        with st.spinner("Préparation de la prévisualisation..."):
                            st.session_state.safe_cdpo_migration_preview = (
                                build_safe_cdpo_migration_preview(limit=5000)
                            )
                            st.session_state.safe_cdpo_migration_confirm = False
                            st.session_state.safe_cdpo_migration_result = None

                    migration_preview = st.session_state.get(
                        "safe_cdpo_migration_preview"
                    )
                    if migration_preview:
                        candidates = migration_preview.get("candidates") or []
                        blocked = migration_preview.get("blocked") or []

                        p1, p2 = st.columns(2)
                        p1.metric(
                            "Corrections sûres applicables",
                            migration_preview.get("candidate_count", 0),
                        )
                        p2.metric(
                            "Bloquées par sécurité",
                            migration_preview.get("blocked_count", 0),
                        )

                        preview_rows = [
                            {
                                "ID": item.get("id"),
                                "Quiz source": item.get("source_quiz_title"),
                                "Domaine": item.get("domain"),
                                "Sous-domaine": item.get("subdomain"),
                                "Type DB actuel": item.get("current_db_type"),
                                "Type JSON actuel": item.get("current_json_type"),
                                "Type futur": item.get("target_type"),
                                "Anomalies": " | ".join(item.get("issues") or []),
                                "Question": item.get("question_preview"),
                            }
                            for item in candidates
                        ]

                        if preview_rows:
                            st.dataframe(
                                preview_rows,
                                width="stretch",
                                hide_index=True,
                            )

                        if blocked:
                            st.warning(
                                f"{len(blocked)} question(s) ont été exclue(s) "
                                "automatiquement de la migration par sécurité."
                            )
                            blocked_rows = [
                                {
                                    "ID": item.get("id"),
                                    "Type futur": item.get("target_type"),
                                    "Motif": item.get("blocked_reason"),
                                    "Question": item.get("question_preview"),
                                }
                                for item in blocked
                            ]
                            st.dataframe(
                                blocked_rows,
                                width="stretch",
                                hide_index=True,
                            )

                        st.download_button(
                            "Télécharger la prévisualisation de migration",
                            data=json.dumps(
                                migration_preview,
                                ensure_ascii=False,
                                indent=2,
                                default=str,
                            ),
                            file_name="preview_migration_schema_cdpo_v2.json",
                            mime="application/json",
                            width="stretch",
                        )

                        if candidates:
                            st.warning(
                                "L'application ne modifiera que les lignes listées "
                                "ci-dessus. Une sauvegarde avant/après sera conservée "
                                "dans question_schema_migration_log."
                            )
                            confirm_safe_migration = st.checkbox(
                                "J'ai contrôlé la prévisualisation et j'autorise "
                                "la migration des candidats sûrs de la banque CDPO.",
                                key="safe_cdpo_migration_confirm",
                            )

                            if st.button(
                                "Appliquer les corrections sûres à la banque CDPO",
                                type="primary",
                                width="stretch",
                                disabled=not confirm_safe_migration,
                                key="apply_safe_cdpo_schema_migration",
                            ):
                                ids_to_apply = [
                                    int(item["id"])
                                    for item in candidates
                                    if item.get("id") is not None
                                ]
                                try:
                                    with st.spinner(
                                        "Sauvegarde et migration atomique en cours..."
                                    ):
                                        migration_result = (
                                            apply_safe_cdpo_question_migration(
                                                ids_to_apply
                                            )
                                        )
                                    st.session_state.safe_cdpo_migration_result = (
                                        migration_result
                                    )
                                    st.session_state.safe_cdpo_migration_preview = None
                                    st.session_state.question_schema_audit = None
                                    st.success(
                                        f"Migration terminée : "
                                        f"{migration_result.get('applied', 0)} "
                                        "question(s) corrigée(s). "
                                        "Le journal de sauvegarde a été créé."
                                    )
                                    st.info(
                                        "Relance maintenant l'audit CDPO actif pour "
                                        "mesurer le résultat de la migration."
                                    )
                                except Exception as exc:
                                    st.error(
                                        "Migration annulée sans modification complète : "
                                        f"{exc}"
                                    )

                    migration_result = st.session_state.get(
                        "safe_cdpo_migration_result"
                    )
                    if migration_result:
                        run_id = migration_result.get("migration_run_id") or ""
                        if run_id:
                            log_rows = list_question_schema_migration_log(
                                migration_run_id=run_id,
                                limit=500,
                            )
                            st.success(
                                f"Sauvegarde de migration : {run_id} — "
                                f"{len(log_rows)} entrée(s) journalisée(s)."
                            )

                    st.markdown("---")
                    st.markdown("### Revue facultative — questions vertes")
                    st.caption(
                        "Les questions vertes sont des corrections jugées sûres par l'auditeur. "
                        "Tu peux néanmoins contrôler et corriger manuellement le type avant validation."
                    )

                    green_saved_count = sum(
                        1
                        for row in rows
                        if row.get("source_kind") == "Quiz sauvegardé"
                        and audit_action(row) == "safe_candidate"
                        and row.get("needs_review")
                    )

                    if st.button(
                        "Charger / actualiser les questions vertes de la banque CDPO",
                        key="load_green_cdpo_questions",
                        width="stretch",
                    ):
                        st.session_state.green_cdpo_review_preview = (
                            build_cdpo_safe_review_preview(limit=5000)
                        )

                    green_notice = st.session_state.pop(
                        "green_cdpo_review_notice",
                        None,
                    )
                    if green_notice:
                        st.success(green_notice)

                    green_preview = st.session_state.get("green_cdpo_review_preview")
                    if green_preview is None:
                        green_preview = build_cdpo_safe_review_preview(limit=5000)
                        st.session_state.green_cdpo_review_preview = green_preview

                    green_candidates = green_preview.get("candidates") or []
                    g1, g2 = st.columns(2)
                    g1.metric("Verts dans la banque CDPO", len(green_candidates))
                    g2.metric("Verts dans les quiz sauvegardés", green_saved_count)

                    if green_saved_count:
                        st.info(
                            "Les verts présents dans des quiz déjà sauvegardés restent "
                            "inchangés pour cette étape et seront traités séparément."
                        )

                    if not green_candidates:
                        st.success(
                            "Aucune question verte à revoir dans la banque CDPO active."
                        )
                    else:
                        green_labels = [
                            (
                                f"#{item.get('id')} — proposé {item.get('target_type')} — "
                                f"{item.get('domain') or 'Non classé'} — "
                                f"{(item.get('question_preview') or '')[:90]}"
                            )
                            for item in green_candidates
                        ]
                        green_index = st.selectbox(
                            "Question verte à contrôler",
                            options=list(range(len(green_candidates))),
                            format_func=lambda i: green_labels[i],
                            key="green_cdpo_question_select",
                        )
                        green_item = green_candidates[green_index]
                        green_question = green_item.get("question") or {}
                        green_proposed = green_item.get("target_type") or ""
                        green_suggested = green_item.get("suggested_patch") or {}
                        green_items = (
                            green_question.get("items")
                            or green_suggested.get("items")
                            or []
                        )

                        st.markdown(
                            f"**Question #{green_item.get('id')} — proposition : "
                            f"{green_proposed}**"
                        )
                        st.write(green_item.get("question_preview") or "")
                        st.caption(
                            "Anomalie(s) : "
                            + (
                                " | ".join(green_item.get("issues") or [])
                                if green_item.get("issues")
                                else "aucune"
                            )
                        )

                        if green_items:
                            st.markdown("**Éléments structurés détectés**")
                            for item in green_items:
                                if isinstance(item, dict):
                                    st.write(
                                        f"{item.get('label', '')}. "
                                        f"{item.get('text', '')}"
                                    )
                                else:
                                    st.write(str(item))

                        with st.form(f"green_review_form_{green_item.get('id')}"):
                            green_type_labels = {
                                "short_answer": "Réponse libre courte",
                                "long_answer": "Réponse rédigée longue",
                                "priority_ranking": "Priorisation / classement",
                                "point_allocation": "Répartition de points",
                                "ordering": "Ordonnancement",
                                "fill_blank": "Question à trous",
                                "self_assessment": "Auto-positionnement",
                                "matching": "Appariement",
                                "single_choice": "QCM — choix unique",
                                "true_false": "Vrai / Faux",
                            }
                            green_type_values = list(green_type_labels.keys())
                            green_default = (
                                green_proposed
                                if green_proposed in green_type_values
                                else "short_answer"
                            )
                            green_selected_type = st.selectbox(
                                "Type final retenu par le formateur",
                                options=green_type_values,
                                index=green_type_values.index(green_default),
                                format_func=lambda value: (
                                    green_type_labels[value]
                                    + (
                                        " — proposé"
                                        if value == green_proposed
                                        else ""
                                    )
                                ),
                            )
                            green_patch: Dict[str, Any] = {
                                "_target_type_override": green_selected_type,
                            }

                            if green_selected_type == "short_answer":
                                accepted = green_question.get("accepted_answers") or []
                                green_patch.update({
                                    "accepted_answers": st.text_area(
                                        "Réponses acceptées — facultatif, une par ligne",
                                        value=(
                                            "\n".join(str(x) for x in accepted)
                                            if isinstance(accepted, list)
                                            else str(accepted or "")
                                        ),
                                        height=110,
                                    ),
                                    "max_words": st.text_input(
                                        "Nombre maximal de mots — facultatif",
                                        value=str(green_question.get("max_words") or ""),
                                        placeholder="Exemple : 3",
                                    ),
                                })

                            elif green_selected_type == "long_answer":
                                criteria = (
                                    green_question.get("evaluation_criteria")
                                    or green_question.get("rubric")
                                    or []
                                )
                                green_patch.update({
                                    "evaluation_criteria": st.text_area(
                                        "Critères d'évaluation — un par ligne",
                                        value=(
                                            "\n".join(str(x) for x in criteria)
                                            if isinstance(criteria, list)
                                            else str(criteria or "")
                                        ),
                                        height=150,
                                    ),
                                    "max_points": st.text_input(
                                        "Barème maximal — facultatif",
                                        value=str(green_question.get("max_points") or ""),
                                    ),
                                })

                            elif green_selected_type == "priority_ranking":
                                ranking_mode = st.selectbox(
                                    "Mode de priorisation",
                                    ["rank_all", "top_n"],
                                    format_func=lambda value: (
                                        "Classer tous les éléments"
                                        if value == "rank_all"
                                        else "Sélectionner et classer un Top N"
                                    ),
                                )
                                top_n = ""
                                if ranking_mode == "top_n":
                                    top_n = st.text_input(
                                        "Nombre de priorités à retenir",
                                        value=str(green_question.get("top_n") or "3"),
                                    )
                                green_patch.update({
                                    "ranking_mode": ranking_mode,
                                    "top_n": top_n,
                                    "require_justification": st.checkbox(
                                        "Demander une justification",
                                        value=bool(
                                            green_question.get(
                                                "require_justification",
                                                True,
                                            )
                                        ),
                                    ),
                                })

                            elif green_selected_type == "point_allocation":
                                green_patch.update({
                                    "total_points": st.text_input(
                                        "Total de points à répartir",
                                        value=str(
                                            green_question.get("total_points") or "100"
                                        ),
                                    ),
                                    "require_justification": st.checkbox(
                                        "Demander une justification",
                                        value=bool(
                                            green_question.get(
                                                "require_justification",
                                                True,
                                            )
                                        ),
                                    ),
                                })

                            elif green_selected_type == "ordering":
                                order = (
                                    green_question.get("correct_order")
                                    or green_question.get("expected_order")
                                    or ""
                                )
                                if isinstance(order, list):
                                    order = "".join(str(x) for x in order)
                                green_patch["correct_order"] = st.text_input(
                                    "Ordre attendu",
                                    value=str(order),
                                    placeholder="Exemple : ABCDE",
                                )

                            elif green_selected_type == "fill_blank":
                                answers = green_question.get("correct_answers") or []
                                green_patch["correct_answers"] = st.text_area(
                                    "Réponses attendues — une par trou",
                                    value=(
                                        "\n".join(str(x) for x in answers)
                                        if isinstance(answers, list)
                                        else str(answers or "")
                                    ),
                                    height=130,
                                )

                            elif green_selected_type == "self_assessment":
                                st.caption("Échelle standard : 1 à 5.")
                                green_patch.update({
                                    "scale_min": 1,
                                    "scale_max": 5,
                                })

                            elif green_selected_type == "matching":
                                pair_lines = []
                                for pair in green_question.get("pairs") or []:
                                    if isinstance(pair, dict):
                                        pair_lines.append(
                                            f"{pair.get('left', '')} => "
                                            f"{pair.get('right', '')}"
                                        )
                                green_patch["_pairs_text"] = st.text_area(
                                    "Associations — format gauche => droite",
                                    value="\n".join(pair_lines),
                                    height=140,
                                )

                            elif green_selected_type in {"single_choice", "true_false"}:
                                options = green_question.get("options") or []
                                if green_selected_type == "true_false" and not options:
                                    options = ["Vrai", "Faux"]
                                green_patch["options"] = st.text_area(
                                    "Options — une par ligne",
                                    value="\n".join(str(x) for x in options),
                                    height=120,
                                )
                                green_patch["correct_answer"] = st.text_input(
                                    "Bonne réponse",
                                    value=str(
                                        green_question.get("correct_answer") or ""
                                    ),
                                )

                            submitted_green = st.form_submit_button(
                                "Valider cette question verte",
                                type="primary",
                                width="stretch",
                            )

                        if submitted_green:
                            try:
                                if "_pairs_text" in green_patch:
                                    parsed_pairs = []
                                    for line in str(
                                        green_patch.pop("_pairs_text") or ""
                                    ).splitlines():
                                        if "=>" not in line:
                                            continue
                                        left, right = line.split("=>", 1)
                                        if left.strip() and right.strip():
                                            parsed_pairs.append({
                                                "left": left.strip(),
                                                "right": right.strip(),
                                            })
                                    green_patch["pairs"] = parsed_pairs

                                green_result = apply_cdpo_completion_patch(
                                    int(green_item["id"]),
                                    green_patch,
                                )
                                st.session_state.green_cdpo_review_preview = (
                                    build_cdpo_safe_review_preview(limit=5000)
                                )
                                st.session_state.green_cdpo_review_notice = (
                                    f"Question #{green_result.get('question_id')} "
                                    f"validée comme {green_result.get('target_type')} "
                                    "et journalisée."
                                )
                                st.rerun()
                            except Exception as exc:
                                st.error(f"Validation non appliquée : {exc}")

                    st.markdown("---")
                    st.markdown("### Correction assistée — questions orange")
                    st.caption(
                        "Les questions orange ont un type identifiable mais une donnée "
                        "manque. On complète une question à la fois, avec sauvegarde "
                        "avant/après. Les quiz sauvegardés restent inchangés."
                    )

                    orange_saved_count = sum(
                        1
                        for row in rows
                        if row.get("source_kind") == "Quiz sauvegardé"
                        and audit_action(row) == "needs_completion"
                    )

                    if st.button(
                        "Charger / actualiser les questions orange de la banque CDPO",
                        key="load_orange_cdpo_questions",
                        width="stretch",
                    ):
                        st.session_state.orange_cdpo_completion_preview = (
                            build_cdpo_completion_preview(limit=5000)
                        )

                    notice = st.session_state.pop(
                        "orange_cdpo_completion_notice",
                        None,
                    )
                    if notice:
                        st.success(notice)

                    orange_preview = st.session_state.get(
                        "orange_cdpo_completion_preview"
                    )
                    if orange_preview is None:
                        orange_preview = build_cdpo_completion_preview(limit=5000)
                        st.session_state.orange_cdpo_completion_preview = orange_preview

                    orange_candidates = orange_preview.get("candidates") or []
                    o1, o2 = st.columns(2)
                    o1.metric(
                        "Orange dans la banque CDPO",
                        len(orange_candidates),
                    )
                    o2.metric(
                        "Orange dans les quiz sauvegardés",
                        orange_saved_count,
                    )

                    if orange_saved_count:
                        st.info(
                            "Les questions orange présentes dans des quiz déjà sauvegardés "
                            "seront traitées séparément après la banque."
                        )

                    if not orange_candidates:
                        st.success(
                            "Plus aucune question orange dans la banque CDPO active."
                        )
                    else:
                        orange_labels = [
                            (
                                f"#{item.get('id')} — {item.get('target_type')} — "
                                f"{item.get('domain') or 'Non classé'} — "
                                f"{(item.get('question_preview') or '')[:90]}"
                            )
                            for item in orange_candidates
                        ]
                        orange_index = st.selectbox(
                            "Question orange à compléter",
                            options=list(range(len(orange_candidates))),
                            format_func=lambda i: orange_labels[i],
                            key="orange_cdpo_question_select",
                        )
                        orange_item = orange_candidates[orange_index]
                        orange_question = orange_item.get("question") or {}
                        orange_type = orange_item.get("target_type") or ""
                        orange_issues = orange_item.get("issues") or []
                        orange_suggested = orange_item.get("suggested_patch") or {}
                        orange_items = (
                            orange_question.get("items")
                            or orange_suggested.get("items")
                            or []
                        )

                        st.markdown(
                            f"**Question #{orange_item.get('id')} — type proposé : "
                            f"{orange_type}**"
                        )
                        st.write(orange_item.get("question_preview") or "")
                        st.caption(
                            "Anomalie(s) : "
                            + (" | ".join(orange_issues) if orange_issues else "—")
                        )

                        if orange_items:
                            st.markdown("**Éléments structurés détectés**")
                            for item in orange_items:
                                if isinstance(item, dict):
                                    st.write(
                                        f"{item.get('label', '')}. "
                                        f"{item.get('text', '')}"
                                    )
                                else:
                                    st.write(str(item))

                        with st.form(
                            f"orange_completion_form_{orange_item.get('id')}"
                        ):
                            completion_patch = {}

                            type_labels = {
                                "point_allocation": "Répartition de points",
                                "priority_ranking": "Priorisation / classement",
                                "short_answer": "Réponse libre courte",
                                "long_answer": "Réponse rédigée longue",
                                "ordering": "Ordonnancement",
                                "fill_blank": "Question à trous",
                                "self_assessment": "Auto-positionnement",
                                "matching": "Appariement",
                                "single_choice": "QCM — choix unique",
                                "true_false": "Vrai / Faux",
                            }
                            type_values = [
                                "priority_ranking",
                                "point_allocation",
                                "short_answer",
                                "long_answer",
                                "ordering",
                                "fill_blank",
                                "self_assessment",
                                "matching",
                                "single_choice",
                                "true_false",
                            ]
                            proposed_type = orange_type if orange_type in type_values else "long_answer"
                            proposed_index = type_values.index(proposed_type)
                            selected_orange_type = st.selectbox(
                                "Type retenu par le formateur",
                                options=type_values,
                                index=proposed_index,
                                format_func=lambda value: (
                                    f"{type_labels.get(value, value)}"
                                    + (" — proposé" if value == proposed_type else "")
                                ),
                                help=(
                                    "L'auditeur propose un type, mais le formateur peut le corriger. "
                                    "Le type validé sera ensuite verrouillé dans le schéma."
                                ),
                            )
                            completion_patch["_target_type_override"] = selected_orange_type

                            if selected_orange_type == "point_allocation":
                                total_default = orange_question.get("total_points")
                                total_points_text = st.text_input(
                                    "Total de points à répartir",
                                    value=(
                                        str(total_default)
                                        if total_default not in (None, "")
                                        else ""
                                    ),
                                    placeholder="Exemple : 100",
                                )
                                require_justification = st.checkbox(
                                    "Demander une justification de l'arbitrage",
                                    value=bool(
                                        orange_question.get(
                                            "require_justification",
                                            True,
                                        )
                                    ),
                                )
                                completion_patch.update({
                                    "total_points": total_points_text,
                                    "require_justification": require_justification,
                                })

                            elif selected_orange_type == "priority_ranking":
                                existing_mode = str(
                                    orange_question.get("ranking_mode") or ""
                                )
                                mode_labels = {
                                    "": "— Choisir —",
                                    "rank_all": "Classer tous les éléments",
                                    "top_n": "Sélectionner et classer un Top N",
                                }
                                mode_values = ["", "rank_all", "top_n"]
                                default_index = (
                                    mode_values.index(existing_mode)
                                    if existing_mode in mode_values
                                    else 0
                                )
                                ranking_mode = st.selectbox(
                                    "Mode de priorisation",
                                    options=mode_values,
                                    index=default_index,
                                    format_func=lambda value: mode_labels[value],
                                )
                                top_n = ""
                                if ranking_mode == "top_n":
                                    top_n = st.text_input(
                                        "Nombre de priorités à retenir",
                                        value=str(
                                            orange_question.get("top_n") or ""
                                        ),
                                        placeholder="Exemple : 3",
                                    )
                                require_justification = st.checkbox(
                                    "Demander une justification de l'arbitrage",
                                    value=bool(
                                        orange_question.get(
                                            "require_justification",
                                            True,
                                        )
                                    ),
                                )
                                completion_patch.update({
                                    "ranking_mode": ranking_mode,
                                    "top_n": top_n,
                                    "require_justification": require_justification,
                                })

                            elif selected_orange_type == "long_answer":
                                existing_criteria = (
                                    orange_question.get("evaluation_criteria")
                                    or orange_question.get("rubric")
                                    or []
                                )
                                if isinstance(existing_criteria, list):
                                    criteria_default = "\n".join(
                                        str(item) for item in existing_criteria
                                    )
                                else:
                                    criteria_default = str(existing_criteria or "")
                                criteria_text = st.text_area(
                                    "Critères d'évaluation — un critère par ligne",
                                    value=criteria_default,
                                    height=180,
                                    placeholder=(
                                        "Identifier les obligations applicables\n"
                                        "Justifier le raisonnement\n"
                                        "Proposer une recommandation opérationnelle"
                                    ),
                                )
                                max_points_text = st.text_input(
                                    "Barème maximal (facultatif)",
                                    value=str(
                                        orange_question.get("max_points") or ""
                                    ),
                                    placeholder="Exemple : 10",
                                )
                                completion_patch.update({
                                    "evaluation_criteria": criteria_text,
                                    "max_points": max_points_text,
                                })

                            elif selected_orange_type == "fill_blank":
                                existing_answers = (
                                    orange_question.get("correct_answers") or []
                                )
                                if isinstance(existing_answers, list):
                                    answers_default = "\n".join(
                                        str(item) for item in existing_answers
                                    )
                                else:
                                    answers_default = str(existing_answers or "")
                                answers_text = st.text_area(
                                    "Réponses attendues — une réponse par trou",
                                    value=answers_default,
                                    height=150,
                                )
                                completion_patch.update({
                                    "correct_answers": answers_text,
                                })

                            elif selected_orange_type == "ordering":
                                existing_order = (
                                    orange_question.get("correct_order")
                                    or orange_question.get("expected_order")
                                    or ""
                                )
                                if isinstance(existing_order, list):
                                    order_default = "".join(
                                        str(item) for item in existing_order
                                    )
                                else:
                                    order_default = str(existing_order or "")
                                order_text = st.text_input(
                                    "Ordre attendu",
                                    value=order_default,
                                    placeholder="Exemple : ABCDE",
                                )
                                completion_patch.update({
                                    "correct_order": order_text,
                                })

                            elif selected_orange_type == "matching":
                                existing_pairs = orange_question.get("pairs") or []
                                pair_lines = []
                                for pair in existing_pairs:
                                    if isinstance(pair, dict):
                                        pair_lines.append(
                                            f"{pair.get('left', '')} => "
                                            f"{pair.get('right', '')}"
                                        )
                                pairs_text = st.text_area(
                                    "Associations — une ligne par paire, format gauche => droite",
                                    value="\n".join(pair_lines),
                                    height=180,
                                )
                                completion_patch.update({
                                    "_pairs_text": pairs_text,
                                })

                            elif selected_orange_type in {"single_choice", "true_false"}:
                                existing_options = orange_question.get("options") or []
                                options_text = st.text_area(
                                    "Options — une par ligne",
                                    value="\n".join(
                                        str(item) for item in existing_options
                                    ),
                                    height=140,
                                )
                                correct_answer_text = st.text_input(
                                    "Bonne réponse",
                                    value=str(
                                        orange_question.get("correct_answer") or ""
                                    ),
                                )
                                completion_patch.update({
                                    "options": options_text,
                                    "correct_answer": correct_answer_text,
                                })

                            elif selected_orange_type == "short_answer":
                                accepted_default = orange_question.get("accepted_answers") or []
                                if isinstance(accepted_default, list):
                                    accepted_default_text = "\n".join(
                                        str(item) for item in accepted_default
                                    )
                                else:
                                    accepted_default_text = str(accepted_default or "")
                                accepted_text = st.text_area(
                                    "Réponses acceptées (facultatif) — une par ligne",
                                    value=accepted_default_text,
                                    height=120,
                                    help=(
                                        "Laisse vide si la réponse doit être relue manuellement. "
                                        "Tu pourras ajouter les réponses acceptées plus tard."
                                    ),
                                )
                                max_words_text = st.text_input(
                                    "Nombre maximal de mots (facultatif)",
                                    value=str(orange_question.get("max_words") or ""),
                                    placeholder="Exemple : 3",
                                )
                                completion_patch.update({
                                    "accepted_answers": accepted_text,
                                    "max_words": max_words_text,
                                })

                            elif selected_orange_type == "self_assessment":
                                st.caption(
                                    "Échelle proposée : 1 à 5. "
                                    "Les dimensions déjà détectées seront conservées."
                                )
                                completion_patch.update({
                                    "scale_min": 1,
                                    "scale_max": 5,
                                })

                            else:
                                st.warning(
                                    "Ce type orange n'a pas encore d'éditeur dédié. "
                                    "Ne valide pas cette question."
                                )

                            submitted_orange = st.form_submit_button(
                                "Valider et sauvegarder cette correction",
                                type="primary",
                                disabled=selected_orange_type not in {
                                    "point_allocation",
                                    "priority_ranking",
                                    "short_answer",
                                    "long_answer",
                                    "fill_blank",
                                    "ordering",
                                    "self_assessment",
                                    "matching",
                                    "single_choice",
                                    "true_false",
                                },
                            )

                        if submitted_orange:
                            try:
                                if "_pairs_text" in completion_patch:
                                    pairs = []
                                    for line in str(
                                        completion_patch.pop("_pairs_text") or ""
                                    ).splitlines():
                                        if "=>" not in line:
                                            continue
                                        left, right = line.split("=>", 1)
                                        left = left.strip()
                                        right = right.strip()
                                        if left and right:
                                            pairs.append({
                                                "left": left,
                                                "right": right,
                                            })
                                    completion_patch["pairs"] = pairs

                                result = apply_cdpo_completion_patch(
                                    int(orange_item["id"]),
                                    completion_patch,
                                )
                                st.session_state.orange_cdpo_completion_preview = (
                                    build_cdpo_completion_preview(limit=5000)
                                )
                                st.session_state.orange_cdpo_completion_notice = (
                                    f"Question #{result.get('question_id')} complétée "
                                    f"et journalisée ({result.get('target_type')})"
                                    + (
                                        " — type corrigé par le formateur."
                                        if result.get("trainer_override")
                                        else "."
                                    )
                                )
                                st.rerun()
                            except Exception as exc:
                                st.error(f"Correction non appliquée : {exc}")

                    st.caption(
                        "Quand toutes les questions orange de la banque seront traitées, "
                        "relance l'audit CDPO actif pour actualiser les compteurs."
                    )

                    st.markdown("---")
                    st.markdown("### Revue humaine — questions rouges")
                    st.caption(
                        "Ici l'auditeur n'est pas assez fiable pour décider seul. "
                        "Le formateur choisit explicitement le type final, complète "
                        "les champs nécessaires, puis le type est verrouillé."
                    )

                    red_saved_count = sum(
                        1
                        for row in rows
                        if row.get("source_kind") == "Quiz sauvegardé"
                        and audit_action(row) == "manual_review"
                        and row.get("needs_review")
                    )

                    if st.button(
                        "Charger / actualiser les questions rouges de la banque CDPO",
                        key="load_red_cdpo_questions",
                        width="stretch",
                    ):
                        st.session_state.red_cdpo_review_preview = (
                            build_cdpo_manual_review_preview(limit=5000)
                        )

                    red_notice = st.session_state.pop(
                        "red_cdpo_review_notice",
                        None,
                    )
                    if red_notice:
                        st.success(red_notice)

                    red_preview = st.session_state.get("red_cdpo_review_preview")
                    if red_preview is None:
                        red_preview = build_cdpo_manual_review_preview(limit=5000)
                        st.session_state.red_cdpo_review_preview = red_preview

                    red_candidates = red_preview.get("candidates") or []
                    r1, r2 = st.columns(2)
                    r1.metric("Rouges dans la banque CDPO", len(red_candidates))
                    r2.metric("Rouges dans les quiz sauvegardés", red_saved_count)

                    if red_saved_count:
                        st.info(
                            "Les rouges des quiz déjà sauvegardés restent inchangés "
                            "pour cette étape et seront traités séparément."
                        )

                    if not red_candidates:
                        st.success(
                            "Plus aucune question rouge dans la banque CDPO active."
                        )
                    else:
                        red_labels = [
                            (
                                f"#{item.get('id')} — détecté {item.get('detected_type')} "
                                f"({item.get('confidence')}) — "
                                f"{(item.get('question_preview') or '')[:95]}"
                            )
                            for item in red_candidates
                        ]
                        red_index = st.selectbox(
                            "Question rouge à arbitrer",
                            options=list(range(len(red_candidates))),
                            format_func=lambda i: red_labels[i],
                            key="red_cdpo_question_select",
                        )
                        red_item = red_candidates[red_index]
                        red_question = red_item.get("question") or {}
                        red_detected = red_item.get("detected_type") or "unknown"
                        red_suggested = red_item.get("suggested_patch") or {}
                        red_items = (
                            red_question.get("items")
                            or red_suggested.get("items")
                            or []
                        )

                        st.markdown(
                            f"**Question #{red_item.get('id')} — détection actuelle : "
                            f"{red_detected} ({red_item.get('confidence')})**"
                        )
                        st.write(red_item.get("question_preview") or "")
                        st.caption(
                            "Anomalie(s) : "
                            + (
                                " | ".join(red_item.get("issues") or [])
                                if red_item.get("issues")
                                else "aucune anomalie structurée — intention ambiguë"
                            )
                        )
                        if red_items:
                            st.markdown("**Éléments déjà détectés**")
                            for item in red_items:
                                if isinstance(item, dict):
                                    st.write(
                                        f"{item.get('label', '')}. "
                                        f"{item.get('text', '')}"
                                    )
                                else:
                                    st.write(str(item))

                        with st.form(f"red_review_form_{red_item.get('id')}"):
                            red_type_labels = {
                                "short_answer": "Réponse libre courte",
                                "long_answer": "Réponse rédigée longue",
                                "priority_ranking": "Priorisation / classement",
                                "point_allocation": "Répartition de points",
                                "ordering": "Ordonnancement",
                                "fill_blank": "Question à trous",
                                "self_assessment": "Auto-positionnement",
                                "matching": "Appariement",
                                "single_choice": "QCM — choix unique",
                                "true_false": "Vrai / Faux",
                            }
                            red_type_values = list(red_type_labels.keys())
                            red_default = (
                                red_detected
                                if red_detected in red_type_values
                                else "short_answer"
                            )
                            red_selected_type = st.selectbox(
                                "Type final retenu par le formateur",
                                options=red_type_values,
                                index=red_type_values.index(red_default),
                                format_func=lambda value: red_type_labels[value],
                            )
                            red_patch: Dict[str, Any] = {
                                "_target_type_override": red_selected_type,
                            }

                            if red_selected_type == "short_answer":
                                red_accepted = st.text_area(
                                    "Réponses acceptées — facultatif, une par ligne",
                                    value="\n".join(
                                        str(x)
                                        for x in (
                                            red_question.get("accepted_answers") or []
                                        )
                                    ),
                                    height=110,
                                )
                                red_max_words = st.text_input(
                                    "Nombre maximal de mots — facultatif",
                                    value=str(red_question.get("max_words") or ""),
                                    placeholder="Exemple : 3",
                                )
                                red_patch.update({
                                    "accepted_answers": red_accepted,
                                    "max_words": red_max_words,
                                })

                            elif red_selected_type == "long_answer":
                                red_existing_criteria = (
                                    red_question.get("evaluation_criteria")
                                    or red_question.get("rubric")
                                    or []
                                )
                                red_criteria = st.text_area(
                                    "Critères d'évaluation — un par ligne",
                                    value=(
                                        "\n".join(
                                            str(x) for x in red_existing_criteria
                                        )
                                        if isinstance(red_existing_criteria, list)
                                        else str(red_existing_criteria or "")
                                    ),
                                    height=160,
                                    placeholder=(
                                        "Identifier les éléments clés\n"
                                        "Justifier le raisonnement\n"
                                        "Proposer une réponse opérationnelle"
                                    ),
                                )
                                red_max_points = st.text_input(
                                    "Barème maximal — facultatif",
                                    value=str(red_question.get("max_points") or ""),
                                    placeholder="Exemple : 10",
                                )
                                red_patch.update({
                                    "evaluation_criteria": red_criteria,
                                    "max_points": red_max_points,
                                })

                            elif red_selected_type == "priority_ranking":
                                red_ranking_mode = st.selectbox(
                                    "Mode de priorisation",
                                    ["rank_all", "top_n"],
                                    format_func=lambda value: (
                                        "Classer tous les éléments"
                                        if value == "rank_all"
                                        else "Sélectionner et classer un Top N"
                                    ),
                                )
                                red_top_n = ""
                                if red_ranking_mode == "top_n":
                                    red_top_n = st.text_input(
                                        "Nombre de priorités à retenir",
                                        value=str(red_question.get("top_n") or "3"),
                                    )
                                red_patch.update({
                                    "ranking_mode": red_ranking_mode,
                                    "top_n": red_top_n,
                                    "require_justification": st.checkbox(
                                        "Demander une justification",
                                        value=True,
                                    ),
                                })

                            elif red_selected_type == "point_allocation":
                                red_patch.update({
                                    "total_points": st.text_input(
                                        "Total de points à répartir",
                                        value=str(red_question.get("total_points") or "100"),
                                    ),
                                    "require_justification": st.checkbox(
                                        "Demander une justification",
                                        value=True,
                                    ),
                                })

                            elif red_selected_type == "ordering":
                                red_order = red_question.get("correct_order") or ""
                                if isinstance(red_order, list):
                                    red_order = "".join(str(x) for x in red_order)
                                red_patch["correct_order"] = st.text_input(
                                    "Ordre attendu",
                                    value=str(red_order),
                                    placeholder="Exemple : CABDE",
                                )

                            elif red_selected_type == "fill_blank":
                                red_answers = red_question.get("correct_answers") or []
                                red_patch["correct_answers"] = st.text_area(
                                    "Réponses attendues — une par trou",
                                    value=(
                                        "\n".join(str(x) for x in red_answers)
                                        if isinstance(red_answers, list)
                                        else str(red_answers or "")
                                    ),
                                    height=130,
                                )

                            elif red_selected_type == "self_assessment":
                                st.caption("Échelle standard retenue : 1 à 5.")
                                red_patch.update({
                                    "scale_min": 1,
                                    "scale_max": 5,
                                })

                            elif red_selected_type == "matching":
                                red_pairs = red_question.get("pairs") or []
                                red_pair_lines = []
                                for pair in red_pairs:
                                    if isinstance(pair, dict):
                                        red_pair_lines.append(
                                            f"{pair.get('left', '')} => "
                                            f"{pair.get('right', '')}"
                                        )
                                red_patch["_pairs_text"] = st.text_area(
                                    "Associations — format gauche => droite",
                                    value="\n".join(red_pair_lines),
                                    height=150,
                                )

                            elif red_selected_type in {"single_choice", "true_false"}:
                                red_options = red_question.get("options") or []
                                if red_selected_type == "true_false" and not red_options:
                                    red_options = ["Vrai", "Faux"]
                                red_patch["options"] = st.text_area(
                                    "Options — une par ligne",
                                    value="\n".join(str(x) for x in red_options),
                                    height=130,
                                )
                                red_patch["correct_answer"] = st.text_input(
                                    "Bonne réponse",
                                    value=str(red_question.get("correct_answer") or ""),
                                )

                            submitted_red = st.form_submit_button(
                                "Valider cette revue humaine",
                                type="primary",
                                width="stretch",
                            )

                        if submitted_red:
                            try:
                                if "_pairs_text" in red_patch:
                                    parsed_pairs = []
                                    for line in str(
                                        red_patch.pop("_pairs_text") or ""
                                    ).splitlines():
                                        if "=>" not in line:
                                            continue
                                        left, right = line.split("=>", 1)
                                        if left.strip() and right.strip():
                                            parsed_pairs.append({
                                                "left": left.strip(),
                                                "right": right.strip(),
                                            })
                                    red_patch["pairs"] = parsed_pairs

                                red_result = apply_cdpo_completion_patch(
                                    int(red_item["id"]),
                                    red_patch,
                                )
                                st.session_state.red_cdpo_review_preview = (
                                    build_cdpo_manual_review_preview(limit=5000)
                                )
                                st.session_state.red_cdpo_review_notice = (
                                    f"Question #{red_result.get('question_id')} "
                                    f"validée comme {red_result.get('target_type')} "
                                    "et journalisée."
                                )
                                st.rerun()
                            except Exception as exc:
                                st.error(f"Revue non appliquée : {exc}")

                    st.caption(
                        "Objectif de nettoyage : ramener Orange = 0 et Rouge = 0 "
                        "dans la banque CDPO avant de poursuivre les nouveaux développements."
                    )

        current_quiz = st.session_state.quiz
        if current_quiz and not current_quiz.get("error"):
            if st.button("Ajouter le quiz actuellement chargé à la banque", type="primary", width="stretch"):
                result = add_quiz_to_bank(current_quiz, source_quiz_id=st.session_state.last_saved_id)
                st.success(
                    f"Ajout terminé : {result['added']} nouvelle(s) question(s), "
                    f"{result['ignored']} doublon(s) ou question(s) ignorée(s)."
                )
        else:
            st.info("Charge ou importe d'abord un quiz pour pouvoir l'ajouter à la banque.")

        stats = get_question_bank_stats()
        source_stats = get_question_bank_source_stats()

        def _bank_stat_table(rows):
            cleaned = []
            for row in rows or []:
                cleaned.append({
                    "Libellé": row.get("label", ""),
                    "Nombre": int(row.get("count", 0) or 0),
                })
            return cleaned

        st.metric("Nombre total de questions actives", stats["total"])

        # V23 - filtres taxonomie banque
        st.markdown("### Répartition par taxonomie")

        stat_tax_col1, stat_tax_col2 = st.columns(2)
        with stat_tax_col1:
            st.markdown("#### Par formation")
            st.dataframe(
                _bank_stat_table(stats.get("by_training_scope", [])),
                width="stretch",
                hide_index=True,
                column_config={
                    "Libellé": st.column_config.TextColumn("Libellé", width="large"),
                    "Nombre": st.column_config.NumberColumn("Nombre", width="small"),
                },
            )
        with stat_tax_col2:
            st.markdown("#### Par type de série")
            st.dataframe(
                _bank_stat_table(stats.get("by_question_set_type", [])),
                width="stretch",
                hide_index=True,
                column_config={
                    "Libellé": st.column_config.TextColumn("Libellé", width="large"),
                    "Nombre": st.column_config.NumberColumn("Nombre", width="small"),
                },
            )

        with st.expander("Détail par quiz source", expanded=False):
            st.dataframe(
                _bank_stat_table(source_stats),
                width="stretch",
                hide_index=True,
                column_config={
                    "Libellé": st.column_config.TextColumn("Libellé", width="large"),
                    "Nombre": st.column_config.NumberColumn("Nombre", width="small"),
                },
            )

        col_stats1, col_stats2 = st.columns(2)
        with col_stats1:
            st.markdown("### Par domaine")
            st.dataframe(
                _bank_stat_table(stats["by_domain"]),
                width="stretch",
                hide_index=True,
                column_config={
                    "Libellé": st.column_config.TextColumn("Libellé", width="large"),
                    "Nombre": st.column_config.NumberColumn("Nombre", width="small"),
                },
            )
        with col_stats2:
            st.markdown("### Par niveau")
            st.dataframe(
                _bank_stat_table(stats["by_difficulty"]),
                width="stretch",
                hide_index=True,
                column_config={
                    "Libellé": st.column_config.TextColumn("Libellé", width="medium"),
                    "Nombre": st.column_config.NumberColumn("Nombre", width="small"),
                },
            )

        st.markdown("### Par type de question")
        st.dataframe(
            _bank_stat_table(stats["by_type"]),
            width="stretch",
            hide_index=True,
            column_config={
                "Libellé": st.column_config.TextColumn("Libellé", width="medium"),
                "Nombre": st.column_config.NumberColumn("Nombre", width="small"),
            },
        )

        st.markdown("### Créer un quiz depuis la banque")
        st.caption("V23 : sélection par formation, type de série, source, domaine et sous-domaine.")

        bank_training_scopes = ["Tous"] + list_bank_training_scopes()
        bank_question_set_types = ["Tous"] + list_bank_question_set_types()
        bank_sources = ["Tous"] + list_bank_sources()
        bank_domains = ["Tous"] + list_bank_domains()
        bank_subdomains = ["Tous"] + list_bank_subdomains()
        bank_difficulties = ["Tous"] + list_bank_difficulties()
        bank_question_types = ["Tous"] + list_bank_question_types()

        col_b0, col_b1, col_b2, col_b3 = st.columns(4)
        with col_b0:
            bank_training_scope = st.selectbox("Formation", bank_training_scopes, key="trainer_bank_training_scope")
        with col_b1:
            bank_question_set_type = st.selectbox("Type de série", bank_question_set_types, key="trainer_bank_question_set_type")
        with col_b2:
            bank_source = st.selectbox("Quiz source", bank_sources, key="trainer_bank_source")
        with col_b3:
            bank_count = st.number_input("Nombre de questions", min_value=1, max_value=200, value=40, step=1)

        col_b4, col_b5, col_b6, col_b7 = st.columns(4)
        with col_b4:
            bank_domain = st.selectbox("Domaine", bank_domains, key="trainer_bank_domain")
        with col_b5:
            bank_subdomain = st.selectbox("Sous-domaine", bank_subdomains, key="trainer_bank_subdomain")
        with col_b6:
            bank_difficulty = st.selectbox("Niveau", bank_difficulties, key="trainer_bank_difficulty")
        with col_b7:
            bank_question_type = st.selectbox("Type de question", bank_question_types, key="trainer_bank_question_type")

        bank_title = st.text_input(
            "Titre du quiz créé",
            value="Examen généré depuis la banque - 40 questions",
            key="trainer_bank_title",
        )

        auto_save_bank_quiz = st.checkbox(
            "Enregistrer automatiquement ce quiz dans l'historique",
            value=True,
            key="auto_save_bank_quiz",
        )

        if st.button("Créer un examen aléatoire depuis la banque", width="stretch"):
            selected_questions = select_random_questions_scoped(
                limit=int(bank_count),
                training_scope="" if bank_training_scope == "Tous" else bank_training_scope,
                question_set_type="" if bank_question_set_type == "Tous" else bank_question_set_type,
                source_quiz_title="" if bank_source == "Tous" else bank_source,
                domain="" if bank_domain == "Tous" else bank_domain,
                subdomain="" if bank_subdomain == "Tous" else bank_subdomain,
                difficulty="" if bank_difficulty == "Tous" else bank_difficulty,
                question_type="" if bank_question_type == "Tous" else bank_question_type,
            )

            if not selected_questions:
                st.warning("Aucune question disponible avec ces critères.")
            else:
                new_quiz = build_quiz_from_bank(
                    selected_questions,
                    title=bank_title,
                    mode="random",
                )
                st.session_state.quiz = new_quiz
                if auto_save_bank_quiz:
                    saved_id = save_quiz(
                        quiz=new_quiz,
                        title=bank_title,
                        module="Banque de questions",
                        difficulty=bank_difficulty if bank_difficulty != "Tous" else "",
                        source_preview="Quiz généré depuis la banque de questions.",
                    )
                    st.session_state.last_saved_id = saved_id
                    st.success(f"Quiz créé et enregistré. ID : {saved_id}")
                else:
                    st.success("Quiz créé et chargé dans l'onglet Quiz créateur. Tu peux l'enregistrer manuellement.")

        st.info(
            "La sélection adaptative côté apprenant utilise les erreurs précédentes : "
            "elle privilégie les domaines où l'apprenant s'est trompé, puis complète avec des questions aléatoires."
        )


    with tab_sessions:
        st.subheader("Sessions de formation")
        st.caption("Session dirigée : le formateur pilote les questions et voit les réponses en direct.")

        st.markdown("### Créer une session")

        saved_quizzes = list_saved_quizzes()
        source_type = st.radio(
            "Source des questions",
            ["Quiz sauvegardé", "Banque de questions aléatoire"],
            horizontal=True,
            key="session_source_type",
        )

        session_title = st.text_input("Titre de la session", value="Session dirigée - formation", key="session_title")
        session_code = st.text_input(
            "Code session à communiquer",
            value=generate_session_code("SESSION"),
            key="session_code",
        ).upper()

        questions_for_session = []
        source_label = ""

        if source_type == "Quiz sauvegardé":
            if not saved_quizzes:
                st.warning("Aucun quiz sauvegardé disponible.")
            else:
                labels = [f"#{row['id']} | {row['title']} | {row['question_count']} questions" for row in saved_quizzes]
                selected_index = st.selectbox(
                    "Quiz à utiliser",
                    options=list(range(len(saved_quizzes))),
                    format_func=labels.__getitem__,
                    key="session_saved_quiz_select",
                )
                selected_quiz_row = saved_quizzes[selected_index]
                selected_quiz = load_quiz(selected_quiz_row["id"])
                questions_for_session = selected_quiz.get("questions", []) if selected_quiz else []
                source_label = f"quiz_saved:{selected_quiz_row['id']}"
                st.info(f"{len(questions_for_session)} question(s) disponibles pour cette session.")
        else:
            stats = get_question_bank_stats()
            st.info(f"Banque disponible : {stats['total']} question(s).")

            session_training_scopes = ["Tous"] + list_bank_training_scopes()
            session_question_set_types = ["Tous"] + list_bank_question_set_types()
            session_bank_sources = ["Tous"] + list_bank_sources()
            session_bank_domains = ["Tous"] + list_bank_domains()
            session_bank_subdomains = ["Tous"] + list_bank_subdomains()
            session_bank_difficulties = ["Tous"] + list_bank_difficulties()
            session_bank_question_types = ["Tous"] + list_bank_question_types()

            col_s0, col_s1, col_s2, col_s3 = st.columns(4)
            with col_s0:
                session_bank_training_scope = st.selectbox("Formation", session_training_scopes, key="session_bank_training_scope")
            with col_s1:
                session_bank_question_set_type = st.selectbox("Type de série", session_question_set_types, key="session_bank_question_set_type")
            with col_s2:
                session_bank_source = st.selectbox("Quiz source", session_bank_sources, key="session_bank_source")
            with col_s3:
                session_bank_count = st.number_input("Nombre de questions", min_value=1, max_value=200, value=10, step=1, key="session_bank_count")

            col_s4, col_s5, col_s6, col_s7 = st.columns(4)
            with col_s4:
                session_bank_domain = st.selectbox("Domaine", session_bank_domains, key="session_bank_domain")
            with col_s5:
                session_bank_subdomain = st.selectbox("Sous-domaine", session_bank_subdomains, key="session_bank_subdomain")
            with col_s6:
                session_bank_difficulty = st.selectbox("Niveau", session_bank_difficulties, key="session_bank_difficulty")
            with col_s7:
                session_bank_question_type = st.selectbox("Type de question", session_bank_question_types, key="session_bank_question_type")

            if stats["total"] > 0:
                questions_for_session = select_random_questions_scoped(
                    limit=int(session_bank_count),
                    training_scope="" if session_bank_training_scope == "Tous" else session_bank_training_scope,
                    question_set_type="" if session_bank_question_set_type == "Tous" else session_bank_question_set_type,
                    source_quiz_title="" if session_bank_source == "Tous" else session_bank_source,
                    domain="" if session_bank_domain == "Tous" else session_bank_domain,
                    subdomain="" if session_bank_subdomain == "Tous" else session_bank_subdomain,
                    difficulty="" if session_bank_difficulty == "Tous" else session_bank_difficulty,
                    question_type="" if session_bank_question_type == "Tous" else session_bank_question_type,
                )
                source_label = "question_bank_random"
                st.info(f"{len(questions_for_session)} question(s) seront sélectionnées.")

        if st.button("Créer la session dirigée", type="primary", width="stretch"):
            if not questions_for_session:
                st.warning("Impossible de créer la session : aucune question disponible.")
            else:
                try:
                    session_id = create_training_session(
                        title=session_title,
                        access_code=session_code,
                        questions=questions_for_session,
                        mode="directed",
                        source=source_label,
                    )
                    st.success(f"Session créée. ID : {session_id} | Code : {session_code}")
                    st.info("Communique ce code aux apprenants, puis clique sur Ouvrir dans le pilotage ci-dessous.")
                except Exception as exc:
                    st.error(f"Création impossible : {exc}")

        st.markdown("---")
        st.markdown("### Piloter une session")

        sessions = list_training_sessions(limit=100)
        if not sessions:
            st.info("Aucune session créée pour le moment.")
        else:
            session_labels = [f"#{row['id']} | {row['access_code']} | {row['title']} | {row['status']}" for row in sessions]
            selected_session_index = st.selectbox(
                "Session",
                options=list(range(len(sessions))),
                format_func=lambda i: session_labels[i],
                key="trainer_session_select",
            )
            session = get_training_session(sessions[selected_session_index]["id"])

            if not session:
                st.error("Session introuvable.")
            else:
                questions = session.get("questions", [])
                current_index = max(0, min(int(session.get("current_question_index") or 0), max(0, len(questions) - 1)))
                current_question_number = current_index + 1 if questions else 0
                current_question = questions[current_index] if questions else {}

                col_meta1, col_meta2, col_meta3, col_meta4 = st.columns(4)
                col_meta1.metric("Statut", session["status"])
                col_meta2.metric("Question", f"{current_question_number} / {len(questions)}")
                col_meta3.metric("Code", session["access_code"])
                col_meta4.metric("Correction", "Visible" if session["show_correction"] else "Masquée")

                control_cols = st.columns(6)
                with control_cols[0]:
                    if st.button("Ouvrir", width="stretch"):
                        update_session_status(session["id"], "live")
                        st.rerun()
                with control_cols[1]:
                    if st.button("Pause", width="stretch"):
                        update_session_status(session["id"], "paused")
                        st.rerun()
                with control_cols[2]:
                    if st.button("Précédente", width="stretch"):
                        update_session_position(session["id"], current_index - 1)
                        set_session_show_correction(session["id"], False)
                        st.rerun()
                with control_cols[3]:
                    if st.button("Suivante", width="stretch"):
                        update_session_position(session["id"], current_index + 1)
                        set_session_show_correction(session["id"], False)
                        st.rerun()
                with control_cols[4]:
                    if st.button("Correction", width="stretch"):
                        set_session_show_correction(session["id"], not session["show_correction"])
                        st.rerun()
                with control_cols[5]:
                    if st.button("Clôturer", width="stretch"):
                        update_session_status(session["id"], "closed")
                        st.rerun()

                if st.button("Actualiser les réponses", width="stretch", key=f"trainer_refresh_session_{session['id']}_{current_question_number}"):
                    st.rerun()

                participants = list_session_participants(session["id"])
                stats = get_session_live_stats(session["id"], current_question_number)

                st.markdown("### Question en cours")
                if current_question:
                    st.write(current_question.get("question", ""))
                    for i, option in enumerate(current_question.get("options") or []):
                        st.write(f"{option_label(i)}. {option}")

                stat_cols = st.columns(4)
                stat_cols[0].metric("Participants", len(participants))
                stat_cols[1].metric("Réponses reçues", stats["answer_count"])
                stat_cols[2].metric("Taux de réponse", f"{stats['percent_answered']}%")
                stat_cols[3].metric("Bonnes réponses", f"{stats['percent_correct']}%")

                st.markdown("#### Répartition des réponses")
                if stats["distribution"]:
                    distribution_rows = [{"Réponse": key, "Nombre": value} for key, value in sorted(stats["distribution"].items())]
                    st.dataframe(distribution_rows, width="stretch", hide_index=True)
                else:
                    st.info("Aucune réponse reçue pour cette question.")

                st.markdown("#### Réponses individuelles")
                if stats["answers"]:
                    answer_rows = []
                    for answer in stats["answers"]:
                        answer_rows.append({
                            "Apprenant": answer.get("learner_name"),
                            "Email": answer.get("learner_email"),
                            "Réponse": answer.get("user_answer_json"),
                            "Correct": answer.get("is_correct"),
                            "Score": answer.get("score"),
                        })
                    st.dataframe(answer_rows, width="stretch", hide_index=True)
                else:
                    st.caption("Aucune réponse individuelle à afficher.")

                st.markdown("### Bilan provisoire par stagiaire")
                summary_rows = get_session_participant_summary(session["id"])
                if summary_rows:
                    st.dataframe(summary_rows, width="stretch", hide_index=True)
                else:
                    st.info("Aucun participant pour le moment.")

    with tab_settings:
        st.subheader("Paramètres d’accès")
        st.write("Gère les invitations individuelles et le calendrier dans « Mes stagiaires ».")


def render_cdpo_pilot(learner):
    import streamlit.components.v1 as components

    attempt_id = st.session_state.get("cdpo_pilot_attempt")
    source = None
    if not attempt_id:
        if not st.button("Tester le pré-assessment CDPO", type="primary", key="start_cdpo"):
            return False
        try:
            source = cdpo.prepared_source()
        except cdpo.PilotUnavailable as exc:
            st.info(str(exc))
            return True
        attempt_id = start_or_resume_learner_attempt(learner["id"], cdpo.TITLE)
        st.session_state.cdpo_pilot_attempt = attempt_id

    attempt = get_learner_attempt(attempt_id, learner["id"])
    if not attempt or attempt["quiz_title"] != cdpo.TITLE:
        st.session_state.pop("cdpo_pilot_attempt", None)
        st.rerun()
    if attempt["finished_at"]:
        st.success("Ton bilan est enregistré dans « Mes résultats et restitutions ».")
        if st.button("Revenir aux quiz préparés", key="cdpo_menu"):
            st.session_state.pop("cdpo_pilot_attempt", None)
            st.rerun()
        render_attempt_report(attempt, get_attempt_answers(attempt_id), show_learner=False)
        return True

    pinned = st.session_state.get("cdpo_attempt_questions")
    if not pinned or pinned[0] != attempt_id:
        try:
            items = cdpo.questions(started_at=attempt["started_at"], source=source)
        except cdpo.PilotUnavailable as exc:
            st.info(str(exc))
            return True
        st.session_state.cdpo_attempt_questions = (attempt_id, items)
    else:
        items = pinned[1]
    widget = components.declare_component("cdpo_pilot", path=str(cdpo.WIDGET))
    submission = widget(attempt_id=attempt_id, questions=cdpo.public_questions(items),
                        key=f"cdpo_pilot_{attempt_id}", default=None)
    if submission is not None:
        try:
            if not isinstance(submission, dict) or submission.get("attempt_id") != attempt_id:
                raise ValueError("Vérifie que la tentative ouverte est la bonne.")
            results = cdpo.grade(submission.get("answers"), items)
            submit_graded_attempt(attempt_id, learner["id"], cdpo.TITLE, results,
                                  recommendation_from_percentage)
        except ValueError as exc:
            st.error(str(exc))
        except Exception:
            st.error("Le bilan n’a pas pu être enregistré. Ta saisie reste disponible dans cet onglet.")
            st.button("Réessayer l’enregistrement", key="cdpo_retry")
        else:
            st.session_state.last_completed_attempt_id = attempt_id
            st.rerun()
    return True


@st.fragment(run_every="30s")
def check_open_access(login, revision, activities):
    # A full page run has already checked access. Only poll when the page is idle.
    if time.monotonic() - st.session_state.get("enrol_checked_at", 0) < 20:
        return
    fresh = enrolment.account(login, revision=revision)
    st.session_state.enrol_checked_at = time.monotonic()
    if not fresh or fresh["activities"] != activities:
        st.rerun(scope="app")


def _normalized_question_for_report(question):
    question_for_save = dict(question)
    if is_fill_blank_question(question):
        question_for_save["type"] = "fill_blank"
    elif is_self_assessment_question(question):
        question_for_save["type"] = "self_assessment"
    elif is_ordering_question(question):
        question_for_save["type"] = "ordering"
    return question_for_save


def learner_app(account=None) -> None:
    learner = st.session_state.learner
    learner_name = (
        learner.get("name")
        or learner.get("full_name")
        or learner.get("learner_name")
        or learner.get("prenom")
        or learner.get("first_name")
        or "Apprenant"
    )
    learner_identifier = (
        learner.get("email")
        or learner.get("identifier")
        or learner.get("login")
        or learner.get("id")
        or "-"
    )
    learner_group = (
        learner.get("group_name")
        or learner.get("group")
        or learner.get("session_code")
        or "-"
    )

    if st.session_state.get("learner_page_v21_4") not in [
        "Passer un quiz / s’entraîner",
        "Mes résultats et restitutions",
    ]:
        st.session_state["learner_page_v21_4"] = "Passer un quiz / s’entraîner"

    with st.sidebar:
        st.image("assets/qa_services_logo_v22_13.svg", use_container_width=True)
        st.markdown("## QA Services")
        st.caption("Clarté • Pratique • Excellence")
        st.divider()

        learner_page = st.radio(
            "Navigation",
            ["Passer un quiz / s’entraîner", "Mes résultats et restitutions"],
            key="learner_page_v21_4",
        )

        st.divider()
        if st.button("Déconnexion", key="qa_v22_13_nav_logout", width="stretch"):
            logout()

    if account and account.get("continuation_only"):
        # The short extension for an ongoing paper does not reopen any other results.
        written_ui.learner_exam(learner, account)
        return
    resume = bool(account) and quiz_progress.enabled()
    if (resume and learner_page == "Passer un quiz / s’entraîner"
            and resume_ui.run(learner["id"], account["activities"], evaluate_answer,
                              recommendation_from_percentage, render_attempt_report,
                              _normalized_question_for_report,
                              (render_test_question, has_interactive_card_activity, is_complete_decision))):
        return

    activity = st.session_state.get("attempt_activity")
    if (
        learner_page == "Passer un quiz / s’entraîner"
        and account
        and isinstance(activity, str) and activity.startswith("quiz:")
        and activity in account["activities"]
        and st.session_state.active_attempt_id
    ):
        active = st.session_state.active_quiz_for_test
        reader = domain_player.reader(active)
        if reader in ("atelier", "classic"):
            from utils.domain_attempt_ui import run_attempt
            run_attempt(active, st.session_state.active_attempt_id, learner, evaluate_answer,
                        recommendation_from_percentage, render_attempt_report)
            return
        if reader == "invalid":
            st.warning("Cette version de l’atelier ne peut pas être affichée. Préviens ton formateur.")
            return

    qa_top_left, qa_top_right = st.columns([0.72, 0.28])
    with qa_top_left:
        st.title("Espace apprenant")
        st.caption("Votre espace dédié pour apprendre, vous entraîner et progresser.")
    with qa_top_right:
        st.image("assets/qa_services_logo_v22_13.svg", width=210)

    qa_hero_left, qa_hero_right = st.columns([0.42, 0.58])
    with qa_hero_left:
        with st.container(border=True):
            st.markdown(f"## Bienvenue, {learner_name}")
            st.markdown(f"**Identifiant :** {learner_identifier}")
            st.markdown(f"**Groupe :** {learner_group}")
            st.success("Progresser avec méthode, viser l’excellence.")

    with qa_hero_right:
        with st.container(border=True):
            st.image("assets/qa_services_excellence_v22_13.svg", use_container_width=True)

    qa_method_1, qa_method_2, qa_method_3 = st.columns(3)
    with qa_method_1:
        st.metric("Clarté", "Comprendre")
    with qa_method_2:
        st.metric("Pratique", "S’entraîner")
    with qa_method_3:
        st.metric("Excellence", "Maîtriser")

    qa_status_left, qa_status_right = st.columns([0.74, 0.26])
    with qa_status_left:
        st.info(f"Connecté : {learner_name} | Identifiant : {learner_identifier} | Groupe : {learner_group}")
    with qa_status_right:
        if st.button("Se déconnecter", width="stretch", key="qa_v22_13_logout_top"):
            logout()


    if learner_page == "Passer un quiz / s’entraîner" and account and not account["activities"]:
        st.info(f"Les épreuves sont fermées. Tu peux consulter tes résultats jusqu’au {account['results_until']}.")
        learner_page = "Mes résultats et restitutions"

    if learner_page == "Passer un quiz / s’entraîner":
        st.subheader("Choisir et passer un quiz")
        st.caption(
            "Pour préserver la fluidité, l’application ne charge que le mode choisi. "
            "Le mode Quiz préparé est recommandé pour les examens et formations."
        )

        learner_modes = ["Quiz préparé", "Banque de questions", "Session dirigée", "Examen écrit"]
        if account:
            activities = account["activities"]
            available = {
                "Quiz préparé": "pre" in activities or any(k.startswith("quiz:") for k in activities),
                "Session dirigée": any(k.startswith("session:") for k in activities),
                "Banque de questions": "bank" in activities,
                "Examen écrit": any(k.startswith("written:") for k in activities),
            }
            learner_modes = [m for m in learner_modes if available[m]]
        else:
            learner_modes = ["Quiz préparé", "Examen écrit"]
        preferred = "Examen écrit" if st.query_params.get("epreuve") == "ecrit" else "Quiz préparé"
        default_mode_index = learner_modes.index(preferred) if preferred in learner_modes else 0
        if st.session_state.get("learner_training_mode_v23_perf") not in learner_modes:
            st.session_state.pop("learner_training_mode_v23_perf", None)
        learner_mode = st.radio(
            "Mode d’entraînement",
            learner_modes,
            index=default_mode_index,
            horizontal=True,
            key="learner_training_mode_v23_perf",
        )
        _learner_mode_started = time.perf_counter()

        drafts = set()
        if resume and learner_mode in ("Quiz préparé", "Banque de questions"):
            drafts = resume_ui.menu(learner["id"], account["activities"], learner_mode)
            if drafts is None or "bank" in drafts:
                return

        if learner_mode == "Examen écrit":
            written_ui.learner_exam(learner, account)
            return

        if learner_mode == "Session dirigée":
            st.markdown("### Session dirigée")
            st.caption("Utilise ce mode si le formateur pilote les questions en direct.")

            sessions = [r for r in list_training_sessions() if f"session:{r['id']}" in account["activities"]]
            selected_session = st.selectbox("Session de ta promotion", sessions, format_func=lambda r:r["title"])
            if st.button("Rejoindre la session", type="primary", width="stretch", disabled=not selected_session):
                session = get_training_session(selected_session["id"])
                if not session:
                    st.error("Session introuvable.")
                elif session["status"] == "closed":
                    st.warning("Cette session est clôturée.")
                else:
                    participant = join_training_session(session["id"], learner["id"])
                    st.session_state.active_directed_session_id = session["id"]
                    st.session_state.active_directed_participant_id = participant["id"]
                    st.success(f"Session rejointe : {session['title']}")

            active_session_id = st.session_state.get("active_directed_session_id")
            active_participant_id = st.session_state.get("active_directed_participant_id")

            if active_session_id and active_participant_id and f"session:{active_session_id}" in account["activities"]:
                st.caption(
                    "Session dirigée : l’actualisation automatique est désactivée "
                    "pour éviter de couper la saisie."
                )

                if st.button(
                    "Actualiser maintenant",
                    width="stretch",
                    key=f"manual_refresh_directed_session_{active_session_id}",
                ):
                    st.rerun()

                session = get_training_session(active_session_id)
                if not session:
                    st.error("Session active introuvable.")
                elif session["status"] == "closed":
                    st.warning("La session est clôturée.")
                elif session["status"] in ["waiting", "paused"]:
                    st.info("La session est en attente ou en pause. Attends que le formateur l'ouvre.")
                else:
                    questions = session.get("questions", [])
                    if not questions:
                        st.warning("Aucune question dans cette session.")
                    else:
                        current_index = max(
                            0,
                            min(
                                int(session.get("current_question_index") or 0),
                                len(questions) - 1,
                            ),
                        )
                        current_question_number = current_index + 1
                        current_question = questions[current_index]

                        existing_answer = get_session_answer(
                            session["id"],
                            active_participant_id,
                            current_question_number,
                        )

                        st.markdown("---")
                        st.markdown(f"## Session : {session['title']}")
                        st.caption(f"Question {current_question_number} / {len(questions)}")

                        if existing_answer:
                            st.success(
                                "Réponse enregistrée. Attends la correction ou la question suivante du formateur."
                            )
                            if session.get("show_correction"):
                                render_session_correction(existing_answer, current_question)
                            else:
                                st.info("Correction masquée pour le moment.")
                        else:
                            interactive_session = has_interactive_card_activity(current_question)
                            with (
                                st.container()
                                if interactive_session
                                else st.form(
                                    f"session_question_form_{session['id']}_{current_question_number}"
                                )
                            ):
                                user_answer = render_session_question(
                                    current_question,
                                    current_question_number,
                                    session["id"],
                                    active_participant_id,
                                )
                                if interactive_session:
                                    can_submit_session = is_complete_decision(
                                        current_question, user_answer
                                    )
                                    if not can_submit_session:
                                        st.caption(
                                            "Complète l'exercice et la justification demandée "
                                            "avant de valider."
                                        )
                                    submitted_session_answer = st.button(
                                        "Valider ma réponse",
                                        type="primary",
                                        disabled=not can_submit_session,
                                    )
                                else:
                                    submitted_session_answer = st.form_submit_button(
                                        "Valider ma réponse"
                                    )

                            if submitted_session_answer:
                                evaluation = evaluate_answer(current_question, user_answer)
                                save_session_answer(
                                    session_id=session["id"],
                                    participant_id=active_participant_id,
                                    learner_id=learner["id"],
                                    question_index=current_question_number,
                                    question=current_question,
                                    user_answer=user_answer,
                                    correct_answer=evaluation["correct_answer"],
                                    is_correct=evaluation["is_correct"],
                                    score=evaluation["score"],
                                    selected_feedback=evaluation.get("selected_feedback", ""),
                                    correct_feedback=evaluation.get("correct_feedback", ""),
                                )
                                st.success(
                                    "Réponse enregistrée. Attends que le formateur affiche "
                                    "la correction ou passe à la question suivante."
                                )
                                st.rerun()

        elif learner_mode == "Banque de questions":
            st.markdown("### Entraînement depuis la banque")

            stats = get_question_bank_stats()
            st.caption(f"Banque disponible : {stats['total']} question(s).")

            bank_training_scopes = ["Tous"] + list_bank_training_scopes()
            bank_question_set_types = ["Tous"] + list_bank_question_set_types()
            bank_domains = ["Tous"] + list_bank_domains()
            bank_subdomains = ["Tous"] + list_bank_subdomains()
            bank_difficulties = ["Tous"] + list_bank_difficulties()

            col_l1, col_l2, col_l3 = st.columns(3)
            with col_l1:
                learner_bank_mode = st.selectbox(
                    "Mode",
                    ["Aléatoire", "Adaptatif selon mes erreurs"],
                    key="learner_bank_mode",
                )
            with col_l2:
                learner_bank_count = st.number_input(
                    "Nombre de questions",
                    min_value=1,
                    max_value=100,
                    value=20,
                    step=1,
                    key="learner_bank_count",
                )
            with col_l3:
                learner_bank_training_scope = st.selectbox(
                    "Formation",
                    bank_training_scopes,
                    key="learner_bank_training_scope",
                )

            col_l4, col_l5, col_l6, col_l7 = st.columns(4)
            with col_l4:
                learner_bank_question_set_type = st.selectbox(
                    "Type d'entraînement",
                    bank_question_set_types,
                    key="learner_bank_question_set_type",
                )
            with col_l5:
                learner_bank_domain = st.selectbox(
                    "Domaine",
                    bank_domains,
                    key="learner_bank_domain",
                )
            with col_l6:
                learner_bank_subdomain = st.selectbox(
                    "Sous-domaine",
                    bank_subdomains,
                    key="learner_bank_subdomain",
                )
            with col_l7:
                learner_bank_difficulty = st.selectbox(
                    "Niveau",
                    bank_difficulties,
                    key="learner_bank_difficulty",
                )

            if st.button("Démarrer depuis la banque", type="primary", width="stretch"):
                training_scope_filter = (
                    "" if learner_bank_training_scope == "Tous"
                    else learner_bank_training_scope
                )
                question_set_type_filter = (
                    "" if learner_bank_question_set_type == "Tous"
                    else learner_bank_question_set_type
                )
                domain_filter = (
                    "" if learner_bank_domain == "Tous"
                    else learner_bank_domain
                )
                subdomain_filter = (
                    "" if learner_bank_subdomain == "Tous"
                    else learner_bank_subdomain
                )
                difficulty_filter = (
                    "" if learner_bank_difficulty == "Tous"
                    else learner_bank_difficulty
                )

                has_scope_filter = any(
                    [
                        training_scope_filter,
                        question_set_type_filter,
                        subdomain_filter,
                    ]
                )

                if learner_bank_mode == "Adaptatif selon mes erreurs" and not has_scope_filter:
                    selected_questions = select_adaptive_questions(
                        learner_email=learner["email"],
                        limit=int(learner_bank_count),
                        domain=domain_filter,
                        difficulty=difficulty_filter,
                    )
                    mode_key = "adaptive"
                    title = (
                        f"Entraînement adaptatif - {int(learner_bank_count)} questions"
                    )
                else:
                    if learner_bank_mode == "Adaptatif selon mes erreurs" and has_scope_filter:
                        st.info(
                            "Le mode adaptatif est limité aux filtres Domaine/Niveau. "
                            "Avec une formation, un type ou un sous-domaine choisi, "
                            "le tirage est aléatoire filtré."
                        )
                    selected_questions = select_random_questions_scoped(
                        limit=int(learner_bank_count),
                        training_scope=training_scope_filter,
                        question_set_type=question_set_type_filter,
                        domain=domain_filter,
                        subdomain=subdomain_filter,
                        difficulty=difficulty_filter,
                    )
                    mode_key = "random"
                    title = (
                        f"Entraînement depuis la banque - "
                        f"{int(learner_bank_count)} questions"
                    )

                if not selected_questions:
                    st.warning("Aucune question disponible dans la banque avec ces critères.")
                else:
                    active_quiz = build_quiz_from_bank(
                        selected_questions,
                        title=title,
                        mode=mode_key,
                        learner_email=learner["email"],
                    )
                    if resume:
                        resume_ui.start(learner["id"], "bank", None, active_quiz)
                        return
                    attempt_id = start_attempt(
                        learner_id=learner["id"],
                        quiz_id=None,
                        quiz_title=title,
                    )
                    st.session_state.attempt_activity = "bank"
                    st.session_state.active_attempt_id = attempt_id
                    st.session_state.active_quiz_for_test = active_quiz
                    st.session_state.last_completed_attempt_id = None
                    st.success(
                        "Quiz démarré depuis la banque. Réponds aux questions ci-dessous."
                    )

        else:
            st.markdown("### Quiz préparé")
            if resume:
                if ("pre" in account["activities"] and "pre" not in drafts and
                        st.button("Tester le pré-assessment CDPO", type="primary", key="start_cdpo")):
                    resume_ui.start_pre(learner["id"])
                    return
            elif (not account or "pre" in account["activities"]) and render_cdpo_pilot(learner):
                return
            st.caption(
                "Choisis un quiz déjà préparé par le formateur. "
                "Ce mode évite de charger la banque de questions et les sessions en direct."
            )

            if not account:
                return
            saved_quizzes = [r for r in list_saved_quizzes() if f"quiz:{r['id']}" in account["activities"]]
            if not saved_quizzes:
                if not drafts and not (resume and "pre" in account["activities"]):
                    st.warning("Aucun quiz disponible pour le moment.")
            else:
                labels = []
                for row in saved_quizzes:
                    module = f" | {row['module']}" if row.get("module") else ""
                    labels.append(
                        f"#{row['id']} | {row['title']}{module} | "
                        f"{row['question_count']} questions"
                    )

                selected_index = st.selectbox(
                    "Quiz disponible",
                    options=list(range(len(saved_quizzes))),
                    format_func=labels.__getitem__,
                    key="learner_quiz_select",
                )
                selected = saved_quizzes[selected_index]

                if f"quiz:{selected['id']}" in drafts:
                    st.caption("Ce quiz est déjà commencé. Utilise « Reprendre » ci-dessus.")
                elif st.button("Démarrer ce quiz", type="primary", width="stretch"):
                    loaded_quiz = load_quiz(selected["id"])
                    if loaded_quiz is None:
                        st.error("Quiz introuvable.")
                    elif (reader := domain_player.reader(loaded_quiz)) == "invalid":
                        st.warning("L’atelier est en cours de vérification. Préviens ton formateur.")
                    elif ("pre" in account["activities"] and cdpo.is_prepared_pilot(loaded_quiz)):
                        if resume:
                            resume_ui.start_pre(learner["id"])
                            return
                        st.session_state.cdpo_pilot_attempt = start_or_resume_learner_attempt(learner["id"], cdpo.TITLE)
                        st.rerun()
                    elif resume:
                        resume_ui.start(learner["id"], f"quiz:{selected['id']}", selected["id"], loaded_quiz)
                        return
                    else:
                        attempt_id = start_attempt(
                            learner_id=learner["id"],
                            quiz_id=selected["id"],
                            quiz_title=selected["title"],
                        )
                        st.session_state.attempt_activity = f"quiz:{selected['id']}"
                        st.session_state.active_attempt_id = attempt_id
                        st.session_state.active_quiz_for_test = loaded_quiz
                        st.session_state.last_completed_attempt_id = None
                        if reader in ("atelier", "classic"):
                            st.rerun()
                        st.success("Quiz démarré. Réponds aux questions ci-dessous.")

        active_quiz = st.session_state.active_quiz_for_test
        attempt_id = st.session_state.active_attempt_id

        if active_quiz and attempt_id and account and st.session_state.get("attempt_activity") in account["activities"]:
            st.markdown("---")
            st.markdown(f"## Quiz en cours : {active_quiz.get('quiz_title', 'Quiz')}")
            questions = active_quiz.get("questions", [])

            interactive_quiz = any(
                has_interactive_card_activity(question) for question in questions
            )
            with (st.container() if interactive_quiz else st.form("take_quiz_form")):
                answers = {}
                for i, question in enumerate(questions, start=1):
                    answers[i] = render_test_question(question, i, attempt_id=attempt_id)
                    st.markdown("---")

                if interactive_quiz:
                    pending_decisions = [
                        i for i, question in enumerate(questions, start=1)
                        if has_interactive_card_activity(question)
                        and not is_complete_decision(question, answers.get(i))
                    ]
                    if pending_decisions:
                        st.warning(
                            "Termine les exercices interactifs avant de valider : "
                            + ", ".join(f"Q{i}" for i in pending_decisions)
                            + "."
                        )
                    submitted = st.button(
                        "Valider mes réponses",
                        type="primary",
                        disabled=bool(pending_decisions),
                    )
                else:
                    submitted = st.form_submit_button("Valider mes réponses")

            if submitted:
                total_score = 0.0
                max_score = 0.0
                manual_count = 0

                for i, question in enumerate(questions, start=1):
                    user_answer = answers.get(i)
                    evaluation = evaluate_answer(question, user_answer)

                    is_correct = evaluation["is_correct"]
                    score = evaluation["score"]
                    scorable = evaluation.get("scorable", True)

                    if scorable is False:
                        pass
                    elif is_correct is None:
                        manual_count += 1
                    else:
                        max_score += 1.0
                        total_score += score

                    question_for_save = _normalized_question_for_report(question)

                    save_attempt_result(
                        attempt_id=attempt_id,
                        question_index=i,
                        question=question_for_save,
                        user_answer=user_answer,
                        correct_answer=evaluation["correct_answer"],
                        is_correct=is_correct,
                        score=score,
                        selected_feedback=evaluation.get("selected_feedback", ""),
                        correct_feedback=evaluation.get("correct_feedback", ""),
                    )

                percentage = (
                    round((total_score / max_score) * 100, 1)
                    if max_score
                    else 0.0
                )
                recommended_level = recommendation_from_percentage(percentage)
                finish_attempt(
                    attempt_id=attempt_id,
                    score=total_score,
                    max_score=max_score,
                    percentage=percentage,
                    recommended_level=recommended_level,
                    manual_count=manual_count,
                )

                st.session_state.last_completed_attempt_id = attempt_id
                st.session_state.active_attempt_id = None
                st.session_state.active_quiz_for_test = None

                st.success("Quiz terminé. Voici ta restitution.")
                current_attempt = get_learner_attempt(attempt_id, learner["id"])
                details = get_attempt_answers(attempt_id)
                render_attempt_report(
                    current_attempt,
                    details,
                    show_learner=False,
                )

        print(
            f"[PERF][LEARNER_MODE] mode={learner_mode} "
            f"total={time.perf_counter() - _learner_mode_started:.3f}s",
            flush=True,
        )

    if learner_page == "Mes résultats et restitutions":
        st.subheader("Mes résultats et restitutions")

        learner_email = learner.get("email", "")
        attempts = get_attempts_for_learner_email(learner_email, limit=100, completed_only=True)
        papers = written_ui.results_access(learner, account)
        paper_by_id = {p["id"]: p for p in papers}
        written_rows = []
        for paper in papers:
            summary, rows = written_ui.progress(paper)
            summary["recommended_level"] = recommendation_from_percentage(summary["percentage"])
            attempts.append(summary)
            written_rows.extend(rows)
        if papers:
            attempts.sort(key=lambda a: str(a["created_at"]), reverse=True)

        st.info(
            f"Profil affiché : {learner_email or '-'} — "
            f"{len(attempts)} tentative(s) trouvée(s)."
        )

        if not attempts:
            st.warning("Aucun résultat enregistré pour ce profil.")
        else:
            result_view = st.radio(
                "Affichage",
                ["Vue globale", "Vue par tentative"],
                horizontal=True,
                key="learner_results_view_v24",
            )

            if result_view == "Vue globale":
                _global_started = time.perf_counter()
                progress_rows = get_progress_answers_for_learner_email(
                    learner_email,
                    limit=5000,
                )
                render_global_progress(attempts, [*progress_rows, *written_rows])
                print(
                    f"[PERF][LEARNER_GLOBAL_RESULTS] "
                    f"total={time.perf_counter() - _global_started:.3f}s",
                    flush=True,
                )
            else:
                labels = [
                    f"{attempt.get('created_at', '')} | {attempt.get('quiz_title', '')} | "
                    f"{attempt.get('percentage', 0)}% | niveau conseillé : "
                    f"{attempt.get('recommended_level') or '-'}"
                    for attempt in attempts
                ]

                selected_attempt_index = st.selectbox(
                    "Choisir une tentative à afficher",
                    options=list(range(len(attempts))),
                    format_func=labels.__getitem__,
                    key="learner_result_attempt_select_v21_3",
                )

                selected_attempt = attempts[selected_attempt_index]
                if selected_attempt["id"] in paper_by_id:
                    written_ui.report(paper_by_id[selected_attempt["id"]])
                    return
                details = get_attempt_answers(selected_attempt["id"])

                st.success(
                    f"Tentative sélectionnée : {selected_attempt.get('quiz_title', '')} — "
                    f"{len(details)} réponse(s) détaillée(s)."
                )

                try:
                    render_attempt_report(
                        selected_attempt,
                        details,
                        show_learner=False,
                    )
                except Exception as exc:
                    st.error(f"Erreur pendant l'affichage de la restitution : {exc}")
                    with st.expander("Diagnostic résultat", expanded=True):
                        st.write("Tentative :", selected_attempt)
                        st.write("Nombre de réponses détaillées :", len(details))
                        st.write(
                            "Exemple de réponse :",
                            details[0] if details else "Aucune réponse",
                        )


if st.session_state.role is None:
    login_screen()
    st.stop()

if st.session_state.role == "trainer":
    if not st.session_state.get("trainer_proof") or not hmac.compare_digest(st.session_state.trainer_proof, trainer_key()):
        logout()
    _perf_started = time.perf_counter()
    with learner_records(trainer=True):
        trainer_app()
    print(f"[PERF][APP_RENDER] role=trainer total={time.perf_counter() - _perf_started:.3f}s", flush=True)
elif st.session_state.role == "learner":
    _perf_started = time.perf_counter()
    identity = st.session_state.get("learner") or {}
    account = None
    if st.session_state.get("enrol_revision"):
        account = enrolment.account(identity.get("email",""), revision=st.session_state.enrol_revision)
        if not account:
            logout()
    elif not (PILOT_CODE and st.session_state.get("pilot_authenticated") and identity.get("email") == enrolment.PILOT):
        logout()
    if account:
        st.session_state.enrol_checked_at = time.monotonic()
        check_open_access(account["login"], account["revision"], account["activities"])
        with learner_records():
            learner_app(account)
    else:
        learner_app()
    print(f"[PERF][APP_RENDER] role=learner total={time.perf_counter() - _perf_started:.3f}s", flush=True)
else:
    logout()
