from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Dict, List, Optional

from utils.db_runtime import get_connection, get_database_mode
from utils.question_display import with_correction_highlights


def _pg() -> bool:
    return get_database_mode() == "postgres"


def _row(row: Any) -> Dict[str, Any]:
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    return dict(row)


def _json_value(value: Any) -> Any:
    if _pg():
        from psycopg.types.json import Jsonb
        return Jsonb(value)
    return json.dumps(value, ensure_ascii=False)


def _json_display(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _fetchall(sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        if _pg():
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return [_row(r) for r in cur.fetchall()]
        rows = conn.execute(sql, params).fetchall()
        return [_row(r) for r in rows]


@lru_cache(maxsize=1)
def init_learner_db() -> None:
    if _pg():
        with get_connection(catalog=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS learners (
                        id bigserial PRIMARY KEY,
                        name text NOT NULL,
                        email text NOT NULL UNIQUE,
                        group_name text,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS quiz_attempts (
                        id bigserial PRIMARY KEY,
                        learner_id bigint NOT NULL REFERENCES learners(id) ON DELETE CASCADE,
                        quiz_id bigint,
                        quiz_title text NOT NULL,
                        started_at timestamptz NOT NULL DEFAULT now(),
                        finished_at timestamptz,
                        score numeric NOT NULL DEFAULT 0,
                        max_score numeric NOT NULL DEFAULT 0,
                        percentage numeric NOT NULL DEFAULT 0,
                        recommended_level text,
                        manual_count integer NOT NULL DEFAULT 0
                    )
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS learner_answers (
                        id bigserial PRIMARY KEY,
                        attempt_id bigint NOT NULL REFERENCES quiz_attempts(id) ON DELETE CASCADE,
                        question_index integer NOT NULL,
                        question_type text,
                        question_text text,
                        user_answer_json jsonb,
                        correct_answer_json jsonb,
                        is_correct boolean,
                        score numeric NOT NULL DEFAULT 0,
                        domain text,
                        subdomain text,
                        learning_objective text,
                        concept_evaluated text,
                        cognitive_level text,
                        competency text,
                        explanation text,
                        selected_feedback text,
                        correct_feedback text,
                        remediation text,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )
                """)
                cur.execute(
                    "ALTER TABLE learner_answers "
                    "ADD COLUMN IF NOT EXISTS question_snapshot_json jsonb"
                )
            conn.commit()
        return

    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS learners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                group_name TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                learner_id INTEGER NOT NULL,
                quiz_id INTEGER,
                quiz_title TEXT NOT NULL,
                started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                finished_at TEXT,
                score REAL NOT NULL DEFAULT 0,
                max_score REAL NOT NULL DEFAULT 0,
                percentage REAL NOT NULL DEFAULT 0,
                recommended_level TEXT,
                manual_count INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (learner_id) REFERENCES learners(id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS learner_answers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                attempt_id INTEGER NOT NULL,
                question_index INTEGER NOT NULL,
                question_type TEXT,
                question_text TEXT,
                user_answer_json TEXT,
                correct_answer_json TEXT,
                is_correct INTEGER,
                score REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id)
            )
        """)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(learner_answers)").fetchall()}
        extras = {
            "domain": "TEXT",
            "subdomain": "TEXT",
            "learning_objective": "TEXT",
            "concept_evaluated": "TEXT",
            "cognitive_level": "TEXT",
            "competency": "TEXT",
            "explanation": "TEXT",
            "selected_feedback": "TEXT",
            "correct_feedback": "TEXT",
            "remediation": "TEXT",
            "question_snapshot_json": "TEXT",
        }
        for name, typ in extras.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE learner_answers ADD COLUMN {name} {typ}")
        conn.commit()


def create_or_get_learner(name: str, email: str, group_name: str = "") -> Dict[str, Any]:
    init_learner_db()
    clean_email = email.strip().lower()
    clean_name = name.strip()
    clean_group = group_name.strip()

    if _pg():
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO learners (name, email, group_name)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (email)
                    DO UPDATE SET name = EXCLUDED.name, group_name = EXCLUDED.group_name
                    RETURNING id, name, email, group_name, created_at
                """, (clean_name, clean_email, clean_group))
                row = cur.fetchone()
            conn.commit()
        return _row(row)

    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, name, email, group_name, created_at FROM learners WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE learners SET name = ?, group_name = ? WHERE id = ?",
                (clean_name, clean_group, row["id"]),
            )
            conn.commit()
            row = conn.execute(
                "SELECT id, name, email, group_name, created_at FROM learners WHERE id = ?",
                (row["id"],),
            ).fetchone()
            return dict(row)

        cursor = conn.execute(
            "INSERT INTO learners (name, email, group_name) VALUES (?, ?, ?)",
            (clean_name, clean_email, clean_group),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, name, email, group_name, created_at FROM learners WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return dict(row)


def start_attempt(learner_id: int, quiz_id: Optional[int], quiz_title: str) -> int:
    init_learner_db()
    if _pg():
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO quiz_attempts (learner_id, quiz_id, quiz_title)
                    VALUES (%s, %s, %s)
                    RETURNING id
                """, (learner_id, quiz_id, quiz_title))
                row = cur.fetchone()
            conn.commit()
        return int(row["id"])

    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO quiz_attempts (learner_id, quiz_id, quiz_title) VALUES (?, ?, ?)",
            (learner_id, quiz_id, quiz_title),
        )
        conn.commit()
        return int(cursor.lastrowid)


def _answer_values(
    attempt_id: int,
    question_index: int,
    question: Dict[str, Any],
    user_answer: Any,
    correct_answer: Any,
    is_correct: Optional[bool],
    score: float,
    selected_feedback: str = "",
    correct_feedback: str = "",
) -> tuple:
    is_correct_db = None if is_correct is None else (bool(is_correct) if _pg() else (1 if is_correct else 0))
    return (
        attempt_id,
        question_index,
        question.get("type", ""),
        question.get("question", ""),
        _json_value(user_answer),
        _json_value(correct_answer),
        is_correct_db,
        float(score),
        question.get("domain", "") or question.get("domaine", ""),
        question.get("subdomain", "") or question.get("sous_domaine", ""),
        question.get("learning_objective", "") or question.get("objectif_pedagogique", ""),
        question.get("concept_evaluated", ""),
        question.get("cognitive_level", "") or question.get("niveau_cognitif", ""),
        question.get("competency", "") or question.get("competence", ""),
        question.get("explanation", ""),
        selected_feedback,
        correct_feedback,
        question.get("remediation", "") or question.get("piste_de_revision", ""),
        _json_value(question),
    )


def _insert_answer_sql():
    placeholder = "%s" if _pg() else "?"
    return """
        INSERT INTO learner_answers (
            attempt_id, question_index, question_type, question_text,
            user_answer_json, correct_answer_json, is_correct, score,
            domain, subdomain, learning_objective, concept_evaluated,
            cognitive_level, competency, explanation, selected_feedback,
            correct_feedback, remediation, question_snapshot_json
        ) VALUES (""" + ", ".join([placeholder] * 19) + ")"


def save_attempt_result(
    attempt_id: int,
    question_index: int,
    question: Dict[str, Any],
    user_answer: Any,
    correct_answer: Any,
    is_correct: Optional[bool],
    score: float,
    selected_feedback: str = "",
    correct_feedback: str = "",
) -> None:
    init_learner_db()
    values = _answer_values(attempt_id, question_index, question, user_answer,
                            correct_answer, is_correct, score, selected_feedback, correct_feedback)
    with get_connection() as conn:
        conn.execute(_insert_answer_sql(), values)
        conn.commit()


def start_or_resume_learner_attempt(learner_id, quiz_title):
    init_learner_db()
    pg = _pg()
    mark = "%s" if pg else "?"
    with get_connection() as conn:
        if pg:
            conn.execute("SELECT id FROM learners WHERE id = %s FOR UPDATE", (learner_id,))
        else:
            conn.execute("BEGIN IMMEDIATE")
        # A legacy pre-assessment must not take over a resumable draft when
        # the feature is switched off. Installs without the migration still work.
        exclude_drafts = ""
        if pg:
            private = conn.execute(
                "SELECT CASE WHEN current_schema() = 'formation_stagiaires' THEN "
                "to_regclass('formation_stagiaires.quiz_progress') IS NOT NULL ELSE false END AS ok"
            ).fetchone()["ok"]
            if private:
                exclude_drafts = ("AND NOT EXISTS (SELECT 1 FROM formation_stagiaires.quiz_progress p "
                                  "WHERE p.attempt_id = qa.id) ")
        elif conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='quiz_progress'").fetchone():
            exclude_drafts = "AND NOT EXISTS (SELECT 1 FROM quiz_progress p WHERE p.attempt_id = qa.id) "
        row = conn.execute(
            f"SELECT qa.id FROM quiz_attempts qa WHERE learner_id = {mark} AND quiz_title = {mark} "
            "AND quiz_id IS NULL AND finished_at IS NULL " + exclude_drafts + "ORDER BY qa.id DESC LIMIT 1",
            (learner_id, quiz_title),
        ).fetchone()
        if row:
            return int(row["id"])
        if pg:
            cursor = conn.execute(
                "INSERT INTO quiz_attempts (learner_id, quiz_title) VALUES (%s, %s) RETURNING id",
                (learner_id, quiz_title),
            )
        else:
            cursor = conn.execute(
                "INSERT INTO quiz_attempts (learner_id, quiz_title, started_at) VALUES (?, ?, ?)",
                (learner_id, quiz_title, datetime.now(timezone.utc).isoformat(sep=" ")),
            )
        attempt_id = cursor.fetchone()["id"] if pg else cursor.lastrowid
        conn.commit()
        return int(attempt_id)


def submit_graded_attempt(attempt_id, learner_id, quiz_title, results, level_for_percentage, *, revision=None, timed=False):
    """Enregistre le bilan et toutes ses réponses dans une même transaction."""
    init_learner_db()
    pg = _pg()
    mark = "%s" if pg else "?"
    where = f"WHERE id = {mark} AND learner_id = {mark} AND quiz_title = {mark}"
    identity = (attempt_id, learner_id, quiz_title)
    with get_connection() as conn:
        if not pg:
            conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT finished_at FROM quiz_attempts " + where
                           + (" FOR UPDATE" if pg else ""), identity).fetchone()
        if row is None:
            raise ValueError("Cette tentative ne correspond pas au test en cours.")
        if row["finished_at"] is None:
            if revision is not None:
                from utils.quiz_progress import before_finish
                before_finish(conn, learner_id, attempt_id, revision, timed=timed)
            values = [_answer_values(attempt_id=attempt_id, **{
                k: v for k, v in item.items() if k != "scorable"
            }) for item in results]
            cursor = conn.cursor()
            try:
                cursor.executemany(_insert_answer_sql(), values)
            finally:
                cursor.close()
            # Keep the original denominator for legacy players. The new
            # mixed reader can also contain ungraded or manually marked items.
            scored, manual = results, 0
            if revision is not None:
                graded = [item for item in results if item.get("scorable", True) is not False]
                manual = sum(item["is_correct"] is None for item in graded)
                scored = [item for item in graded if item["is_correct"] is not None]
            score = sum(item["score"] for item in scored)
            percentage = round(100 * score / len(scored), 1) if scored else 0.0
            conn.execute(
                f"UPDATE quiz_attempts SET finished_at = CURRENT_TIMESTAMP, score = {mark}, "
                f"max_score = {mark}, percentage = {mark}, recommended_level = {mark}, manual_count = {mark} " + where,
                (score, len(scored), percentage, level_for_percentage(percentage), manual, *identity),
            )
        conn.commit()


