"""V24.1 - optional, read-only report. Imported only on explicit navigation."""
import hashlib
import json
import logging
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from utils import db_runtime, enrolment, progress_quiz, progress_written
from utils.progress_model import build_payload


_COMPONENT = components.declare_component(
    "cdpo_progression_v241", path=str(Path(__file__).with_name("progress_widget"))
)
_CODE_PREFIX = "written_staff_"
_LOG = logging.getLogger(__name__)


def _dashboard_shell():
    # Scope the contrast override to this page. The shared sidebar sets white
    # labels even inside light expanders, alerts and form surfaces.
    st.html("""
        <style>
        .stApp .block-container {padding-top:4.7rem !important}
        .stApp .block-container [data-testid="stCaptionContainer"] p {
            color:#425e67 !important; opacity:1 !important;
        }
        .stApp .block-container [data-baseweb="tag"] {
            background:#e2f5ee !important; color:#064936 !important;
            border:1px solid #8cc6b3 !important; border-radius:8px;
        }
        .stApp .block-container [data-baseweb="tag"] * {color:#064936 !important}
        section[data-testid="stSidebar"] [data-testid="stImage"] img {
            background:white; border-radius:12px; padding:6px;
        }
        section[data-testid="stSidebar"] [data-testid="stAlert"] [data-testid="stMarkdownContainer"] p,
        section[data-testid="stSidebar"] [data-testid="stExpander"] details :is(
            [data-testid="stMarkdownContainer"] p, [data-testid="stCaptionContainer"],
            [data-testid="stText"], [data-testid="stText"] *, [data-testid="stWidgetLabel"] *,
            label, label *, button, button *, pre
        ) {color:#093e32 !important}
        section[data-testid="stSidebar"] [data-testid="stExpander"] details {
            background:#f6fcf9 !important;
        }
        section[data-testid="stSidebar"] [data-testid="stExpander"] details button:hover {
            background:#e2f5ee !important;
        }
        section[data-testid="stSidebar"] [data-testid="stExpander"] details [data-testid="stForm"] {
            border-radius:12px !important; padding:10px !important;
        }
        .stApp .block-container button[data-variant="pills"] {
            border-radius:10px !important; height:auto !important;
            min-height:36px; max-width:100%; text-align:left;
            white-space:normal; overflow-wrap:anywhere; padding:6px 12px;
        }
        .stApp .block-container button[data-variant="pills"][aria-pressed="true"] {
            border:1px solid #16725e !important; background:#e4f6ef !important;
            color:#074e3b !important;
        }
        .stApp .block-container button[data-variant="pills"][aria-pressed="true"]::before {
            content:"✓"; color:#076752; margin-right:5px; font-weight:700;
        }
        .stApp .block-container button[data-variant="pills"]:focus-visible {
            outline:3px solid #c17414; outline-offset:2px;
        }
        .stApp .block-container [data-testid="stCaptionContainer"] * {color:#465f69 !important}
        </style>
    """)


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:20]


def _staff_codes():
    # Server-only session, also used by "Copies à corriger". Never read URL arguments.
    return {k[len(_CODE_PREFIX):]: v for k, v in st.session_state.items()
            if isinstance(k, str) and k.startswith(_CODE_PREFIX) and isinstance(v, str) and v}


def _default_exclusions(members):
    configured = db_runtime.get_setting("QA_PROGRESS_TEST_LOGINS", "") or ""
    excluded = {item.strip().casefold() for item in configured.split(",") if item.strip()}
    return [i for i, member in enumerate(members) if member["login"].casefold() in excluded]


def _roster():
    from utils import nav_scope
    groups = nav_scope.selected_groups() if nav_scope.active() else [row["name"] for row in enrolment.cohorts()]
    if not groups:
        st.info("Aucune promotion enregistrée. Crée une promotion dans « Mes stagiaires ».")
        return None
    with st.sidebar:
        group = groups[0] if nav_scope.active() and len(groups)==1 else st.selectbox("Promotion", groups, key="progress_v241_cohort")
        members = enrolment.accounts(group)
        if not members:
            st.info("Aucun compte dans cette promotion.")
            return None
        identity = _key(group, [a["login"] for a in members])
        masked = st.checkbox("Masquer les noms dans le bilan", key="progress_v241_mask_" + identity)
        filter_key = "progress_v241_exclude_" + identity
        if not masked:
            exclude = st.multiselect(
                "Comptes à exclure du bilan",
                options=list(range(len(members))),
                format_func=lambda i: str(i + 1) + " · " + members[i]["name"],
                default=_default_exclusions(members),
                key=filter_key,
                help="Exclus ici les comptes de test. L’exclusion ne supprime aucune donnée.",
            )
            st.session_state["progress_kept_" + identity] = list(exclude)
        else:
            exclude = st.session_state.get("progress_kept_" + identity, _default_exclusions(members))
            if filter_key not in st.session_state:
                st.session_state[filter_key] = list(exclude)
            else:
                st.session_state[filter_key] = list(st.session_state[filter_key])
            st.caption("Noms masqués. Le périmètre reste inchangé.")
        selected = [
            {"name": ("Stagiaire " + str(i + 1)) if masked else member["name"],
             "login": member["login"]}
            for i, member in enumerate(members) if i not in exclude
        ]
        st.caption(f"{len(selected)} compte(s) inclus sur {len(members)}.")
        if not selected:
            st.info("Réintègre au moins un compte pour afficher le bilan.")
            return None
    return group, selected


