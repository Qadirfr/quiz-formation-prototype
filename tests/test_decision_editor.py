"""Trainer editor: no publication on switching, stale, invalid or colliding previews."""
import copy
import json

import pytest
from streamlit.testing.v1 import AppTest
from utils import database as db, domain_player as player


@pytest.fixture
def saved(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "decisions.sqlite"))
    db.init_quiz_history_db.cache_clear()
    q = dict(type="single_choice", case_id="case1", question="Quel choix ?",
             training_mode="single", options=["Bleu", "Rouge", "Jaune"], correct_answer="B",
             feedbacks={"A": "Premier", "B": "Second", "C": "Troisième"},
             subdomain="Couleurs", reference="Test", explanation="Exemple", points=1)
    quiz = dict(question_set_type="Entraînement", training_scope="CDPO", quiz_title="Domaine 2", questions=[q, dict(q, case_id="case2")])
    assert player.reader(quiz) == "atelier"
    yield db.save_quiz(quiz), quiz
    db.init_quiz_history_db.cache_clear()


def _editor(qid):
    app = AppTest.from_string("from utils.quiz_editor_ui import render_editor\n"
                              f"render_editor({qid}, None, evaluator=lambda q, a: dict())")
    app.secrets = {}
    app.run()
    app.toggle(key=f"edit_quiz_{qid}").set_value(True).run()
    assert not app.exception
    return app


def _click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def test_decision_controls_enable_preview_rename_remove(saved):
    qid, quiz = saved
    app = _editor(qid)
    prefix = f"question_form_{qid}_0_0_decision_"
    app.toggle(key=prefix+"on").set_value(True).run()
    app.radio(key=prefix+"kind").set_value("choice").run()
    app.text_area(key=prefix+"arguments").input("Une seule raison")
    _click(app, "Aperçu stagiaire")
    assert app.error and not any(b.label=="Valider et enregistrer" for b in app.button)
    assert db.load_quiz(qid)==quiz
    app.text_area(key=prefix+"arguments").input("Un fait \n\n Deux faits")
    app.checkbox(key=prefix+"required").check()
    app.text_input(key=prefix+"prompt").input("Pourquoi ?")
    app.text_area(key=prefix+"reflection").input("Après correction seulement")
    _click(app, "Aperçu stagiaire")
    assert not app.error
    widget, = app.get("component_instance")
    draft = json.loads(widget.proto.json_args)["questions"][0]
    assert draft['decision']['arguments']==['Un fait','Deux faits']
    assert 'Après correction seulement' not in repr(draft)
    assert db.load_quiz(qid)==quiz
    app.text_area(key=prefix+"reflection").input("Nouvelle réflexion")
    _click(app,"Valider et enregistrer")
    assert db.load_quiz(qid)==quiz
    assert not any(b.label=="Valider et enregistrer" for b in app.button)
    _click(app, "Aperçu stagiaire")
    _click(app,"Valider et enregistrer")
    saved=copy.deepcopy(quiz)
    saved['questions'][0]['decision']=dict(confidence=True, justification='choice', required=True,
        prompt="Pourquoi ?", arguments=['Un fait','Deux faits'], reflection="Nouvelle réflexion")
    assert db.load_quiz(qid)==saved
    prefix=f"question_form_{qid}_0_1_decision_"
    app.radio(key=prefix+"kind").set_value("text").run()
    app.checkbox(key=prefix+"confidence").uncheck()
    _click(app,"Aperçu stagiaire")
    _click(app,"Valider et enregistrer")
    saved['questions'][0]['decision'].update(confidence=False, justification='text', arguments=[])
    assert db.load_quiz(qid)==saved
    prefix=f"question_form_{qid}_0_2_decision_"
    app.toggle(key=prefix+"on").set_value(False).run()
    _click(app,"Aperçu stagiaire")
    _click(app,"Valider et enregistrer")
    assert db.load_quiz(qid)==quiz


def test_no_confidence_no_reason_rejected(saved):
    qid, quiz=saved
    app=_editor(qid)
    prefix=f"question_form_{qid}_0_0_decision_"
    app.toggle(key=prefix+"on").set_value(True).run()
    app.checkbox(key=prefix+"confidence").uncheck()
    _click(app,"Aperçu stagiaire")
    assert app.error and not any(b.label=="Valider et enregistrer" for b in app.button)
    assert db.load_quiz(qid)==quiz


def test_backend_reject_stale_and_invalid(saved):
    qid, quiz = saved
    valid=dict(confidence=True, justification='none', required=False, prompt="", arguments=[], reflection="")
    q=quiz['questions'][0]
    with pytest.raises(ValueError):
        db.save_question_presentation(qid,0,q,dict(q,decision=dict(valid, justification='choice', arguments=['A'])))
    assert db.load_quiz(qid)==quiz
    assert db.save_question_presentation(qid,0,q,dict(q,decision=valid))
    assert not db.save_question_presentation(qid,0,q,dict(q,question="Stale"))
    assert db.load_quiz(qid)['questions'][0]==dict(q,decision=valid)
    quiz['question_set_type']="Examen blanc"
    exam=db.save_quiz(quiz)
    with pytest.raises(ValueError):
        db.save_question_presentation(exam,0,q,dict(q,decision=valid))
    assert db.load_quiz(exam)==quiz


def test_last_decision_other_scope_retains_reader_or_refuses_to_change(saved):
    from utils import decision_mode
    _, source = saved
    source['training_scope'] = 'ISO27001'
    source['questions'][0]['decision'] = dict(decision_mode.DEFAULT)
    prepared = decision_mode.prepare(source)
    assert prepared['decision_workshop'] is True
    for deck, allowed in ((prepared, True), (source, False)):
        qid = db.save_quiz(deck)
        original = deck['questions'][0]
        updated = {k:v for k,v in original.items() if k != 'decision'}
        if allowed:
            assert db.save_question_presentation(qid, 0, original, updated)
            assert db.load_quiz(qid)['questions'][0]==updated
        else:
            with pytest.raises(ValueError):
                db.save_question_presentation(qid, 0, original, updated)
            assert db.load_quiz(qid)==deck
        assert player.reader(db.load_quiz(qid))=='atelier'
