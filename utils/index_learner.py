"""Read-only, assigned training indexes. Notes never enter the shared database."""
from __future__ import annotations
import secrets
import streamlit as st
from utils import db_runtime as db, index_html, index_store, quiz_progress, training_memo
from utils.index_views import _browser, _display

_CLOSED = "L’index est indisponible pendant une activité en cours. Termine ou remets ton épreuve, puis reviens ici."
_DENIED = "L’index de cette formation n’est pas ouvert pour ton compte."


def _directed(learner_id, activities):
    from utils import session_db
    assigned = {int(x[8:]) for x in activities if x.startswith("session:")}
    if not assigned:
        return False
    mark = "%s" if session_db._pg() else "?"
    joined = session_db._fetchall("SELECT session_id FROM session_participants WHERE learner_id = " + mark, (learner_id,))
    for row in joined:
        if row["session_id"] in assigned:
            session = session_db.get_training_session(row["session_id"])
            if session and session.get("status") not in ("waiting", "closed"):
                return True
    return False


def permitted(account, scope, *, practice=False):
    s = st.session_state
    profile = s.get("learner") or {}
    if (not account or account.get("continuation_only") or not profile.get("id")
            or db._record_schema.get() != "formation_stagiaires" or s.get("role") != "learner"
            or not s.get("enrol_revision") or account.get("revision") != s.get("enrol_revision")
            or profile.get("email") != account.get("login") or profile.get("group_name") != account.get("cohort")
            or scope not in account.get("index_scopes", [])):
        raise PermissionError(_DENIED)
    if any(s.get(k) for k in ("_learner_progress", "active_attempt_id", "cdpo_pilot_attempt")):
        raise PermissionError(_CLOSED)
    if practice and not training_memo._training(s):
        raise PermissionError(_DENIED)
    try:
        activities = account["activities"]
        if quiz_progress.enabled() and quiz_progress.list_open(profile["id"], activities):
            raise PermissionError(_CLOSED)
        if any(a.startswith("written:") for a in activities):
            from utils import written_exam, written_timing
            with written_exam._db() as run:
                if written_timing.active_slugs(run, account["login"]):
                    raise PermissionError(_CLOSED)
        if _directed(profile["id"], activities):
            raise PermissionError(_CLOSED)
    except PermissionError:
        raise
    except Exception:
        raise PermissionError("Impossible de vérifier les activités en cours. Réessaie dans un instant.") from None


def notes_for(scope):
    s = st.session_state
    key = (s.learner["id"], s.enrol_revision, scope)
    return s.setdefault("_qa_notes_by_course", {}).setdefault(key, {})


def _personal(topic, notes, key):
    uid = topic["uid"]
    n = notes.get(uid, {})
    with st.form(key+"note_"+uid):
        st.markdown("**Mes annotations personnelles**")
        st.caption("Enregistre avant de changer de thème. Les annotations restent dans ta session et ta copie téléchargée.")
        left, right = st.columns(2)
        day = left.text_input("Jour de formation", n.get("day", ""), max_chars=32, key=key+"day_"+uid)
        pages = right.text_input("Pages du support", n.get("pages", ""), max_chars=100, key=key+"pages_"+uid)
        note = st.text_area("Ma note", n.get("note", ""), max_chars=2000, height=95, key=key+"memo_"+uid)
        if st.form_submit_button("Enregistrer mes annotations"):
            data = dict(day=day.strip(), pages=pages.strip(), note=note.strip())
            if any(data.values()):
                notes[uid] = data
            else:
                notes.pop(uid, None)
            st.success("Annotations enregistrées pour cette session. Télécharge ta copie pour les conserver.")


def render(account):
    st.session_state.pop("_qa_index_visible", None)
    st.header("Index pédagogique")
    scopes = [c for c in index_store.visible_scopes() if c in account.get("index_scopes", [])]
    if not scopes:
        st.info("Aucun index ouvert pour ta promotion. Ton formateur peut activer l’accès dans « Mes stagiaires ».")
        return
    scope = scopes[0] if len(scopes)==1 else st.selectbox("Formation de l’index", scopes, key="qa_learner_scope", format_func=index_store.course_label)
    st.button("Actualiser l’index", key="qa_index_refresh")
    try:
        release = index_store.for_learner(scope, account)
        topics = release["topics"]
        if not topics:
            st.info("Ton formateur n’a pas encore publié de thème pour cette formation.")
            return
        st.session_state["_qa_index_visible"] = scope
        version = release["version"]
        st.caption(f"{index_store.course_label(scope)} · Version publiée {version} · {len(topics)} thème{'s' if len(topics)>1 else ''}")
        # Use a session-local namespace, not a login or a database id in the UI.
        owner = (st.session_state.learner["id"], account["revision"])
        nonce = st.session_state.setdefault("_qa_index_widget_keys", {}).setdefault(owner, secrets.token_hex(8))
        key = f"qa_view_{scope}_{nonce}_"
        notes = notes_for(scope)
        item = _browser(topics, key, scope=scope, version=version)
        if item:
            _display(item)
            _personal(item, notes, key)
        st.download_button("Télécharger mon index complet (HTML)", index_html.build(scope, topics, version, notes),
                           file_name=f"Index_{scope}_V{version}_personnel.html", mime="text/html",
                           key=key+"download", on_click="ignore", type="primary")
        st.caption("Ouvre ce fichier dans ton navigateur pour le consulter ou le compléter hors ligne. "
                   "Avant de le fermer, exporte tes nouvelles annotations depuis le fichier.")
    except PermissionError as exc:
        st.info(str(exc))
    except (RuntimeError, ValueError, OSError):
        st.warning("L’index est temporairement indisponible. Préviens ton formateur.")
