"""Synthetic Atelier feedback examples. The native score must be preserved."""
import pytest

from utils.atelier_feedback import feedback
from utils.domain_player import UNKNOWN, _decode
from utils.interactive_scenarios import evaluate_scenario


def grade(score, key=None):
    return {"score": score, "is_correct": score == 1, "correct_answer": key}


def test_single_correct_letter_refers_to_visible_button_even_when_abstaining():
    q = dict(training_mode="single", options=[UNKNOWN, "Lune", "Soleil"],
             correct_answer="C", feedbacks={"A": "Masqué", "B": "Satellite", "C": "Étoile"})
    shown = {"mode": "single", "options": q["options"][1:]}
    for skipped in (True, False):
        answer = _decode(q, shown, {"unknown": skipped, "values": [] if skipped else [1]})
        result = feedback(q, shown, answer, grade(0 if skipped else 1))
        assert result["lines"] == ["Réponse attendue · B", "A · Satellite", "B · Étoile"]
        assert result["heading"] == ("À découvrir" if skipped else "Bonne réponse")


def test_multiple_has_two_visible_solutions_and_preserves_partial_grade():
    q = {"training_mode": "multiple", "scenario_nodes": [{"choices": [
        dict(score=int(i > 1), rationale=f"Motif {i}") for i in [1, 2, 3]
    ]}]}
    result = feedback(q, {"mode": "multiple"}, {"path": []}, grade(.5))
    assert result["heading"] == "Partiellement correct · 1 / 2"
    assert result["score"] == .5 and not result["ok"]
    assert result["lines"][0] == "Réponses attendues · B et C"
    assert result["lines"][1] == "A · À écarter. Motif 1"


@pytest.mark.parametrize("mode", ["sort", "scenario"])
def test_graph_replays_actual_branch_or_gives_model_path(mode):
    def node(name, yes="END", no="END"):
        return dict(id=name, prompt=name + " ?", choices=[
            dict(id=label, next=link, label=label, consequence="Suite", score=score,
                 rationale=f"Motif {name} {label}")
            for label, link, score in (("Oui", yes, 1), ("Non", no, 0))
        ])

    q = dict(training_mode=mode, scenario_start="Test",
             scenario_nodes=[node("Test", "Valide", "Erreur"), node("Valide"), node("Erreur")])
    chosen = {"path": [{"node_id": "Test", "choice_id": "Non"}, {"node_id": "Erreur", "choice_id": "Oui"}]}
    seen = feedback(q, {"mode": mode}, chosen, evaluate_scenario(q, chosen))
    assert seen["heading"] == "Partiellement correct · 1 / 2"
    assert seen["lines"][0].startswith("✗ 1.") and seen["lines"][-1].startswith("✓ 2.")
    assert "Motif Erreur Oui" in seen["lines"][-1]
    model = feedback(q, {"mode": mode}, UNKNOWN, grade(0))
    assert model["heading"] == "À découvrir"
    assert "Motif Valide Oui" in model["lines"][1]


def test_pairs_order_and_gaps_are_readable():
    match = feedback({}, {"mode": "match", "rows": ["B", "A"]}, {"A": "2", "B": "1"},
                     grade(.5, {"A": "2", "B": "3"}))
    assert match["lines"] == ["✗ B → 3", "✓ A → 2"]
    order = feedback({"case_id": "TEST", "items": [dict(text=t) for t in ("Fin", "Début")]},
                     {"mode": "order"}, UNKNOWN, grade(0, ["B", "A"]))
    assert order["lines"] == ["1. Début", "2. Fin"]
    fill = feedback({}, {"mode": "fill", "prompt": "Je [1]. Tu [2]."},
                    {"1": "lis", "2": "vis"}, grade(.5, ["lis", "écris"]))
    assert fill["lines"] == ["✓ Je lis.", "✗ Tu écris."]


def test_image_explains_the_selected_zone_and_identifies_expected_one():
    zones = [dict(id="A", label="Gauche", x_pct=20, y_pct=50, radius_pct=6, is_target=False,
                  feedback="Trop à gauche."),
             dict(id="B", label="Centre", x_pct=50, y_pct=50, radius_pct=6, is_target=True)]
    result = feedback({"hotspots": zones}, {"mode": "image", "needed": 1},
                      {"points": [{"x": 20, "y": 50}]}, grade(0))
    assert result["lines"] == ["Zone attendue · B · Centre", "A · Trop à gauche."]
