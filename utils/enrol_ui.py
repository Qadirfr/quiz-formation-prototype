from datetime import date, timedelta
import json
import streamlit as st
from utils import enrolment as db, written_exam
from utils.written_labels import trainer_labels
from utils.database import list_saved_quizzes
from utils.session_db import list_training_sessions
from urllib.parse import urlsplit
from utils.db_runtime import get_setting


def activity_labels():
    labels = {"pre": "Pré-assessment CDPO interactif", "bank": "Entraînement libre dans la banque"}
    if (get_setting("QA_INDEX_V2416", "1") or "").strip() == "1":
        from utils import index_store
        for scope in index_store.scopes():
            labels["index:" + scope] = "Index pédagogique · " + scope
    for kind, prefix, rows in (
        ("quiz", "Quiz", list_saved_quizzes()),
        ("session", "Session dirigée", list_training_sessions()),
    ):
        for row in rows:
            labels[f"{kind}:{row['id']}"] = f"{prefix} · {row['title']} (n° {row['id']})"
    for slug, title in trainer_labels(written_exam.catalog()).items():
        labels["written:" + slug] = "Écrit · " + title
    from utils import nav_scope
    return nav_scope.scope_labels(labels)


def _settings(group):
    name = group["name"] if group else ""
    today = db.today()
    key = f"promotion_{name}_{group['revision'] if group else 'nouvelle'}"
    labels = activity_labels()
    selected = json.loads(group["activities"]) if group else ["pre"]
    for item in selected:
        labels.setdefault(item, item)
    if any(k.startswith("written:cdpo-red-") for k in labels):
        st.caption("Écrits chronométrés : le dernier jour fixe la limite pour commencer. "
                   "Une copie démarrée conserve ses 3 h, même après minuit. "
                   "Retirer une activité ou désactiver le compte interrompt l’accès.")
    with st.form(key):
        if not group:
            name = st.text_input("Nom de la promotion", max_chars=120)
        start = st.date_input(
            "Ouverture des épreuves", date.fromisoformat(group["starts"]) if group else today
        )
        end = st.date_input(
            "Dernier jour des épreuves",
            date.fromisoformat(group["exams_until"]) if group else today + timedelta(days=4),
        )
        until = st.date_input(
            "Dernier jour de consultation des résultats",
            date.fromisoformat(group["results_until"]) if group else end + timedelta(days=30),
        )
        enabled = st.multiselect(
            "Activités ouvertes à la promotion", list(labels), default=selected, format_func=labels.get
        )
        save = st.form_submit_button("Enregistrer la promotion")
    if save:
        try:
            db.cohort_settings(name, start, end, until, enabled, group["revision"] if group else None)
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.session_state["roster_notice"] = "Promotion enregistrée."
            st.rerun()


def trainer():
    st.header("Mes stagiaires")
    if notice := st.session_state.pop("roster_notice", None):
        st.success(notice)
    from utils import nav_scope
    groups = {g["name"]: g for g in db.cohorts()}
    if nav_scope.active():
        team=set(nav_scope.selection())
        groups={n:g for n,g in groups.items() if n in team}
        if not groups:
            st.caption("Choisis des activités de la formation active pour y rattacher la nouvelle promotion.")
    if (get_setting("QA_COHORT_V244", "1") or "").strip() == "1":
        from utils import cohort_tools

        group = cohort_tools.editor(groups, activity_labels)
        if not group:
            return
        name = group["name"]
    else:
        name = st.selectbox(
            "Promotion", list(groups) + [None], format_func=lambda x: x or "Créer une promotion"
        )
        group = groups.get(name)
        if not group:
            _settings(None)
            return
        with st.expander("Calendrier et activités ouvertes"):
            _settings(group)
    st.caption(
        "Le stagiaire se connecte avec son identifiant et son code personnel. Tu lui transmets son invitation."
    )
    with st.form("invite_" + name, clear_on_submit=True):
        person = st.text_input("Nom du stagiaire", max_chars=160)
        login = st.text_input("Email ou identifiant du stagiaire", max_chars=320)
        invite = st.form_submit_button("Créer l’invitation")
    access = None
    if invite:
        try:
            access = db.invite(person, login, name)
        except ValueError as exc:
            st.error(str(exc))
    rows = db.accounts(name)
    if rows:
        by_login = {r["login"]: r for r in rows}
        selected = st.selectbox(
            "Gérer un accès",
            list(by_login),
            format_func=lambda k: f"{by_login[k]['name']} · {k} · "
            + ("actif" if by_login[k]["active"] else "désactivé"),
        )
        row = by_login[selected]
        left, right = st.columns(2)
        disable = left.button("Désactiver l’accès", disabled=not row["active"])
        renew = right.button("Renouveler le code" if row["active"] else "Réactiver avec un nouveau code")
        if disable or renew:
            try:
                access = db.change_access(selected, row["revision"], "disable" if disable else "renew")
                login = selected
            except ValueError as exc:
                st.error(str(exc))
            else:
                if disable:
                    st.session_state["roster_notice"] = "Accès désactivé."
                    st.rerun()
    if access:
        st.success("Invitation prête. Copie ces éléments avant de quitter cet écran.")
        location = urlsplit(st.context.url)
        portal = get_setting("QUIZ_PUBLIC_URL") or f"{location.scheme}://{location.netloc}/"
        st.code(
            f"Quiz Formation — {name}\n{portal}\nIdentifiant : {login.strip().lower()}\nCode personnel : {access}",
            language=None,
        )
