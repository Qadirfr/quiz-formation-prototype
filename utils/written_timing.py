"""Server-owned clocks for the new CDPO written papers. Never trust a client timestamp."""

from datetime import datetime, timezone
import hmac
import json
import time

from utils import enrolment, written_exam as exam
from utils.db_runtime import get_database_mode
from utils.written_exam import ExamError, _db, _validate_texts, digest, encode

_PREFIX = "cdpo-red-"
_COUNT = 12
_FILTERS = ("all", "flagged", "empty", "answered", "draft")
_DENIED = "Cette copie ou cette épreuve n’est pas accessible à ce compte."
_CONFLICT = "La copie a changé dans un autre onglet. Conserve ton texte et recharge la version enregistrée."
_CLOSED = "Le temps est écoulé. La copie a été remise avec les dernières réponses enregistrées."


def _now():
    # Keep milliseconds on both engines, including when SQLite uses TEXT for timestamps.
    return (time.time_ns() // 1_000_000) / 1000


def _stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _authorized(row):
    slug = row["exam"]
    activities = json.loads(row["activities"])
    return (
        slug.startswith(_PREFIX)
        and isinstance(activities, list) and "written:" + slug in activities
        and hmac.compare_digest(row["token_hash"], digest(enrolment.written_token(row, slug)))
    )


def _locked_copy(run, login, token):
    # SQLite already holds BEGIN IMMEDIATE. In PostgreSQL serialize against
    # grading/expiry and keep access changes from racing this write.
    locks = " FOR UPDATE OF c FOR SHARE OF a,g" if get_database_mode() == "postgres" else ""
    row = run(
        """SELECT c.id,c.exam,c.token_hash,c.version,c.state,c.last_event,c.limits,
                  a.paper_key,g.starts,g.exams_until,g.activities
           FROM written_copies c JOIN enrol_accounts a ON a.login=c.login
           JOIN enrol_cohorts g ON g.name=a.cohort
           WHERE c.login=? AND c.token_hash=? AND a.active=1""" + locks,
        (login.strip().lower(), digest(token)),
    ).fetchone()
    if not row or not _authorized(row):
        raise ExamError(_DENIED)
    # A separate read after acquiring the lock observes any concurrent start.
    clock = run("SELECT * FROM written_timing WHERE copy_id=?", (row["id"],)).fetchone()
    return row, clock


def active_slugs(run, login):
    """Date-bound access extension: only this account's already running, still assigned papers."""
    rows = run(
        """SELECT c.exam,c.token_hash,a.paper_key,g.activities
           FROM written_timing t JOIN written_copies c ON c.id=t.copy_id
           JOIN enrol_accounts a ON a.login=c.login JOIN enrol_cohorts g ON g.name=a.cohort
           WHERE c.login=? AND c.state='draft' AND t.submission_mode IS NULL
             AND t.deadline>? AND a.active=1""",
        (login.strip().lower(), _now()),
    ).fetchall()
    return {row["exam"] for row in rows if _authorized(row)}


def enrich(run, paper):
    """Extend learner_copy in place, without exposing extra columns or starting time."""
    if not paper["slug"].startswith(_PREFIX):
        return
    row = run("SELECT * FROM written_timing WHERE copy_id=?", (paper["id"],)).fetchone()
    paper.update(
        position=row["position"] if row else 1,
        flags=json.loads(row["flags"]) if row else [],
        filter=row["question_filter"] if row else "all",
        started_at=row["started_at"] if row else None,
        deadline=row["deadline"] if row else None,
        server_now=_now(),
        submission_mode=row["submission_mode"] if row else None,
    )


def _submit_clock(run, copy_id, mode):
    if run(
        """UPDATE written_timing SET submission_mode=?,flags='[]',position=1,question_filter='all'
           WHERE copy_id=? AND submission_mode IS NULL""",
        (mode, copy_id),
    ).rowcount != 1:
        raise ExamError(_CONFLICT)


def _timeout(run, copy_id, version, deadline):
    # Never ingest a late payload, not even from the browser's own timer.
    # Preserve the last confirmed answers (including blanks and over-limit text).
    if run(
        """UPDATE written_copies SET state='submitted',version=version+1,scratch='{}',
                  submitted_at=?,updated_at=?
           WHERE id=? AND version=? AND state='draft'""",
        (_stamp(deadline), _stamp(_now()), copy_id, version),
    ).rowcount != 1:
        raise ExamError(_CONFLICT)
    _submit_clock(run, copy_id, "timeout")


def expire_due(run, *, slug=None, login=None, token_hash=None):
    """Finalize overdue drafts in the caller's write transaction, even if the browser closed."""
    if slug is not None and not slug.startswith(_PREFIX):
        return 0
    sql = """SELECT c.id,c.version,t.deadline
             FROM written_timing t JOIN written_copies c ON c.id=t.copy_id
             WHERE t.submission_mode IS NULL AND t.deadline<=? AND c.state='draft'
               AND substr(c.exam,1,?)=?"""
    params = [_now(), len(_PREFIX), _PREFIX]
    if slug is not None:
        sql += " AND c.exam=?"
        params.append(slug)
    if login is not None:
        sql += " AND c.login=?"
        params.append(login.strip().lower())
    if token_hash is not None:
        sql += " AND c.token_hash=?"
        params.append(token_hash)
    sql += " ORDER BY c.id"
    if get_database_mode() == "postgres":
        sql += " FOR UPDATE OF c"
    due = run(sql, tuple(params)).fetchall()
    for row in due:
        _timeout(run, row["id"], row["version"], row["deadline"])
    return len(due)


def start(login, token):
    """Only the first explicit start sets a deadline. The cohort window gates starts, not duration."""
    with _db(True) as run:
        row, clock = _locked_copy(run, login, token)
        if row["state"] != "draft":
            raise ExamError("Cette copie a déjà été remise.")
        if clock:
            if _now() < clock["deadline"]:
                return
            _timeout(run, row["id"], row["version"], clock["deadline"])
        else:
            if not exam.is_enabled(row["exam"]):
                raise ExamError("Le démarrage de cette épreuve est suspendu.")
            if not row["starts"] <= enrolment.today().isoformat() <= row["exams_until"]:
                raise ExamError("La période de démarrage de cette épreuve est fermée.")
            subject = run("SELECT minutes,questions FROM written_exams WHERE slug=?", (row["exam"],)).fetchone()
            if subject["minutes"] != 180 or len(json.loads(subject["questions"])) != _COUNT:
                raise ExamError("Vérifie la durée et les douze questions de ce sujet avant de démarrer.")
            started = _now()
            # Version 0 is also the only state in which staff can change the limits.
            if run(
                """UPDATE written_copies SET version=version+1,updated_at=?
                   WHERE id=? AND version=0 AND state='draft'""",
                (_stamp(started), row["id"]),
            ).rowcount != 1:
                raise ExamError(_CONFLICT)
            run(
                "INSERT INTO written_timing(copy_id,started_at,deadline) VALUES(?,?,?)",
                (row["id"], started, started + 180 * 60),
            )
            return
    # Never roll back the expiry by raising inside the write transaction.
    raise ExamError(_CLOSED)


def _navigation(event, clock):
    position = event.get("position", clock["position"])
    flags = event.get("flags", json.loads(clock["flags"]))
    mode = event.get("filter", clock["question_filter"])
    if (
        type(position) is not int or not 1 <= position <= _COUNT or mode not in _FILTERS
        or not isinstance(flags, list) or len(flags) > _COUNT
        or any(type(i) is not int or not 1 <= i <= _COUNT for i in flags)
        or len(flags) != len(set(flags))
    ):
        raise ExamError("Vérifie la question affichée, les repères et le filtre.")
    return position, encode(flags), mode


def _validate_submission(answers, limits):
    missing = [str(n) for n in range(1, _COUNT + 1) if not answers.get(str(n), "").strip()]
    if missing:
        raise ExamError("Réponses manquantes : " + ", ".join("Q" + n for n in missing) + ".")
    if len(limits) != _COUNT or any(type(n) is not int or not 0 <= n <= 10000 for n in limits):
        raise ExamError("Le paramétrage des limites de cette épreuve est invalide.")
    for i, limit in enumerate(limits, 1):
        if limit and len(answers[str(i)].split()) > limit:
            raise ExamError(f"La réponse {i} dépasse la limite de {limit} mots.")


def _record(run, row, clock, event, now):
    eid = event.get("event")
    version = event.get("version")
    action = event.get("action")
    if not isinstance(eid, str) or not eid.strip() or len(eid) > 80 or "\x00" in eid:
        raise ExamError("Enregistrement non identifié.")
    if action not in ("save", "submit") or type(version) is not int:
        raise ExamError("Évènement de copie invalide.")
    submit = action == "submit"
    replay = eid == row["last_event"]
    if not replay and (row["state"] != "draft" or row["version"] != version):
        raise ExamError(_CONFLICT)
    answers, scratch = event.get("answers"), event.get("scratch")
    _validate_texts(answers, _COUNT)
    _validate_texts(scratch, _COUNT)
    position, flags, mode = _navigation(event, clock)
    if replay:
        # Only acknowledge an actual retry. An event ID reused for different
        # text must never cause the browser to report a false successful save.
        stored = run("SELECT answers,scratch FROM written_copies WHERE id=?", (row["id"],)).fetchone()
        if (
            version + 1 == row["version"]
            and answers == json.loads(stored["answers"])
            and ((submit and clock["submission_mode"] == "manual")
                 or (not submit and row["state"] == "draft"
                     and scratch == json.loads(stored["scratch"])
                     and (position, flags, mode) == (clock["position"], clock["flags"], clock["question_filter"])))
        ):
            return
        raise ExamError(_CONFLICT)
    if submit:
        _validate_submission(answers, json.loads(row["limits"]))
    stamp = _stamp(now)
    if run(
        """UPDATE written_copies SET answers=?,scratch=?,version=version+1,last_event=?,
                  updated_at=?,state=?,submitted_at=?
           WHERE id=? AND version=? AND state='draft'""",
        (encode(answers), encode({} if submit else scratch), eid, stamp,
         "submitted" if submit else "draft", stamp if submit else None, row["id"], version),
    ).rowcount != 1:
        raise ExamError(_CONFLICT)
    if submit:
        _submit_clock(run, row["id"], "manual")
    else:
        run(
            "UPDATE written_timing SET position=?,flags=?,question_filter=? WHERE copy_id=?",
            (position, flags, mode, row["id"]),
        )


def save(login, token, event):
    """Save or submit a complete versioned snapshot. Expire notifications carry no answers."""
    with _db(True) as run:
        row, clock = _locked_copy(run, login, token)
        if not clock:
            raise ExamError("Démarre l’épreuve avant d’enregistrer ta copie.")
        now = _now()
        if row["state"] == "draft" and now >= clock["deadline"]:
            _timeout(run, row["id"], row["version"], clock["deadline"])
        elif not isinstance(event, dict) or event.get("copy") != row["id"]:
            raise ExamError("La saisie ne correspond pas à cette copie.")
        elif event.get("action") != "expire":
            return _record(run, row, clock, event, now)
        else:
            return  # Early or repeated expiry notification: no state change.
    if not isinstance(event, dict) or event.get("action") != "expire":
        raise ExamError(_CLOSED)
