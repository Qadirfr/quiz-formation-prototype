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


@pytest.fixture
def atelier_quiz(questions):
    def choice(letter, label, correct, destination):
        return dict(id=letter, label=label, next=destination, score=int(correct),
                    consequence="Correction réservée", rationale="Correction réservée")

    options = [choice(k, f"Option {k}", k in "AC", f"Suite{k}") for k in "ABCD"]
    nodes = [dict(id="Choix", prompt="Premier choix", choices=options)]
    for k in "ABCD":
        nodes.append(dict(id=f"Suite{k}", prompt="Second choix",
                          choices=[{**c, "next": "END"} for c in options if c["id"] != k]))
    multiple = dict(type="branching_scenario", question="Quelles options ?", scenario_start="Choix",
                    scenario_nodes=nodes)
    rows = [dict(id=f"S{i}", prompt=f"Carte {i}", choices=[
        choice(k, label, k == answer, f"S{i+1}" if i < 4 else "END")
        for k, label in zip("AB", ["Oui", "Non"])]) for i, answer in enumerate("ABBA", 1)]
    sort = dict(type="branching_scenario", question="Classe ces cartes.", scenario_start="S1",
                scenario_nodes=rows)
    scenario = deepcopy(questions[-1])
    scenario["scenario_start"] = scenario["scenario_nodes"][0]["id"] = "Depart"
    modes = ["multiple", "sort", "single", "match", "order", "fill", "image", "scenario"]
    samples = [multiple, sort, questions[0], *questions[2:-1], scenario]
    items = [dict(deepcopy(q), case_id=f"CDPO-D1-AT-{i}", source_case_id=f"CDPO-D1-V3-{i}",
                  source_bank_id=i, training_mode=mode)
             for i, (q, mode) in enumerate(list(zip(samples, modes)) * 5, 854)]
    return {"quiz_title": "Atelier de test", "training_scope": "CDPO", "questions": items}


def test_atelier_uses_its_own_catalog_entry_and_eight_public_modes(atelier_quiz, domain_quiz):
    assert player.supports(atelier_quiz, player.ATELIER_ID)
    assert not player.supports(atelier_quiz, 4)
    assert not player.supports(domain_quiz, player.ATELIER_ID)
    items = atelier_quiz["questions"]
    shown = player.public_questions(items)
    assert [v["mode"] for v in shown] == [q["training_mode"] for q in items]
    assert shown[0]["needed"] == 2 and shown[0]["options"] == [f"Option {k}" for k in "ABCD"]
    assert shown[1]["rows"] == [f"Carte {i}" for i in range(1, 5)] and shown[1]["options"] == ["Oui", "Non"]
    public = json.dumps(shown, ensure_ascii=False)
    for private in ("Correction réservée", '"score":', '"rationale":', '"consequence":', '"key":'):
        assert private not in public
    items[0]["scenario_nodes"][1]["choices"][0]["next"] = "Choix"
    assert not player.supports(atelier_quiz, player.ATELIER_ID)


@pytest.mark.parametrize("pair, cards, scores", [
    ((0, 2), (0, 1, 1, 0), [1, 1]), ((2, 0), (0, 1, 1, 0), [1, 1]),
    ((1, 2), (1, 1, 1, 0), [0.5, 0.75]), ((1, 3), (1, 0, 0, 1), [0, 0]),
])
def test_atelier_grades_two_distinct_picks_and_reusable_categories(atelier_quiz, pair, cards, scores):
    items = atelier_quiz["questions"][:2]
    answers = player.decode_submission(items, 71, submission(items, [picked(*pair), picked(*cards)]))
    for i, item in enumerate(items, 1):
        native = evaluate_scenario(item, answers[i])
        assert native["score"] == scores[i - 1]
        assert player.evaluate(item, answers[i], evaluate_scenario)["score"] == native["score"]


def test_atelier_report_shows_each_expected_choice_once_even_after_an_error(atelier_quiz):
    from utils.domain_attempt_ui import _scenario_summary

    items = atelier_quiz["questions"][:2]
    answers = player.decode_submission(items, 71, submission(items, [picked(1, 2), picked(1, 1, 1, 0)]))
    expected = ["Option A", "Option C"]
    assert _scenario_summary(items[0], answers[1]) == (["Option B", "Option C"], expected)
    assert _scenario_summary(items[0], player.UNKNOWN) == ([player.UNKNOWN], expected)
    chosen, correct = _scenario_summary(items[1], answers[2])
    assert chosen[0] == "Carte 1 → Non" and correct[0] == "Carte 1 → Oui"
    scenario = atelier_quiz["questions"][7]
    chosen, correct = _scenario_summary(scenario, player.UNKNOWN)
    assert chosen == [player.UNKNOWN]
    assert len(correct) >= 1 and scenario["scenario_nodes"][0]["prompt"] in correct[0]
    feedback = player.evaluate(items[0], answers[1], evaluate_scenario)
    assert "SuiteB" not in feedback["selected_feedback"] + feedback["correct_feedback"]


@pytest.mark.parametrize("index, bad", [
    (0, picked(1)), (0, picked(2, 2)), (0, picked(0, 1, 2)), (0, picked(0, 4)),
    (1, picked(0, 1, 1)), (1, picked(0, 1, 2, 1)), (1, picked(0, True, 1, 0)),
])
def test_atelier_rejects_malformed_answers(atelier_quiz, index, bad):
    items = [atelier_quiz["questions"][index]]
    with pytest.raises(ValueError):
        player.decode_submission(items, 71, submission(items, [bad]))


