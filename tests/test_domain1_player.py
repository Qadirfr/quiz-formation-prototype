"""Contract between the Domain 1 learner screen and the existing scoring/report formats."""
from copy import deepcopy
import json

import pytest

from utils import cdpo_preassessment, domain_player as player
from utils.interactive_scenarios import evaluate_scenario
from utils.scenario_templates import example_rows as scenario_rows, rows_to_scenario_quiz
from utils.visual_hotspots import evaluate_visual
from utils.visual_templates import example_rows as visual_rows, rows_to_visual_quiz


@pytest.fixture
def questions():
    single = dict(type="single_choice", options=["Je ne sais pas encore.", "Lire", "Signer"],
                  correct_answer="C", feedbacks={"C": "Correction réservée"})
    binary = dict(type="true_false", options=["Vrai", "Je ne sais pas encore.", "Faux"], correct_answer="A")
    match = dict(type="matching", pairs=[{"left": "Auteur", "right": "Nom"},
                                         {"left": "Date", "right": "Jour"},
                                         {"left": "Lieu", "right": "Ville"}])
    # Some prepared quizzes still have ordering_items instead of the import alias items.
    order = dict(type="ordering", ordering_items=[{"label": "A", "text": "Lire"},
                                                  {"label": "B", "text": "Écrire"},
                                                  {"label": "C", "text": "Signer"}],
                 correct_order=["B", "C", "A"])
    fill = dict(type="fill_blank", question="Complète […] et […].", word_bank=["nom", "mot", "date"],
                blanks=[{"correct_answer": "nom"}, {"correct_answer": "date"}], correct_answers=["nom", "date"])
    image = rows_to_visual_quiz(visual_rows())["questions"][0]
    scenario = rows_to_scenario_quiz(scenario_rows())["questions"][0]
    items = [single, binary, match, order, fill, image, scenario]
    for i, q in enumerate(items, start=854):
        q.update(case_id=f"CDPO-D1-V3-{i}", bank_question_id=i, explanation="Correction réservée")
        q.setdefault("question", "Que proposes-tu ?")
    return items


def submission(questions, answers, attempt=71):
    return {"attempt_id": attempt, "submission": 1,
            "version": player.question_version(player.public_questions(questions)), "answers": answers}


def picked(*values):
    return {"unknown": False, "values": list(values)}


@pytest.fixture
def domain_quiz(questions):
    items = []
    for i in range(40):
        item = deepcopy(questions[i % len(questions)])
        item.update(case_id=f"CDPO-D1-V3-{854 + i}", bank_question_id=854 + i)
        items.append(item)
    return {"quiz_title": "CDPO – Domaine 1 · Concepts, RGPD et conformité",
            "source_quiz_title": "CDPO - Entraînement Domaine 1 - V3",
            "training_scope": "CDPO", "questions": items}


def test_only_the_published_domain_1_uses_this_player(domain_quiz):
    quiz = domain_quiz
    items = quiz["questions"]
    assert player.supports(quiz, 4)
    assert player.supports({**quiz, "questions": list(reversed(items))}, 4)
    assert not player.supports(quiz, 3)
    assert not player.supports(quiz, 5)
    assert not player.supports({**quiz, "questions": [items[0], *items[:-1]]}, 4)
    for incompatible in (
        {**items[3], "ordering_items": ["Lire", "Signer"]},
        {**items[4], "word_bank": []},
        {**items[0], "context": {"text": "Consulter la pièce jointe", "media": {"type": "document"}}},
    ):
        others = [incompatible if q["case_id"] == incompatible["case_id"] else q for q in items]
        assert not player.supports({**quiz, "questions": others}, 4)
    assert not cdpo_preassessment.is_prepared_pilot(quiz)
    pre = {"questions": [{**items[0], "case_id": ident} for ident in cdpo_preassessment.CASE_IDS]}
    assert not player.supports(pre, 3)


def test_invited_learner_starts_player_and_loses_it_when_quiz_closes(domain_quiz, monkeypatch, tmp_path, request):
    from pathlib import Path
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    from utils import database, enrolment, learner_db, question_bank, session_db

    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "learner.sqlite"))
    for clear in (st.cache_resource.clear, database.init_quiz_history_db.cache_clear,
                  learner_db.init_learner_db.cache_clear, question_bank.init_question_bank_db.cache_clear,
                  session_db.init_session_db.cache_clear):
        clear()
        request.addfinalizer(clear)
    for i in range(3):
        database.save_quiz({"quiz_title": f"Autre quiz {i}", "questions": []})
    assert database.save_quiz(domain_quiz) == 4
    today = enrolment.today()
    enrolment.cohort_settings("Essai", today, today, today, ["quiz:4"])
    code = enrolment.invite("Stagiaire", "test-d1", "Essai")
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=45)
    app.secrets = {}
    app.run()
    app.text_input(key="login_learner_email").input("test-d1")
    app.text_input(key="login_learner_code").input(code)
    next(b for b in app.button if b.label == "Entrer comme apprenant").click().run()
    next(b for b in app.button if b.label == "Démarrer ce quiz").click().run()
    assert not app.exception
    component, = app.get("component_instance")
    assert component.proto.component_name.endswith("domain_question_player")
    args = json.loads(component.proto.json_args)
    assert args["preview"] is False and args["attempt_id"] == app.session_state.active_attempt_id
    assert args["questions"] == player.public_questions(domain_quiz["questions"])

    # Keep another activity open to enforce the check for this exact quiz.
    revision = enrolment.cohorts()[0]["revision"]
    enrolment.cohort_settings("Essai", today, today, today, ["pre"], revision)
    app.run()
    assert not app.exception and not app.get("component_instance")
    assert any(b.label == "Tester le pré-assessment CDPO" for b in app.button)


