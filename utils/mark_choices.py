"""Editable answer keys for the choice controls displayed to learners."""

from utils.choice_labels import choice_labels, correct_choice_indices


def _pilot_choices(question, pilot):
    if not pilot or question.get("type") != "branching_scenario" or question.get("scenario_start") != "Choix":
        return []
    nodes = question.get("scenario_nodes")
    if not isinstance(nodes, list) or not nodes or not isinstance(nodes[0], dict):
        return []
    choices = nodes[0].get("choices")
    if not isinstance(choices, list) or not choices or not all(
        isinstance(c, dict) and isinstance(c.get("label"), str)
        and isinstance(c.get("score"), (int, float))
        for c in choices
    ):
        return []
    return choices


def choice_mark(question, *, pilot):
    """Return display positions, including an empty key that the trainer can repair."""
    if choice_labels(question, is_pilot=pilot):
        return list(correct_choice_indices(question, is_pilot=pilot))
    choices = _pilot_choices(question, pilot)
    if choices:
        return [i for i, choice in enumerate(choices) if choice["score"] > 0]
    return None


def with_choice_mark(question, indices, *, pilot):
    """Apply a trainer's selection, preserving the original question for past attempts."""
    single = choice_labels(question, is_pilot=pilot)
    multiple = _pilot_choices(question, pilot)
    if not (single or multiple):
        raise ValueError("Cette question utilise un autre type de corrigé.")
    if not isinstance(indices, (list, tuple)) or not indices:
        raise ValueError("Sélectionne au moins une bonne réponse.")
    count = len(single or multiple)
    if (any(type(i) is not int or not 0 <= i < count for i in indices)
            or len(set(indices)) != len(indices)):
        raise ValueError("La sélection contient un choix invalide.")
    if single and len(indices) != 1:
        raise ValueError("Sélectionne une seule bonne réponse pour cette question.")
    if sorted(indices) == choice_mark(question, pilot=pilot):
        return question
    if single:
        return {**question, "correct_answer": chr(ord("A") + indices[0])}

    # The same choices occur again in follow-up nodes, sometimes in a different
    # order. The player reads the first node, while the stored scenario keeps
    # a score for every occurrence of an option.
    by_label = {choice["label"]: i for i, choice in enumerate(multiple)}
    if len(by_label) != count:
        raise ValueError("Donne un texte distinct à chaque choix avant de modifier le corrigé.")
    by_id = {c["id"]: i for i, c in enumerate(multiple) if isinstance(c.get("id"), str) and c["id"]}
    if len(by_id) != count:
        by_id = {}
    selected = set(indices)
    updated_nodes = []
    for node in question["scenario_nodes"]:
        if not isinstance(node, dict) or not isinstance(node.get("choices"), list):
            raise ValueError("Les choix de ce scénario sont incomplets.")
        choices = []
        for choice in node["choices"]:
            if not isinstance(choice, dict) or not isinstance(choice.get("score"), (int, float)):
                raise ValueError("Le barème de ce scénario est incomplet.")
            index = by_id.get(choice.get("id"), by_label.get(choice.get("label")))
            if index is None:
                # Extra choices unique to a subsequent branch retain their own score.
                choices.append(choice)
                continue
            score = choice["score"]
            if (score > 0) != (index in selected):
                choices.append({**choice, "score": int(index in selected)})
            else:
                choices.append(choice)
        updated_nodes.append({**node, "choices": choices})
    return {**question, "scenario_nodes": updated_nodes}
