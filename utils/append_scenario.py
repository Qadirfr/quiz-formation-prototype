"""Extend the CDPO selection and sorting exercises without changing existing marks."""
from string import ascii_uppercase

from utils.interactive_scenarios import MAX_NODES, validate_scenario
from utils.question_schema import normalize_text


def _distinct_text(value, existing):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Saisis le libellé à ajouter.")
    value = value.strip()
    key = normalize_text(value) or value.casefold()
    if any((normalize_text(text) or text.casefold()) == key for text in existing):
        raise ValueError("Ce libellé existe déjà dans la question.")
    return value


def _next_letter(choices):
    used = {c["id"] for c in choices}
    for letter in ascii_uppercase:
        if letter not in used:
            return letter
    raise ValueError("Tous les identifiants de proposition de A à Z sont utilisés.")


def _decision(letter, text, score, destination):
    return {"id": letter, "label": text, "score": score, "next": destination,
            "consequence": "Réponse enregistrée."}


def _add_choice(nodes, text, correct):
    if type(correct) is not bool:
        raise ValueError("Indique si la proposition est une bonne réponse.")
    first = nodes[0]["choices"]
    roots = {c["id"] for c in first}
    branches = {node["id"]: node for node in nodes[1:]}
    if {c["next"] for c in first} != set(branches) or len(first) != len(branches):
        raise ValueError("La structure des suites de ce scénario nécessite une édition par étape.")
    for choice in first:
        following = branches[choice["next"]]["choices"]
        if ({c["id"] for c in following} != roots - {choice["id"]}
                or any(c["next"] != "END" for c in following)):
            raise ValueError("Les suites du scénario ne proposent pas les mêmes combinaisons.")
    letter = _next_letter(first)
    node_id = "Suite" + letter
    if node_id in branches:
        node_id = next(f"Suite{i}" for i in range(1, MAX_NODES + 1) if f"Suite{i}" not in branches)
    option = _decision(letter, text, int(correct), node_id)
    nodes_out = [{**nodes[0], "choices": [*first, option]}]
    for node in nodes[1:]:
        nodes_out.append({**node, "choices": [*node["choices"], {**option, "next": "END"}]})
    nodes_out.append({"id": node_id, "prompt": "Choisis une autre proposition.",
                      "choices": [_decision(c["id"], c["label"], c["score"], "END") for c in first]})
    return nodes_out


def _add_sort_item(nodes, operation, text, target):
    first = nodes[0]["choices"]
    categories = {(c["id"], c["label"]) for c in first}
    for index, node in enumerate(nodes):
        next_node = nodes[index + 1]["id"] if index + 1 < len(nodes) else "END"
        if ({(c["id"], c["label"]) for c in node["choices"]} != categories
                or any(c["next"] != next_node for c in node["choices"])):
            raise ValueError("Ce scénario utilise des embranchements plutôt qu’une série de cartes.")
    if operation == "category":
        letter = _next_letter(first)
        return [
            {**node, "choices": [*node["choices"], _decision(letter, text, 0, node["choices"][0]["next"])]}
            for node in nodes
        ]
    if type(target) is not int or not 0 <= target < len(first):
        raise ValueError("Choisis la catégorie attendue pour la nouvelle carte.")
    existing_ids = {node["id"] for node in nodes}
    node_id = next(f"S{i}" for i in range(1, MAX_NODES + 1) if f"S{i}" not in existing_ids)
    last = nodes[-1]
    new_last = {**last, "choices": [{**c, "next": node_id} for c in last["choices"]]}
    card = {"id": node_id, "prompt": text, "choices": [
        _decision(c["id"], c["label"], int(i == target), "END") for i, c in enumerate(first)
    ]}
    return [*nodes[:-1], new_last, card]


def append_scenario(question, operation, values):
    """Return a new question for a choice, a card (zero-based category), or a category."""
    if question.get("type") != "branching_scenario" or not isinstance(values, dict):
        raise ValueError("Cette question utilise un autre format.")
    errors = validate_scenario(question)
    if errors:
        raise ValueError(errors[0])
    nodes = question["scenario_nodes"]
    multiple = question["scenario_start"] == "Choix"
    if nodes[0]["id"] != question["scenario_start"] or operation not in (
        ("choice",) if multiple else ("card", "category")
    ):
        raise ValueError("Cet ajout ne correspond pas au format de la question.")
    if operation != "category" and len(nodes) >= MAX_NODES:
        raise ValueError(f"Le scénario a atteint sa limite de {MAX_NODES} étapes.")
    existing = ([n["prompt"] for n in nodes] if operation == "card" else
                [c["label"] for c in nodes[0]["choices"]] + ["Je ne sais pas encore"])
    text = _distinct_text(values.get("text"), existing)
    added = (_add_choice(nodes, text, values.get("correct")) if multiple else
             _add_sort_item(nodes, operation, text, values.get("target")))
    result = {**question, "scenario_nodes": added}
    errors = validate_scenario(result)
    if errors:
        raise ValueError(errors[0])
    return result
