"""Timed CDPO and ISO 27001 Lead Auditor mock exams. Only new, structurally valid saved exams opt in.

No SQL migration. One reserved object in the private draft stores the immutable
clock and the mutable flags. The UI can request neither a new start nor a new
deadline. All paths (submit, deadline, background catch-up) grade the last
accepted version from the database, never an untrusted client payload.
"""
import re
import secrets
import time
from datetime import timezone

from utils import db_runtime, domain_player, learner_db, quiz_progress as drafts
from utils.choice_evaluation import evaluate_choice, recommendation_from_percentage

SIZE = 80
MARKER = "_qcm80"
# Enforce the scalar columns written by the existing grade transaction before
# opening a clock. Invalid external imports must not strand a candidate at 0:00.
_REPORT_FIELDS = (
    "domain", "domaine", "subdomain", "sous_domaine", "learning_objective",
    "objectif_pedagogique", "concept_evaluated", "cognitive_level", "niveau_cognitif",
    "competency", "competence", "explanation", "remediation", "piste_de_revision",
)


def enabled():
    return (db_runtime.get_setting("QCM80_ENABLED", "1" if db_runtime.get_database_mode() == "postgres" else "0") or "").strip().lower() in {"1", "yes", "on", "true"}


def minutes():
    raw = db_runtime.get_setting("QCM80_MINUTES", "180")
    if not re.fullmatch(r"[1-9][0-9]{0,2}", raw or "") or int(raw) > 480:
        raise ValueError("QCM80_MINUTES : saisir une durée entre 1 et 480 minutes.")
    return int(raw)


def candidate(quiz):
    if not isinstance(quiz, dict):
        return False
    items = quiz.get("questions")
    if not isinstance(items, list) or len(items) != SIZE:
        return False
    title = str(quiz.get("quiz_title") or quiz.get("title") or "")
    description = str(quiz.get("question_set_type") or "") + " " + title
    scope = str(quiz.get("training_scope") or quiz.get("module") or "").strip().upper()
    if scope == "ISO27001_LA":
        # Explicit marker only. Ordinary workshops keep their original reader.
        return quiz.get("iso_mock_v") == 1 and quiz.get("exam_form") in ("A", "B")
    return bool((scope == "CDPO" or (not scope and re.search(r"\bCDPO\b", title, re.I)))
                and re.search(r"\b(?:examen|exam|mock[_ -]?exam)\b", description, re.I)
                and not re.search(r"pr[ée][ -]?assessment|atelier", description, re.I)
                and not any(isinstance(q, dict) and q.get("training_mode") for q in items))


def compatible(quiz):
    if not candidate(quiz) or not all(
        isinstance(q, dict) and domain_player.can_show_question(q) and q.get("type") == "single_choice"
        and not q.get("presentation_image")
        and all(q.get(k) is None or isinstance(q[k], str) for k in _REPORT_FIELDS)
        and len(q["options"]) <= 4
        and str(q.get("correct_answer") or "").strip().upper() in [k for k, _ in domain_player._choices(q)]
        for q in quiz["questions"]
    ):
        return False
    # Each exam uses one consistent number of choices. A legacy abstention
    # can occupy any stored position and is never a visible alternative.
    counts = {len(domain_player.visible_choice_positions(q)) for q in quiz["questions"]}
    if quiz.get("training_scope") == "ISO27001_LA":
        form = quiz["exam_form"]
        return (counts == {3} and quiz.get("question_set_type") == "Examen blanc"
                and all(q.get("training_scope") == "ISO27001_LA" and q.get("iso_mock_v") == 1
                        and q.get("exam_form") == form and len(q["options"]) == 3
                        and q.get("case_id") == f"ISO27001-LA-EB{form}-{i:02}"
                        for i,q in enumerate(quiz["questions"], 1)))
    return counts in ({3}, {4})


def public_items(quiz):
    """Allowlist, not redaction: do not expose keys, feedback or the server snapshot."""
    if not compatible(quiz):
        raise ValueError("Les 80 questions doivent toutes proposer trois choix ou toutes en proposer quatre.")
    items = []
    for q in quiz["questions"]:
        prompt, context = domain_player._split_prompt(q)
        text = (context["text"] + "\n\n" if context else "") + prompt
        options = [{"key": key, "text": label} for key, label in domain_player._choices(q)]
        items.append({"text": text, "options": options})
    return items


def validate(questions, answers, flags, position):
    if (len(questions) != SIZE or type(position) is not int or not 0 <= position < SIZE
            or not isinstance(flags, list) or len(flags) > SIZE
            or any(type(i) is not int or not 0 <= i < SIZE for i in flags)
            or len(set(flags)) != len(flags) or not isinstance(answers, dict) or len(answers) > SIZE):
        raise ValueError("État de la copie invalide.")
    for i, key in answers.items():
        if (not isinstance(i, str) or not re.fullmatch(r"[0-9]|[1-7][0-9]", i)
                or key not in [v for v, _ in domain_player._choices(questions[int(i)])]):
            raise ValueError("Réponse invalide.")


def due(progress):
    exam = progress["exam"]
    return exam["sealed"] or time.time() >= exam["deadline"]


def _clock_sql(pg, prefix=""):
    """Read the clock from the locked row. A late write cannot update the deadline."""
    if pg:
        return (f"({prefix}entries->'_qcm80'->>'deadline')::double precision",
                f"({prefix}entries->'_qcm80'->>'sealed')::boolean", "EXTRACT(EPOCH FROM clock_timestamp())")
    return (f"json_extract({prefix}entries,'$._qcm80.deadline')",
            f"json_extract({prefix}entries,'$._qcm80.sealed')", "qcm80_now()")


