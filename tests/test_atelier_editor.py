"""Trainer preview and save via the workshop reader, on a short synthetic quiz."""
import json

import pytest
from streamlit.testing.v1 import AppTest

from utils import atelier_ui, database as db, domain_player as player


@pytest.fixture
def workshop(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "atelier.sqlite"))
    db.init_quiz_history_db.cache_clear()

    def node(name, choices):
        return dict(id=name, prompt=name, choices=choices)

    def option(name, good, target):
        return dict(id=name, label=f"Libellé {name}", next=target, score=int(good),
                    rationale="Justification", consequence="Justification")

    def exercise(mode, nodes):
        return dict(type="branching_scenario", question="Question " + mode, case_id="test-" + mode,
                    training_mode=mode, scenario_nodes=nodes, scenario_start=nodes[0]["id"])

    multiple = [node("Selection", [option(k, k in "AC", "Suite" + k) for k in "ABCD"])]
    multiple.extend(node("Suite" + k, [option(j, j in "AC", "END") for j in "DCBA" if j != k])
                    for k in "ABCD")
    cards = [node("CarteX", [option(k, k == "A", "CarteY") for k in "AB"]),
             node("CarteY", [option(k, k == "B", "END") for k in "AB"])]
    quiz = dict(training_scope="CDPO", quiz_title="Domaine 2", questions=[
        exercise("multiple", multiple), exercise("sort", cards)])
    quiz_id = db.save_quiz(quiz)
    assert player.reader(quiz) == "atelier"
    yield quiz_id, quiz
    db.init_quiz_history_db.cache_clear()


def _editor(quiz_id):
    app = AppTest.from_string("from utils.quiz_editor_ui import render_editor\n"
                              f"render_editor({quiz_id}, None, evaluator=lambda q, a: dict())")
    app.secrets = {}
    app.run()
    assert any(b.label == "Tester les 2 questions" for b in app.button)
    app.toggle(key=f"edit_quiz_{quiz_id}").set_value(True).run()
    assert not app.exception
    return app


def _click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def test_multiple_live_count_consistent_branches_and_private_preview(workshop):
    quiz_id, original = workshop
    app = _editor(quiz_id)
    prefix = f"question_form_{quiz_id}_0_0"
    assert not app.number_input
    app.checkbox(key=prefix + "_correct_0").uncheck().run()
    assert any("1 / 2" in c.value for c in app.caption)
    _click(app, "Aperçu stagiaire")
    assert app.error and db.load_quiz(quiz_id) == original
    app.checkbox(key=prefix + "_correct_1").check()
    app.text_area(key=prefix + "_flat_option_1").input("Option corrigée")
    app.text_area(key=prefix + "_flat_why_1").input("Nouveau motif")
    _click(app, "Aperçu stagiaire")
    assert not app.error and db.load_quiz(quiz_id) == original
    widget, = app.get("component_instance")
    draft = json.loads(widget.proto.json_args)["questions"][0]
    assert draft["options"][1] == "Option corrigée" and draft["mode"] == "multiple"
    assert "Nouveau motif" not in repr(draft)
    _click(app, "Valider et enregistrer")
    saved = db.load_quiz(quiz_id)
    assert player.reader(saved) == "atelier" and saved["questions"][1] == original["questions"][1]
    for node in saved["questions"][0]["scenario_nodes"]:
        for choice in node["choices"]:
            assert choice["score"] == int(choice["id"] in "BC")
            if choice["id"] == "B":
                assert choice["label"] == "Option corrigée"
                assert choice["rationale"] == choice["consequence"] == "Nouveau motif"


def test_sort_shows_all_categories_for_every_card_and_can_reuse_one(workshop):
    quiz_id, original = workshop
    app = _editor(quiz_id)
    app.selectbox(key=f"edit_question_{quiz_id}").select(1).run()
    assert not app.exception and not app.number_input
    assert [r.options for r in app.radio] == [["Libellé A", "Libellé B"]] * 2
    prefix = f"question_form_{quiz_id}_1_0"
    app.text_area(key=prefix + "_flat_option_0").input("Catégorie modifiée").run()
    app.text_area(key=prefix + "_flat_card_1").input("Carte révisée")
    app.radio(key=prefix + "_category_1").set_value(0)
    _click(app, "Aperçu stagiaire")
    _click(app, "Valider et enregistrer")
    assert not app.error
    quiz = db.load_quiz(quiz_id)
    assert player.reader(quiz) == "atelier" and quiz["questions"][0] == original["questions"][0]
    nodes = quiz["questions"][1]["scenario_nodes"]
    assert nodes[1]["prompt"] == "Carte révisée"
    for node in nodes:
        assert node["choices"][0]["label"] == "Catégorie modifiée"
        assert [c["score"] for c in node["choices"]] == [1, 0]


def test_atomic_save_rejects_malformed_workshop_edits(workshop):
    quiz_id, original = workshop
    q = original["questions"][0]
    for fields in ({"answer_indices": [0, 0]}, {"answer_indices": [True, 1]},
                   {"response_edits": {"option_0": "Libellé B"}},
                   {"response_edits": {"choice_id": "Z"}},
                   {"additions": [("decision", {"score": 1})]}):
        with pytest.raises(ValueError):
            db.save_question_presentation(quiz_id, 0, q, q, **fields)
        assert db.load_quiz(quiz_id) == original


