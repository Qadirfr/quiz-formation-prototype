"""Read-only projection of registered learners' written exams for progression.

The caller supplies the authenticated server-side account or the trainer's
per-exam credentials, never a choice of role or an identity from a widget.
Keep the existing staff and candidate capabilities separate. No clock updates,
assessment creation, response text, correction, comments or private reviews.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hmac
import json
import math
import sqlite3

from utils import db_runtime, enrolment, quiz_progress, written_exam
from utils.written_labels import trainer_labels


@contextmanager
def _reader(*, trainer):
    quiz_progress._private_context(trainer=trainer)
    pg = db_runtime.get_database_mode() == "postgres"
    # Do not call written_exam._db: its SQLite bootstrap creates missing tables.
    if pg:
        client = db_runtime.get_connection()
    else:
        path = db_runtime.get_sqlite_path().resolve()
        if not path.is_file():
            yield (lambda sql, params=(): []), False
            return
        uri = path.as_uri() + "?mode=ro"
        client = closing(sqlite3.connect(uri, uri=True))
    with client as conn:
        if not pg:
            conn.row_factory = sqlite3.Row

        def read(sql, params=()):
            sql = sql.replace("private.", "formation_ecrite." if pg else "")
            return conn.execute(sql.replace("?", "%s") if pg else sql, params).fetchall()

        yield read, pg


def _access(codes):
    pairs = [(slug, written_exam.digest(secret)) for slug, secret in codes.items()
             if isinstance(slug, str) and isinstance(secret, str) and secret.strip()]
    values = "VALUES " + ",".join("(?,?)" for _ in pairs) if pairs else "SELECT '','' WHERE 1=0"
    return "WITH allowed(slug,proof) AS (" + values + ") ", tuple(v for pair in pairs for v in pair)


def trainer_choices(cohort, staff_codes):
    """Titles only. Include previous subjects even when no longer assigned."""
    auth, params = _access(staff_codes)
    with _reader(trainer=True) as (read, _):
        rows = read(auth + """
            SELECT e.slug,e.title,g.activities,k.slug IS NOT NULL AS unlocked,EXISTS(
                SELECT 1 FROM private.written_copies c
                JOIN private.enrol_accounts a ON a.login=c.login
                WHERE c.exam=e.slug AND a.cohort=g.name
            ) AS historical
            FROM private.enrol_cohorts g CROSS JOIN private.written_exams e
            LEFT JOIN allowed k ON k.slug=e.slug AND k.proof=e.staff_hash
            WHERE g.name=? ORDER BY e.title,e.slug
        """, (*params, cohort))
    exams = {r["slug"]: r for r in rows
             if r["historical"] or "written:" + r["slug"] in json.loads(r["activities"])}
    return [dict(slug=slug, title=label, unlocked=bool(exams[slug]["unlocked"]))
            for slug, label in trainer_labels(exams.values()).items()]


# Only project published numerical marks and taxonomic labels. No candidate
# text or grading feedback. Account binding keys never leave server-side checks.
_POSTGRES = """
    SELECT jsonb_agg(jsonb_build_object(
        'number',q->'number','domain',q->>'domain','subdomain',q->>'title',
        'possible',q->'points','points',c.marks::jsonb->(q->>'number')->'score'
    )) FROM jsonb_array_elements(e.questions::jsonb) q
"""
_SQLITE = """
    SELECT json_group_array(json_object(
        'number',json_extract(q.value,'$.number'),'domain',json_extract(q.value,'$.domain'),
        'subdomain',json_extract(q.value,'$.title'),'possible',json_extract(q.value,'$.points'),
        'points',json_extract(c.marks,'$."' || json_extract(q.value,'$.number') || '".score')
    )) FROM json_each(e.questions) q