def get_learner_attempt(attempt_id, learner_id):
    mark = "%s" if _pg() else "?"
    rows = _attempts(f"WHERE qa.id = {mark} AND qa.learner_id = {mark}", (attempt_id, learner_id), limit=1)
    return rows[0] if rows else None


def finish_attempt(
    attempt_id: int,
    score: float,
    max_score: float,
    percentage: float,
    recommended_level: str,
    manual_count: int = 0,
) -> None:
    init_learner_db()
    if _pg():
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE quiz_attempts
                    SET finished_at = now(),
                        score = %s,
                        max_score = %s,
                        percentage = %s,
                        recommended_level = %s,
                        manual_count = %s
                    WHERE id = %s
                """, (score, max_score, percentage, recommended_level, manual_count, attempt_id))
            conn.commit()
        return

    with get_connection() as conn:
        conn.execute("""
            UPDATE quiz_attempts
            SET finished_at = CURRENT_TIMESTAMP,
                score = ?,
                max_score = ?,
                percentage = ?,
                recommended_level = ?,
                manual_count = ?
            WHERE id = ?
        """, (score, max_score, percentage, recommended_level, manual_count, attempt_id))
        conn.commit()


def _attempts(where_sql: str = "", params: tuple = (), limit: int = 200) -> List[Dict[str, Any]]:
    if _pg():
        sql = f"""
            SELECT
                qa.id, qa.quiz_id, qa.quiz_title, qa.started_at, qa.finished_at,
                qa.score::float AS score,
                qa.max_score::float AS max_score,
                qa.percentage::float AS percentage,
                qa.recommended_level, qa.manual_count,
                qa.started_at AS created_at,
                l.name AS learner_name, l.email AS learner_email, l.group_name
            FROM quiz_attempts qa
            JOIN learners l ON l.id = qa.learner_id
            {where_sql}
            ORDER BY qa.started_at DESC, qa.id DESC
            LIMIT %s
        """
        return _fetchall(sql, (*params, limit))

    sql = f"""
        SELECT
            qa.id, qa.quiz_id, qa.quiz_title, qa.started_at, qa.finished_at,
            qa.score, qa.max_score, qa.percentage,
            qa.recommended_level, qa.manual_count,
            qa.started_at AS created_at,
            l.name AS learner_name, l.email AS learner_email, l.group_name
        FROM quiz_attempts qa
        JOIN learners l ON l.id = qa.learner_id
        {where_sql}
        ORDER BY datetime(qa.started_at) DESC, qa.id DESC
        LIMIT ?
    """
    return _fetchall(sql, (*params, limit))


def get_attempts_summary(limit: int = 200, *, completed_only: bool = False) -> List[Dict[str, Any]]:
    init_learner_db()
    return _attempts("WHERE qa.finished_at IS NOT NULL" if completed_only else "", limit=limit)


def get_attempts_for_learner_email(email: str, limit: int = 100, *, completed_only: bool = False) -> List[Dict[str, Any]]:
    init_learner_db()
    clean_email = email.strip().lower()
    where = "WHERE lower(l.email) = %s" if _pg() else "WHERE lower(l.email) = ?"
    if completed_only:
        where += " AND qa.finished_at IS NOT NULL"
    return _attempts(where, (clean_email,), limit)


def get_progress_answers_for_learner_email(
    email: str,
    limit: int = 5000,
) -> List[Dict[str, Any]]:
    """Retourne les réponses de toutes les tentatives terminées d'un apprenant.

    Une seule requête est utilisée afin d'éviter un aller-retour base par tentative
    lors de la construction de la vue globale de progression.
    """
    init_learner_db()
    clean_email = email.strip().lower()
    if not clean_email:
        return []

    if _pg():
        sql = """
            SELECT
                qa.id AS attempt_id,
                qa.quiz_id,
                qa.quiz_title,
                qa.started_at,
                qa.finished_at,
                qa.percentage::float AS attempt_percentage,
                la.question_index,
                la.question_type,
                la.is_correct,
                la.score::float AS score,
                la.domain,
                la.subdomain,
                la.learning_objective,
                la.concept_evaluated,
                la.cognitive_level,
                la.competency,
                la.remediation
            FROM quiz_attempts qa
            JOIN learners l ON l.id = qa.learner_id
            JOIN learner_answers la ON la.attempt_id = qa.id
            WHERE lower(l.email) = %s
              AND qa.finished_at IS NOT NULL
            ORDER BY qa.started_at ASC, qa.id ASC, la.question_index ASC
            LIMIT %s
        """
        rows = _fetchall(sql, (clean_email, int(limit)))
    else:
        sql = """
            SELECT
                qa.id AS attempt_id,
                qa.quiz_id,
                qa.quiz_title,
                qa.started_at,
                qa.finished_at,
                qa.percentage AS attempt_percentage,
                la.question_index,
                la.question_type,
                la.is_correct,
                la.score,
                la.domain,
                la.subdomain,
                la.learning_objective,
                la.concept_evaluated,
                la.cognitive_level,
                la.competency,
                la.remediation
            FROM quiz_attempts qa
            JOIN learners l ON l.id = qa.learner_id
            JOIN learner_answers la ON la.attempt_id = qa.id
            WHERE lower(l.email) = ?
              AND qa.finished_at IS NOT NULL
            ORDER BY datetime(qa.started_at) ASC, qa.id ASC, la.question_index ASC
            LIMIT ?
        """
        rows = _fetchall(sql, (clean_email, int(limit)))

    for item in rows:
        if item.get("is_correct") is not None:
            item["is_correct"] = bool(item["is_correct"])
        try:
            item["score"] = float(item.get("score") or 0)
        except Exception:
            item["score"] = 0.0

    return rows


def get_selected_progress_answers(
    attempt_ids, *, learner_email: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Projection de synthèse des seules tentatives terminées et sélectionnées.

    L'appelant fournit les identifiants de quiz autorisés dans sa vue et,
    côté stagiaire, le login authentifié (jamais une valeur fournie par le
    tableau). Aucun contenu de réponse ou de copie n'est chargé ici.
    """
    from contextlib import closing
    import sqlite3
    from utils import db_runtime, quiz_progress

    trainer = learner_email is None
    quiz_progress._private_context(trainer=trainer)
    if not trainer:
        if not isinstance(learner_email, str) or not learner_email.strip():
            return []
        learner_email = learner_email.strip().lower()

    # Validate before deduplication (True compares equal to the integer 1).
    unique = {}
    for ident in attempt_ids:
        if type(ident) is not int or not 0 < ident < 2**63:
            raise ValueError("Identifiant de tentative de quiz non valide.")
        unique[ident] = None
    ids = list(unique)
    if not ids:
        return []

    pg = _pg()
    if pg:
        # Never fall back to public tables when reading learner results.
        schema = "formation_bilans." if trainer else "formation_stagiaires."
        client = get_connection()
    else:
        schema = ""
        path = db_runtime.get_sqlite_path().resolve()
        if not path.is_file():
            return []
        client = closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True))

    mark = "%s" if pg else "?"
    owner = "" if trainer else f"AND l.email = {mark}"
    # Bound SQL parameters, not answer rows. Keep one connection for the whole
    # selection; even a large exam must contribute every question to its score.
    batch_size = 400
    rows = []
    with client as conn:
        if not pg:
            conn.row_factory = sqlite3.Row
            tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"quiz_attempts", "learners", "learner_answers"} <= tables:
                return []
        for start in range(0, len(ids), batch_size):
            batch = ids[start:start + batch_size]
            placeholders = ",".join([mark] * len(batch))
            sql = f"""
                SELECT qa.id AS attempt_id, qa.quiz_id, qa.quiz_title,
                       qa.started_at, qa.finished_at, qa.percentage AS attempt_percentage,
                       la.question_index, la.question_type, la.is_correct, la.score,
                       la.domain, la.subdomain, la.learning_objective, la.concept_evaluated,
                       la.cognitive_level, la.competency, la.remediation
                FROM {schema}quiz_attempts qa
                JOIN {schema}learners l ON l.id = qa.learner_id
                JOIN {schema}learner_answers la ON la.attempt_id = qa.id
                WHERE qa.finished_at IS NOT NULL AND qa.id IN ({placeholders}) {owner}
            """
            params = tuple(batch) if trainer else (*batch, learner_email)
            for record in conn.execute(sql, params):
                row = dict(record)
                if row["is_correct"] is not None:
                    row["is_correct"] = bool(row["is_correct"])
                row["score"] = float(row["score"] or 0)
                row["attempt_percentage"] = float(row["attempt_percentage"] or 0)
                rows.append(row)
    rows.sort(key=lambda r: (r["started_at"], r["attempt_id"], r["question_index"]))
    return rows


