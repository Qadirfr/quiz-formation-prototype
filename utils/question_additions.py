"""Extend the current question without changing the saved quiz's list of questions."""

from utils.append_items import append_item
from utils.append_scenario import append_scenario
from utils.append_visual_decision import append_visual_decision


def new_correct_indices(question, answer_indices, additions, *, pilot):
    """Positions to mark when the trainer deselects every old choice or image zone."""
    key = answer_indices.get("key") if isinstance(answer_indices, dict) else answer_indices
    if key != []:
        return []
    if question.get("type") == "image_hotspots":
        operation = "zone"
        count = len(question["hotspots"])
    elif pilot and question.get("scenario_start") == "Choix":
        operation = "choice"
        count = len(question["scenario_nodes"][0]["choices"])
    else:
        return []
    positions = []
    for name, values in additions:
        if name == operation:
            if values.get("correct") is True:
                positions.append(count)
            count += 1
    return positions


def apply_additions(question, additions, *, pilot):
    for operation, values in additions:
        if operation in ("zone", "decision"):
            question = append_visual_decision(question, operation, values, pilot=pilot)
        elif pilot and question.get("type") == "branching_scenario":
            question = append_scenario(question, operation, values)
        else:
            question = append_item(question, operation, values, pilot=pilot)
    return question
