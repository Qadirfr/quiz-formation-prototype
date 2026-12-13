"""Trainer answer keys for the structured exercises in ordinary saved quizzes."""

import math
import re
from collections import Counter

from utils.interactive_lot2 import parse_word_bank, usable_word_bank
from utils.interactive_scenarios import validate_scenario
from utils.visual_hotspots import validate_visual_question


def _unique(values):
    return list(dict.fromkeys(values))


def _fill_state(question):
    count = len(re.findall(r"\[\s*(?:\.\.\.|…+)\s*\]", str(question.get("question") or "")))
    if not count:
        return None
    blanks = question.get("blanks")
    accepted = []
    if isinstance(blanks, list) and len(blanks) == count:
        for blank in blanks:
            if isinstance(blank, dict):
                main = blank.get("correct_answer") or blank.get("answer") or blank.get("value")
                others = parse_word_bank(blank.get("accepted_answers") or blank.get("accepted"))
                accepted.append(_unique(([str(main).strip()] if main else []) + others))
            else:
                accepted.append([blank] if isinstance(blank, str) and blank.strip() else [])
    if len(accepted) != count or not all(accepted):
        primary = parse_word_bank(question.get("correct_answers"))
        if len(primary) != count:
            primary = parse_word_bank(question.get("correct_answer"))
        if len(primary) != count:
            primary = parse_word_bank(question.get("accepted_answers"))
        if len(primary) != count:
            return None
        accepted = [[word] for word in primary]
    words = parse_word_bank(question.get("word_bank"))
    # The generic learner can type a free response when the imported bank
    # cannot supply the tokens. Include those existing solutions in the form.
    options = _unique(words + [group[0] for group in accepted])
    return dict(mode="fill_blank", rows=[f"Trou {i + 1}" for i in range(count)], options=options,
                key=[options.index(group[0]) for group in accepted], aliases=[a[1:] for a in accepted])


def generic_mark(question):
    mode = question.get("type")
    if mode == "fill_blank":
        return _fill_state(question)
    if mode == "matching":
        pairs = question.get("pairs") or []
        if not pairs or not all(isinstance(p, dict) and p.get("left") and p.get("right") for p in pairs):
            return None
        options = _unique(p["right"] for p in pairs)
        return dict(mode=mode, rows=[p["left"] for p in pairs], options=options,
                    key=[options.index(p["right"]) for p in pairs])
    if mode == "ordering":
        items = question.get("ordering_items") or question.get("items") or []
        if not items or not all(isinstance(p, dict) and p.get("label") and p.get("text") for p in items):
            return None
        labels = [str(p["label"]).upper() for p in items]
        order = question.get("correct_order") or question.get("expected_order")
        if not isinstance(order, list) or set(order) != set(labels) or len(order) != len(labels):
            return None
        return dict(mode=mode, rows=[f"Position {i+1}" for i in range(len(items))],
                    options=[p["text"] for p in items], labels=labels, key=[labels.index(k) for k in order])
    if mode == "image_hotspots":
        if validate_visual_question(question):
            return None
        zones = question["hotspots"]
        return dict(mode=mode, rows=[], options=[p["label"] for p in zones],
                    key=[i for i,p in enumerate(zones) if p["is_target"]],
                    feedback=[p.get("feedback") or "" for p in zones])
    if mode == "branching_scenario":
        if validate_scenario(question):
            return None
        rows, scores = [], []
        for node in question["scenario_nodes"]:
            for option in node["choices"]:
                rows.append(f'{node["id"]} · {option["label"]}')
                scores.append(float(option["score"]))
        return dict(mode=mode, rows=rows, options=[], key=scores)
    return None


