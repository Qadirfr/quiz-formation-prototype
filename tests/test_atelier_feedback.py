"""Synthetic Atelier feedback examples. The native score must be preserved."""
import pytest

from utils.atelier_feedback import feedback, selected_lines
from utils.atelier_sections import correction_sections, parse_sections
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


def test_structured_blocks_keep_order_paragraphs_and_inline_formatting():
    explanation = (
        "**Réponse attendue**\r\nB · Choisir **deux**.\r\n\r\n"
        "**Pourquoi écarter les autres choix ?**\r\nA · Trop peu.\r\nC · Trop.\r\n"
        "**Raisonnement**\r\nCalcul.\r\n\r\nDeuxième paragraphe.\r\n"
        "**Références et portée**\r\nNotes.\r\n"
        "**Domaine d’évaluation**\r\nCompter.\r\n"
        "**À retenir pour l’examen**\r\nVérifier.\r\n"
        "**Point de vigilance du DPO**\r\nLire <b>avant</b>."
    )
    q = dict(explanation=explanation, remediation="Recommencer.")
    blocks = correction_sections(q)
    assert [b["kind"] for b in blocks] == ["keyed", "pitfall"] + ["detail"] * 5 + ["practice"]
    assert blocks[0]["body"] == "B · Choisir **deux**."
    assert blocks[1]["body"] == "A · Trop peu.\nC · Trop."
    assert blocks[2]["body"] == "Calcul.\n\nDeuxième paragraphe."
    assert blocks[-2]["body"] == "Lire <b>avant</b>."
    assert blocks[-1] == {"title": "Pour progresser", "body": "Recommencer.", "kind": "practice"}
    q["explanation"] += "\n\n**Pour progresser**\nRecommencer."
    assert correction_sections(q) == blocks


@pytest.mark.parametrize("legacy", [
    None, "Du **texte**.", "**Réponse attendue**\nA",
    "**Réponse attendue**\nA\n**Autre**\n",
    "Introduction.\n**Réponse attendue**\nA\n**Règle**\nB",
    "**Premier point**\nA\n**Second point**\nB",
])
def test_plain_and_incomplete_edits_keep_legacy_rendering(legacy):
    assert not parse_sections(legacy)
    q = dict(training_mode="single", options=["Un", "Deux"], correct_answer="B",
             explanation=legacy, remediation="Relire.")
    result = feedback(q, {"mode": "single"}, "A", grade(0))
    assert "sections" not in result and result["explanation"] == (legacy or "")
    assert result["lines"][0] == "Réponse attendue · B" and result["remediation"] == "Relire."


def test_structured_solution_is_private_until_each_response_is_locked():
    from utils.atelier_ui import process, public_deck
    items = [dict(training_mode="single", question="Quelle couleur ?", type="single_choice",
                  options=["Vert", UNKNOWN, "Rouge"], correct_answer="C", case_id=f"synthetic-{i}",
                  explanation=f"**Réponse attendue**\nB · Rouge\n**Raisonnement**\nSecret {i}",
                  remediation="Revoir le cours.") for i in (1, 2)]
    shown = public_deck(items, preview=False)
    state = {"marks": {}}
    assert "Secret" not in str(shown) and "Revoir le cours" not in str(shown)
    for i, skip in enumerate((False, True)):
        event = dict(action="mark", index=i, version="v1", attempt_id=7, request=f"req{i}",
                     answer={"unknown": skip, "values": [] if skip else [1]})
        process(event, state, items, shown, lambda _, value: grade(int(value == "C")),
                version="v1", attempt_id=7)
        mark = state["marks"][str(i)]
        assert mark["selected"] == (["Je ne sais pas encore."] if skip else ["B · Rouge"])
        assert mark["heading"] == ("À découvrir" if skip else "Bonne réponse")
        assert mark["sections"] == correction_sections(items[i])
        assert not {"lines", "explanation", "remediation"}.intersection(mark)
        if i == 0:
            assert "Secret 2" not in str(state) and str(state).count("Secret 1") == 1


@pytest.mark.parametrize(("mode", "lines"), [
    ("multiple", ["B · Non", "A · Oui"]),
    ("sort", ["Alpha → Non", "Suite → Oui"]),
    ("scenario", ["✗ Non", "✓ Oui"]),
])
def test_structured_choice_history_uses_the_actual_path_and_visible_letters(mode, lines):
    def node(name, yes="END", no="END"):
        return dict(id=name, prompt=name, choices=[
            dict(id=k, label=label, next=link, consequence="Suite", score=score)
            for k, label, link, score in (("x", "Oui", yes, 1), ("y", "Non", no, 0))
        ])

    q = dict(training_mode=mode, scenario_start="Alpha",
             scenario_nodes=[node("Alpha", "Autre", "Suite"), node("Autre"), node("Suite")],
             explanation="**Réponses attendues**\nVoir le modèle.\n**Confusion à éviter**\nNe pas inverser.")
    q["scenario_nodes"][-1]["choices"].reverse()
    answer = {"path": [{"node_id": "Alpha", "choice_id": "y"}, {"node_id": "Suite", "choice_id": "x"}]}
    mark = feedback(q, {"mode": mode}, answer, evaluate_scenario(q, answer))
    assert mark["selected"] == lines
    assert mark["score"] == .5 and mark["heading"] == "Partiellement correct · 1 / 2"
    assert selected_lines(q, {"path": [{"node_id": "Autre", "choice_id": "x"}]}) == []


def test_native_response_lines_keep_card_pairs_order_steps_and_hidden_abstentions():
    assert selected_lines(dict(type="true_false", options=["Vrai", UNKNOWN, "Faux"]), "B") == [UNKNOWN + "."]
    assert selected_lines(dict(training_mode="match", pairs=[{"left": "B"}, {"left": "A"}]),
                          {"A": "Un", "B": "Deux"}) == ["B → Deux", "A → Un"]
    assert selected_lines(dict(training_mode="fill"), {"2": "fin", "1": "début"}) == ["1. début", "2. fin"]
    assert selected_lines(dict(training_mode="order", ordering_items=[{"text": "Y"}, {"text": "X"}]),
                          ["B", "A"]) == ["1. X", "2. Y"]
    zones = [dict(label="Gauche", x_pct=20, y_pct=50, radius_pct=6)]
    assert selected_lines(dict(training_mode="image", hotspots=zones),
                          {"points": [{"x": 20, "y": 50}]}) == ["A · Gauche"]
    assert selected_lines({"training_mode": "multiple"}, UNKNOWN) == [UNKNOWN + "."]
    assert selected_lines({"training_mode": "match"}, {"old": True}) == []
    assert selected_lines(None, None) == [] and correction_sections(None) == []
