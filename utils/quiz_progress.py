"""Private, resumable attempts. Never send a complete snapshot to a component.

The caller supplies the authenticated learner and checks current activity rights.
Only a final submission writes grades. A draft belongs to one attempt; replacing
or clearing an answer never changes that attempt's original question set.
"""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
from functools import lru_cache
import json

from utils import db_runtime as db


class Conflict(ValueError):
    """The draft is missing, owned by someone else, already finished or newer."""

    def __init__(self, message="Cette tentative a changé ou n’est plus disponible. Recharge ta progression."):
        super().__init__(message)


def enabled():
    return (db.get_setting("QUIZ_RESUME_ENABLED", "0") or "").strip().lower() in {"1", "true", "yes", "on"}


def _encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _private_context(trainer=False):
    expected = "formation_bilans" if trainer else "formation_stagiaires"
    if db._record_schema.get() != expected:
        raise PermissionError("Contexte de formation privé requis.")


@lru_cache(maxsize=8)
def _sqlite_schema(path):
    with closing(db.get_sqlite_connection()) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS quiz_progress (
                attempt_id INTEGER PRIMARY KEY REFERENCES quiz_attempts(id) ON DELETE CASCADE,
                learner_id INTEGER NOT NULL REFERENCES learners(id) ON DELETE CASCADE,
                activity TEXT NOT NULL, snapshot TEXT NOT NULL,
                total INTEGER NOT NULL CHECK (total > 0),
                position INTEGER NOT NULL DEFAULT 0 CHECK (position >= 0 AND position < total),
                entries TEXT NOT NULL DEFAULT '{}',
                revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                UNIQUE (learner_id, activity)
            )
        """)


def _execute(conn, pg, sql, params=()):
    # No public fallback, even when PostgreSQL search_path includes public.
    sql = sql.replace("private.", "formation_stagiaires." if pg else "")
    return conn.execute(sql.replace("?", "%s") if pg else sql, params)


@contextmanager
def _db(*, write=False, trainer=False):
    pg = db.get_database_mode() == "postgres"
    if pg:
        _private_context(trainer)
    else:
        _sqlite_schema(str(db.get_sqlite_path()))
    with db.get_connection() if pg else closing(db.get_sqlite_connection()) as conn:
        if write and not pg:
            conn.execute("BEGIN IMMEDIATE")
        yield conn, pg
        if write:
            conn.commit()


_SOURCE = """
    FROM private.quiz_progress p
    JOIN private.quiz_attempts a ON a.id=p.attempt_id AND a.learner_id=p.learner_id
"""
_FULL = "SELECT p.attempt_id,p.activity,p.snapshot,p.entries,p.position,p.revision,p.updated_at,a.finished_at " + _SOURCE


def _unpack(row):
    if row is None:
        return None
    data = dict(row)
    data.pop("finished_at", None)
    data["quiz"] = json.loads(data.pop("snapshot"))
    if isinstance(data["entries"], str):
        data["entries"] = json.loads(data["entries"])
    if isinstance(data["updated_at"], datetime):
        data["updated_at"] = data["updated_at"].astimezone(timezone.utc).isoformat()
    return data


def begin(learner_id, activity, quiz_id, quiz):
    """Start once, or reopen the snapshot even if a newer quiz is now available."""
    if not ((activity in ("pre", "bank") and quiz_id is None)
            or (type(quiz_id) is int and quiz_id > 0 and activity == f"quiz:{quiz_id}")):
        raise ValueError("Activité incorrecte.")
    with _db(write=True) as (conn, pg):
        # Serialize first launches *before* inserting an attempt. An advisory
        # lock on the caller's browser or a SELECT on an empty draft won't do.
        owner = _execute(conn, pg, "SELECT id FROM private.learners WHERE id=?" +
                         (" FOR UPDATE" if pg else ""), (learner_id,)).fetchone()
        if owner is None:
            raise Conflict()
        where = " WHERE p.learner_id=? AND p.activity=?"
        current = _execute(conn, pg, _FULL + where, (learner_id, activity)).fetchone()
        if current:
            if current["finished_at"] is None:
                return _unpack(current)
            # During a rollback the pre-assessment may have been submitted via
            # the legacy writer. Remove only its now-obsolete draft, not its grade.
            _execute(conn, pg, "DELETE FROM private.quiz_progress WHERE attempt_id=? AND learner_id=?",
                     (current["attempt_id"], learner_id))
        questions = quiz.get("questions")
        if not isinstance(questions, list) or not questions or not quiz.get("quiz_title"):
            raise ValueError("Questionnaire indisponible.")
        snapshot = _encode(quiz)
        attempt_id = _execute(conn, pg, """
            INSERT INTO private.quiz_attempts(learner_id,quiz_id,quiz_title) VALUES (?,?,?) RETURNING id
        """, (learner_id, quiz_id, quiz["quiz_title"])).fetchone()["id"]
        row = _execute(conn, pg, """
            INSERT INTO private.quiz_progress(attempt_id,learner_id,activity,snapshot,total)
            VALUES (?,?,?,?,?) RETURNING attempt_id,activity,entries,position,revision,updated_at
        """, (attempt_id, learner_id, activity, snapshot, len(questions))).fetchone()
        return _unpack({**dict(row), "snapshot": snapshot})


def load(learner_id, attempt_id, activity):
    with _db() as (conn, pg):
        row = _execute(conn, pg, _FULL + """ WHERE a.finished_at IS NULL
                       AND p.learner_id=? AND p.attempt_id=? AND p.activity=?""",
                       (learner_id, attempt_id, activity)).fetchone()
        return _unpack(row)


def _summary(learner_id=None, activities=(), *, trainer=False):
    with _db(trainer=trainer) as (conn, pg):
        count = "jsonb_object_keys(p.entries)" if pg else "json_each(p.entries)"
        cols = "p.attempt_id,p.activity,p.total,p.position,p.revision,p.updated_at,a.quiz_title AS title"
        if trainer:
            cols += ",l.name AS learner_name,l.group_name"
            join = "JOIN private.learners l ON l.id=p.learner_id"
            where, params = "", ()
        else:
            join = ""
            where = "AND p.learner_id=? AND p.activity IN (" + ",".join("?" for _ in activities) + ")"
            params = (learner_id, *activities)
        rows = _execute(conn, pg, f"""
            SELECT {cols},(SELECT COUNT(*) FROM {count}) AS count
            FROM private.quiz_progress p
            JOIN private.quiz_attempts a ON a.id=p.attempt_id AND a.learner_id=p.learner_id
            {join}
            WHERE a.finished_at IS NULL {where}
            ORDER BY p.updated_at DESC,p.attempt_id DESC
        """, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            if pg:
                item["updated_at"] = item["updated_at"].astimezone(timezone.utc).isoformat()
            result.append(item)
        return result


def list_open(learner_id, activities):
    """List only activities currently accessible to this learner, never keys or answers."""
    return _summary(learner_id, tuple(activities)) if activities else []


def list_open_for_trainer():
    return _summary(trainer=True)


# The revision check is on the write itself: two tabs cannot both successfully
# save or finish against one revision. No snapshot read on the checkpoint path.
_CURRENT = """
    WHERE learner_id=? AND attempt_id=? AND revision=?
    AND EXISTS (SELECT 1 FROM private.quiz_attempts a
                WHERE a.id=quiz_progress.attempt_id AND a.learner_id=quiz_progress.learner_id
                AND a.finished_at IS NULL)
