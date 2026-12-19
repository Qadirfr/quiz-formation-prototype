"""Annexes individuelles du parcours CDPO, uniquement sur demande du formateur.

Relire la tentative complète sous le compte de la promotion. Ni les réponses,
ni les clés ne transitent par le composant de statistiques. Aucune migration,
expiration ou notation ; aucune lecture de la banque actuelle.
"""
import hmac
import json
from math import fsum, isclose

from utils import atelier_feedback, atelier_sections, decision_mode, domain_player
from utils import enrolment, progress_model, progress_written, quiz_progress, written_exam

_UNAVAILABLE = ("Annexe indisponible : vérifie la promotion, les accès et les données de "
                "la tentative terminée. Aucun corrigé de remplacement n’est utilisé.")


def _require(ok):
    if not ok:
        raise ValueError(_UNAVAILABLE)


def _text(value):
    _require(isinstance(value, str))
    return value.strip()


def _points(value):
    n = progress_model._number(value)
    _require(n is not None and n >= 0)
    return n


def _check_total(got, maximum, expected, possible):
    _require(0 <= got <= maximum and maximum > 0
             and isclose(got, _points(expected), rel_tol=0, abs_tol=1e-7)
             and isclose(maximum, _points(possible), rel_tol=0, abs_tol=1e-7))


def _fmt(number):
    return f"{number:.4f}".rstrip("0").rstrip(".").replace(".", ",")


def _heading(i, topic, got, maximum):
    return f"Q{i:02} · {_text(topic)} · {_fmt(got)} / {_fmt(maximum)} pt{'s' if maximum > 1 else ''}"


def _written(run, cohort, login, row, codes):
    slug = row["quiz_id"]
    _require(row.get("state") == "published" and row.get("published_at")
             and isinstance(slug, str) and isinstance(row["attempt_id"], str)
             and isinstance(codes, dict) and _text(codes.get(slug)))
    # Les notes publiées contiennent la projection apprenant, jamais la grille privée.
    copies = run("""
        SELECT e.title,e.questions,c.answers,c.marks,c.submitted_at,c.published_at,
               c.token_hash,a.paper_key
        FROM private.written_copies c
        JOIN private.written_exams e ON e.slug=c.exam
        JOIN private.enrol_accounts a ON a.login=c.login
        JOIN private.enrol_cohorts g ON g.name=a.cohort
        WHERE g.name=? AND a.login=? AND c.id=? AND e.slug=? AND e.staff_hash=?
          AND c.state='published' AND c.published_at IS NOT NULL AND c.submitted_at IS NOT NULL
    """, (cohort, login, row["attempt_id"], slug, written_exam.digest(codes[slug])))
    _require(len(copies) == 1)
    item = copies[0]
    expected = written_exam.digest(enrolment.written_token(item, slug))
    _require(hmac.compare_digest(expected, item["token_hash"]) and item["title"] == row["quiz_title"]
             and progress_written._stamp(item["published_at"]) == row["published_at"]
             and progress_written._stamp(item["submitted_at"]) == row["finished_at"])
    questions, answers, marks = (json.loads(item[k]) if isinstance(item[k], str) else item[k]
                                 for k in ("questions", "answers", "marks"))
    _require(isinstance(questions, list) and questions and isinstance(answers, dict) and isinstance(marks, dict))
    out, scores, maxima = [], [], []
    for i, q in enumerate(questions, 1):
        key = str(i)
        _require(type(q["number"]) is int and q["number"] == i)
        mark = marks[key]
        maximum, score = _points(q["points"]), _points(mark["score"])
        _require(maximum > 0 and score <= maximum)
        scores.append(score)
        maxima.append(maximum)
        lines = []
        if q.get("context"):
            lines.append(("Exposé", _text(q["context"])))
        lines.append(("Question", _text(q["task"])))
        lines.append(("Réponse remise", _text(answers.get(key, "")) or "Sans réponse"))
        if mark.get("comment"):
            lines.append(("Commentaire du formateur", _text(mark["comment"])))
        criteria = mark.get("criteria") or []
        if criteria:
            for j, criterion in enumerate(criteria, 1):
                got, total = _points(criterion["points"]), _points(criterion["max_points"])
                _require(0 < total and got <= total)
                value = _text(criterion["label"])
                if criterion.get("justification"):
                    value += "\n" + _text(criterion["justification"])
                lines.append((f"Critère {j} · {_fmt(got)} / {_fmt(total)}", value))
            _check_total(fsum(_points(c["points"]) for c in criteria),
                         fsum(_points(c["max_points"]) for c in criteria), score, maximum)
        out.append({"title": _heading(i, q["title"], score, maximum), "lines": lines})
    _check_total(fsum(scores), fsum(maxima), row["score"], row["max_score"])
    # La projection des écrits contient une ligne par question.
    number = row["question_index"]
    _require(type(number) is int and 1 <= number <= len(questions))
    q = questions[number - 1]
    _require(q["domain"] == row["domain"] and q["title"] == row["subdomain"])
    _check_total(scores[number - 1], maxima[number - 1], row["points"], row["possible"])
    return {"title": _text(item["title"]), "questions": out}


def _response(q, value):
    """Traduire les clés enregistrées en libellés, sans exporter les structures JSON."""
    if value is None or value == "" or value == []:
        return "Sans réponse"
    if q.get("cdpo_pilot") or (q["type"] in ("fill_blank", "image_hotspots") and isinstance(value, list)):
        _require(isinstance(value, list))
        return "\n".join(_text(part) for part in value)
    if q["type"] == "short_answer" or (q["type"] in ("fill_blank", "image_hotspots")
                                       and isinstance(value, str)):
        return _text(value)
    lines = atelier_feedback.selected_lines(q, value)
    _require(lines)
    return "\n".join(_text(part) for part in lines)