def test_public_questions_exclude_scoring_and_preserve_author_material(questions):
    before = deepcopy(questions)
    public = player.public_questions(questions)
    assert questions == before
    assert [q["mode"] for q in public] == ["single", "true_false", "match", "order", "fill", "image", "scenario"]
    assert public[0]["options"] == ["Lire", "Signer"] and public[1]["options"] == ["Vrai", "Faux"]
    assert len(public[5]["zones"]) == len(questions[5]["hotspots"])
    assert "Correction réservée" not in json.dumps(public, ensure_ascii=False)

    def keys_in(obj):
        if isinstance(obj, dict):
            yield from obj
            for value in obj.values():
                yield from keys_in(value)
        elif isinstance(obj, list):
            for item in obj:
                yield from keys_in(item)

    assert not set(keys_in(public)).intersection({"key", "score", "correct_answer", "correct_answers",
        "accepted_answers", "correct_order", "pairs", "hotspots", "feedback", "feedbacks", "is_target", "rationale"})


def test_answers_are_translated_back_to_native_formats_and_partial_credit(questions):
    public = player.public_questions(questions)
    rights = public[2]["options"]
    order = public[3]["options"]
    words = public[4]["options"]
    target = next(z for z in questions[5]["hotspots"] if z["is_target"])
    points = [{"x": target["x_pct"], "y": target["y_pct"]}]
    needed = sum(z["is_target"] for z in questions[5]["hotspots"])
    points.extend({"x": 0.1 * (i + 1), "y": 0} for i in range(needed - 1))
    scenario = questions[6]
    first = scenario["scenario_nodes"][0]
    choice1 = first["choices"][1]
    second = next(n for n in scenario["scenario_nodes"] if n["id"] == choice1["next"])
    choice2 = second["choices"][0]
    path = [{"node_id": first["id"], "choice_id": choice1["id"]},
            {"node_id": second["id"], "choice_id": choice2["id"]}]
    answers = [picked(1), picked(0), picked(*(rights.index(r) for r in ["Nom", "Ville", "Jour"])),
               picked(*(order.index(text) for text in ["Écrire", "Lire", "Signer"])),
               picked(words.index("nom"), words.index("mot")),
               picked(*points), picked(choice1["id"], choice2["id"])]
    native = player.decode_submission(questions, 71, submission(questions, answers))
    assert native == {1: "C", 2: "A", 3: {"Auteur": "Nom", "Date": "Ville", "Lieu": "Jour"},
                      4: ["B", "A", "C"], 5: {"1": "nom", "2": "mot"}, 6: {"points": points}, 7: {"path": path, "completed": True}}
    for index, evaluator in [(6, evaluate_visual), (7, evaluate_scenario)]:
        question = questions[index - 1]
        assert player.evaluate(question, native[index], evaluator) == evaluator(question, native[index])
    assert 0 < player.evaluate(scenario, native[7], evaluate_scenario)["score"] < 1


def test_unknown_is_explicit_and_never_earns_points(questions):
    unknown = {"unknown": True, "values": []}
    native = player.decode_submission(questions, 71, submission(questions, [unknown] * len(questions)))
    assert native[1] == "A" and native[2] == "B"  # Original position of the unknown option, before filtering.
    for index in range(3, len(questions) + 1):
        q = questions[index - 1]
        assert native[index] == "Je ne sais pas encore"
        def score_empty(question, value):
            assert question is q and value is None
            return {"score": 0.0, "is_correct": False, "correct_feedback": "Attendu",
                    "correct_answer": "Attendu", "selected_feedback": "Incomplet"}
        result = player.evaluate(q, native[index], score_empty)
        assert result["score"] == 0 and result["is_correct"] is False
        assert result["selected_feedback"].startswith("Je ne sais pas encore")
        assert result["correct_feedback"]


@pytest.mark.parametrize(("index", "bad"), [
    (0, picked()), (0, picked(-1)), (0, picked(True)), (1, picked(2)), (2, picked(0, 0, 1)),
    (3, picked(0, 1, 0)), (4, picked(0)), (5, picked({"x": float("nan"), "y": 50})),
    (6, picked("unreachable")), (0, {"unknown": True, "values": [0]}),
])
def test_incomplete_or_forged_answers_are_rejected(questions, index, bad):
    answers = [{"unknown": True, "values": []} for q in questions]
    answers[index] = bad
    with pytest.raises(ValueError):
        player.decode_submission(questions, 71, submission(questions, answers))


