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
    assert next(f for f in app.radio if f.label == 'Bonne réponse').value == 1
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


def two_answer_question(question, labels):
    letters = 'ABCD'
    choices = [
        {'id': letter, 'label': label, 'score': int(letter in 'BD'), 'next': f'Suite{letter}',
         'rationale': 'Explication du choix', 'consequence': 'Suite du cas'}
        for letter, label in zip(letters, labels)
    ]
    nodes = [{'id': 'Choix', 'prompt': 'Première sélection', 'choices': choices}]
    for letter in letters:
        nodes.append({'id': f'Suite{letter}', 'prompt': 'Deuxième sélection',
                      'choices': [{**c, 'next': 'END'} for c in choices if c['id'] != letter]})
    return {**question, 'type': 'branching_scenario', 'options': [],
            'scenario_start': 'Choix', 'scenario_nodes': nodes}


def test_two_answer_editor_previews_validates_and_saves_question_six(saved_pilot):
    from streamlit.testing.v1 import AppTest

    _, questions = saved_pilot
    labels = ['Conserver le reçu', 'Noter le délai', 'Rayer le dossier', 'Signer le registre']
    questions[5] = two_answer_question(questions[5], labels)
    nodes = questions[5]['scenario_nodes']
    quiz_id = db.save_quiz({'questions': questions}, title='Deux réponses')
    app = AppTest.from_string('from utils.quiz_editor_ui import render_editor\n'
                              f'render_editor({quiz_id}, None)')
    app.secrets = {}
    app.run()
    app.toggle[0].set_value(True).run()
    app.selectbox[0].set_value(5).run()
    assert not app.exception
    choice_fields = {f.value: f.label for f in app.text_area if f.value in labels}
    assert set(choice_fields) == set(labels)
    label_b = choice_fields[labels[1]]

    def field(name):
        return next(f for f in app.text_area if f.label == name)

    def submit(name):
        next(b for b in app.button if b.label == name).click().run()
        assert not app.exception

    revised_prompt = 'Choisissez deux étapes pour le nouveau dossier.'
    field('Énoncé').input(revised_prompt)
    field(label_b).input(labels[0])
    submit('Enregistrer pour les prochaines tentatives')
    assert app.error
    assert db.load_quiz(quiz_id)['questions'] == questions
    assert field('Énoncé').value == revised_prompt

    new_text = 'Documenter le délai'
    field(label_b).input(new_text)
    submit('Aperçu stagiaire')
    assert not app.error
    preview = json.loads(app.get('component_instance')[0].proto.json_args)['questions'][0]
    assert preview['mode'] == 'multiple' and preview['needed'] == 2
    assert 'key' not in preview and preview['prompt'] == revised_prompt
    assert preview['options'] == [labels[0], new_text, labels[2], labels[3]]
    assert db.load_quiz(quiz_id)['questions'] == questions

    submit('Enregistrer pour les prochaines tentatives')
    assert not app.error
    app.toggle[0].set_value(False).run()
    app.toggle[0].set_value(True).run()
    app.selectbox[0].set_value(5).run()
    assert field(label_b).value == new_text
    saved = db.load_quiz(quiz_id)
    for old_node, updated_node in zip(nodes, saved['questions'][5]['scenario_nodes']):
        for old, updated in zip(old_node['choices'], updated_node['choices']):
            assert updated == ({**old, 'label': new_text} if old['id'] == 'B' else old)
    item = cdpo.from_prepared_quiz(saved)[5]
    marked = cdpo.grade([{'unknown': False, 'values': [3, 1]}], [item])[0]
    assert marked['score'] == 1 and marked['correct_answer'] == [new_text, labels[3]]
    assert cdpo.grade([{'unknown': False, 'values': [0, 1]}], [item])[0]['score'] == 0
    assert db.quiz_at_attempt_start(saved, datetime(2026, 1, 1))['questions'] == questions


