"""Published and pending written papers in the trainer's ordinary history.

Use the dashboard's read-only connection and capability checks. In particular,
do not call submissions()/staff_copy(): these can close other expired papers.
"""
import hmac
import math

from utils import enrolment, progress_written as projection, written_exam as exam
from utils.written_labels import trainer_labels


def _tables(read, pg):
    """A fresh local database need not have written exams or enrolment yet."""
    tables = ("written_exams", "written_copies", "enrol_accounts", "written_timing")
    if pg:
        fields = ", ".join(f"to_regclass('private.{name}') IS NOT NULL AS {name}" for name in tables)
        row = read("SELECT " + fields)[0]
        return {name for name in tables if row[name]}
    return {r["name"] for r in read("SELECT name FROM sqlite_master WHERE type='table'")}


def trainer_choices(staff_codes):
    """Only subject labels and unlocking state; no trainee identities or counts."""
    with projection._reader(trainer=True) as (read, pg):
        if not {"written_exams", "written_copies"} <= _tables(read, pg):
            return []
        auth, params = projection._access(staff_codes)
        rows = read(auth + """
            SELECT e.slug,e.title,k.slug IS NOT NULL AS unlocked
            FROM private.written_exams e
            LEFT JOIN allowed k ON k.slug=e.slug AND k.proof=e.staff_hash
            WHERE EXISTS (SELECT 1 FROM private.written_copies c
                          WHERE c.exam=e.slug AND c.state IN ('submitted','published'))
            ORDER BY e.title,e.slug
        """, params)
    unlocked = {r["slug"]: bool(r["unlocked"]) for r in rows}
    return [dict(slug=slug, title=label, unlocked=unlocked[slug])
            for slug, label in trainer_labels(rows).items()]


def _identity(row):
    # A paper created manually may share a login with a later enrolment.
    # The login belongs to the paper; attach account details only after
    # verifying that it really was issued to this account.
    if row["paper_key"]:
        expected = exam.digest(enrolment.written_token(row, row["slug"]))
        if hmac.compare_digest(expected, row["token_hash"]):
            return row["name"] or row["login"], row["cohort"]
    return row["login"], ""


def trainer_attempts(staff_codes):
    """One row per returned copy, independent of assignments and opening dates."""
    with projection._reader(trainer=True) as (read, pg):
        if not staff_codes:
            return []
        tables = _tables(read, pg)
        if not {"written_exams", "written_copies"} <= tables:
            return []
        account = "enrol_accounts" in tables
        fields = "a.name,a.cohort,a.paper_key,c.token_hash" if account else "NULL AS paper_key"
        join = "LEFT JOIN private.enrol_accounts a ON a.login=c.login" if account else ""
        auth, params = projection._access(staff_codes)
        scores = projection._POSTGRES if pg else projection._SQLITE
        rows = read(auth + f"""
            SELECT c.id,e.slug,e.title,c.login,c.state,c.submitted_at,c.published_at,{fields},
                   CASE WHEN c.state='published' AND c.published_at IS NOT NULL
                        THEN ({scores}) END AS items
            FROM private.written_copies c
            JOIN private.written_exams e ON e.slug=c.exam
            JOIN allowed k ON k.slug=e.slug AND k.proof=e.staff_hash
            {join}
            WHERE c.state IN ('submitted','published')
            ORDER BY COALESCE(c.published_at,c.submitted_at) DESC,c.id
        """, params)
    labels = trainer_labels({r["slug"]: r for r in rows}.values())
    attempts = []
    for row in rows:
        name, group = _identity(row)
        items = projection._validated(row["items"])
        submitted = projection._stamp(row["submitted_at"])
        published = projection._stamp(row["published_at"]) if items else None
        total = math.fsum(item["points"] for item in items) if items else None
        maximum = math.fsum(item["possible"] for item in items) if items else None
        attempts.append(dict(
            id=row["id"], kind="written", slug=row["slug"], quiz_id=row["slug"],
            quiz_title=labels[row["slug"]], learner_email=row["login"],
            learner_name=name, group_name=group,
            state="published" if published else "submitted",
            created_at=published or submitted, finished_at=submitted, published_at=published,
            # The query has already authorized this paper. Retain only the
            # published numerical projection for multi-row charts, never answers.
            breakdown=[dict(domain=item["domain"], subdomain=item["subdomain"],
                            is_correct=item["points"] == item["possible"], question_type="written",
                            score=item["points"], max_points=item["possible"])
                       for item in items] if published else [],
            score=total, max_score=maximum, percentage=round(100 * total / maximum, 1) if items else None,
        ))
    return attempts


def trainer_paper(staff_codes, slug, copy_id):
    """Read exactly one published report; recheck authorisation in the same query."""
    denied = exam.ExamError("Ce résultat publié n’est pas accessible pour cette épreuve.")
    with projection._reader(trainer=True) as (read, pg):
        code = staff_codes.get(slug)
        if not isinstance(code, str) or not code.strip():
            raise denied
        timed = exam.timed(slug)
        tables = _tables(read, pg)
        if not {"written_exams", "written_copies"} <= tables or (timed and "written_timing" not in tables):
            raise denied
        # Only the previous, untimed format uses a separate published model
        # correction. New subjects keep it private, exactly as in learner_copy.
        fields = "t.started_at,t.deadline,t.submission_mode" if timed else "e.correction"
        join = "JOIN private.written_timing t ON t.copy_id=c.id" if timed else ""
        rows = read(f"""
            SELECT c.id,c.login,c.state,c.answers,c.marks,c.submitted_at,c.published_at,
                   e.slug,e.title,e.questions,{fields}
            FROM private.written_copies c
            JOIN private.written_exams e ON e.slug=c.exam
            {join}
            WHERE e.slug=? AND e.staff_hash=? AND c.id=?
              AND c.state='published' AND c.published_at IS NOT NULL
        """, (slug, exam.digest(code), copy_id))
    if not rows:
        raise denied
    paper = exam._unpack(rows[0])
    if timed:
        paper["opinion"] = paper["marks"].pop("_opinion", None)
        if not paper["opinion"]:
            raise denied
    return paper
