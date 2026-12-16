"""Private, offline CDPO exchange. No networking, file access or persistence.

Only a server-generated request, never a request supplied by the user, is a
trusted basis for validating proposals. A reference identifies a copy and
grading key, NOT an author or a unique proposal.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import wraps
import hashlib
import json
import math
import re
import unicodedata

from jsonschema import Draft202012Validator

from utils.written_exam import ExamError

COPY = "qa.cdpo.copie.v1"
NATIVE = "qa.cdpo.native.v1"
REQUEST = "qa.cdpo.demande.v1"
PROPOSAL = "qa.cdpo.proposition.v1"
CORRECTION = "qa.cdpo.correction.v1"
REVIEW = "qa.cdpo.revue.v3"
_OPINION = ("summary", "strengths", "gaps", "plan")
_LIMIT = 20 * 1024 * 1024
_HASH = re.compile(r"[0-9a-f]{64}")
_CENT = Decimal("0.01")


def _check(condition, message):
    if not condition:
        raise ExamError(message)


def _guard(function):
    """Do not reveal JSON values, copies or validator diagnostics on malformed input."""
    @wraps(function)
    def checked(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except ExamError:
            raise
        except (ValueError, KeyError, TypeError, IndexError, AttributeError,
                ArithmeticError, RecursionError, OSError):
            raise ExamError("Données incomplètes ou invalides. Vérifie le fichier et la copie sélectionnée.") from None
    return checked


def _object(pairs):
    out = {}
    for key, value in pairs:
        _check(key not in out, "Clé JSON dupliquée. Demande un fichier complet sans doublons.")
        out[key] = value
    return out


def _number(value):
    number = float(value)
    _check(math.isfinite(number) and Decimal(str(number)) == Decimal(value),
           "Nombre non fini ou précision excessive. Utilise au plus deux décimales pour les notes.")
    return number


@_guard
def loads(text):
    """Strict JSON from an upload or paste; allow a single Markdown code fence."""
    _check(isinstance(text, (str, bytes)), "Choisis un fichier JSON ou colle son contenu.")
    _check(len(text) <= _LIMIT, "Le fichier JSON dépasse 20 Mo.")
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ExamError("Enregistre le fichier JSON en UTF-8.") from None
    text = text.removeprefix("\ufeff").strip()
    _check(len(text.encode("utf-8")) <= _LIMIT, "Le fichier JSON dépasse 20 Mo.")
    if text.startswith("```") and text.endswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text[:-3], flags=re.I).strip()
    try:
        obj = json.loads(text, object_pairs_hook=_object, parse_float=_number, parse_constant=_number)
    except json.JSONDecodeError as exc:
        raise ExamError(f"JSON incomplet ou invalide, ligne {exc.lineno}, colonne {exc.colno}. "
                        "Recopie l’objet entier ou sélectionne le fichier JSON.") from None
    _check(isinstance(obj, dict), "Le fichier doit contenir un seul objet JSON.")
    # Reject isolated surrogates and U+0000 before the persistence layer.
    stack = [(obj, 0)]
    while stack:
        item, depth = stack.pop()
        _check(depth <= 32, "Structure JSON trop profonde.")
        if isinstance(item, str):
            _check("\x00" not in item and not re.search(r"[\ud800-\udfff]", item),
                   "Caractère non valide dans le JSON. Vérifie l’encodage UTF-8.")
        elif isinstance(item, (list, dict)):
            _check(len(item) <= 10000, "Trop d’éléments dans le JSON.")
            stack.extend((v, depth + 1) for v in item)
            if isinstance(item, dict):
                stack.extend((v, depth + 1) for v in item.values())
    return obj


def identify(obj):
    """Classify by content, never by file name. Validation is separate."""
    _check(isinstance(obj, dict), "Objet JSON attendu.")
    if "schema" not in obj and {"examen", "copie", "remise", "questions"} <= obj.keys():
        return NATIVE
    schema = obj.get("schema")
    _check(schema in (COPY, NATIVE, REQUEST, PROPOSAL, CORRECTION, REVIEW),
           "Format inconnu. Vérifie le type de fichier et sa version.")
    return schema


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _iso(value):
    if isinstance(value, str):
        return value  # the literal original timestamp is part of the digest
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    _check(type(value) in (float, int), "Horodatage de la copie invalide.")
    return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()


def _ms(value):
    _check(_text(value), "Horodatage de la copie manquant.")
    try:
        dt = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        raise ExamError("Horodatage de la copie invalide. Conserve la date et l’heure d’origine.") from None
    if not dt.tzinfo:
        dt = dt.replace(tzinfo=timezone.utc)
    elapsed = dt - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return elapsed // timedelta(milliseconds=1)


def _row(q, n, answer):
    _check(isinstance(answer, str) and len(answer) <= 120000, f"Q{n:02d} : réponse invalide ou trop longue.")
    words = len(answer.split())
    return dict(question_id=q["case_id"], number=n, max_points=q["max_points"], answer=answer,
                word_count=words, status="answered" if words else "blank")


def _answers(subject, copy):
    _check(copy.get("exam_id") == subject["exam_id"] and copy.get("subject_hash") == subject["subject_hash"],
           "La copie ne correspond pas au sujet ou à sa version.")
    _check(_text(copy.get("attempt_id")) and _text(copy.get("submitted_at")),
           "Copie non remise ou modèle vide. Ouvre la copie définitive.")
    rows = copy.get("answers")
    _check(isinstance(rows, list) and len(rows) == len(subject["questions"]) == 12,
           "La copie doit contenir les douze questions dans l’ordre.")
    for n, (q, row) in enumerate(zip(subject["questions"], rows), 1):
        expected = _row(q, n, row["answer"])
        _check(row.get("question_id") == expected["question_id"] and type(row.get("number")) is int
               and row["number"] == n and row.get("max_points") == expected["max_points"],
               f"Q{n:02d} : identifiant, ordre ou barème incompatible.")
    return rows


@_guard
def make_copy(subject, paper):
    """Render a submitted server paper without login, scratchpad, flags or grades."""
    _check(paper.get("state") in (None, "submitted", "published") and paper.get("submitted_at") is not None,
           "Seule une copie remise peut être exportée.")
    started, end, submitted = map(_iso, (paper["started_at"], paper["deadline"], paper["submitted_at"]))
    rows = [_row(q, n, paper["answers"].get(str(n), "")) for n, q in enumerate(subject["questions"], 1)]
    copy = dict(schema=COPY, exam_id=subject["exam_id"], subject_hash=subject["subject_hash"],
                attempt_id=paper["id"], candidate_code=paper["id"], session_code=subject["exam_id"],
                started_at=started, deadline_at=end, submitted_at=submitted,
                elapsed_seconds=(_ms(submitted) - _ms(started)) // 1000,
                submission_mode=paper["submission_mode"], grading_status="pending", answers=rows)
    return adapt_copy(subject, copy)


def _normal(value):
    return " ".join(unicodedata.normalize("NFC", value).replace("'", "’").split())


def _native(subject, obj):
    """Compatibility reader only: a historical terminal copy may have blanks."""
    _check(all(_text(obj.get(k)) for k in ("copie", "examen", "remise"))
           and isinstance(obj.get("questions"), list) and len(obj["questions"]) == len(subject["questions"]) == 12,
           "Export historique incomplet. Vérifie l’épreuve, la remise et les douze questions.")
    _ms(obj["remise"])
    _check(set(obj) == {"examen", "copie", "remise", "questions"},
           "L’export historique contient des champs inattendus.")
    rows = []
    for n, (q, old) in enumerate(zip(subject["questions"], obj["questions"]), 1):
        _check(type(old.get("number")) is int and old["number"] == n and old.get("points") == q["max_points"]
               and old.get("question_id", q["case_id"]) == q["case_id"]
               and old.get("exam_id", subject["exam_id"]) == subject["exam_id"]
               and old.get("subject_hash", subject["subject_hash"]) == subject["subject_hash"]
               and all(_normal(old.get(k, "")) == _normal(q[v]) for k, v in
                       (("title", "subdomain"), ("context", "case_text"), ("task", "question"), ("domain", "domain"))),
               f"Q{n:02d} : l’export historique ne correspond pas au sujet. Vérifie l’énoncé et les points.")
        rows.append(_row(q, n, old.get("reponse")))
    return dict(schema=NATIVE, exam_id=subject["exam_id"], subject_hash=subject["subject_hash"],
                attempt_id=obj["copie"], candidate_code="Copie " + obj["copie"][:12], session_code="Quiz Formation",
                submitted_at=obj["remise"], submission_mode="native", answers=rows, source_export=deepcopy(obj))


@_guard
def adapt_copy(subject, obj):
    """Validate an external terminal copy. Never use as authorization to retrieve a paper."""
    kind = identify(obj)
    if kind == NATIVE:
        return _native(subject, obj if "schema" not in obj else obj["source_export"])
    _check(kind == COPY, "Ouvre une copie remise, pas un dossier de correction.")
    rows = _answers(subject, obj)
    _check(set(obj) <= {"schema", "demo", "exam_id", "subject_hash", "attempt_id", "candidate_code",
                        "session_code", "started_at", "deadline_at", "submitted_at", "elapsed_seconds",
                        "submission_mode", "grading_status", "answers"}
           and type(obj.get("demo", False)) is bool, "La copie contient des champs inattendus.")
    _check(all(_text(obj.get(k)) and len(obj[k]) < 100 for k in ("session_code", "attempt_id", "candidate_code"))
           and obj.get("grading_status") == "pending" and obj.get("submission_mode") in ("manual", "timeout"),
           "Identifiants ou mode de remise invalides.")
    start, end, submitted = map(_ms, (obj["started_at"], obj["deadline_at"], obj["submitted_at"]))
    timed = obj["submission_mode"] == "timeout"
    _check(end - start == 180 * 60000 and start <= submitted <= end and (not timed or submitted == end)
           and type(obj.get("elapsed_seconds")) is int and obj["elapsed_seconds"] == (submitted - start) // 1000,
           "Horaires incohérents. Vérifie le départ, les 180 minutes et l’heure de remise.")
    for n, (q, row) in enumerate(zip(subject["questions"], rows), 1):
        expected = _row(q, n, row["answer"])
        _check(row.keys() == expected.keys() and row.get("status") == expected["status"]
               and type(row.get("word_count")) is int
               and row["word_count"] == expected["word_count"], f"Q{n:02d} : état ou décompte des mots incorrect.")
        _check(timed or expected["word_count"], f"Q{n:02d} : réponse vide dans une remise volontaire.")
    return deepcopy(obj)


def _rubric(q):
    # Rebuild the three keys in the delivered order, even after a JSONB round-trip.
    _check(all(set(r) == {"id", "criterion", "max_points"} for r in q["rubric"]),
           "Vérifie les champs du barème de référence.")
    return [dict(id=r["id"], criterion=r["criterion"], max_points=r["max_points"]) for r in q["rubric"]]


@_guard
def reference(key, copy):
    """Match JSON.stringify for the two delivered keys, including e.g. 2 rather than 2.0."""
    rows = _answers(key, copy)
    materials = []
    for q in key["questions"]:
        rubric = _rubric(q)
        for r in rubric:
            value = r["max_points"]
            if isinstance(value, float) and value.is_integer():
                r["max_points"] = int(value)
        materials.append([q["case_id"], rubric, q["model_answer"]])
    data = [key["exam_id"], key["subject_hash"], materials, copy["attempt_id"], copy["submitted_at"],
            [[row["question_id"], row["answer"]] for row in rows]]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()).hexdigest()


@_guard
def make_request(subject, key, copy, *, consigne=None):
    """Export a new allowlisted packet from the frozen key and the reviewed answer texts."""
    _check(_text(consigne), "Consigne du Coach absente. Recharge le lot validé.")
    _check(identify(copy) in (COPY, NATIVE), "Sélectionne la copie remise.")
    rows = _answers(subject, copy)
    _check(all(subject[k] == key[k] for k in ("version", "exam_id", "subject_hash", "max_points", "quiz_title"))
           and subject["max_points"] == 75 and _HASH.fullmatch(subject["subject_hash"]),
           "Le barème ne correspond pas à cette version du sujet.")
    template = dict(schema=PROPOSAL, exam_id=key["exam_id"], subject_hash=key["subject_hash"],
                    reference=reference(key, copy), grades=[], opinion=dict.fromkeys(_OPINION, ""))
    questions = []
    seen = set()
    for n, (s, q, row) in enumerate(zip(subject["questions"], key["questions"], rows), 1):
        _check(q["prompt"] == s["question"] and q["case_id"] not in seen
               and all(q[k] == s[k] for k in ("domain", "subdomain", "case_text")),
               f"Q{n:02d} : consigne, exposé ou identifiant incompatible avec le sujet.")
        seen.add(q["case_id"])
        criteria = _rubric(q)
        _check(criteria and len({c["id"] for c in criteria}) == len(criteria)
               and sum(Decimal(str(c["max_points"])) for c in criteria) == q["max_points"],
               f"Q{n:02d} : identifiants de critères ou barème invalides.")
        questions.append(dict(question_id=q["case_id"], domain=q["domain"], title=q["subdomain"],
                              context=q["case_text"], task=q["prompt"], answer=row["answer"],
                              max_points=q["max_points"], criteria=criteria, expected=q["model_answer"],
                              reasoning=q["reasoning"], caution=q["caution"], references=q["source_excerpt"]))
        template["grades"].append(dict(question_id=q["case_id"], criteria=[
            dict(id=c["id"], points=None, excerpt="", justification="") for c in criteria], comment=""))
    return dict(schema=REQUEST, consigne=consigne, sujet=key["quiz_title"], points_max=75,
                questions=questions, modele_retour=template)


def _closed(**properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


def _array(count):
    return {"type": "array", "minItems": count, "maxItems": count}


_STRING = {"type": "string"}
_REQUIRED = {"type": "string", "pattern": r"\S"}
_OPINION_SCHEMA = Draft202012Validator(_closed(**dict.fromkeys(_OPINION, _REQUIRED)))
_ENVELOPE = Draft202012Validator(_closed(
    schema={"const": PROPOSAL}, exam_id=_REQUIRED, subject_hash=_REQUIRED,
    reference={"type": "string", "pattern": "^[0-9a-f]{64}$"}, grades=_array(12), opinion={"type": "object"},
))


@_guard
def validate_opinion(opinion):
    _check(_OPINION_SCHEMA.is_valid(opinion) and all(_text(v) for v in opinion.values()),
           "Complète les quatre champs de l’avis : synthèse, acquis, écarts et plan de progression.")


def _grade(request, index, grade):
    """Build the positional schema from this copy's private, frozen request."""
    _check(type(index) is int and 0 <= index < 12, "Numéro de question invalide.")
    item = request["questions"][index]
    label = f"Q{index + 1:02d}"
    expected = item["criteria"]
    _check(Draft202012Validator(_closed(question_id={"const": item["question_id"]},
                                       criteria=_array(len(expected)), comment=_REQUIRED)).is_valid(grade),
           f"{label} : vérifie l’identifiant, l’ordre, le nombre de critères et le commentaire.")
    total = Decimal(0)
    for row, rubric in zip(grade["criteria"], expected):
        where = f"{label} · critère {rubric['id']}"
        _check(isinstance(row, dict) and set(row) == {"id", "points", "excerpt", "justification"}
               and row["id"] == rubric["id"], f"{where} : identifiant, ordre ou champs incorrects.")
        _check(_text(row["justification"]), f"{where} : justification obligatoire.")
        points = row["points"]
        cap = rubric["max_points"]
        message = f"{where} : indique une note de 0 à {cap}, avec deux décimales au plus."
        _check(type(points) in (float, int, Decimal), message)
        value = Decimal(str(points))
        # Decimal on both sides: binary floating point rejects e.g. 0.29 / 0.01.
        _check(value.is_finite() and 0 <= value <= Decimal(str(cap))
               and value == value.quantize(_CENT), message)
        quote, answer = row["excerpt"], item["answer"]
        _check(not value or _text(answer), f"{where} : une réponse vide vaut zéro.")
        _check(isinstance(quote, str) and quote in answer and (not value or _text(quote)),
               f"{where} : copie un extrait exact et continu de la réponse transmise. "
               "Une note positive exige une citation.")
        total += value
    return total