structured_examples = pytest.mark.parametrize(('exercise', 'rewrite', 'expected_key'), [
    ({'type': 'ordering', 'items': [{'label': 'A', 'text': 'Signer'}, {'label': 'B', 'text': 'Lire'}],
      'correct_order': ['B', 'A']},
     {'Signer': 'Parapher'}, ['Lire', 'Parapher']),
    ({'type': 'matching', 'pairs': [{'left': 'Alpha', 'right': 'Bureau'}, {'left': 'Bravo', 'right': 'Archive'},
                                   {'left': 'Charlie', 'right': 'Bureau'}]},
     {'Bureau': 'Accueil', 'Bravo': 'Delta'}, ['Accueil', 'Archive', 'Accueil']),
    ({'type': 'fill_blank', 'question': 'D’abord [...]. Ensuite [...].',
      'word_bank': ['Trier', 'Lire', 'Relire'], 'correct_answers': ['Lire', 'Relire']},
     {'Lire': 'Consulter', 'Relire': 'Lire'}, ['Consulter', 'Lire']),
    ({'type': 'image_hotspots', 'media': {'alt_text': 'Plan de salle'},
      'hotspots': [{'id': 'A', 'label': 'Mur', 'is_target': False, 'y_pct': 10},
                   {'id': 'B', 'label': 'Table', 'is_target': True, 'y_pct': 80}]},
     {'Table': 'Bureau central'}, ['Bureau central']),
    ({'type': 'branching_scenario', 'scenario_start': 'S1', 'scenario_nodes': [
        {'id': 'S1', 'prompt': 'Dossier ancien', 'choices': [
            {'id': 'A', 'label': 'Trier', 'score': 1, 'next': 'S2'},
            {'id': 'B', 'label': 'Classer', 'score': 0, 'next': 'S2'}]},
        {'id': 'S2', 'prompt': 'Dossier récent', 'choices': [
            {'id': 'A', 'label': 'Trier', 'score': 0, 'next': 'END'},
            {'id': 'B', 'label': 'Classer', 'score': 1, 'next': 'END'}]}]},
     {'Trier': 'Séparer', 'Dossier récent': 'Dossier ouvert'}, ['Séparer', 'Classer']),
], ids=['ordre', 'association', 'trous', 'zone-image', 'tri'])


@structured_examples
def test_structured_labels_preserve_marking_and_history(saved_pilot, exercise, rewrite, expected_key):
    from utils.pilot_response_fields import response_fields, with_response_fields

    _, questions = saved_pilot
    questions[5] = {**questions[5], **exercise, 'options': []}
    original = questions[5]
    quiz_id = db.save_quiz({'questions': questions}, title='Question interactive')
    fields = response_fields(original)
    assert set(rewrite).issubset({value for _, _, value, _ in fields})
    edits = {key: rewrite.get(value, value) for key, _, value, _ in fields}
    draft = with_response_fields(original, edits)
    assert db.save_question_presentation(quiz_id, 5, original, draft, response_edits=edits)
    saved = db.load_quiz(quiz_id)
    item = cdpo.from_prepared_quiz(saved)[5]
    assert set(rewrite.values()).issubset(item['options'] + item.get('rows', []))
    assert [item['options'][i] for i in item['key']] == expected_key
    assert cdpo.grade([{'unknown': False, 'values': item['key']}], [item])[0]['score'] == 1
    assert db.quiz_at_attempt_start(saved, datetime(2026, 1, 1))['questions'] == questions


def test_trainer_changes_multiple_correct_choices_and_preserves_previous_grading(saved_pilot):
    from streamlit.testing.v1 import AppTest

    _, questions = saved_pilot
    labels = ['Relire', 'Signer', 'Classer', 'Transmettre']
    questions[5] = two_answer_question(questions[5], labels)
    quiz_id = db.save_quiz({'questions': questions}, title='Corrigé multiple')
    app = AppTest.from_string('from utils.quiz_editor_ui import render_editor\n'
                              f'render_editor({quiz_id}, None)')
    app.secrets = {}
    app.run()
    app.toggle[0].set_value(True).run()
    app.selectbox[0].set_value(5).run()

    def marks():
        return {box.label: box for box in app.checkbox if box.label.startswith('Le choix ')}

    def submit(name):
        next(button for button in app.button if button.label == name).click().run()
        assert not app.exception

    letters = 'ABCD'
    mark_names = [f'Le choix {letter} est correct' for letter in letters]
    assert set(marks()) == set(mark_names)
    assert [marks()[name].value for name in mark_names] == [False, True, False, True]
    for name in mark_names:
        marks()[name].set_value(False)
    next(f for f in app.text_area if f.label == 'Choix A').input('Relire le rapport')
    submit('Enregistrer pour les prochaines tentatives')
    assert app.error
    assert db.load_quiz(quiz_id)['questions'] == questions

    for idx in (0, 1, 2):
        marks()[mark_names[idx]].set_value(True)
    submit('Aperçu stagiaire')
    assert not app.error
    preview = json.loads(app.get('component_instance')[0].proto.json_args)['questions'][0]
    assert preview['mode'] == 'multiple' and preview['needed'] == 3
    assert preview['options'] == ['Relire le rapport', *labels[1:]]
    assert 'key' not in preview and 'scenario_nodes' not in preview
    assert db.load_quiz(quiz_id)['questions'] == questions

    submit('Enregistrer pour les prochaines tentatives')
    assert not app.error
    app.toggle[0].set_value(False).run()
    app.toggle[0].set_value(True).run()
    app.selectbox[0].set_value(5).run()
    assert [marks()[name].value for name in mark_names] == [True, True, True, False]
    saved = db.load_quiz(quiz_id)
    current = cdpo.from_prepared_quiz(saved)[5]
    assert cdpo.grade([{'unknown': False, 'values': [2, 0, 1]}], [current])[0]['score'] == 1
    assert cdpo.grade([{'unknown': False, 'values': [1, 2, 3]}], [current])[0]['score'] == 0
    historic = db.quiz_at_attempt_start(saved, datetime(2026, 1, 1))
    assert historic['questions'] == questions
    old = cdpo.from_prepared_quiz(historic)[5]
    assert cdpo.grade([{'unknown': False, 'values': [3, 1]}], [old])[0]['score'] == 1
    assert not db.save_question_presentation(quiz_id, 5, questions[5], questions[5], answer_indices=[0])


