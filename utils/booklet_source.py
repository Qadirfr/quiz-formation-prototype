"""Trainer-only historical QCM80 booklets. No catalogue lookup or schema bootstrap.

Call under the authenticated trainer's private context. Every detail request
checks the invitation and completed attempt again, regardless of earlier lists.
Only server-side PDF generation should receive this projection, not the widget.
"""

from contextlib import closing
from datetime import datetime, timezone
import json
import math
import sqlite3

from utils import db_runtime as db, domain_player, progress_model, qcm80_feedback, quiz_progress


_SIZE = 80
_DENIED = "Aucune copie QCM 80 remise et accessible pour cette sélection."
_INCOMPLETE = "Copie incomplète ou incohérente : vérifie les 80 questions et le score enregistrés."
_UNAVAILABLE = "Les archives du QCM ne sont pas disponibles. Aucun livret n’a été généré."


def _read(cohort, members, attempt=None):
    pg = db.get_database_mode() == "postgres"
    # Never use the trainer's default views: they also include public pilots.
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
        if not pg:
            conn.row_factory = sqlite3.Row
            tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"enrol_accounts", "enrol_cohorts", "learners", "quiz_attempts", "learner_answers"} <= tables:
                return []
        if pg:
            scope, args = "a.login=ANY(?)", [cohort, list(members)]
        else:
            scope = "a.login IN (" + ",".join("?" for _ in members) + ")"
            args = [cohort, *members]
        columns = ""
        if attempt is None:
            # Do not fetch a single response, key or explanation when listing.
            tail = """
                GROUP BY a.login,q.id,q.quiz_id,q.quiz_title,q.finished_at,q.score,q.max_score
                HAVING COUNT(*)=80
                   AND COUNT(CASE WHEN la.question_type='single_choice' THEN 1 END)=80
                ORDER BY q.finished_at,q.id
            """
        else:
            columns = """,la.question_index,la.question_type,la.question_text,
                        la.domain,la.subdomain,la.question_snapshot_json,la.user_answer_json,
                        la.correct_answer_json,la.score AS points,la.is_correct,la.explanation,
                        la.selected_feedback,la.correct_feedback"""
            tail = " AND q.id=? ORDER BY la.question_index LIMIT 81"
            args.append(attempt)
        sql = f"""
            SELECT a.login,q.id AS attempt_id,q.quiz_id,q.quiz_title,q.finished_at,q.score,q.max_score
                   {columns}
              FROM {enrol}enrol_accounts a
              JOIN {enrol}enrol_cohorts c ON c.name=a.cohort
              JOIN {private}learners l ON l.email=a.login AND l.group_name=a.cohort
              JOIN {private}quiz_attempts q ON q.learner_id=l.id
              JOIN {private}learner_answers la ON la.attempt_id=q.id
             WHERE a.cohort=? AND {scope} AND q.finished_at IS NOT NULL AND q.max_score=80
             {tail}
        """
        rows = [dict(r) for r in conn.execute(sql.replace("?", "%s") if pg else sql, tuple(args))]
    if not pg and attempt is not None:
        for row in rows:
            for field in ("question_snapshot_json", "user_answer_json", "correct_answer_json"):
                if row[field] is not None:
                    row[field] = json.loads(row[field])
    return rows


def _metadata(row):
    stage = progress_model._axis(row, written=False)
    if not stage or stage[0] != 2 or not row["finished_at"]:
        return None
    finished = row["finished_at"]
    if isinstance(finished, str):
        finished = datetime.fromisoformat(finished.replace("Z", "+00:00"))
    if finished.tzinfo is None:
        finished = finished.replace(tzinfo=timezone.utc)
    score = float(row["score"])
    if not 0 <= score <= _SIZE or not score.is_integer():
        return None
    return dict(login=row["login"], attempt_id=row["attempt_id"], quiz_id=row["quiz_id"],
                quiz_title=row["quiz_title"], finished_at=finished.astimezone(timezone.utc).isoformat(),
                score=score, max_score=float(_SIZE))


def list_copies(cohort, logins):
    """List candidates by roster, oldest first; load_copy verifies each snapshot on demand."""
    quiz_progress._private_context(trainer=True)
    if not cohort or not logins or isinstance(logins, (str, bytes)):
        return []
    members = tuple(dict.fromkeys(l for l in logins if isinstance(l, str) and l))
    if not members:
        return []
    try:
        results = [_metadata(row) for row in _read(cohort, members)]
    except Exception:
        raise ValueError(_UNAVAILABLE) from None
    return sorted((r for r in results if r), key=lambda r: (r["finished_at"], r["attempt_id"]))


