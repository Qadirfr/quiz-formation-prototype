"""Private learner navigation. A separate invitation is required for each course.

A grant is kept only in the authenticated Streamlit session. It carries no code,
exam key, answer, learner record or token usable in a different session.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import NamedTuple

import streamlit as st
from utils import db_runtime as db, enrolment, learner_db, nav_scope, quiz_progress, written_exam

_REGISTRY = "_nav_verified_invitations"
_RESULT_TYPES = "_qa_result_types_by_course"
_SCOPES = (nav_scope.CDPO, nav_scope.ISO)
_DENIED = "Accès indisponible. Vérifie ton autre invitation et sa période de validité."
_BUSY = ("Une activité est en cours. Termine-la avant de changer de formation. "
         "Si elle est ouverte sur l’autre compte, reconnecte-toi avec cette invitation.")
_CHECK = "Impossible de vérifier les accès. Reste sur cette formation et réessaie dans un instant."


class _Grant(NamedTuple):
    login: str
    revision: int
    learner_id: int
    binding: str


class _Refusal(Exception):
    """Only locally authored messages may reach the UI."""


def _valid(account):
    if (not account or account.get("continuation_only")
            or type(account.get("revision")) is not int
            or account["revision"] <= 0 or not account.get("cohort")
            or not account.get("paper_key") or not account.get("login")
            or account["login"] == enrolment.PILOT):
        return False
    start, end = account.get("starts"), account.get("results_until")
    return isinstance(start, str) and isinstance(end, str) and start <= enrolment.today().isoformat() <= end


def _session_matches(account):
    s = st.session_state
    identity = s.get("learner") or {}
    return (nav_scope.enabled() and db._record_schema.get() == "formation_stagiaires"
            and s.get("role") == "learner" and not s.get("trainer_proof")
            and not s.get("pilot_authenticated") and _valid(account)
            and identity.get("email") == account["login"]
            and identity.get("group_name") == account["cohort"]
            and type(identity.get("id")) is int and identity["id"] > 0
            and type(s.get("enrol_revision")) is int
            and s.get("enrol_revision") == account["revision"])


def _grant(account, uid):
    # A recreated invitation can have the same login and revision. Bind the
    # grant to the server's invitation secret without retaining that secret.
    data = json.dumps(["nav-v1", account["login"], account["cohort"],
                       account["revision"], uid], ensure_ascii=False).encode()
    stamp = hmac.new(account["paper_key"].encode(), data, hashlib.sha256).hexdigest()
    return _Grant(account["login"], account["revision"], uid, stamp)


def _scope(account):
    # Use assignment metadata only. Neither display names nor registration
    # labels establish a course. Rights still come from enrolment.account.
    from utils import database
    # Include expired activity assignments when classifying, never when
    # granting access. Do not query or expose other groups to the learner.
    with written_exam._db() as run:
        row = run("SELECT activities FROM enrol_cohorts WHERE name=?",
                  (account["cohort"],)).fetchone()
    if not row:
        return None
    activities = json.loads(row["activities"])
    if not isinstance(activities, list):
        return None
    assigned = set(activities)
    if not account["activities"] <= assigned or any(
            "index:" + code not in assigned for code in account.get("index_scopes", ())):
        return None
    modules = {}
    ids = tuple(int(k[5:]) for k in assigned if k.startswith("quiz:"))
    if ids:
        markers = ",".join(["%s" if database._pg() else "?"] * len(ids))
        rows = database._fetchall(
            f"SELECT id, module FROM saved_quizzes WHERE id IN ({markers})", ids)
        modules = {"quiz:" + str(item["id"]): (item["module"] or "").strip().upper()
                   for item in rows}
    code = nav_scope.classify(assigned, modules)
    return code if code in nav_scope.available() else None


def register(account):
    """Called after the main app has authenticated and refreshed the account."""
    if not _session_matches(account):
        return None
    try:
        scope = _scope(account)
    except Exception:
        return None
    if not scope:
        return None
    s = st.session_state
    grant = _grant(account, s["learner"]["id"])
    active, grants = s.get(_REGISTRY, (None, {}))
    if active != scope or grants.get(scope) != grant:
        # A fresh sign-in must not inherit another sign-in's cached grants.
        s.pop(_RESULT_TYPES, None)
        s[_REGISTRY] = (scope, {scope: grant})
    return scope


def _filter_owner():
    """Only the currently verified learner may supply a filter preference."""
    s = st.session_state
    code, grants = s.get(_REGISTRY, (None, {}))
    grant = grants.get(code)
    if (s.get("role") != "learner" or code not in _SCOPES or code != s.get("_nav_scope")
            or grant is None or s.get("enrol_revision") != grant.revision
            or (s.get("learner") or {}).get("id") != grant.learner_id):
        return None
    return (grant.learner_id, grant.revision, code)


def _remember_types(owner, widget, options):
    # Store only labels from this view, never attempts or raw widget state.
    s = st.session_state
    if widget not in s or owner != _filter_owner():
        return
    chosen = tuple(item for item in options if item in s[widget])
    prefs = dict(s.get(_RESULT_TYPES, {}))
    if chosen == options:
        prefs.pop(owner, None)  # all, including future types
    else:
        prefs[owner] = chosen  # an intentionally empty selection is valid
    s[_RESULT_TYPES] = prefs


def assessment_types(options):
    """Keep the original multiselect and isolate its state across course switches."""
    title = "Types d’évaluation inclus dans la vue globale"
    owner = _filter_owner()
    if owner is None:
        return st.multiselect(title, options=options, default=options,
                              key="learner_global_assessment_types")
    allowed = tuple(options)
    saved = st.session_state.get(_RESULT_TYPES, {}).get(owner)
    initial = options if saved is None else [x for x in allowed if x in saved]
    # Streamlit reuses widget values on a rerun. A course or option change must
    # create a fresh widget, seeded from this learner's explicit choices only.
    suffix = hashlib.sha256(json.dumps([owner, allowed]).encode()).hexdigest()[:24]
    widget = "learner_global_assessment_types_" + suffix
    return st.multiselect(title, options=options, default=initial, key=widget,
                          on_change=_remember_types, args=(owner, widget, allowed))


def _profile(login):
    # No UPSERT on a switch. Never transfer an existing learner into another
    # group merely because its login happens to match.
    mark = "%s" if db.get_database_mode() == "postgres" else "?"
    rows = learner_db._fetchall(
        "SELECT id,name,email,group_name,created_at FROM learners WHERE email=" + mark,
        (login,))
    return rows[0] if rows else None


def _fresh(scope, grant):
    account = enrolment.account(grant.login, revision=grant.revision)
    if (not _valid(account) or _grant(account, grant.learner_id) != grant
            or _scope(account) != scope):
        raise _Refusal(_DENIED)
    person = _profile(grant.login)
    if not person or person["id"] != grant.learner_id or person["group_name"] != account["cohort"]:
        raise _Refusal(_DENIED)
    return account, person


def available(account):
    """The selector only names courses already authenticated in this session."""
    if not _session_matches(account):
        return []
    s = st.session_state
    current, grants = s.get(_REGISTRY, (None, {}))
    if current not in _SCOPES or grants.get(current) != _grant(account, s["learner"]["id"]):
        return []
    valid = [current]
    for scope, grant in list(grants.items()):
        if scope == current:
            continue
        try:
            _fresh(scope, grant)
        except _Refusal:
            del grants[scope]
        except Exception:
            # Do not advertise a switch when its authorization is unavailable.
            continue
        else:
            valid.append(scope)
    return [scope for scope in _SCOPES if scope in valid]


def _idle(account, uid, *, local):
    from utils import index_learner, written_timing
    s = st.session_state
    if local and any(s.get(k) for k in ("active_attempt_id", "_learner_progress", "cdpo_pilot_attempt")):
        raise _Refusal(_BUSY)
    activities = account["activities"]
    if quiz_progress.enabled() and quiz_progress.list_open(uid, activities):
        raise _Refusal(_BUSY)
    if index_learner._directed(uid, activities):
        raise _Refusal(_BUSY)
    with written_exam._db() as run:
        if written_timing.active_slugs(run, account["login"]):
            raise _Refusal(_BUSY)
        # Untimed written missions have no clock. Opening the selector can
        # create an empty copy, so also distinguish an actual saved draft.
        for row in run("SELECT id,exam,version,token_hash FROM written_copies "
                       "WHERE login=? AND state='draft'", (account["login"],)).fetchall():
            slug = row["exam"]
            if written_exam.timed(slug) or ("written:" + slug) not in activities:
                continue
            if row["version"] > 0 or (local and "written_editor_" + row["id"] in s):
                proof = written_exam.digest(enrolment.written_token(account, slug))
                if hmac.compare_digest(proof, row["token_hash"]):
                    raise _Refusal(_BUSY)


def _open(account, *, scope=None, login=None, code=None):
    if not _session_matches(account):
        raise _Refusal(_DENIED)
    s = st.session_state
    current, grants = s.get(_REGISTRY, (None, {}))
    if current not in _SCOPES or grants.get(current) != _grant(account, s["learner"]["id"]):
        raise _Refusal(_DENIED)
    origin, owner = _fresh(current, grants[current])
    _idle(origin, owner["id"], local=True)
    if login is not None:
        login = login.strip().lower()
        if not login or not code or not code.strip() or login == origin["login"]:
            raise _Refusal("Utilise l’identifiant et le code d’une autre invitation.")
        target = enrolment.account(login, code=code)
        if not _valid(target):
            raise _Refusal(_DENIED)
        scope = _scope(target)
        if not scope or scope == current:
            raise _Refusal("Cette invitation ne correspond pas à une autre formation disponible.")
        # An authorized second account must have its own learner record.
        person = _profile(target["login"])
        if person is None:
            # A concurrent login cannot overwrite a profile in another group.
            with db.get_connection() as conn:
                markers = "%s,%s,%s" if db.get_database_mode() == "postgres" else "?,?,?"
                conn.execute(f"INSERT INTO learners (name,email,group_name) VALUES ({markers}) "
                             "ON CONFLICT(email) DO NOTHING",
                             (target["name"], target["login"], target["cohort"]))
                conn.commit()
            person = _profile(target["login"])
        grant = _grant(target, person["id"])
    else:
        if scope not in _SCOPES or scope == current or scope not in grants:
            raise _Refusal(_DENIED)
        grant = grants[scope]
    destination, profile = _fresh(scope, grant)
    if destination["login"] == origin["login"] or owner["id"] == profile["id"]:
        raise _Refusal(_DENIED)
    _idle(destination, profile["id"], local=False)

    # Discard all quiz state, widget selections, rendered corrections and form
    # contents. Only validated owners keep their notes and assessment labels.
    kept = {k: v for k, v in s.items() if isinstance(k, str) and k.startswith("_nav_filters_")}
    if isinstance(s.get("_nav_page_learner"), str):
        kept["_nav_page_learner"] = s["_nav_page_learner"]
    if "_qa_notes_by_course" in s or _RESULT_TYPES in s:
        # A newly authenticated or recreated invitation must not recover
        # annotations from an earlier grant with a recycled ID / revision.
        owners = {(owner["id"], origin["revision"], current)}
        if grants.get(scope) == grant:
            owners.add((profile["id"], grant.revision, scope))
        for store in ("_qa_notes_by_course", _RESULT_TYPES):
            if store in s:
                kept[store] = {key: value for key, value in s[store].items() if key in owners}
    kept[_REGISTRY] = (scope, {current: grants[current], scope: grant})
    st.query_params.clear()
    s.clear()
    s.update(kept)
    s.update(role="learner", learner=profile, enrol_revision=grant.revision)
    st.rerun()


def switch(account, scope):
    try:
        _open(account, scope=scope)
    except _Refusal as exc:
        st.warning(str(exc))
    except Exception:
        st.warning(_CHECK)


def add_form(account):
    """Collect and verify one extra personal invitation, never a staff code."""
    if not _session_matches(account):
        return
    s = st.session_state
    st.subheader("Ajouter une formation")
    st.caption("Utilise uniquement ton invitation personnelle à l’autre formation. "
               "Tu pourras ensuite changer de formation dans cet onglet jusqu’à ta déconnexion.")
    if message := s.pop("_nav_access_message", None):
        st.warning(message)
    nonce = s.get("_nav_access_round", 0)
    with st.form("nav_invitation_" + str(nonce), clear_on_submit=True):
        login = st.text_input("Identifiant de l’autre invitation", max_chars=320)
        code = st.text_input("Code de l’autre invitation", type="password", max_chars=128)
        submit = st.form_submit_button("Ouvrir cette formation", type="primary")
        cancel = st.form_submit_button("Annuler")
    if cancel:
        s.pop("_nav_add", None)
        st.rerun()
    if submit:
        try:
            _open(account, login=login, code=code)
        except _Refusal as exc:
            s["_nav_access_message"] = str(exc)
        except Exception:
            s["_nav_access_message"] = _CHECK
        # Drop the old widgets and their values, even on a failed attempt.
        s["_nav_access_round"] = nonce + 1
        st.rerun()