def test_atelier_trainer_rehearses_same_public_questions_without_an_attempt(atelier_quiz, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from utils import database

    monkeypatch.setattr(database, "load_quiz", {player.ATELIER_ID: atelier_quiz}.__getitem__)
    app = AppTest.from_string("from utils.quiz_editor_ui import render_editor\n"
                              f"render_editor({player.ATELIER_ID}, None)").run()
    next(b for b in app.button if b.label == "Tester les 40 questions").click().run()
    assert not app.exception
    widget, = app.get("component_instance")
    args = json.loads(widget.proto.json_args)
    assert args["full_preview"] and args["preview"] and args["attempt_id"] == 0
    from utils import atelier_ui
    assert widget.proto.component_name.endswith("cdpo_atelier_d1")
    assert args["questions"] == atelier_ui.public_deck(atelier_quiz["questions"], preview=True)
    assert not args["marks"]


@pytest.mark.parametrize("fixture", ["domain_quiz", "atelier_quiz"])
def test_invited_learner_starts_player_and_loses_it_when_quiz_closes(fixture, monkeypatch, tmp_path, request):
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
    quiz = request.getfixturevalue(fixture)
    quiz_id = 4 if fixture == "domain_quiz" else player.ATELIER_ID
    for i in range(quiz_id - 1):
        database.save_quiz({"quiz_title": f"Autre quiz {i}", "questions": []})
    assert database.save_quiz(quiz) == quiz_id
    today = enrolment.today()
    enrolment.cohort_settings("Essai", today, today, today, [f"quiz:{quiz_id}"])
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
    name = "cdpo_atelier_d1" if fixture == "atelier_quiz" else "domain_question_player"
    assert component.proto.component_name.endswith(name)
    args = json.loads(component.proto.json_args)
    assert args["preview"] is False and args["attempt_id"] == app.session_state.active_attempt_id
    assert args["questions"] == player.public_questions(quiz["questions"])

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
    from unittest.mock import MagicMock, Mock
    from utils import domain_attempt_ui as ui, learner_db as db

    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "attempt.sqlite"))
    db.init_learner_db.cache_clear()
    request.addfinalizer(db.init_learner_db.cache_clear)
    monkeypatch.setattr(ui, "st", MagicMock())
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
    ui.st.empty.return_value.empty.assert_called_once_with()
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


def test_workshop_draft_preview_does_not_fall_back_to_steps(atelier_quiz, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from utils import database

    monkeypatch.setattr(database, "load_quiz", lambda _: atelier_quiz)
    app = AppTest.from_string("from utils.quiz_editor_ui import render_editor\n"
                              f"render_editor({player.ATELIER_ID}, None)").run()
    app.toggle(key=f"edit_quiz_{player.ATELIER_ID}").set_value(True).run()
    prompt = "Situation.\n\nQuelles options ? \nSélectionne deux propositions distinctes."
    next(t for t in app.text_area if t.label == "Énoncé").input(prompt)
    next(b for b in app.button if b.label == "Aperçu stagiaire").click().run()
    assert not app.exception
    component, = app.get("component_instance")
    args = json.loads(component.proto.json_args)
    assert component.proto.component_name.endswith("cdpo_atelier_d1")
    assert args["preview"] and not args["full_preview"] and args["number"] == 1
    assert len(args["questions"]) == 40
    first = args["questions"][0]
    assert first["context"]["text"] == "Situation." and first["prompt"] == "Quelles options ?"
    assert first["mode"] == "multiple" and len(first["options"]) == 4 and first["needed"] == 2
    assert "Correction réservée" not in str(args) and not args["marks"]
    assert atelier_quiz["questions"][0]["question"] != prompt


def test_workshop_single_linebreak_still_separates_context(atelier_quiz):
    q = dict(atelier_quiz["questions"][2], question="Lieu.\nSituation.\nQue choisir ?")
    shown = player.public_questions([q])[0]
    assert shown["prompt"] == "Que choisir ?" and shown["context"]["text"] == "Lieu.\nSituation."


def test_workshop_locks_one_answer_before_disclosing_feedback_and_finishes_from_server(atelier_quiz):
    from utils.atelier_ui import process, public_deck
    questions = atelier_quiz["questions"][:2]
    shown = public_deck(questions, preview=False)
    assert all("objective" not in q and "source_id" not in q for q in shown)
    state = {"marks": {}}
    def send(action="mark", attempt=42, **fields):
        event = {"action": action, "version": "v1", "request": "abc", "attempt_id": attempt, **fields}
        return process(event, state, questions, shown, evaluate_scenario, version="v1", attempt_id=attempt)

    for invalid in [dict(attempt_id=41), dict(version="bad"), dict(index=-1),
                    dict(index=True), dict(answer=picked(0, 0)), dict(answer=picked(2))]:
        with pytest.raises(ValueError):
            send(**{"index": 0, "answer": picked(0, 2), **invalid})
    assert not state["marks"]
    send(index=0, answer=picked(1, 2), score=1, ok=True)
    assert list(state["marks"]) == ["0"] and state["marks"]["0"]["score"] == .5
    send(index=0, answer=picked(0, 2))
    assert state["marks"]["0"]["answer"] == picked(1, 2)
    for action in ["reset", "close_preview", "finish"]:
        with pytest.raises(ValueError):
            send(action)
    send(index=1, answer={"unknown": True, "values": []})
    saved = send("finish", answers=[picked(0, 2), picked(0, 1, 1, 0)])
    assert saved[2] == player.UNKNOWN
    assert evaluate_scenario(questions[0], saved[1])["score"] == .5
    with pytest.raises(ValueError):
        send("finish", attempt=0)
    send("reset", attempt=0)
    assert not state["marks"]
    assert send("close_preview", attempt=0) is True
