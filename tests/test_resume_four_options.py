"""Chronométrage QCM80 à 3 et 4 propositions. Données synthétiques uniquement."""
from copy import deepcopy
import json

import pytest

from utils import database, domain_player, learner_db as records, qcm80, quiz_progress as drafts


def deck():
    return dict(quiz_title="CDPO · Examen blanc · 80 questions", training_scope="CDPO",
                question_set_type="Examen blanc", questions=[
                    dict(type="single_choice", question=f"Question {i + 1} ?",
                         options=["Ambre", "Bleu", "Cyan", "Doré"], correct_answer="ABCD"[i % 4],
                         explanation="Résolution privée", feedbacks={k: f"Retour {k}" for k in "ABCD"})
                    for i in range(80)
                ])


@pytest.fixture
def local(monkeypatch, tmp_path):
    for k, v in dict(APP_DATABASE_MODE="sqlite", SQLITE_DB_PATH=str(tmp_path / "test.sqlite"),
                     QCM80_ENABLED="1", QUIZ_RESUME_ENABLED="1", QCM80_MINUTES="180").items():
        monkeypatch.setenv(k, v)
    records.init_learner_db.cache_clear()
    database.init_quiz_history_db.cache_clear()
    yield records.create_or_get_learner("Pilote", "qcm4@example.invalid", "Test")["id"]
    records.init_learner_db.cache_clear()
    database.init_quiz_history_db.cache_clear()


def test_four_choices_remain_private_and_all_keys_are_graded():
    quiz = deck()
    original = deepcopy(quiz)
    items = qcm80.public_items(quiz)
    assert len(items) == 80
    for row in items:
        assert set(row) == {"text", "options"}
        assert all(set(option) == {"key", "text"} for option in row["options"])
        assert [o["key"] for o in row["options"]] == list("ABCD")
    assert "Retour" not in repr(items) and "Résolution" not in repr(items)
    for letter in "ABCD":
        results = qcm80.grade(quiz, {str(i): letter for i in range(80)})
        assert sum(r["score"] for r in results) == 20
        for i, row in enumerate(results):
            assert row["selected_feedback"] == "Retour " + letter
            assert row["is_correct"] == (i % 4 == "ABCD".index(letter))
            assert row["correct_feedback"] == "Retour " + "ABCD"[i % 4]
    assert all(not row["score"] and row["selected_feedback"] == "Sans réponse."
               for row in qcm80.grade(quiz, {}))
    assert quiz == original
    with pytest.raises(ValueError):
        qcm80.grade(quiz, {"20": "E"})


@pytest.mark.parametrize("unknown", [0, 1, 2, 3])
def test_hidden_legacy_abstention_keeps_the_stored_letters(unknown):
    quiz = deck()
    for q in quiz["questions"]:
        q["options"][unknown] = domain_player.UNKNOWN + "."
        q["correct_answer"] = "D" if unknown != 3 else "C"
    keys = [k for k in "ABCD" if k != "ABCD"[unknown]]
    assert [o["key"] for o in qcm80.public_items(quiz)[0]["options"]] == keys
    assert qcm80.grade(quiz, {"0": keys[-1]})[0]["score"] == 1
    with pytest.raises(ValueError):
        qcm80.grade(quiz, {"0": "ABCD"[unknown]})


def test_wrong_fourth_choice_or_mixed_exam_cannot_start(local):
    for options, key in [
        (["Un", "Deux", "Trois"], "B"),
        (["Un", "Deux", "Trois", "Je ne sais pas encore."], "D"),
        (["Un", "Deux", "Trois", "Quatre", "Cinq"], "A"),
        (["Un", "Deux", "Trois", "  "], "A"),
        (["Un", "Deux", "Trois", "DEUX"], "B"),
        (["Un", "Deux", "Trois", "Quatre"], "A,D"),
    ]:
        quiz = deck()
        quiz["questions"][5].update(options=options, correct_answer=key)
        assert not qcm80.compatible(quiz)
        with pytest.raises(ValueError):
            drafts.begin(local, "quiz:16", 16, quiz, exam_minutes=180)
    assert not records.get_attempts_summary()


def test_draft_restore_and_seal_using_original_fourth_choice(local):
    quiz = deck()
    p = drafts.begin(local, "quiz:16", 16, quiz, exam_minutes=180)
    answers = {str(i): "ABCD"[i % 4] for i in range(80)}
    qcm80.save(p, local, dict(action="save", revision=0, manual=True,
                             position=79, answers=answers, flags=[3, 79]))
    checkpoint = qcm80.points(p)[0]["id"]
    qcm80.save(p, local, dict(action="quit", revision=1, position=4, answers={}, flags=[]))
    quiz["questions"][-1]["correct_answer"] = "A"
    resumed = drafts.begin(local, "quiz:16", 16, quiz, exam_minutes=1)
    qcm80.save(resumed, local, dict(action="restore", revision=2, checkpoint_id=checkpoint))
    assert resumed["position"] == 79 and resumed["entries"] == answers
    assert resumed["exam"]["flags"] == [3, 79] and resumed["exam"]["deadline"] == p["exam"]["deadline"]
    qcm80.save(resumed, local, dict(action="submit", revision=3, position=79, answers=answers, flags=[]))
    assert qcm80.expire_due() == 1
    qcm80.finish(local, p["attempt_id"], "quiz:16")
    assert records.get_learner_attempt(p["attempt_id"], local)["score"] == 80
    details = records.get_attempt_answers(p["attempt_id"])
    assert len(details) == 80 and details[-1]["selected_feedback"] == "Retour D"
    assert details[-1]["question_snapshot_json"]["correct_answer"] == "D"
    assert not drafts.list_open(local, ["quiz:16"])


def test_fourth_choice_is_editable_without_overwriting_a_draft(local):
    from streamlit.testing.v1 import AppTest
    quiz = deck()
    key = database.save_quiz(quiz, module="CDPO")
    before = drafts.begin(local, f"quiz:{key}", key, quiz, exam_minutes=180)
    ui = AppTest.from_string("""
import streamlit as st
from utils.quiz_editor_ui import render_editor
render_editor(st.session_state["quiz_id"], None)
""", default_timeout=10)
    ui.session_state["quiz_id"] = key
    ui.run()
    assert not ui.exception and any(b.label == "Tester les 80 questions" for b in ui.button)
    ui.toggle(key=f"edit_quiz_{key}").set_value(True).run()
    assert [x.label for x in ui.text_area if x.label.startswith("Choix ")] == [f"Choix {k}" for k in "ABCD"]
    next(x for x in ui.text_area if x.label == "Choix D").input("Doré foncé")
    next(x for x in ui.text_area if x.label == "Explication du choix D").input("Corrigé actualisé")
    next(r for r in ui.radio if r.label == "Bonne réponse").set_value(3)
    next(b for b in ui.button if b.label == "Aperçu stagiaire").click().run()
    assert not ui.exception and not ui.error
    preview = json.loads(ui.get("component_instance")[0].proto.json_args)
    assert preview["preview"] and preview["questions"][0]["options"][3]["text"] == "Doré foncé"
    assert "correct_answer" not in repr(preview) and "Corrigé actualisé" not in repr(preview)
    next(b for b in ui.button if b.label.startswith("Enregistrer pour les prochaines")).click().run()
    assert not ui.exception and not ui.error
    q = database.load_quiz(key)["questions"][0]
    assert q["correct_answer"] == "D" and q["options"][-1] == "Doré foncé"
    assert q["feedbacks"]["D"] == "Corrigé actualisé"
    assert drafts.load(local, before["attempt_id"], f"quiz:{key}") == before