@_guard
def validate_grade(request, index, grade):
    """Check one complete grade; index is zero-based."""
    return float(_grade(request, index, grade))


@_guard
def validate_grades(request, grades):
    _check(isinstance(grades, list) and len(grades) == len(request["questions"]) == 12,
           "Conserve les douze questions dans leur ordre d’origine.")
    return float(sum(_grade(request, i, grade) for i, grade in enumerate(grades)))


@_guard
def validate_proposal(request, proposal):
    """Require the complete proposal. Nothing here records or publishes a grade."""
    kind = identify(proposal)
    if kind == REQUEST:
        raise ExamError("Tu as sélectionné la demande destinée au Coach. "
                        "Importe le fichier de proposition qu’il t’a renvoyé.")
    if kind in (CORRECTION, REVIEW):
        raise ExamError("C’est une grille de travail. Utilise « Reprendre une correction ».")
    _check(kind == PROPOSAL, "C’est une copie. Importe la proposition renvoyée par le Coach.")
    _check(identify(request) == REQUEST, "Prépare d’abord une demande pour cette copie.")
    template = request["modele_retour"]
    _check(_ENVELOPE.is_valid(proposal), "Proposition incomplète ou incorrecte. Conserve les champs du modèle, "
           "les douze questions et la référence complète, sans ajouter de total.")
    _check(proposal["exam_id"] == template["exam_id"] and proposal["subject_hash"] == template["subject_hash"],
           "Sujet ou version incompatible. Sélectionne la proposition de la bonne épreuve.")
    _check(proposal["reference"] == template["reference"],
           "La référence ne correspond pas à cette copie. Vérifie la tentative et la demande envoyée.")
    validate_opinion(proposal["opinion"])
    return validate_grades(request, proposal["grades"])
