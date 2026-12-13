"""Saved presentation edits preserve identity, concurrent work and the learner's version."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os

import pytest

from utils import cdpo_preassessment as cdpo
from utils import database as db


@pytest.fixture
def saved_pilot(tmp_path, monkeypatch):
    dsn = os.getenv('QUIZ_ACCESS_TEST_DSN')
    if dsn:
        monkeypatch.setenv('APP_DATABASE_MODE', 'postgres')
        monkeypatch.setenv('DATABASE_URL', dsn)
        with db.get_connection() as conn:
            assert conn.execute('select current_database() as name').fetchone()['name'] == 'quiz_access_ci'
    else:
        monkeypatch.setenv('APP_DATABASE_MODE', 'sqlite')
        monkeypatch.setenv('SQLITE_DB_PATH', str(tmp_path / 'editor.db'))
    db.init_quiz_history_db.cache_clear()
    questions = [dict(case_id=cid, type='single_choice', question='Avant', explanation='Origine',
                      options=['Un total', 'Un identifiant interne', 'Une moyenne', 'Je ne sais pas encore.'],
                      correct_answer='B', domain='1', subdomain='Données',
                      learning_objective='Identifier', cognitive_level='Application', competency='Qualifier')
                 for cid in cdpo.CASE_IDS]
    saved_id = db.save_quiz({'questions': questions}, title='Positionnement')
    yield saved_id, questions
    db.init_quiz_history_db.cache_clear()


def test_edits_at_two_questions_and_resume(saved_pilot):
    quiz_id, questions = saved_pilot
    prompt = 'Contexte\n\nQue choisir ?'
    revised = [{**q, 'question': prompt, 'presentation_image': {'data_url': 'illustration'}}
               for q in questions[:2]]
    with ThreadPoolExecutor(max_workers=2) as pool:
        done = list(pool.map(lambda i: db.save_question_presentation(quiz_id, i, questions[i], revised[i]), [0, 1]))
    assert done == [True, True]
    assert not db.save_question_presentation(quiz_id, 0, questions[0], revised[0])
    publication = db.load_quiz(quiz_id)
    between = publication['presentation_history'][-1]['at']
    assert db.save_question_presentation(quiz_id, 0, revised[0], {**questions[0], 'explanation': 'Nouveau\ncorrigé'})
    current = db.load_quiz(quiz_id)
    assert db.quiz_at_attempt_start(current, datetime(2026, 1, 1))['questions'] == questions
    assert db.quiz_at_attempt_start(current, between)['questions'][:2] == revised
    assert current['questions'][0] == {**questions[0], 'explanation': 'Nouveau\ncorrigé'}
    assert len(current['questions']) == 20


def test_pilot_editor_previews_saves_and_reopens_choice_text(saved_pilot):
    from streamlit.testing.v1 import AppTest

    quiz_id, questions = saved_pilot
    app = AppTest.from_string(
        'from utils.quiz_editor_ui import render_editor\n'
        f'render_editor({quiz_id}, None)'
    )
    app.secrets = {}
    app.run()
    app.toggle[0].set_value(True).run()
    assert not app.exception
    choices = {field.label: field for field in app.text_area if field.label.startswith('Choix ')}
    assert set(choices) == {'Choix A', 'Choix B', 'Choix C'}
    assert choices['Choix B'].value == questions[0]['options'][1]
    assert any('choix B' in note.value and 'bonne réponse' in note.value for note in app.caption)
    new_text = 'Un matricule associé à un annuaire'
    choices['Choix B'].input(new_text)
    next(b for b in app.button if b.label == 'Aperçu stagiaire').click().run()
    assert not app.exception
    preview = json.loads(app.get('component_instance')[0].proto.json_args)['questions'][0]
    assert preview['options'] == [questions[0]['options'][0], new_text, questions[0]['options'][2]]
    assert 'key' not in preview
    assert db.load_quiz(quiz_id)['questions'] == questions

    next(b for b in app.button if b.label == 'Enregistrer pour les prochaines tentatives').click().run()
    assert not app.exception and not app.error
    app.toggle[0].set_value(False).run()
    app.toggle[0].set_value(True).run()
    assert next(f for f in app.text_area if f.label == 'Choix B').value == new_text
    saved = db.load_quiz(quiz_id)
    assert saved['questions'][1:] == questions[1:]
    current = cdpo.from_prepared_quiz(saved)[0]
    assert cdpo.grade([{'unknown': False, 'values': [1]}], [current])[0]['score'] == 1
    assert cdpo.grade([{'unknown': False, 'values': [0]}], [current])[0]['score'] == 0
    assert cdpo.grade([{'unknown': True, 'values': []}], [current])[0]['score'] == 0
    previous = db.quiz_at_attempt_start(saved, datetime(2026, 1, 1))
    assert previous['questions'] == questions


@pytest.mark.parametrize(('correct_answer', 'saved_key'), [('B', 'B'), ('Une preuve', 'Un justificatif')])
def test_generic_choice_quiz_retains_letter_or_text_key(saved_pilot, correct_answer, saved_key):
    from utils.choice_labels import correct_choice_indices, with_choice_labels

    original = {
        'type': 'single_choice', 'question': 'Quel document choisir ?',
        'options': ['Un brouillon', 'Une preuve'], 'correct_answer': correct_answer,
        'feedbacks': {'B': 'Ce document est vérifiable.'},
    }
    quiz_id = db.save_quiz({'questions': [original]}, title='Quiz de journée')
    edited = with_choice_labels(original, ['Une ébauche', 'Un justificatif'])
    assert db.save_question_presentation(quiz_id, 0, original, edited)
    saved = db.load_quiz(quiz_id)['questions'][0]
    assert saved['options'] == ['Une ébauche', 'Un justificatif']
    assert saved['correct_answer'] == saved_key
    assert list(correct_choice_indices(saved)) == [1]
    assert saved['feedbacks'] == original['feedbacks']
    assert not db.save_question_presentation(quiz_id, 0, original, edited)
