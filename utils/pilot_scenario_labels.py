"""Editable propositions and rows for the CDPO multiple-choice and sorting activities."""

from utils.question_schema import normalize_text


def pilot_scenario_fields(question):
    """Return each text shown in the player once, with its trainer-only scoring hint."""
    nodes = question.get("scenario_nodes")
    if question.get("type") != "branching_scenario" or not isinstance(nodes, list) or not nodes:
        return []
    if not all(isinstance(node, dict) and isinstance(node.get("choices"), list) for node in nodes):
        return []
    choices = nodes[0]["choices"]
    if not choices or not all(
        isinstance(c, dict) and isinstance(c.get("label"), str)
        and isinstance(c.get("score"), (int, float))
        for node in nodes for c in node["choices"]
    ):
        return []
    multiple = question.get("scenario_start") == "Choix"
    fields = []
    categories = {}
    for index, choice in enumerate(choices):
        letter = chr(ord("A") + index)
        label = ("Choix " if multiple else "Catégorie ") + letter
        hint = f"Le choix {letter} est une bonne réponse." if multiple and choice["score"] > 0 else ""
        fields.append((f"choice_{index}", label, choice["label"], hint))
        categories[choice["label"]] = letter
    if not multiple:
        for index, node in enumerate(nodes):
            winner = next((choice["label"] for choice in node["choices"] if choice["score"] > 0), None)
            if winner not in categories or not isinstance(node.get("prompt"), str):
                return []
            hint = f"Catégorie attendue : {categories[winner]}."
            fields.append((f"row_{index}", f"Élément {index + 1}", node["prompt"], hint))
    return fields


def with_pilot_scenario_fields(question, edits):
    """Update labels, including their repetitions along each possible scenario path."""
    fields = pilot_scenario_fields(question)
    original = {key: value for key, _, value, _ in fields}
    if not isinstance(edits, dict) or edits.keys() - original.keys():
        raise ValueError("Un champ ne correspond plus aux propositions de cette question.")
    if any(not isinstance(value, str) or not value.strip() for value in edits.values()):
        raise ValueError("Renseigne le texte de chaque proposition et de chaque élément à classer.")
    texts = {**original, **{key: value.strip() for key, value in edits.items() if value != original[key]}}
    if texts == original:
        return question

    nodes = question["scenario_nodes"]
    first = nodes[0]["choices"]
    old_labels = [choice["label"] for choice in first]
    new_labels = [texts[f"choice_{i}"] for i in range(len(first))]
    normalized = [normalize_text(value) or value.casefold() for value in new_labels]
    if len(set(old_labels)) != len(first) or len(set(normalized)) != len(first):
        raise ValueError("Donne un texte distinct à chaque choix.")
    if normalize_text("Je ne sais pas encore") in normalized:
        raise ValueError("Le bouton « Je ne sais pas encore » est déjà prévu pour le stagiaire.")
    renames = dict(zip(old_labels, new_labels))
    updated = []
    for index, node in enumerate(nodes):
        choices = [
            {**choice, "label": renames.get(choice["label"], choice["label"])}
            for choice in node["choices"]
        ]
        node = {**node, "choices": choices}
        if f"row_{index}" in texts:
            node["prompt"] = texts[f"row_{index}"]
        updated.append(node)
    return {**question, "scenario_nodes": updated}
