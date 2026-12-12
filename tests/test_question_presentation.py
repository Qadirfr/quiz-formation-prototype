"""Saved presentation edits preserve identity, concurrent work and the learner's version."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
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
    questions = [dict(case_id=cid, question='Avant', explanation='Origine', options=['A', 'B'])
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