def get_attempt_answers(attempt_id: int) -> List[Dict[str, Any]]:
    init_learner_db()
    if _pg():
        sql = """
            SELECT
                id, question_index, question_type, question_text,
                user_answer_json, correct_answer_json, is_correct,
                score::float AS score,
                domain, subdomain, learning_objective, concept_evaluated,
                cognitive_level, competency, explanation,
                selected_feedback, correct_feedback, remediation,
                question_snapshot_json, created_at
            FROM learner_answers
            WHERE attempt_id = %s
            ORDER BY question_index ASC
        """
        rows = _fetchall(sql, (attempt_id,))
    else:
        sql = """
            SELECT
                id, question_index, question_type, question_text,
                user_answer_json, correct_answer_json, is_correct,
                score,
                domain, subdomain, learning_objective, concept_evaluated,
                cognitive_level, competency, explanation,
                selected_feedback, correct_feedback, remediation,
                question_snapshot_json, created_at
            FROM learner_answers
            WHERE attempt_id = ?
            ORDER BY question_index ASC
        """
        rows = _fetchall(sql, (attempt_id,))

    for item in rows:
        if item.get("is_correct") is not None:
            item["is_correct"] = bool(item["is_correct"])
        item["user_answer_json"] = _json_display(item.get("user_answer_json"))
        item["correct_answer_json"] = _json_display(item.get("correct_answer_json"))
        snapshot = item.get("question_snapshot_json")
        if isinstance(snapshot, str):
            try:
                snapshot = json.loads(snapshot)
            except Exception:
                snapshot = {}
        item["question_snapshot_json"] = snapshot if isinstance(snapshot, dict) else {}
    return [with_correction_highlights(item) for item in rows]
