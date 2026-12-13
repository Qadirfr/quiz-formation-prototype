"""Append a zone to an existing image or a decision to an existing scenario step."""

import math

from utils.interactive_scenarios import validate_scenario
from utils.visual_hotspots import validate_visual_question


# CDPO image buttons are centred on y_pct and have height 17% in test.css.
CDPO_ROW_HEIGHT = 17


def _text(values, key):
    value = values.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Renseigne le texte de la nouvelle proposition et son explication.")
    return value.strip()


def _number(values, key):
    value = values.get(key)
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("Saisis une valeur numérique valide.")
    return value


def _distinct(text, items):
    identity = " ".join(text.casefold().split())
    if any(" ".join(item["label"].casefold().split()) == identity for item in items):
        raise ValueError("Ce libellé existe déjà parmi les propositions.")


def _append_zone(question, values, pilot):
    label = _text(values, "text")
    target = values.get("correct")
    if type(target) is not bool:
        raise ValueError("Indique si la nouvelle zone est une réponse correcte.")
    feedback = values.get("feedback", "")
    if not isinstance(feedback, str) or (target and not feedback.strip()):
        raise ValueError("Explique pourquoi la nouvelle zone est attendue dans le corrigé.")
    feedback = feedback.strip()
    x, y, radius = (_number(values, field) for field in ("x", "y", "radius"))
    zones = question.get("hotspots") or []
    _distinct(label, zones)
    if pilot:
        if not CDPO_ROW_HEIGHT / 2 <= y <= 100 - CDPO_ROW_HEIGHT / 2:
            raise ValueError("Place la bande entièrement dans l’image, entre 8,5 et 91,5 % de hauteur.")
        if any(abs(y - float(z["y_pct"])) < CDPO_ROW_HEIGHT for z in zones):
            raise ValueError("Place la nouvelle bande à au moins 17 % de hauteur des centres existants.")
    elif any(round(x, 2) == round(float(z["x_pct"]), 2) and
             round(y, 2) == round(float(z["y_pct"]), 2) for z in zones):
        raise ValueError("Une zone occupe déjà ce centre. Choisis un autre emplacement.")
    ids = {zone["id"] for zone in zones}
    number = next(i for i in range(1, len(ids) + 2) if f"Z{i}" not in ids)
    zone = {"id": f"Z{number}", "label": label, "x_pct": x, "y_pct": y,
            "radius_pct": radius, "is_target": target, "feedback": feedback}
    updated = {**question, "hotspots": [*zones, zone]}
    problems = validate_visual_question(updated)
    if problems:
        raise ValueError(problems[0])
    return updated


def _append_decision(question, values):
    label = _text(values, "text")
    consequence = _text(values, "consequence")
    score = _number(values, "score")
    nodes = question.get("scenario_nodes") or []
    node = next((n for n in nodes if n["id"] == values.get("node")), None)
    if node is None or len(node["choices"]) >= 4:
        raise ValueError("Choisis une étape comportant moins de quatre décisions.")
    _distinct(label, node["choices"])
    target = values.get("next")
    if not isinstance(target, str) or (target != "END" and not any(n["id"] == target for n in nodes)):
        raise ValueError("Choisis une étape de destination ou la fin du scénario.")
    ids = {c["id"] for c in node["choices"]}
    letter = next(letter for letter in "ABCD" if letter not in ids)
    item = {"id": letter, "label": label, "consequence": consequence, "score": score, "next": target}
    updated = {**question, "scenario_nodes": [
        {**n, "choices": [*n["choices"], item]} if n is node else n for n in nodes
    ]}
    problems = validate_scenario(updated)
    if problems:
        raise ValueError(problems[0])
    return updated


def append_visual_decision(question, operation, values, *, pilot):
    if isinstance(values, dict):
        if operation == "zone" and question.get("type") == "image_hotspots":
            return _append_zone(question, values, pilot)
        if operation == "decision" and question.get("type") == "branching_scenario" and not pilot:
            return _append_decision(question, values)
    raise ValueError("Cet ajout ne correspond pas au format de la question.")
