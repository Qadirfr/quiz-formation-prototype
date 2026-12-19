"""Optional decision layer for practice. No score, network, or SQL of its own."""
from __future__ import annotations

import json
import re
import unicodedata
from copy import deepcopy

LEVELS = {"high": "Élevée", "medium": "Moyenne", "low": "Faible"}
DEFAULT = {"confidence": True, "justification": "none", "required": False,
           "prompt": "", "arguments": [], "reflection": ""}
FORMAT = "decision.v1"


def _text(value, limit, field):
    if (not isinstance(value, str) or len(value) > limit
            or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", value)):
        raise ValueError(f"{field} : texte attendu, {limit} caractères maximum.")
    return value.strip()


def validate_config(config):
    if not isinstance(config, dict) or not config or set(config) - set(DEFAULT):
        raise ValueError("Paramètres de décision absents ou inconnus.")
    c = {**DEFAULT, **config}
    if type(c["confidence"]) is not bool or type(c["required"]) is not bool:
        raise ValueError("Les paramètres de confiance et d’obligation doivent être booléens.")
    kind = c["justification"]
    if kind not in ("none", "choice", "text"):
        raise ValueError("Justification attendue : none, choice ou text.")
    prompt = _text(c["prompt"], 400, "Consigne")
    reflection = _text(c["reflection"], 400, "Réflexion")
    if kind == "none" and (c["required"] or prompt or not c["confidence"]):
        raise ValueError("Active la confiance ou sélectionne un mode de justification, sans consigne orpheline.")
    args = c["arguments"]
    if not isinstance(args, list) or (kind == "choice" and not 2 <= len(args) <= 6):
        raise ValueError("Prévois entre deux et six arguments distincts.")
    if kind != "choice" and args:
        raise ValueError("Seule la justification par choix peut contenir des arguments.")
    args = [_text(a, 200, "Argument") for a in args]
    unique = {" ".join(unicodedata.normalize("NFC", a).casefold().split()) for a in args}
    if "" in unique or len(unique) != len(args):
        raise ValueError("Chaque argument doit être renseigné et distinct.")
    return dict(c, prompt=prompt, reflection=reflection, arguments=args)


def public_config(config):
    # A follow-up question can hint at the correction; keep it private until validation.
    c = validate_config(config)
    return {k:v for k,v in c.items() if k != "reflection"}


def validate_response(config, raw, *, skipped=False):
    c = validate_config(config)
    if not isinstance(raw, dict) or set(raw) - {"confidence", "justification"}:
        raise ValueError("Données de décision invalides.")
    if skipped:
        if raw:
            raise ValueError("Une abstention ne contient ni confiance ni justification.")
        return {}
    clean = {}
    if c["confidence"]:
        if not isinstance(raw.get("confidence"), str) or raw["confidence"] not in LEVELS:
            raise ValueError("Sélectionne ton degré de confiance.")
        clean["confidence"] = raw["confidence"]
    elif "confidence" in raw:
        raise ValueError("Confiance non demandée.")
    if "justification" in raw:
        value = raw["justification"]
        if c["justification"] == "choice":
            if type(value) is not int or not 0 <= value < len(c["arguments"]):
                raise ValueError("Sélectionne un argument proposé.")
            clean["justification"] = value
        elif c["justification"] == "text":
            text = _text(value, 600, "Justification")
            if text:
                clean["justification"] = text
        else:
            raise ValueError("Justification non demandée.")
    if c["required"] and "justification" not in clean:
        raise ValueError("Complète la justification.")
    return clean


def describe(config, raw, ok):
    c = validate_config(config)
    level = raw.get("confidence")
    argument = raw.get("justification", "")
    if type(argument) is int:
        argument = c["arguments"][argument]
    diagnosis = ""
    if level:
        if ok:
            diagnosis = "Bonne réponse donnée avec assurance" if level == "high" else "Bonne réponse à consolider"
        else:
            diagnosis = "Erreur à revoir en priorité" if level == "high" else "Notion à retravailler"
    return dict(confidence=LEVELS.get(level, ""), justification=argument,
                diagnosis=diagnosis, reflection=c["reflection"])


def final_answer(q, raw, choice):
    # Only the server's locked marks enter the result. Plain QCM answers remain plain.
    if "decision" not in q or raw.get("unknown"):
        return choice
    extra = validate_response(q["decision"], raw.get("decision", {}))
    return {"format": FORMAT, "choice": choice, "decision": extra}


def scored_choice(q, answer):
    if ("decision" in q and q.get("type") == "single_choice"
            and isinstance(answer, dict) and answer.get("format") == FORMAT):
        return answer["choice"]
    return answer


def read_record(row):
    """Historic reports: use only the immutable snapshot and recorded grade."""
    q = row.get("question_snapshot_json") or {}
    if not isinstance(q, dict) or not q.get("decision") or q.get("type") != "single_choice":
        return None
    try:
        data = row.get("user_answer_json")
        if isinstance(data, str):
            data = json.loads(data)
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            return None
        raw = validate_response(q["decision"], data["decision"])
        return data["choice"], raw, describe(q["decision"], raw, row["is_correct"])
    except (ValueError, KeyError, TypeError, IndexError):
        return None


def has_decisions(quiz):
    return isinstance(quiz, dict) and isinstance(quiz.get("questions"), list) and any(
        isinstance(q, dict) and "decision" in q for q in quiz["questions"])


def _fold(value):
    return unicodedata.normalize("NFKD", str(value or "")).encode("ascii","ignore").decode().casefold()


def protected_title(quiz):
    label = str(quiz.get("quiz_title") or "") + " " + str(quiz.get("question_set_type") or "")
    return bool(re.search(r"exam|assessment|pretest|pre.test|positionnement|evaluation|epreuve", _fold(label)))


def check_workshop(quiz):
    from utils import training_tools, cdpo_preassessment
    # Older, already structured CDPO workshops sometimes omit their exercise label.
    meta = dict(quiz)
    if not meta.get("training_scope") and re.search(r"\bCDPO\b", str(meta.get("quiz_title","")), re.I):
        meta["training_scope"] = "CDPO"
    if not meta.get("question_set_type"):
        meta["question_set_type"] = "Atelier"
    if not training_tools.practice_scope(meta) or cdpo_preassessment.is_prepared_pilot(quiz):
        raise ValueError("Réserve le mode décision aux entraînements avec une formation identifiée, hors prétest et examen.")
    for i, q in enumerate(quiz["questions"], 1):
        if (re.search(r"exam|assessment|pretest|pre.test|positionnement|evaluation|epreuve", _fold(q.get("question_set_type")))
                or q.get("cdpo_pilot")):
            raise ValueError(f"Q{i} : les questions d’évaluation ne sont pas converties.")
        if "decision" in q:
            if q.get("type") != "single_choice" or q.get("training_mode") != "single":
                raise ValueError(f"Q{i} : la décision nécessite un QCM à choix unique.")
            try:
                validate_config(q["decision"])
            except ValueError as exc:
                raise ValueError(f"Q{i} : {exc}") from exc


def prepare(source, *, confidence_for_all=False, scope="", title=""):
    """Build a separate, explicitly enabled training copy. Never edit bank sources."""
    from utils import domain_player, training_tools
    quiz = deepcopy(source)
    rows = quiz.get("questions")
    if not isinstance(rows, list) or not rows or not all(isinstance(q, dict) for q in rows):
        raise ValueError("Aucune série exploitable.")
    if protected_title(quiz):
        raise ValueError("Convertis uniquement un entraînement, jamais une évaluation.")
    if title:
        quiz["quiz_title"] = title.strip()
    scopes = {str(q["training_scope"]).strip().upper() for q in rows if q.get("training_scope")}
    inferred = next(iter(scopes)) if len(scopes)==1 else ""
    quiz["training_scope"] = training_tools.scope_code(quiz.get("training_scope") or scope or inferred)
    if not quiz["training_scope"]:
        raise ValueError("Précise le code de formation, par exemple CDPO (training_scope).")
    quiz["question_set_type"] = quiz.get("question_set_type") or "Entraînement"
    quiz["decision_workshop"] = True
    for i, q in enumerate(rows, 1):
        if not q.get("case_id"):
            q["case_id"] = f"DECISION-{i:03d}"
        if q.get("type") == "single_choice":
            q.setdefault("training_mode", "single")
            if confidence_for_all:
                q.setdefault("decision", dict(DEFAULT))
        if "decision" in q:
            try:
                q["decision"] = validate_config(q["decision"])
            except ValueError as exc:
                raise ValueError(f"Q{i} : {exc}") from exc
    if not has_decisions(quiz):
        raise ValueError("La série ne contient aucun QCM à choix unique.")
    check_workshop(quiz)
    if domain_player.reader(quiz) != "atelier":
        raise ValueError("Vérifie les identifiants uniques de cas, les modalités, les choix et les bonnes réponses.")
    return quiz



def from_columns(row, getter):
    """For CSV/Excel the optional decision_ columns never alter unmarked rows."""
    data = {field: getter(row, "decision_" + field) for field in DEFAULT}
    if not any(data.values()):
        return None

    def flag(name, default):
        s = data[name].casefold()
        if not s:
            return default
        if s not in ("oui","non","true","false","1","0","yes","no"):
            raise ValueError(f"decision_{name} : utilise oui ou non.")
        return s in ("oui","true","1","yes")

    kind = _fold(data["justification"]).strip() or "none"
    kind = {"aucune":"none", "choix":"choice", "texte":"text"}.get(kind, kind)
    return validate_config(dict(confidence=flag("confidence", True),
                                justification=kind, required=flag("required", False),
                                prompt=data["prompt"], reflection=data["reflection"],
                                arguments=data["arguments"].split("|") if data["arguments"] else []))


def confidence_summary(records):
    """No estimate of competence: counts of individual choices, not a second grade."""
    out = {k: {"total":0, "right":0} for k in LEVELS}
    urgent = []
    for row in records:
        parsed = read_record(row)
        level = parsed[1].get("confidence") if parsed else None
        if not level:
            continue
        out[level]["total"] += 1
        if row.get("is_correct"):
            out[level]["right"] += 1
        elif level == "high":
            urgent.append(row.get("question_index"))
    return out, urgent