def _reference(q):
    # Return what the author recorded. Do not assign new articles by topic,
    # use a live lookup or include raw attachments / internal source objects.
    for field in ("articles_rgpd", "rgpd_articles", "article_rgpd", "legal_reference",
                  "legal_references", "references_rgpd", "reference_reglementaire",
                  "reference", "references", "articles", "source_excerpt"):
        value = q.get(field)
        items = value if isinstance(value, list) else [value]
        parts = [str(x).strip() for x in items if type(x) in (str, int) and str(x).strip()]
        if parts:
            return " ; ".join(dict.fromkeys(parts))
    return ""


def _response(value, options, positions):
    """Translate a stored key to its visible letter, skipping any legacy abstention."""
    if value is None or value == "":
        return "Sans réponse"
    if not isinstance(value, str):
        raise ValueError
    value = value.strip()
    if not value:
        return "Sans réponse"
    if domain_player._unknown_option(value):
        return domain_player.UNKNOWN
    if len(value) == 1 and value.upper() in "ABCD":
        original = ord(value.upper()) - 65
    else:
        original = [text.strip() for text in options].index(value)
    if original >= len(options):
        raise ValueError
    if original not in positions:
        return domain_player.UNKNOWN
    return "ABCD"[positions.index(original)]


def _question(row, number):
    q = row["question_snapshot_json"]
    if (not isinstance(q, dict) or q.get("type") != "single_choice"
            or row["question_type"] != "single_choice" or q.get("training_mode")
            or q.get("presentation_image") or not domain_player.can_show_question(q)):
        raise ValueError
    if row["question_text"] and row["question_text"].strip() != q["question"].strip():
        raise ValueError
    options = q["options"]
    positions = domain_player.visible_choice_positions(q)
    if len(positions) not in (3, 4) or len(options) > 4:
        raise ValueError
    correct = _response(row["correct_answer_json"], options, positions)
    answer = _response(row["user_answer_json"], options, positions)
    if answer == domain_player.UNKNOWN and row["selected_feedback"] == "Sans réponse.":
        answer = "Sans réponse"
    points = float(row["points"])
    if (correct not in ("A", "B", "C", "D") or correct != _response(q["correct_answer"], options, positions)
            or row["is_correct"] not in (True, False) or points != int(answer == correct)
            or bool(row["is_correct"]) != (answer == correct)):
        raise ValueError
    prompt, context = domain_player._split_prompt(q)
    text = context["text"].strip() if context else ""
    if text and prompt.startswith(text):
        text = ""
    # Use the same non-repetitive explanation as the live review. The PDF
    # prints the legal reference separately. Preserve unrecognised archives.
    explanation = (qcm80_feedback.booklet_explanation(q, row)
                   or q.get("explanation") or row["explanation"] or "")
    if not explanation and row["correct_feedback"] and not row["correct_feedback"].startswith(
            ("La bonne réponse est ", "Réponse attendue :")):
        explanation = row["correct_feedback"]
    domain = row["domain"] or q.get("domain") or q.get("domaine") or ""
    subdomain = row["subdomain"] or q.get("subdomain") or q.get("sous_domaine") or ""
    return dict(number=number, domain=domain.strip(), subdomain=subdomain.strip(), context=text,
                question=prompt, options=[options[pos].strip() for pos in positions],
                answer=answer, correct=correct, explanation=explanation.strip(),
                reference=_reference(q), points=points)


def load_copy(cohort, login, attempt_id):
    """Return one verified projection only. Never fall back to today's bank or grade again."""
    quiz_progress._private_context(trainer=True)
    if (not cohort or not isinstance(login, str) or not login
            or type(attempt_id) is not int or not 1 <= attempt_id < 2**63):
        raise ValueError(_DENIED)
    try:
        rows = _read(cohort, (login,), attempt_id)
        metadata = _metadata(rows[0]) if rows else None
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ValueError(_INCOMPLETE) from None
    except Exception:
        raise ValueError(_UNAVAILABLE) from None
    if not metadata:
        raise ValueError(_DENIED)
    # Early test clients used 0..79; current clients store 1..80.
    first = rows[0]["question_index"]
    if (len(rows) != _SIZE or first not in (0, 1)
            or [r["question_index"] for r in rows] != list(range(first, first + _SIZE))):
        raise ValueError(_INCOMPLETE)
    questions = []
    for number, row in enumerate(rows, 1):
        try:
            questions.append(_question(row, number))
        except (ValueError, TypeError, AttributeError, IndexError, KeyError, OverflowError):
            raise ValueError(f"Question {number} : données historiques absentes ou incohérentes. "
                             "Le livret ne peut pas être reconstitué avec certitude.") from None
    if math.fsum(q["points"] for q in questions) != metadata["score"]:
        raise ValueError(_INCOMPLETE)
    return dict(metadata, questions=questions)