def points(progress):
    """Return labels, never snapshots. Points live only in this private draft."""
    return [dict(id=p["id"], at=p["at"], count=len(p["answers"]),
                 flags_count=len(p["flags"]), position=p["position"])
            for p in progress["exam"].get("checkpoints", [])]


def next_state(progress, event):
    """Same validation in preview. Restore by server ID, never by client history."""
    stored = progress["exam"]
    action = event.get("action")
    if action not in ("save", "restore", "quit", "submit"):
        raise ValueError("Opération inconnue.")
    if stored["sealed"] or time.time() >= stored["deadline"]:
        raise drafts.Conflict()
    source = event
    if action == "restore":
        source = next((p for p in stored.get("checkpoints", [])
                       if p["id"] == event.get("checkpoint_id")), None)
        if source is None:
            raise ValueError("Point de reprise indisponible.")
    answers, flags, position = source.get("answers"), source.get("flags"), source.get("position")
    validate(progress["quiz"]["questions"], answers, flags, position)
    clock = dict(stored, flags=list(flags), sealed=action == "submit")
    if action == "save" and event.get("manual") is True:
        point = dict(id=secrets.token_hex(12), at=time.time(), position=position,
                     answers=dict(answers), flags=list(flags))
        clock["checkpoints"] = [point, *stored.get("checkpoints", [])[:2]]
    return dict(answers), position, clock


def save(progress, learner_id, event):
    """Compare-and-swap choices, flags, manual checkpoints and position as one unit."""
    stored = progress["exam"]
    identity = drafts._identity(learner_id, progress["attempt_id"], event.get("revision"))
    if event["revision"] != progress["revision"]:
        raise drafts.Conflict()
    answers, position, clock = next_state(progress, event)
    entries = drafts._encode({**answers, MARKER: clock})
    with drafts._db(write=True) as (conn, pg):
        if not pg:
            conn.create_function("qcm80_now", 0, time.time)
        deadline, sealed, now = _clock_sql(pg)
        stamp = "clock_timestamp()" if pg else "strftime('%Y-%m-%dT%H:%M:%fZ','now')"
        row = drafts._execute(conn, pg, f"""
            UPDATE private.quiz_progress SET entries=?, position=?, revision=revision+1, updated_at={stamp}
            {drafts._CURRENT} AND total=80 AND NOT {sealed} AND {deadline}=? AND {deadline}>{now}
            RETURNING revision, updated_at
        """, (entries, position, *identity, stored["deadline"])).fetchone()
        if not row:
            raise drafts.Conflict()
    progress.update(entries=dict(answers), exam=clock, position=position, revision=row["revision"],
                    updated_at=row["updated_at"].astimezone(timezone.utc).isoformat() if pg else row["updated_at"])


def grade(quiz, answers):
    if not compatible(quiz):
        raise ValueError("Sujet non conforme.")
    validate(quiz["questions"], answers, [], 0)
    results = []
    for i, q in enumerate(quiz["questions"]):
        # Keep the original label (e.g. displayed A -> stored B after abstention).
        choice = answers.get(str(i), domain_player.UNKNOWN)
        evaluation = evaluate_choice(q, choice, key_only=True)
        if choice == domain_player.UNKNOWN:
            evaluation["selected_feedback"] = "Sans réponse."
        results.append(dict(question_index=i+1, question={**q, "domain_player": True},
                            user_answer=choice, **evaluation))
    return results


def finish(learner_id, attempt_id, activity):
    """Idempotent even if the worker and the last browser tick arrive together."""
    progress = drafts.load(learner_id, attempt_id, activity)
    if progress is None:
        attempt = learner_db.get_learner_attempt(attempt_id, learner_id)
        if attempt and attempt.get("finished_at"):
            return
        raise drafts.Conflict()
    if "exam" not in progress or not due(progress):
        raise drafts.Conflict("Le chronomètre n’est pas terminé.")
    quiz = progress["quiz"]
    learner_db.submit_graded_attempt(attempt_id, learner_id, quiz["quiz_title"],
                                    grade(quiz, progress["entries"]), recommendation_from_percentage,
                                    revision=progress["revision"], timed=True)


def expire_due(*, learner_id=None):
    """No client needed. Select only due identifiers, never fetch a bank of answers."""
    with db_runtime.learner_records():
        with drafts._db() as (conn, pg):
            if not pg:
                conn.create_function("qcm80_now", 0, time.time)
            deadline, sealed, now = _clock_sql(pg, "p.")
            where = " AND p.learner_id=?" if learner_id is not None else ""
            rows = drafts._execute(conn, pg, f"""
                SELECT p.learner_id,p.attempt_id,p.activity {drafts._SOURCE}
                WHERE p.total=80 AND a.finished_at IS NULL AND ({sealed} OR {deadline}<={now}) {where}
                ORDER BY p.attempt_id
            """, (learner_id,) if where else ()).fetchall()
        failed = 0
        for row in rows:
            try:
                finish(row["learner_id"], row["attempt_id"], row["activity"])
            except Exception:
                # A rolled back draft remains eligible for the next sweep.
                failed += 1
        if failed:
            raise RuntimeError(f"Remises QCM à réessayer : {failed}.")
        return len(rows)
