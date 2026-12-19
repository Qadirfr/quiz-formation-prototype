"""Private dashboard projections. Never read a question, answer payload or live quiz.

The app checks the session before dispatching to either entry point. The request
namespace and the enrolment join are additional guards, not authentication.
"""

from contextlib import closing
from datetime import datetime, timezone
from itertools import groupby
from math import isclose, isfinite
import sqlite3

from utils import db_runtime as db, enrolment, quiz_progress


def quiz_records(cohort, *, logins):
    """Trainer: explicit, server-selected members of one promotion, including alumni."""
    quiz_progress._private_context(trainer=True)
    if not cohort or not logins or isinstance(logins, str):
        return []
    members = tuple(dict.fromkeys(login for login in logins if login))
    if not members:
        return []
    return _records(cohort, members)


def learner_quiz_records(account, learner_id):
    """Personal invitation only. A retired assignment does not remove a past grade."""
    quiz_progress._private_context()
    if (not account or account.get("continuation_only") or not account.get("login")
            or not account.get("cohort") or type(account.get("revision")) is not int
            or type(learner_id) is not int or learner_id <= 0):
        return []
    return _records(account["cohort"], (account["login"],), account=account, learner_id=learner_id)


def _records(cohort, members, *, account=None, learner_id=None):
    pg = db.get_database_mode() == "postgres"
    # Explicit namespaces: the trainer's default views also contain public pilot
    # records. They must never be merged into a personal invitation by email.
    private = "formation_stagiaires." if pg else ""
    enrol = "formation_ecrite." if pg else ""
    if pg:
        client = db.get_connection()
    else:
        path = db.get_sqlite_path().resolve()
        if not path.is_file():
            return []
        client = closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True))
    with client as conn:
        if pg:
            has_drafts = quiz_progress.enabled() and conn.execute(
                "SELECT to_regclass('formation_stagiaires.quiz_progress') IS NOT NULL AS ok"
            ).fetchone()["ok"]
        else:
            conn.row_factory = sqlite3.Row
            tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"enrol_accounts", "enrol_cohorts", "learners", "quiz_attempts", "learner_answers"} <= tables:
                return []
            has_drafts = quiz_progress.enabled() and "quiz_progress" in tables

        # A restarted attempt can remain unfinished without a draft. Do not
        # report it as in progress. Never inspect the contents of a draft.
        drafts = ""
        activity = "''"
        eligible = "q.finished_at IS NOT NULL AND q.max_score>0"
        if has_drafts:
            drafts = (f"LEFT JOIN {private}quiz_progress p ON p.attempt_id=q.id "
                      "AND p.learner_id=l.id AND q.finished_at IS NULL")
            eligible = f"({eligible}) OR p.attempt_id IS NOT NULL"
            activity = "p.activity"

        if pg:
            members_sql, params = "a.login=ANY(?)", [cohort, list(members)]
        else:
            members_sql = "a.login IN (" + ",".join("?" for _ in members) + ")"
            params = [cohort, *members]
        guard = ""
        if account is not None:
            guard = """AND l.id=? AND a.active=1 AND a.revision=?
                       AND ? BETWEEN c.starts AND c.results_until"""
            params.extend((learner_id, account["revision"], enrolment.today().isoformat()))

        sql = f"""
            SELECT a.login, q.id AS attempt_id, q.quiz_id, q.quiz_title, q.started_at, q.finished_at,
                   CASE WHEN q.finished_at IS NOT NULL THEN q.score END AS score,
                   CASE WHEN q.finished_at IS NOT NULL THEN q.max_score END AS max_score,
                   la.domain, la.subdomain, SUM(la.score) AS points, COUNT(la.id) AS possible,
                   {activity} AS draft_activity
              FROM {enrol}enrol_accounts a
              JOIN {enrol}enrol_cohorts c ON c.name=a.cohort
              JOIN {private}learners l ON l.email=a.login AND l.group_name=a.cohort
              JOIN {private}quiz_attempts q ON q.learner_id=l.id
              {drafts}
              LEFT JOIN {private}learner_answers la ON la.attempt_id=q.id
                   AND q.finished_at IS NOT NULL AND la.is_correct IS NOT NULL
             WHERE a.cohort=? AND {members_sql} {guard} AND ({eligible})
             GROUP BY a.login,q.id,q.quiz_id,q.quiz_title,q.started_at,q.finished_at,
                      q.score,q.max_score,la.domain,la.subdomain{',p.activity' if has_drafts else ''}
             ORDER BY q.started_at,q.id,la.domain,la.subdomain
        """
        rows = conn.execute(sql.replace("?", "%s") if pg else sql, tuple(params)).fetchall()

    out = []
    for _, group in groupby(rows, key=lambda row: row["attempt_id"]):
        items = [dict(row) for row in group]
        activity = items[0]["draft_activity"]
        if activity and account is not None and activity not in account.get("activities", ()):
            continue
        out.extend(_attempt(items))
    return out


def _attempt(items):
    for row in items:
        del row["draft_activity"]
        for field in ("started_at", "finished_at"):
            value = row[field]
            if isinstance(value, str):
                value = datetime.fromisoformat(value)
            if isinstance(value, datetime):
                if value.tzinfo is None:
                    value = value.replace(tzinfo=timezone.utc)
                row[field] = value.astimezone(timezone.utc).isoformat()
        for field in ("domain", "subdomain"):
            row[field] = (row[field] or "").strip()
    first = items[0]
    if first["finished_at"] is None:
        return [dict(first, points=None, possible=None)]

    for row in items:
        for field in ("score", "max_score", "points"):
            row[field] = float(row[field] or 0)
    # The recorded total is authoritative. When historical detail is missing
    # or uses a different scale, retain the grade but never invent a breakdown.
    score, maximum = first["score"], first["max_score"]
    if not (isfinite(maximum) and 0 <= score <= maximum):
        return []
    if (sum(r["possible"] for r in items) != maximum
            or any(not 0 <= r["points"] <= r["possible"] for r in items)
            or not isclose(sum(r["points"] for r in items), score, abs_tol=1e-7)):
        return [dict(first, domain="", subdomain="", points=score, possible=maximum)]
    return items
