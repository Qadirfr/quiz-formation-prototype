from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Dict, List, Optional

from utils.db_runtime import get_connection, get_database_mode


def _pg() -> bool:
    return get_database_mode() == "postgres"


def _row(row: Any) -> Dict[str, Any]:
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    return dict(row)


def _json_db(value: Any) -> Any:
    if _pg():
        from psycopg.types.json import Jsonb
        return Jsonb(value)
    return json.dumps(value, ensure_ascii=False)


def _json_load(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except Exception:
        return value


def _fetchall(sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
    with get_connection(catalog=True) as conn:
        if _pg():
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return [_row(r) for r in cur.fetchall()]
        rows = conn.execute(sql, params).fetchall()
        return [_row(r) for r in rows]


def init_db() -> None:
    init_quiz_db()


def init_quiz_db() -> None:
    init_quiz_history_db()


@lru_cache(maxsize=1)
def init_quiz_history_db() -> None:
    if _pg():
        with get_connection(catalog=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS saved_quizzes (
                        id bigserial PRIMARY KEY,
                        title text NOT NULL,
                        module text,
                        difficulty text,
                        question_count integer NOT NULL DEFAULT 0,
                        quiz_json jsonb NOT NULL,
                        source_preview text,
                        created_at timestamptz NOT NULL DEFAULT now()
                    )
                """)
            conn.commit()
        return

    with get_connection(catalog=True) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS saved_quizzes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                module TEXT,
                difficulty TEXT,
                question_count INTEGER NOT NULL DEFAULT 0,
                quiz_json TEXT NOT NULL,
                source_preview TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()


def save_quiz(
    quiz: Dict[str, Any],
    title: str = "",
    module: str = "",
    difficulty: str = "",
    source_preview: str = "",
) -> int:
    init_quiz_history_db()
    quiz = dict(quiz)
    quiz.pop("presentation_history", None)  # A new quiz has no earlier attempts.
    quiz_title = title or quiz.get("quiz_title", "") or "Quiz sans titre"
    question_count = len(quiz.get("questions", []) or [])

    if _pg():
        with get_connection(catalog=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO saved_quizzes (
                        title, module, difficulty, question_count, quiz_json, source_preview
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                """, (
                    quiz_title,
                    module,
                    difficulty,
                    question_count,
                    _json_db(quiz),
                    source_preview,
                ))
                row = cur.fetchone()
            conn.commit()
        return int(row["id"])

    with get_connection(catalog=True) as conn:
        cursor = conn.execute("""
            INSERT INTO saved_quizzes (
                title, module, difficulty, question_count, quiz_json, source_preview
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            quiz_title,
            module,
            difficulty,
            question_count,
            json.dumps(quiz, ensure_ascii=False),
            source_preview,
        ))
        conn.commit()
        return int(cursor.lastrowid)


def list_saved_quizzes(limit: int = 200) -> List[Dict[str, Any]]:
    init_quiz_history_db()
    if _pg():
        sql = """
            SELECT
                id, title, module, difficulty, question_count,
                source_preview, created_at
            FROM saved_quizzes
            ORDER BY created_at DESC, id DESC
            LIMIT %s
        """
        return _fetchall(sql, (limit,))

    sql = """
        SELECT
            id, title, module, difficulty, question_count,
            source_preview, created_at
        FROM saved_quizzes
        ORDER BY datetime(created_at) DESC, id DESC
        LIMIT ?
    """
    return _fetchall(sql, (limit,))


def list_saved_quizzes_with_content(limit: int = 500) -> List[Dict[str, Any]]:
    """Retourne les quiz sauvegardés avec leur contenu JSON pour audit en lecture seule."""
    init_quiz_history_db()

    if _pg():
        rows = _fetchall(
            """
            SELECT
                id, title, module, difficulty, question_count,
                quiz_json, source_preview, created_at
            FROM saved_quizzes
            ORDER BY created_at DESC, id DESC
            LIMIT %s
            """,
            (int(limit),),
        )
    else:
        rows = _fetchall(
            """
            SELECT
                id, title, module, difficulty, question_count,
                quiz_json, source_preview, created_at
            FROM saved_quizzes
            ORDER BY datetime(created_at) DESC, id DESC
            LIMIT ?
            """,
            (int(limit),),
        )

    result: List[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["quiz_json"] = _json_load(item.get("quiz_json")) or {}
        result.append(item)
    return result


def find_cdpo_pilot_quizzes():
    """Charge uniquement les quiz CDPO de 20 questions pour reconnaître les cas de l'essai."""
    init_quiz_history_db()
    mark = "%s" if _pg() else "?"
    rows = _fetchall(f"""
        SELECT quiz_json FROM saved_quizzes
        WHERE question_count = 20 AND CAST(quiz_json AS TEXT) LIKE {mark}
        ORDER BY id DESC
    """, ('%"CDPO-PRE-M-01"%',))
    return [_json_load(row["quiz_json"]) or {} for row in rows]


def load_quiz(quiz_id: int) -> Optional[Dict[str, Any]]:
    init_quiz_history_db()
    if _pg():
        with get_connection(catalog=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT quiz_json FROM saved_quizzes WHERE id = %s", (quiz_id,))
                row = cur.fetchone()
        if not row:
            return None
        return _json_load(row["quiz_json"])

    with get_connection(catalog=True) as conn:
        row = conn.execute("SELECT quiz_json FROM saved_quizzes WHERE id = ?", (quiz_id,)).fetchone()
    if not row:
        return None
    return _json_load(row["quiz_json"])


def get_saved_quiz(quiz_id: int) -> Optional[Dict[str, Any]]:
    return load_quiz(quiz_id)


_PRESENTATION_FIELDS = ("question", "explanation", "presentation_image")


def save_question_presentation(
    quiz_id, index, original_question, updated_question, *, response_edits=None, answer_indices=None,
    feedback_edits=None, labels=None, additions=None, context_edits=None
):
    """Apply edits and optional additions to one question. The input text precedes additions."""
    from utils.cdpo_preassessment import is_prepared_pilot
    from utils.choice_labels import choice_labels
    from utils.generic_display_context import with_generic_context
    from utils.quiz_answer_edit import update_responses
    from utils.domain_player import reader
    from utils.question_display import normalized_display

    if not isinstance(updated_question.get("question"), str) or not updated_question["question"].strip():
        raise ValueError("Saisis un énoncé avant d’enregistrer.")
    if not isinstance(index, int) or index < 0:
        raise ValueError("La question sélectionnée est invalide.")
    init_quiz_history_db()
    pg = _pg()
    mark = "%s" if pg else "?"
    with get_connection(catalog=True) as conn:
        if not pg:
            conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            f"SELECT quiz_json FROM saved_quizzes WHERE id = {mark}" + (" FOR UPDATE" if pg else ""),
            (quiz_id,),
        ).fetchone()
        if not row:
            return False
        quiz = _json_load(row["quiz_json"])
        questions = quiz.get("questions", [])
        if index >= len(questions) or questions[index] != original_question:
            return False
        current = questions[index]
        pilot = is_prepared_pilot(quiz)
        if labels is None:
            labels = choice_labels(updated_question, is_pilot=pilot) or None
        presentation = dict(current)
        for key in _PRESENTATION_FIELDS:
            if updated_question.get(key) is None:
                presentation.pop(key, None)
            else:
                presentation[key] = updated_question[key]
        if updated_question.get("display") != current.get("display"):
            layout = normalized_display(updated_question.get("display"), strict=True)
            if layout:
                presentation["display"] = layout
            else:
                presentation.pop("display", None)
        if context_edits is not None:
            if pilot:
                raise ValueError("Renseigne le contexte du pré-assessment dans les réglages d’affichage.")
            presentation = with_generic_context(presentation, context_edits)
        mode = reader(quiz)
        if "decision" in current or "decision" in updated_question:
            from utils.decision_editor import eligible
            if eligible(quiz, current, mode, pilot):
                if "decision" in updated_question:
                    from utils.decision_mode import validate_config
                    validate_config(updated_question["decision"])
                    presentation["decision"] = updated_question["decision"]
                else:
                    presentation.pop("decision", None)
            elif updated_question.get("decision") != current.get("decision"):
                raise ValueError("La mise en situation est réservée aux QCM à choix unique des ateliers.")
        if (mode == "atelier" and "remediation" in updated_question
                and updated_question["remediation"] != current.get("remediation")):
            if not isinstance(updated_question["remediation"], str):
                raise ValueError("Vérifie le texte de la rubrique « Pour progresser ».")
            presentation["remediation"] = updated_question["remediation"]
        if mode == "invalid" and current.get("training_mode") in ("multiple", "sort"):
            raise ValueError("L’atelier est incomplet. Vérifie les modalités avant d’enregistrer le corrigé.")
        draft = update_responses(
            presentation, pilot=pilot, atelier=mode == "atelier", labels=labels, response_edits=response_edits,
            answer_indices=answer_indices, feedback_edits=feedback_edits, additions=additions,
        )
        changed = [key for key in current.keys() | draft.keys() if current.get(key) != draft.get(key)]
        if not changed:
            return True

        # A CDPO attempt can resume on another worker. Store only the changed
        # fields, once per edit, to reconstruct the presentation at its start.
        if pilot:
            now = datetime.now(timezone.utc)
            if pg:
                now = conn.execute("SELECT clock_timestamp() AS ts").fetchone()["ts"]
            quiz.setdefault("presentation_history", []).append({
                "at": now.isoformat(), "case_id": current["case_id"],
                "previous": {key: current.get(key) for key in changed},
            })
        questions[index] = draft
        if (mode == "atelier" and ("decision" in draft or "decision" in current)
                and reader(quiz) != "atelier"):
            raise ValueError("Cette modification changerait le lecteur de l’atelier. Vérifie sa configuration.")
        conn.execute(f"UPDATE saved_quizzes SET quiz_json = {mark} WHERE id = {mark}", (_json_db(quiz), quiz_id))
        conn.commit()
        return True


def quiz_at_attempt_start(quiz, started_at):
    """Restore the wording, correction and illustration visible at the start."""
    changes = quiz.get("presentation_history") or []
    if not started_at or not changes:
        return quiz
    start = started_at if isinstance(started_at, datetime) else datetime.fromisoformat(started_at)
    if start.tzinfo is None:  # SQLite timestamps are UTC.
        start = start.replace(tzinfo=timezone.utc)
    questions = [dict(q) for q in quiz["questions"]]
    by_case = {q["case_id"]: q for q in questions}
    for edit in reversed(changes):
        if datetime.fromisoformat(edit["at"]) <= start:
            break
        question = by_case[edit["case_id"]]
        for key, value in edit["previous"].items():
            if value is None:
                question.pop(key, None)
            else:
                question[key] = value
    return {**quiz, "questions": questions}


def delete_quiz(quiz_id: int) -> None:
    init_quiz_history_db()
    if _pg():
        with get_connection(catalog=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM saved_quizzes WHERE id = %s", (quiz_id,))
            conn.commit()
        return

    with get_connection(catalog=True) as conn:
        conn.execute("DELETE FROM saved_quizzes WHERE id = ?", (quiz_id,))
        conn.commit()


def delete_saved_quiz(quiz_id: int) -> None:
    delete_quiz(quiz_id)


def export_quiz_json(quiz_id: int) -> str:
    quiz = load_quiz(quiz_id)
    return json.dumps(quiz or {}, ensure_ascii=False, indent=2)


def update_saved_quiz(
    quiz_id: int,
    quiz: Dict[str, Any],
    title: Optional[str] = None,
    module: Optional[str] = None,
    difficulty: Optional[str] = None,
    source_preview: Optional[str] = None,
) -> None:
    init_quiz_history_db()
    current_title = title or quiz.get("quiz_title", "") or "Quiz sans titre"
    question_count = len(quiz.get("questions", []) or [])

    if _pg():
        with get_connection(catalog=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE saved_quizzes
                    SET title = %s,
                        module = COALESCE(%s, module),
                        difficulty = COALESCE(%s, difficulty),
                        question_count = %s,
                        quiz_json = %s,
                        source_preview = COALESCE(%s, source_preview)
                    WHERE id = %s
                """, (
                    current_title,
                    module,
                    difficulty,
                    question_count,
                    _json_db(quiz),
                    source_preview,
                    quiz_id,
                ))
            conn.commit()
        return

    with get_connection(catalog=True) as conn:
        conn.execute("""
            UPDATE saved_quizzes
            SET title = ?,
                module = COALESCE(?, module),
                difficulty = COALESCE(?, difficulty),
                question_count = ?,
                quiz_json = ?,
                source_preview = COALESCE(?, source_preview)
            WHERE id = ?
        """, (
            current_title,
            module,
            difficulty,
            question_count,
            json.dumps(quiz, ensure_ascii=False),
            source_preview,
            quiz_id,
        ))
        conn.commit()