def test_submission_belongs_to_this_attempt_and_question_version(questions):
    answers = [{"unknown": True, "values": []} for q in questions]
    packet = submission(questions, answers)
    for invalid in ({**packet, "attempt_id": 72}, {**packet, "version": "outdated"},
                    {**packet, "answers": answers[:-1]}, {**packet, "answers": answers + [answers[0]]}):
        with pytest.raises(ValueError):
            player.decode_submission(questions, 71, invalid)
    changed = deepcopy(questions)
    changed[0]["question"] += " Dans ce contexte ?"
    with pytest.raises(ValueError):
        player.decode_submission(changed, 71, packet)


def test_retry_preserves_original_score_snapshot_and_readable_report(questions, monkeypatch, tmp_path, request):
    from unittest.mock import Mock
    from utils import domain_attempt_ui as ui, learner_db as db

    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "attempt.sqlite"))
    db.init_learner_db.cache_clear()
    request.addfinalizer(db.init_learner_db.cache_clear)
    monkeypatch.setattr(ui, "st", Mock())
    title = "Exercices de lecture"
    visual, scenario = questions[-2:]
    quiz = {"quiz_title": title, "questions": [visual, scenario]}
    learner = db.create_or_get_learner("Lecteur", "lecture@example.invalid")
    attempt = db.start_attempt(learner["id"], quiz_id=4, quiz_title=title)
    answers = [{"unknown": True, "values": []}, picked("B", "A")]
    packet = submission(quiz["questions"], answers, attempt)
    monkeypatch.setattr(player, "render", lambda quiz, attempt_id, **_kwargs:
                        player.decode_submission(quiz["questions"], attempt_id, packet))

    def native_grade(question, answer):
        grader = evaluate_visual if question["type"] == "image_hotspots" else evaluate_scenario
        return grader(question, answer)

    report = Mock()
    ui.run_attempt(quiz, attempt, learner, native_grade, str, report)
    assert report.call_count == 1
    summary, rows = report.call_args.args
    assert len(rows) == 2 and summary["id"] == attempt
    assert rows[0]["score"] == 0 and 0 < rows[1]["score"] < 1
    assert summary["percentage"] == round(100 * rows[1]["score"] / 2, 1)
    assert rows[0]["selected_feedback"] == "Je ne sais pas encore."
    assert rows[0]["question_snapshot_json"]["explanation"] == "Correction réservée"
    assert rows[1]["correct_feedback"] and rows[1]["selected_feedback"]

    # A retried component submission must show the already submitted report.
    packet["answers"][1] = picked("A", "A")
    ui.run_attempt(quiz, attempt, learner, native_grade, str, report)
    assert report.call_count == 2
    assert report.call_args.args == (summary, rows)
    assert db.get_attempt_answers(attempt) == rows
    assert db.get_learner_attempt(attempt, learner["id"] + 1) is None
    ui.render_answer_summary(visual, rows[0])
    ui.st.text.assert_any_call("Je ne sais pas encore")
    ui.render_answer_summary(scenario, rows[1])
    ui.st.text.assert_any_call("1. " + scenario["scenario_nodes"][0]["choices"][1]["label"])
    ui.st.text.assert_any_call("1. " + scenario["scenario_nodes"][0]["choices"][0]["label"])
    ui.render_answer_summary(questions[0], {"user_answer_json": '"A"', "correct_answer_json": '"C"'})
    ui.st.text.assert_any_call("Je ne sais pas encore.")
    ui.st.text.assert_any_call("Signer")


def test_scenario_report_explains_only_the_visited_nodes_and_accepts_equal_scores(questions, monkeypatch):
    from unittest.mock import Mock, call
    from utils import domain_attempt_ui as ui

    monkeypatch.setattr(ui, "st", Mock())
    scenario = questions[-1]
    first = scenario["scenario_nodes"][0]
    second = next(n for n in scenario["scenario_nodes"] if n["id"] == first["choices"][1]["next"])
    for choice in second["choices"]:
        choice["score"] = 1
    selected = {"path": [{"node_id": first["id"], "choice_id": first["choices"][1]["id"]},
                          {"node_id": second["id"], "choice_id": second["choices"][-1]["id"]}]}
    ui.render_answer_summary(scenario, {"user_answer_json": json.dumps(selected), "correct_answer_json": "Barème"})
    assert ui.st.text.call_args_list == [
        call("1. " + first["choices"][1]["label"]), call("2. " + second["choices"][-1]["label"]),
        call("1. " + first["choices"][0]["label"]), call("2. " + " / ".join(c["label"] for c in second["choices"])),
    ]
    ui.st.reset_mock()
    ui.render_answer_summary(scenario, {"user_answer_json": '"Je ne sais pas encore"', "correct_answer_json": '""'})
    ui.st.markdown.assert_called_once_with("**Ta réponse**")
    ui.st.text.assert_called_once_with("Je ne sais pas encore")
