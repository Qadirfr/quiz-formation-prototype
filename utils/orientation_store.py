"""Private, explicitly published CDPO messages. No drafts or marks are stored here.

The application authenticates each rerun. These entry points also require its
server role and database context, and check the current enrolment in the DB.
A recipient is bound to the invitation key, never just the displayed login.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import secrets
from zoneinfo import ZoneInfo

import streamlit as st
from utils import db_runtime as db, enrolment, orientation_exchange


_SQLITE = (
    """CREATE TABLE IF NOT EXISTS qa_orientation_messages (
        id TEXT PRIMARY KEY, cohort TEXT NOT NULL, kind TEXT NOT NULL
            CHECK(kind IN ('collectif','individuel')), body TEXT NOT NULL,
        reference TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
        created TEXT NOT NULL, withdrawn_at TEXT, UNIQUE(reference,revision))""",
    """CREATE TABLE IF NOT EXISTS qa_orientation_targets (
        message_id TEXT NOT NULL REFERENCES qa_orientation_messages(id),
        target TEXT NOT NULL, kind TEXT NOT NULL, position INTEGER NOT NULL,
        active INTEGER NOT NULL CHECK(active IN (0,1)), PRIMARY KEY(message_id,target))""",
    """CREATE UNIQUE INDEX IF NOT EXISTS qa_orientation_current
       ON qa_orientation_targets(target,kind) WHERE active=1""",
    """CREATE INDEX IF NOT EXISTS qa_orientation_history ON qa_orientation_messages(cohort,created)""",
)
_DENIED = "Accès aux messages pédagogiques refusé."
_CONFLICT = "Cette version est déjà publiée ou dépassée. Consulte l’historique avant de poursuivre."


def _guard(trainer):
    state = st.session_state
    if (db.get_setting("QA_ORIENTATION_V2417", "1") or "").strip() != "1":
        raise PermissionError(_DENIED)
    if trainer:
        ok = (db._record_schema.get() == "formation_bilans" and state.get("role") == "trainer"
              and state.get("trainer_proof"))
    else:
        ok = (db._record_schema.get() == "formation_stagiaires" and state.get("role") == "learner"
              and state.get("enrol_revision"))
    if not ok:
        raise PermissionError(_DENIED)


@contextmanager
def _connection(cohort, write=False):
    if not isinstance(cohort, str) or not cohort.strip() or len(cohort) > 120:
        raise ValueError("Choisis une promotion.")
    pg = db.get_database_mode() == "postgres"
    try:
        # Explicit private namespaces on PostgreSQL. Never use public pilot tables.
        client = db.get_postgres_connection(catalog=True) if pg else closing(db.get_sqlite_connection())
        with client as conn:
            def run(sql, params=()):
                if pg:
                    sql = (sql.replace("qa_orientation_messages", "formation_orientation.messages")
                           .replace("qa_orientation_targets", "formation_orientation.destinataires")
                           .replace("enrol_accounts", "formation_ecrite.enrol_accounts")
                           .replace("enrol_cohorts", "formation_ecrite.enrol_cohorts")
                           .replace("learners", "formation_stagiaires.learners").replace("?", "%s"))
                return conn.execute(sql, params)

            if pg:
                if write:
                    run("SELECT pg_advisory_xact_lock(2417,hashtext(?))", (cohort,))
            else:
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                if write:
                    for command in _SQLITE:
                        run(command)
                elif not run("SELECT 1 FROM sqlite_master WHERE type='table' AND name='qa_orientation_messages'").fetchone():
                    yield None, False
                    return
            yield run, pg
            if write and not pg:
                conn.commit()
    except (PermissionError, ValueError):
        raise
    except Exception:
        raise RuntimeError("Les messages sont indisponibles. Vérifie le stockage privé et actualise la page.") from None


def _target(cohort, login, key):
    # A new invitation for a recycled login has its own paper key. Rotating
    # only an access code invalidates stale sessions without losing messages.
    if not isinstance(key, str) or not key:
        raise PermissionError(_DENIED)
    payload = json.dumps(["orientation-v1", cohort, login], ensure_ascii=False).encode()
    return hmac.new(key.encode(), payload, hashlib.sha256).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _display(stamp):
    return datetime.fromisoformat(stamp).astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y à %H h %M")


def _recipients(kind, recipients):
    if (kind not in ("collectif", "individuel") or not isinstance(recipients, (tuple, list))
            or any(not isinstance(login, str) or not login for login in recipients)
            or len(set(recipients)) != len(recipients)
            or (len(recipients) < 3 if kind == "collectif" else len(recipients) != 1)):
        raise ValueError("Sélectionne un seul compte individuel ou au moins trois comptes distincts pour le groupe.")
    exclusions = {x.strip().casefold() for x in (db.get_setting("QA_PROGRESS_TEST_LOGINS", "") or "").split(",")}
    if any(x.casefold() in exclusions for x in recipients):
        raise PermissionError("Les comptes témoins sont exclus des messages.")
    return tuple(recipients)


def publish(cohort, kind, recipients, body, reference, revision):
    """Atomically replace the current message of this kind for each selected account."""
    _guard(True)
    members = _recipients(kind, recipients)
    body = orientation_exchange.clean(body, public=True)
    if (not isinstance(reference, str) or not re.fullmatch(r"[A-F0-9]{10}", reference)
            or type(revision) is not int or not 1 <= revision <= 2147483647):
        raise ValueError("Vérifie la référence et le numéro de révision.")
    with _connection(cohort, write=True) as (run, pg):
        if pg:
            run("SELECT pg_advisory_xact_lock(2418,hashtext(?))", (reference,))
        rows = run("""SELECT a.login,a.paper_key FROM enrol_accounts a
                      JOIN enrol_cohorts c ON c.name=a.cohort
                      WHERE a.cohort=? AND a.active=1 AND ? BETWEEN c.starts AND c.results_until"""
                   + (" FOR SHARE OF a,c" if pg else ""), (cohort, enrolment.today().isoformat())).fetchall()
        allowed = {r["login"]: r["paper_key"] for r in rows}
        if not set(members) <= allowed.keys():
            raise PermissionError("Une invitation, la promotion ou la période d’accès a changé. Vérifie les destinataires.")
        targets = [_target(cohort, login, allowed[login]) for login in members]
        prior = run("""SELECT id,cohort,kind,revision FROM qa_orientation_messages
                       WHERE reference=? ORDER BY revision DESC LIMIT 1""", (reference,)).fetchone()
        if prior:
            actual = {r["target"] for r in run("SELECT target FROM qa_orientation_targets WHERE message_id=?",
                                              (prior["id"],)).fetchall()}
            if prior["cohort"] != cohort or prior["kind"] != kind or actual != set(targets):
                raise ValueError("Cette référence est déjà associée à une autre sélection.")
            if revision <= prior["revision"]:
                raise ValueError(_CONFLICT)
        ident = secrets.token_hex(16)
        run("""INSERT INTO qa_orientation_messages(id,cohort,kind,body,reference,revision,created)
               VALUES(?,?,?,?,?,?,?)""", (ident, cohort, kind, body, reference, revision, _now()))
        for i, token in enumerate(targets):
            run("UPDATE qa_orientation_targets SET active=0 WHERE target=? AND kind=? AND active=1", (token, kind))
            run("""INSERT INTO qa_orientation_targets(message_id,target,kind,position,active)
                   VALUES(?,?,?,?,1)""", (ident, token, kind, i))
    return ident


def history(cohort):
    """All releases, newest first. Partial supersession is visible to the trainer."""
    _guard(True)
    with _connection(cohort) as (run, _):
        if run is None:
            return []
        rows = run("SELECT login,paper_key FROM enrol_accounts WHERE cohort=?", (cohort,)).fetchall()
        logins = {_target(cohort, r["login"], r["paper_key"]): r["login"] for r in rows}
        messages = {}
        for r in run("""SELECT * FROM qa_orientation_messages WHERE cohort=?
                        ORDER BY created DESC,id DESC""", (cohort,)).fetchall():
            messages[r["id"]] = dict(id=r["id"], kind=r["kind"], body=r["body"], reference=r["reference"],
                                     revision=r["revision"], created=_display(r["created"]), recipients=[],
                                     active_recipients=[], recipient_count=0, active_count=0,
                                     active=False, withdrawn=r["withdrawn_at"] is not None)
        for t in run("""SELECT t.message_id,t.target,t.active FROM qa_orientation_targets t
                        JOIN qa_orientation_messages m ON m.id=t.message_id
                        WHERE m.cohort=? ORDER BY t.message_id,t.position""", (cohort,)).fetchall():
            message = messages.get(t["message_id"])
            if not message:  # A release committed between the two SELECTs. It belongs to the next refresh.
                continue
            message["recipient_count"] += 1
            login = logins.get(t["target"])
            if login:
                message["recipients"].append(login)
            if t["active"] and not message["withdrawn"]:
                message["active"] = True
                message["active_count"] += 1
                if login:
                    message["active_recipients"].append(login)
        return list(messages.values())


def withdraw(cohort, publication_id):
    """Remove only active deliveries from this release. Never revive an older one."""
    _guard(True)
    with _connection(cohort, write=True) as (run, _):
        updated = run("""UPDATE qa_orientation_messages SET withdrawn_at=?
                         WHERE id=? AND cohort=? AND withdrawn_at IS NULL""", (_now(), publication_id, cohort))
        if updated.rowcount != 1:
            raise ValueError("Cette publication est absente ou déjà retirée.")
        run("UPDATE qa_orientation_targets SET active=0 WHERE message_id=? AND active=1", (publication_id,))


def inbox(account):
    """Return only the current authenticated learner's published text, without routing data."""
    _guard(False)
    state = st.session_state
    identity = state.get("learner") or {}
    if (not account or account.get("continuation_only") or not account.get("login")
            or type(identity.get("id")) is not int or identity["id"] <= 0
            or identity.get("email") != account["login"] or identity.get("group_name") != account.get("cohort")
            or type(account.get("revision")) is not int or account["revision"] != state.get("enrol_revision")):
        raise PermissionError(_DENIED)
    cohort, login, key = account["cohort"], account["login"], account.get("paper_key")
    token = _target(cohort, login, key)
    with _connection(cohort) as (run, _):
        if run is None:
            return []
        rows = run("""SELECT m.kind,m.body,m.created,m.revision
            FROM qa_orientation_targets t
            JOIN qa_orientation_messages m ON m.id=t.message_id AND m.kind=t.kind
            JOIN enrol_accounts a ON a.cohort=m.cohort
            JOIN enrol_cohorts c ON c.name=a.cohort
            JOIN learners l ON l.email=a.login AND l.group_name=a.cohort
            WHERE t.target=? AND t.active=1 AND m.withdrawn_at IS NULL
              AND a.cohort=? AND a.login=? AND a.active=1 AND a.revision=? AND a.paper_key=?
              AND l.id=? AND ? BETWEEN c.starts AND c.results_until
            ORDER BY m.kind""", (token, cohort, login, account["revision"], key,
                                  identity["id"], enrolment.today().isoformat())).fetchall()
        return [dict(kind=r["kind"], body=r["body"], created=_display(r["created"]), revision=r["revision"])
                for r in rows]