def with_generic_mark(question, edits):
    state = generic_mark(question)
    if not state or not isinstance(edits, dict) or not isinstance(edits.get("key"), list):
        raise ValueError("Le corrigé de cette question est incomplet.")
    kind = state["mode"]
    allowed = {"key"} | ({"feedback"} if kind == "image_hotspots" else {"aliases"} if kind == "fill_blank" else set())
    if edits.keys() - allowed:
        raise ValueError("Le corrigé contient un champ inconnu.")
    key = edits["key"]
    base = state["key"]
    if kind == "branching_scenario":
        if len(key) != len(base) or any(type(n) not in (int, float) or not math.isfinite(n) or not 0 <= n <= 1 for n in key):
            raise ValueError("Attribue à chaque décision un score compris entre 0 et 1.")
        if key == base:
            return question
        scores = iter(key)
        nodes = [{**node, "choices": [{**option, "score": next(scores)} for option in node["choices"]]}
                 for node in question["scenario_nodes"]]
        return {**question, "scenario_nodes": nodes}
    options = state["options"]
    if any(type(n) is not int or not 0 <= n < len(options) for n in key):
        raise ValueError("Choisis une réponse disponible pour chaque élément.")
    if kind == "image_hotspots":
        if not key or len(set(key)) != len(key):
            raise ValueError("Sélectionne les zones attendues, chacune une seule fois.")
        feedback = edits.get("feedback", state["feedback"])
        if not isinstance(feedback, list) or len(feedback) != len(options) or any(not isinstance(f, str) for f in feedback):
            raise ValueError("Vérifie les explications des zones de l’image.")
        if set(key) == set(base) and feedback == state["feedback"]:
            return question
        zones = []
        for i, spot in enumerate(question["hotspots"]):
            result = {**spot, "is_target": i in key}
            if feedback[i] != state["feedback"][i]:
                result["feedback"] = feedback[i].strip()
            zones.append(result)
        updated = {**question, "hotspots": zones}
        issues = validate_visual_question(updated)
        if issues:
            raise ValueError(issues[0])
        return updated
    if len(key) != len(base):
        raise ValueError("Choisis une réponse pour chaque position.")
    if kind == "fill_blank":
        return _with_fill_mark(question, state, edits)
    if Counter(key) != Counter(base):
        raise ValueError("Affecte chaque proposition autant de fois qu’elle apparaît dans l’exercice.")
    if key == base:
        return question
    if kind == "ordering":
        order = [state["labels"][i] for i in key]
        updated = {**question, "correct_order": order, "correct_answer": " → ".join(order)}
        if "expected_order" in updated:
            updated["expected_order"] = order
        return updated
    pairs = [{**pair, "right": options[i]} for pair, i in zip(question["pairs"], key)]
    return {**question, "pairs": pairs, "correct_answer": {p["left"]: p["right"] for p in pairs}}


def _with_fill_mark(question, state, edits):
    key = edits["key"]
    aliases = edits.get("aliases", state["aliases"])
    if not isinstance(aliases, list) or len(aliases) != len(key) or not all(
        isinstance(group, list) and all(isinstance(v, str) and v.strip() for v in group) for group in aliases
    ):
        raise ValueError("Renseigne les variantes acceptées trou par trou.")
    if key == state["key"] and aliases == state["aliases"]:
        return question
    primary = [state["options"][i] for i in key]
    old = [state["options"][i] for i in state["key"]]
    words = question.get("word_bank")
    if usable_word_bank(words, old) and not usable_word_bank(words, primary):
        raise ValueError("Le choix d’un mot pour plusieurs trous nécessite autant de jetons dans la liste.")
    blanks = []
    original = question.get("blanks") or []
    for i, answer in enumerate(primary):
        row = dict(original[i]) if i < len(original) and isinstance(original[i], dict) else {}
        others = aliases[i]
        if answer != old[i] and others == state["aliases"][i]:
            others = []
        alternatives = _unique([answer] + [v.strip() for v in others])
        row.update(correct_answer=answer, accepted_answers=alternatives)
        for k in ("value", "answer"):
            if k in row:
                row[k] = answer
        if "accepted" in row:
            row["accepted"] = alternatives
        blanks.append(row)
    result = {**question, "blanks": blanks, "correct_answers": primary, "correct_answer": " | ".join(primary)}
    if "accepted_answers" in question:
        result["accepted_answers"] = blanks[0]["accepted_answers"] if len(primary) == 1 else primary
    return result