"""


def _stamp(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        dt = datetime.fromtimestamp(value, timezone.utc)
    elif isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _validated(rows):
    if isinstance(rows, str):
        rows = json.loads(rows)
    if not isinstance(rows, list) or not rows:
        return []
    seen = set()
    for r in rows:
        number = r["number"]
        if type(number) is not int or number < 1 or number in seen:
            return []
        seen.add(number)
        points, possible = r["points"], r["possible"]
        if (any(type(n) not in (int, float) or not math.isfinite(n) for n in (points, possible))
                or not 0 <= points <= possible or possible <= 0):
            return []
    return sorted(rows, key=lambda r: r["number"])


def _records(read, pg, codes, *, trainer, where, args, activities=()):
    if not codes:
        return []
    auth, params = _access(codes)
    proof = "e.staff_hash" if trainer else "c.token_hash"
    # Unlike a manual paper that predated registration, a cohort paper must
    # have a valid server-derived binding, not merely a matching email address.
    binding = ",a.paper_key,c.token_hash" if trainer else ""
    projection = _POSTGRES if pg else _SQLITE
    rows = read(auth + f"""
        SELECT c.login,e.slug AS quiz_id,c.id AS attempt_id,e.title AS quiz_title,
               c.state,t.started_at,t.deadline,c.submitted_at AS finished_at,c.published_at,
               CASE WHEN c.state='published' AND c.published_at IS NOT NULL
                    THEN ({projection}) END AS items {binding}
        FROM private.written_copies c
        JOIN private.written_exams e ON e.slug=c.exam
        JOIN private.enrol_accounts a ON a.login=c.login
        JOIN private.enrol_cohorts g ON g.name=a.cohort
        JOIN allowed k ON k.slug=e.slug AND k.proof={proof}
        LEFT JOIN private.written_timing t ON t.copy_id=c.id
        WHERE {where} ORDER BY c.login,c.exam,c.id
    """, (*params, *args))
    records = []
    for row in rows:
        if trainer:
            expected = written_exam.digest(enrolment.written_token(row, row["quiz_id"]))
            if not hmac.compare_digest(expected, row["token_hash"]):
                continue
        base = {k: row[k] for k in ("login", "quiz_id", "attempt_id", "quiz_title", "state",
                                     "started_at", "deadline", "finished_at", "published_at")}
        if not trainer and base["state"] == "draft" and "written:" + base["quiz_id"] not in activities:
            continue
        items = _validated(row["items"])
        for key in ("started_at", "deadline", "finished_at", "published_at"):
            base[key] = _stamp(base[key])
        if not items:
            if base["state"] == "published":
                # Never report an incomplete publication as a zero, even partly.
                base["state"] = "submitted"
            base["published_at"] = None
            records.append(base)
            continue
        base.update(score=math.fsum(r["points"] for r in items),
                    max_score=math.fsum(r["possible"] for r in items))
        for item in items:
            records.append(dict(base, question_index=item["number"], domain=item["domain"] or "",
                                subdomain=item["subdomain"] or "", points=item["points"],
                                possible=item["possible"]))
    return records


def trainer_records(cohort, staff_codes, *, logins):
    """One bounded query. Historical results survive assignment/account closure."""
    with _reader(trainer=True) as (read, pg):
        if not cohort or isinstance(logins, str):
            return []
        selected = tuple(dict.fromkeys(login for login in logins if login))
        if not selected:
            return []
        if pg:
            members, args = "a.login=ANY(?)", (cohort, list(selected))
        else:
            members, args = "a.login IN (" + ",".join("?" for _ in selected) + ")", (cohort, *selected)
        return _records(read, pg, staff_codes, trainer=True,
                        where="a.cohort=? AND " + members, args=args)


def learner_records(account):
    """Recheck the active account and its revision at the time of the grade read."""
    with _reader(trainer=False) as (read, pg):
        if (not account or account.get("continuation_only") or not account.get("paper_key")
                or not account.get("login") or not account.get("cohort") or type(account.get("revision")) is not int):
            return []
        slugs = read("SELECT DISTINCT exam FROM private.written_copies WHERE login=?",
                     (account["login"],))
        codes = {r["exam"]: enrolment.written_token(account, r["exam"]) for r in slugs}
        return _records(read, pg, codes, trainer=False,
                        where="a.login=? AND a.cohort=? AND a.active=1 AND a.revision=? "
                              "AND ? BETWEEN g.starts AND g.results_until",
                        args=(account["login"], account["cohort"], account["revision"],
                              enrolment.today().isoformat()), activities=account.get("activities", ()))
