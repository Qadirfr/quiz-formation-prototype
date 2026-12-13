"""Editable answer text for the structured activities of the CDPO pre-assessment."""

from utils.pilot_item_labels import pilot_item_fields, with_pilot_item_fields
from utils.pilot_scenario_labels import pilot_scenario_fields, with_pilot_scenario_fields


def response_fields(question):
    if question.get("type") == "branching_scenario":
        return pilot_scenario_fields(question)
    return pilot_item_fields(question)


def with_response_fields(question, edits):
    if question.get("type") == "branching_scenario":
        return with_pilot_scenario_fields(question, edits)
    return with_pilot_item_fields(question, edits)