def _unlocks(cohort, *, access=None):
    codes = _staff_codes()
    # Same server-side grant across results, correction, dashboard and booklets.
    if cohort is None and access is not None:
        read_access = access
    elif cohort is None:
        from utils.written_history import trainer_choices as read_access
    else:
        def read_access(values):
            return progress_written.trainer_choices(cohort, values)
    choices = read_access(codes)
    locked = [c for c in choices if not c["unlocked"]]
    allowed = {c["slug"]: codes[c["slug"]] for c in choices if c["unlocked"]}
    if choices:
        from inspect import signature
        options_ui = {"key": "progress_lock_panel_"+_key(cohort)} if "key" in signature(st.expander).parameters else {}
        if cohort is None:
            if options_ui:
                options_ui["key"] += _key(list(allowed))
            host = st
            title = (f"Déverrouiller les résultats protégés · {len(locked)} " +
                     ("épreuve non incluse (écrit verrouillé)" if len(locked) == 1 else "épreuves non incluses (écrits verrouillés)")
                     if locked else "Accès aux évaluations protégées · toutes incluses")
        else:
            host = st.sidebar
            title = f"Écrits : {len(allowed)} sur {len(choices)} ouverts"
        with host.expander(title, expanded=False, **options_ui):
            st.caption("Utilise le code formateur de chaque épreuve. L’accès est partagé entre les résultats, "
                       "les corrections, le tableau de bord et les livrets jusqu’à déconnexion ou verrouillage.")
            for choice in choices:
                slug = choice["slug"]
                suffix = _key(cohort, slug)
                st.text(choice["title"])
                if choice["unlocked"]:
                    if st.button("Verrouiller", key="progress_lock_" + suffix):
                        st.session_state.pop(_CODE_PREFIX + slug, None)
                        st.rerun()
                else:
                    with st.form("progress_access_" + suffix, clear_on_submit=True):
                        entered = st.text_input("Code formateur de l’épreuve", type="password",
                                                key="progress_key_" + suffix)
                        submitted = st.form_submit_button("Déverrouiller")
                    if submitted:
                        if entered.strip() and any(
                            r["slug"] == slug and r["unlocked"]
                            for r in read_access({slug: entered})
                        ):
                            st.session_state[_CODE_PREFIX + slug] = entered
                            st.rerun()
                        st.error("Accès refusé pour cette épreuve.")
    return allowed, bool(locked)


def _display(payload, *, owner):
    from utils import evaluation_scope
    payload = evaluation_scope.select(payload, owner=owner, page="dashboard")
    if payload is None:
        return
    if not payload["people"]:
        st.info("Aucun compte sélectionné.")
        return
    # Change the instance when scope, authorisations or data change. This prevents
    # stale charts after a relock, even on a browser shared by two trainees.
    key = "cdpo_progress_" + _key(payload)
    _COMPONENT(payload=payload, key=key, default=None)


def _warn(source, exc):
    # No login, code, exam metadata, query or SQL error in the browser or logs.
    _LOG.warning("CDPO V24.1 unavailable: %s (%s)", source, type(exc).__name__)
    st.warning(f"{source} : données indisponibles. Aucun zéro n’a été ajouté. "
               "Actualise la page ou utilise la restitution habituelle.")


def trainer():
    if db_runtime._record_schema.get() != "formation_bilans" or not st.session_state.get("trainer_proof"):
        raise PermissionError("Accès formateur requis.")
    _dashboard_shell()
    try:
        roster = _roster()
        if not roster:
            return
        group, selected = roster
        logins = [a["login"] for a in selected]
    except Exception as exc:
        _warn("Promotions", exc)
        return
    try:
        quizzes = progress_quiz.quiz_records(group, logins=logins)
    except Exception as exc:
        _warn("Quiz et ateliers", exc)
        quizzes = []
    try:
        codes, locked = _unlocks(group)
        papers = progress_written.trainer_records(group, codes, logins=logins) if codes else []
    except Exception as exc:
        _warn("Examens écrits", exc)
        papers, locked = [], True
    st.button("Actualiser", key="reload_dashboard_trainer")
    _display(build_payload(group, selected, quizzes, papers, trainer=True, locked=locked, counts=True), owner="trainer")


def learner(account, identity):
    # Account is revalidated by app.py. SQL revalidates the invitation, revision,
    # membership and results window inside each SELECT. No cohort list is read.
    if (db_runtime._record_schema.get() != "formation_stagiaires" or not account
            or account.get("continuation_only") or not identity.get("id")
            or identity.get("email") != account.get("login")
            or enrolment.today().isoformat() < account["starts"]
            or enrolment.today().isoformat() > account["results_until"]):
        st.info("Le bilan n’est pas accessible pour cette session.")
        return
    _dashboard_shell()
    try:
        quizzes = progress_quiz.learner_quiz_records(account, identity["id"])
    except Exception as exc:
        _warn("Quiz et ateliers", exc)
        quizzes = []
    try:
        papers = progress_written.learner_records(account)
    except Exception as exc:
        _warn("Examens écrits", exc)
        papers = []
    st.button("Actualiser", key="reload_dashboard_learner")
    _display(build_payload(account["cohort"], [account], quizzes, papers, trainer=False, counts=True), owner=account["login"])