def _quiz_question(i, record):
    q = record["question_snapshot_json"]
    _require(isinstance(q, dict) and q["type"] == record["question_type"]
             and _text(q["question"]) and _text(q["question"]) == _text(record["question_text"]))
    points = _points(record["points"])
    _require(points <= 1)
    prompt, context = domain_player._split_prompt(q)
    lines = []
    if context and context["text"] and not prompt.startswith(context["text"]):
        lines.append(("Exposé", context["text"]))
    if q.get("cdpo_pilot") and q.get("image_alt"):
        lines.append(("Illustration", _text(q["image_alt"])))
    lines.append(("Question", prompt))
    chosen, expected = record["user_answer_json"], record["correct_answer_json"]
    if q.get("decision") and isinstance(chosen, dict):
        decision = decision_mode.read_record(record)
        _require(decision is not None)
        chosen = decision[0]  # ni le texte libre de réflexion ni le degré de confiance
    if q["type"] == "branching_scenario" and not q.get("cdpo_pilot"):
        from utils.domain_attempt_ui import _scenario_summary
        if isinstance(chosen, dict):
            _require(domain_player.replay_path(q, chosen.get("path"))["complete"])
        else:
            _require(chosen == domain_player.UNKNOWN)
        selected, key = _scenario_summary(q, chosen)
        _require(selected and key)
        answer, solution = "\n".join(selected), "\n".join(key)
    else:
        answer = _response(q, chosen)
        _require(expected is not None and expected != "" and expected != [])
        solution = _response(q, expected)
        if q["type"] in ("single_choice", "true_false") and not q.get("cdpo_pilot"):
            _require(solution == _response(q, q["correct_answer"]))
    lines.append(("Réponse remise", answer))
    sections = atelier_sections.correction_sections(q)
    if sections:
        lines.extend((_text(s["title"]), _text(s["body"])) for s in sections)
    else:
        lines.append(("Réponse attendue", solution))
        explanation = q.get("explanation") or record["explanation"] or record["correct_feedback"]
        if explanation:
            lines.append(("Explication", _text(explanation)))
    reference = q.get("reference") or (q.get("cdpo_pilot") and q.get("source_excerpt"))
    if isinstance(reference, str) and reference.strip():
        lines.append(("Référence", _text(reference)))
    topic = record["subdomain"] or record["domain"] or "Question"
    return {"title": _heading(i, topic, points, 1), "lines": lines}


def _quiz(run, pg, cohort, login, row):
    namespace = "formation_stagiaires." if pg else ""
    _require(type(row["attempt_id"]) is int and row["attempt_id"] > 0)
    records = run(f"""
        SELECT q.quiz_id,q.quiz_title,q.finished_at,q.score,q.max_score,
               r.question_index,r.question_type,r.question_text,r.domain,r.subdomain,
               r.question_snapshot_json,r.user_answer_json,r.correct_answer_json,
               r.score AS points,r.is_correct,r.explanation,r.correct_feedback
        FROM private.enrol_accounts a
        JOIN private.enrol_cohorts g ON g.name=a.cohort
        JOIN {namespace}learners l ON l.email=a.login AND l.group_name=a.cohort
        JOIN {namespace}quiz_attempts q ON q.learner_id=l.id
        JOIN {namespace}learner_answers r ON r.attempt_id=q.id
        WHERE g.name=? AND a.login=? AND q.id=? AND q.finished_at IS NOT NULL AND q.max_score>0
        ORDER BY r.question_index
    """, (cohort, login, row["attempt_id"]))
    _require(records)
    head = records[0]
    _require(head["quiz_id"] == row["quiz_id"] and head["quiz_title"] == row["quiz_title"]
             and progress_written._stamp(head["finished_at"]) == row["finished_at"])
    _check_total(_points(head["score"]), _points(head["max_score"]), row["score"], row["max_score"])
    first = head["question_index"]
    _require(first in (0, 1))
    out, scores, selected_scores = [], [], []
    for i, source in enumerate(records, 1):
        _require(source["question_index"] == first + i - 1)
        if source["is_correct"] is None:  # ne pas diffuser un brouillon ou une réponse non notée
            continue
        record = dict(source)
        if not pg:
            for field in ("question_snapshot_json", "user_answer_json", "correct_answer_json"):
                if record[field] is not None:
                    record[field] = json.loads(record[field])
        out.append(_quiz_question(i, record))
        scores.append(_points(record["points"]))
        if all((record[key] or "").strip() == row[key] for key in ("domain", "subdomain")):
            selected_scores.append(scores[-1])
    _check_total(fsum(scores), len(out), row["score"], row["max_score"])
    _check_total(fsum(selected_scores), len(selected_scores), row["points"], row["possible"])
    return {"title": _text(head["quiz_title"]), "questions": out}


def read(cohort, login, row, codes):
    """Une seule annexe. 'row' vient de quiz_records ou trainer_records, jamais du navigateur."""
    quiz_progress._private_context(trainer=True)
    try:
        _require(_text(cohort) and _text(login) and row["login"] == login and row.get("finished_at"))
        written = "state" in row
        axis = progress_model._axis(row, written)
        _require(axis and axis[0] in (0, 1, 3))
        with progress_written._reader(trainer=True) as (run, pg):
            if written:
                return _written(run, cohort, login, row, codes)
            return _quiz(run, pg, cohort, login, row)
    except Exception:
        # Pas de trace SQL, de contenu d'une réponse ou de code dans le message du PDF.
        raise ValueError(_UNAVAILABLE) from None