@pytest.mark.parametrize("declared", [False, True])
def test_choice_editor_letters_match_learner_without_moving_the_abstention(workshop, declared):
    q = dict(type="single_choice", case_id="item", question="Choisis une couleur.",
             options=[player.UNKNOWN, "Bleu", "Rouge"], correct_answer="B",
             feedbacks={"A": "Sans réponse", "B": "Premier", "C": "Second"})
    if declared:
        q["training_mode"] = "single"
    quiz = dict(training_scope="CDPO", quiz_title="Domaine 2", questions=[q, dict(q, case_id="other")])
    quiz_id = db.save_quiz(quiz)
    app = _editor(quiz_id)
    prefix = f"question_form_{quiz_id}_0_0"
    answers = app.radio(key=prefix + "_single_mark")
    assert answers.options == ["A · Bleu", "B · Rouge"] and answers.value == 0
    assert app.text_area(key=prefix + "_choice_1").label == "Choix A"
    assert app.text_area(key=prefix + "_feedback_2").label == "Explication du choix B"
    answers.set_value(1)
    app.text_area(key=prefix + "_feedback_2").input("Nouveau")
    if declared:
        _click(app, "Aperçu stagiaire")
        _click(app, "Valider et enregistrer")
    else:
        _click(app, "Enregistrer pour les prochaines tentatives")
    saved = db.load_quiz(quiz_id)["questions"][0]
    assert saved["options"] == q["options"]
    assert saved["correct_answer"] == "C"
    assert saved["feedbacks"] == {"A": "Sans réponse", "B": "Premier", "C": "Nouveau"}


def test_only_full_trainer_preview_can_request_the_editor(workshop):
    _, quiz = workshop
    event = dict(action="edit_question", index=1, request="edit", version="a", attempt_id=0)

    def process(attempt_id=0, full=True, **extra):
        return atelier_ui.process({**event, "attempt_id": attempt_id, **extra}, {"marks": {}},
                                  quiz["questions"], [], None, version="a", attempt_id=attempt_id,
                                  full_preview=full)

    assert process() == {"edit_index": 1}
    for fields in (dict(attempt_id=1), dict(full=False), dict(index=True), dict(index=2), dict(index=-1)):
        with pytest.raises(ValueError):
            process(**fields)


def _widget_action(app, state_key, action, index, **data):
    widget, = app.get("component_instance")
    args = json.loads(widget.proto.json_args)
    app.session_state[state_key]["pending"] = {
        "version": args["version"], "attempt_id": args["attempt_id"], "request": action,
        "action": action, "index": index, **data,
    }
    app.run()
    assert not app.exception


def test_edit_from_rehearsal_opens_selected_question_without_writing(workshop):
    quiz_id, original = workshop
    app = AppTest.from_string("from utils.quiz_editor_ui import render_editor\n"
                              f"render_editor({quiz_id}, None)")
    app.secrets = {}
    app.run()
    _click(app, "Tester les 2 questions")
    _widget_action(app, atelier_ui.REHEARSAL, "edit_question", 1)
    assert app.toggle(key=f"edit_quiz_{quiz_id}").value
    assert app.selectbox(key=f"edit_question_{quiz_id}").value == 1
    assert app.text_area(key=f"question_form_{quiz_id}_1_0_prompt").value == "Question sort"
    assert db.load_quiz(quiz_id) == original


def test_only_unchanged_preview_can_save_full_text_and_remediation(workshop):
    quiz_id, original = workshop
    app = _editor(quiz_id)
    prefix = f"question_form_{quiz_id}_0_0"
    assert not any(b.label == "Valider et enregistrer" for b in app.button)
    app.text_area(key=prefix + "_explanation").input("Une explication.\n\nLa suite.")
    _click(app, "Aperçu stagiaire")
    assert db.load_quiz(quiz_id) == original
    _widget_action(app, atelier_ui.QUESTION, "mark", 0, answer={"unknown": True, "values": []})
    assert app.session_state[atelier_ui.QUESTION]["marks"]["0"]["heading"] == "À découvrir"
    assert db.load_quiz(quiz_id) == original
    app.text_area(key=prefix + "_remediation").input("Un conseil.")
    _click(app, "Valider et enregistrer")
    assert db.load_quiz(quiz_id) == original
    assert not any(b.label == "Valider et enregistrer" for b in app.button)
    _click(app, "Aperçu stagiaire")
    _widget_action(app, atelier_ui.QUESTION, "close_preview", 0)
    _click(app, "Valider et enregistrer")
    original["questions"][0].update(explanation="Une explication.\n\nLa suite.", remediation="Un conseil.")
    assert db.load_quiz(quiz_id) == original


def test_unchanged_detailed_correction_after_response_edit_needs_review(workshop):
    _, original = workshop
    explanation = "**Réponses attendues**\nA et C.\n\n**Raisonnement**\nMotif.\n\n**Domaine d’évaluation**\nD2."
    original["questions"][0].update(explanation=explanation)
    quiz_id = db.save_quiz(original)
    app = _editor(quiz_id)
    prefix = f"question_form_{quiz_id}_0_0"
    app.text_area(key=prefix + "_flat_option_1").input("Un libellé révisé")
    _click(app, "Aperçu stagiaire")
    assert app.button(key=prefix + "_save").disabled
    assert db.load_quiz(quiz_id) == original
    app.checkbox(key=prefix + "_review_1").check().run()
    assert not app.button(key=prefix + "_save").disabled
    _click(app, "Valider et enregistrer")
    saved = db.load_quiz(quiz_id)["questions"][0]
    assert saved["explanation"] == explanation
    assert saved["scenario_nodes"][0]["choices"][1]["label"] == "Un libellé révisé"