@pytest.mark.parametrize('kind,options,original_key', [
    ('single_choice', ['Analyste', 'Archiviste', 'Comptable'], 'Archiviste'),
    ('true_false', ['Vrai', 'Faux'], 'Faux'),
])
def test_trainer_changes_single_correct_answer(saved_pilot, kind, options, original_key):
    from streamlit.testing.v1 import AppTest
    from utils.choice_labels import correct_choice_indices

    original = {'type': kind, 'options': options, 'question': 'Choisir la réponse.', 'correct_answer': original_key}
    quiz_id = db.save_quiz({'questions': [original]}, title='Corrigé de la journée')
    app = AppTest.from_string('from utils.quiz_editor_ui import render_editor\n'
                              f'render_editor({quiz_id}, None)')
    app.secrets = {}
    app.run()
    app.toggle[0].set_value(True).run()
    correct = next(f for f in app.radio if f.label == 'Bonne réponse')
    assert correct.value == 1
    correct.set_value(0)
    next(b for b in app.button if b.label == 'Enregistrer pour les prochaines tentatives').click().run()
    assert not app.exception and not app.error
    saved = db.load_quiz(quiz_id)['questions'][0]
    assert saved['options'] == options and list(correct_choice_indices(saved)) == [0]
    assert next(f for f in app.radio if f.label == 'Bonne réponse').value == 0


@structured_examples
def test_changed_structured_mark_survives_label_edits_and_reopening(saved_pilot, exercise, rewrite, expected_key):
    from utils.mark_structured import structured_mark
    from utils.pilot_response_fields import response_fields, with_response_fields

    _, questions = saved_pilot
    questions[5] = {**questions[5], **exercise, 'options': []}
    original = questions[5]
    quiz_id = db.save_quiz({'questions': questions}, title='Corrigé interactif')
    marking = structured_mark(original)
    new_targets = {
        'order': ['Signer', 'Lire'],
        'match': ['Bureau', 'Bureau', 'Bureau'],
        'fill': ['Relire', 'Trier'],
        'image': ['Mur', 'Table'],
        'sort': ['Classer', 'Trier'],
    }[marking['mode']]
    new_indices = [marking['options'].index(label) for label in new_targets]
    edits = {key: rewrite[value] for key, _, value, _ in response_fields(original) if value in rewrite}
    draft = with_response_fields(original, edits)
    assert db.save_question_presentation(quiz_id, 5, original, draft, response_edits=edits, answer_indices=new_indices)
    saved = db.load_quiz(quiz_id)
    current = cdpo.from_prepared_quiz(saved)[5]
    target_labels = [rewrite.get(label, label) for label in new_targets]
    assert [current['options'][i] for i in current['key']] == target_labels
    assert target_labels != expected_key
    actual = cdpo.grade([{'unknown': False, 'values': current['key']}], [current])[0]
    assert actual['score'] == 1
    reopened = structured_mark(saved['questions'][5])
    assert [reopened['options'][i] for i in reopened['key']] == target_labels
    if marking['mode'] == 'match':
        assert 'Archive' in current['options'] and 'Archive' in reopened['options']
    if marking['mode'] == 'image':
        reversed_hits = list(reversed(current['key']))
        assert cdpo.grade([{'unknown': False, 'values': reversed_hits}], [current])[0]['score'] == 1
        with pytest.raises(ValueError):
            cdpo.grade([{'unknown': False, 'values': [0, 0]}], [current])
    assert db.quiz_at_attempt_start(saved, datetime(2026, 1, 1))['questions'] == questions


def test_generic_choice_feedback_preserves_positions_and_clears_legacy_fallback():
    from utils.choice_feedback import _feedback_text, with_choice_feedback
    from utils.choice_labels import with_choice_labels

    before = {'type': 'true_false', 'question': 'Affirmation', 'options': ['Vrai', 'Faux'],
              'correct_answer': 'A', 'feedbacks': {'VRAI': 'Précision ancienne.'},
              'feedback_b': 'Ancienne explication directe.', 'explanation': 'Explication générale.'}
    assert _feedback_text(before, 1, 'Faux') == 'Ancienne explication directe.'
    relabelled = with_choice_labels(before, ['Non', 'Oui'])
    assert with_choice_feedback(relabelled, None, original=before) is relabelled
    edited = with_choice_feedback(relabelled, {0: 'Précision revue.', 1: ''}, original=before)
    assert _feedback_text(edited, 0, 'Non') == 'Précision revue.'
    assert _feedback_text(edited, 1, 'Oui') == ''
    assert edited['explanation'] == before['explanation']
    assert before['feedbacks'] == {'VRAI': 'Précision ancienne.'}