"""


def _identity(learner_id, attempt_id, revision):
    if type(revision) is not int or not 0 <= revision < 2**63 - 1:
        raise Conflict()
    return learner_id, attempt_id, revision


def checkpoint(learner_id, attempt_id, revision, changes, position):
    """Replace only the changed indices (zero-based decimal strings); None means removal."""
    identity = _identity(learner_id, attempt_id, revision)
    if type(position) is not int or not 0 <= position < 2**31 or not isinstance(changes, dict):
        raise ValueError("Position ou réponses invalides.")
    highest = position
    for key in changes:
        if not (isinstance(key, str) and len(key) <= 9 and key.isdecimal() and key == str(int(key))):
            raise ValueError("Numéro de question invalide.")
        highest = max(highest, int(key))
    additions = {k: v for k, v in changes.items() if v is not None}
    removals = [k for k, v in changes.items() if v is None]
    if db.get_database_mode() == "postgres":
        _private_context()
        # One schema-qualified atomic statement, including the version check.
        # Avoid an additional remote SELECT and COMMIT on every saved answer.
        with db._get_postgres_pool().connection() as conn:
            previous = conn.autocommit
            conn.autocommit = True
            try:
                row = _execute(conn, True, """
                    UPDATE private.quiz_progress SET
                        entries=(entries - ?::text[]) || ?::jsonb,
                        position=?, revision=revision+1, updated_at=clock_timestamp()
                """ + _CURRENT + " AND total>? RETURNING revision",
                    (removals, _encode(additions), position, *identity, highest)).fetchone()
            finally:
                conn.autocommit = previous
    else:
        with _db(write=True) as (conn, pg):
            # json_patch would merge nested objects rather than replace them.
            def apply(raw):
                entries = json.loads(raw)
                for k in removals:
                    entries.pop(k, None)
                entries.update(additions)
                return _encode(entries)

            conn.create_function("apply_changes", 1, apply)
            row = _execute(conn, pg, """
                UPDATE quiz_progress SET entries=apply_changes(entries),
                    position=?, revision=revision+1, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
            """ + _CURRENT + " AND total>? RETURNING revision", (position, *identity, highest)).fetchone()
    if not row:
        raise Conflict()
    return row["revision"]


def before_finish(conn, learner_id, attempt_id, revision):
    """Inside the result writer's transaction: on failure the draft rolls back too."""
    pg = db.get_database_mode() == "postgres"
    if pg:
        _private_context()
    removed = _execute(conn, pg, "DELETE FROM private.quiz_progress " + _CURRENT,
                       _identity(learner_id, attempt_id, revision))
    if removed.rowcount != 1:
        raise Conflict()


def restart(learner_id, attempt_id, revision):
    """Explicit abandon. Never delete an attempt, grade or answer history."""
    with _db(write=True) as (conn, _):
        before_finish(conn, learner_id, attempt_id, revision)
