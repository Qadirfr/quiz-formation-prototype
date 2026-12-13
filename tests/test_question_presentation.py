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


def _open_element_editor(quiz_id, question_index):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string('from utils.quiz_editor_ui import render_editor\n'
                              'import streamlit as st\n'
                              'def generic_preview(draft, index, **kwargs):\n'
                              '    st.json(draft)\n'
                              f'render_editor({quiz_id}, generic_preview)')
    app.secrets = {}
    app.run()
    app.toggle[0].set_value(True).run()
    app.selectbox[0].set_value(question_index).run()
    assert not app.exception
    return app


def _editor_text(app, label):
    return next(f for f in [*app.text_area, *app.text_input] if f.label == label)


def _submit_editor(app, *, preview=False):
    label = 'Aperçu stagiaire' if preview else 'Enregistrer pour les prochaines tentatives'
    next(button for button in app.button if button.label == label).click().run()
    assert not app.exception


def test_add_card_to_question_18_preserves_attempt_and_rejects_stale_retry(saved_pilot):
    from utils import learner_db

    _, questions = saved_pilot
    idx = 17
    nodes = []
    for i, card in enumerate(['Préparer le dossier', 'Signer le document', 'Envoyer le courrier']):
        target = f'S{i+2}' if i < 2 else 'END'
        choices = [{'id': code, 'label': label, 'next': target, 'score': int(n == i % 2),
                    'consequence': 'Suite du classement'}
                   for n, (code, label) in enumerate([('A', 'En interne'), ('B', 'À transmettre')])]
        nodes.append({'id': f'S{i+1}', 'prompt': card, 'choices': choices})
    questions[idx] = {**questions[idx], 'type': 'branching_scenario', 'options': [], 'scenario_start': 'S1',
                      'scenario_nodes': nodes}
    quiz_id = db.save_quiz({'questions': questions}, title='Tri du jour')
    ids_before = [row['id'] for row in db.list_saved_quizzes()]
    learner_db.init_learner_db.cache_clear()
    try:
        learner = learner_db.create_or_get_learner('Lecteur', f'lecteur-{quiz_id}@example.invalid')
        attempt = learner_db.start_or_resume_learner_attempt(learner['id'], f'Tri {quiz_id}')
        started = learner_db.get_learner_attempt(attempt, learner['id'])['started_at']
    finally:
        learner_db.init_learner_db.cache_clear()
    original_quiz = db.load_quiz(quiz_id)
    original_row = cdpo.from_prepared_quiz(original_quiz)[idx]
    app = _open_element_editor(quiz_id, idx)
    _editor_text(app, 'Nouvelle carte').input('Classer la réponse')
    next(f for f in app.selectbox if f.label == 'Catégorie de la nouvelle carte').set_value(1)
    _editor_text(app, 'Énoncé').input('Classe les quatre tâches.')
    _submit_editor(app, preview=True)
    assert not app.error
    view = json.loads(app.get('component_instance')[0].proto.json_args)['questions'][0]
    assert view['mode'] == 'sort' and view['rows'] == [*original_row['rows'], 'Classer la réponse']
    assert view['needed'] == 4 and view['prompt'] == 'Classe les quatre tâches.' and 'key' not in view
    assert db.load_quiz(quiz_id) == original_quiz

    _submit_editor(app)
    assert not app.error
    saved = db.load_quiz(quiz_id)
    assert [row['id'] for row in db.list_saved_quizzes()] == ids_before
    assert len(saved['questions']) == 20
    assert saved['questions'][:idx] + saved['questions'][idx+1:] == questions[:idx] + questions[idx+1:]
    fresh = cdpo.from_prepared_quiz(saved)[idx]
    assert fresh['key'] == [*original_row['key'], 1]
    assert cdpo.grade([{'unknown': False, 'values': fresh['key']}], [fresh])[0]['score'] == 1
    historic = cdpo.questions(started, source=saved)[idx]
    assert historic == original_row
    assert cdpo.grade([{'unknown': False, 'values': original_row['key']}], [historic])[0]['score'] == 1
    stale_command = [('card', {'text': 'Classer la réponse', 'target': 1})]
    assert not db.save_question_presentation(quiz_id, idx, questions[idx], questions[idx], additions=stale_command)
    _submit_editor(app)
    assert not app.error and db.load_quiz(quiz_id) == saved


@pytest.mark.parametrize('pilot', [True, False], ids=['preassessment', 'quiz-de-journee'])
def test_add_pair_previews_and_saves_both_sides_together(saved_pilot, pilot):
    _, questions = saved_pilot
    original_pairs = [{'left': 'Première tâche', 'right': 'Bureau'}, {'left': 'Deuxième tâche', 'right': 'Archive'}]
    item = {**questions[0], 'type': 'matching', 'pairs': original_pairs, 'options': []}
    if pilot:
        questions[0] = item
    else:
        questions = [item]
    quiz_id = db.save_quiz({'questions': questions}, title='Association')
    app = _open_element_editor(quiz_id, 0)
    _editor_text(app, 'Nouvel élément à associer').input('Troisième tâche')
    _submit_editor(app)
    assert app.error and db.load_quiz(quiz_id)['questions'] == questions
    assert _editor_text(app, 'Nouvel élément à associer').value == 'Troisième tâche'
    _editor_text(app, 'Réponse de la nouvelle paire').input('Atelier')
    _submit_editor(app, preview=True)
    assert not app.error
    if pilot:
        view = json.loads(app.get('component_instance')[0].proto.json_args)['questions'][0]
        assert view['rows'][-1] == 'Troisième tâche' and 'Atelier' in view['options']
    else:
        draft = json.loads(app.json[0].value)
        assert draft['pairs'][-1]['right'] == 'Atelier'
    assert db.load_quiz(quiz_id)['questions'] == questions
    _submit_editor(app)
    assert not app.error
    saved = db.load_quiz(quiz_id)
    pairs = saved['questions'][0]['pairs']
    assert pairs[:-1] == original_pairs and pairs[-1]['left'] == 'Troisième tâche' and pairs[-1]['right'] == 'Atelier'
    if pilot:
        q = cdpo.from_prepared_quiz(saved)[0]
        assert q['options'][q['key'][-1]] == 'Atelier'
        assert cdpo.grade([{'unknown': False, 'values': q['key']}], [q])[0]['score'] == 1
    else:
        from utils.mark_generic import generic_mark
        mark = generic_mark(saved['questions'][0])
        assert mark['rows'][-1] == 'Troisième tâche' and mark['options'][mark['key'][-1]] == 'Atelier'


def test_add_correct_option_to_multiple_choice_preserves_previous_score(saved_pilot):
    _, questions = saved_pilot
    choices = ['Ouvrir', 'Préparer', 'Renvoyer', 'Confirmer']
    questions[5] = two_answer_question(questions[5], choices)
    quiz_id = db.save_quiz({'questions': questions}, title='Choix multiples')
    app = _open_element_editor(quiz_id, 5)
    _editor_text(app, 'Nouvelle proposition').input('Vérifier la trace')
    next(f for f in app.checkbox if f.label == 'Cette nouvelle proposition est correcte').set_value(True)
    _submit_editor(app, preview=True)
    assert not app.error
    view = json.loads(app.get('component_instance')[0].proto.json_args)['questions'][0]
    assert view['needed'] == 3 and view['options'] == [*choices, 'Vérifier la trace'] and 'key' not in view
    assert db.load_quiz(quiz_id)['questions'] == questions
    _submit_editor(app)
    assert not app.error
    current = db.load_quiz(quiz_id)
    item = cdpo.from_prepared_quiz(current)[5]
    assert item['key'] == [1, 3, 4]
    assert cdpo.grade([{'unknown': False, 'values': [4, 3, 1]}], [item])[0]['score'] == 1
    historic = cdpo.questions(datetime(2026, 1, 1), source=current)[5]
    assert historic['options'] == choices and historic['key'] == [1, 3]


@pytest.mark.parametrize(('exercise', 'operation', 'values'), [
    ({'type': 'single_choice', 'options': ['Bleu', 'Vert', 'Rouge', 'Je ne sais pas encore.'],
      'correct_answer': 'A', 'feedbacks': {'A': 'Précision.', 'D': 'Abstention.'}},
     'choice', {'text': 'Jaune', 'correct': True}),
    ({'type': 'ordering', 'items': [{'label': 'A', 'text': 'Signer'}, {'label': 'B', 'text': 'Préparer'}],
      'correct_order': ['B', 'A']}, 'step', {'text': 'Relire', 'rank': 1}),
    ({'type': 'fill_blank', 'question': 'Il faut [...].', 'correct_answers': ['relire'],
      'word_bank': ['relire', 'effacer']}, 'word', {'text': 'imprimer'}),
    ({'type': 'fill_blank', 'question': 'Il faut [...].', 'correct_answers': ['relire'],
      'word_bank': ['relire', 'effacer']}, 'blank', {'sentence': 'Puis il faut [...].', 'answer': 'archiver'}),
], ids=['choix-unique', 'rang', 'distracteur', 'nouveau-trou'])
def test_additions_are_replayed_from_source_and_versioned(saved_pilot, exercise, operation, values):
    _, questions = saved_pilot
    questions[0] = {**questions[0], **exercise}
    original = questions[0]
    quiz_id = db.save_quiz({'questions': questions}, title='Éléments supplémentaires')
    assert db.save_question_presentation(quiz_id, 0, original, original, additions=[(operation, values)])
    saved = db.load_quiz(quiz_id)
    item = cdpo.from_prepared_quiz(saved)[0]
    expected = [item['options'][i] for i in item['key']]
    if operation == 'choice':
        assert expected == ['Jaune'] and item['options'] == ['Bleu', 'Vert', 'Rouge', 'Jaune']
        stored = saved['questions'][0]
        assert stored['options'][-1] == 'Je ne sais pas encore.'
        assert stored['feedbacks'] == {'A': 'Précision.', 'E': 'Abstention.'}
    elif operation == 'step':
        assert expected == ['Préparer', 'Relire', 'Signer']
    elif operation == 'word':
        assert item['options'][-1] == 'imprimer' and expected == ['relire']
    else:
        assert expected == ['relire', 'archiver'] and len(item['rows']) == 2
    assert cdpo.grade([{'unknown': False, 'values': item['key']}], [item])[0]['score'] == 1
    assert db.quiz_at_attempt_start(saved, datetime(2026, 1, 1))['questions'] == questions


def test_make_only_the_new_multiple_choice_correct(saved_pilot):
    _, questions = saved_pilot
    questions[5] = two_answer_question(questions[5], ['Étudier', 'Décrire', 'Relire', 'Classer'])
    q = questions[5]
    quiz_id = db.save_quiz({'questions': questions}, title='Corrigé renouvelé')
    assert db.save_question_presentation(quiz_id, 5, q, q, additions=[('choice', {
        'text': 'Transmettre', 'correct': True})], answer_indices=[])
    fresh = cdpo.from_prepared_quiz(db.load_quiz(quiz_id))[5]
    assert fresh['key'] == [4]
    assert cdpo.grade([{'unknown': False, 'values': [4]}], [fresh])[0]['score'] == 1
    assert cdpo.grade([{'unknown': False, 'values': [1]}], [fresh])[0]['score'] == 0


def test_new_ordinary_blank_keeps_a_token_per_slot(saved_pilot):
    from utils.interactive_lot2 import usable_word_bank

    q = {'question': 'Pour commencer, il faut [...].', 'type': 'fill_blank', 'correct_answers': ['relire'],
         'word_bank': ['relire', 'envoyer'], 'blanks': [{'correct_answer': 'relire', 'accepted_answers': ['vérifier']}]}
    quiz_id = db.save_quiz({'questions': [q]}, title='Mots à placer')
    assert db.save_question_presentation(quiz_id, 0, q, q, additions=[
        ('blank', {'sentence': 'Pour terminer, il faut [...].', 'answer': 'relire'})])
    saved = db.load_quiz(quiz_id)['questions'][0]
    assert saved['blanks'][0] == q['blanks'][0]
    assert saved['correct_answers'] == ['relire', 'relire'] and saved['word_bank'].count('relire') == 2
    assert usable_word_bank(saved['word_bank'], saved['correct_answers'])


def test_question_display_preview_persistence_and_previous_attempt(saved_pilot):
    quiz_id, questions = saved_pilot
    original_quiz = db.load_quiz(quiz_id)
    original_item = cdpo.from_prepared_quiz(original_quiz)[0]
    app = _open_element_editor(quiz_id, 0)

    def setting(label):
        return next(field for field in app.selectbox if field.label == label)

    def learner_preview():
        _submit_editor(app, preview=True)
        assert not app.error
        return json.loads(app.get('component_instance')[0].proto.json_args)['questions'][0]

    # Opening and saving without changing any setting leaves the old quiz intact.
    assert setting('Taille du texte').value == 'auto'
    _submit_editor(app)
    assert db.load_quiz(quiz_id) == original_quiz

    prompt = 'Quels indices faut-il vérifier dans le registre ?'
    context = 'Le dossier contient une note et un registre.'
    explanation = 'La preuve attendue porte le code INDICE-CORRIGÉ.'
    _editor_text(app, 'Énoncé').input(prompt)
    _editor_text(app, 'Explication du corrigé').input(explanation)
    setting('Taille du texte').set_value('compact')
    setting('Couleur du surlignage').set_value('blue')
    _editor_text(app, 'Passages à surligner (un par ligne)').input('registre\nINDICE-CORRIGÉ')
    _editor_text(app, 'Contexte à déplier').input(context)
    view = learner_preview()
    correction_preview = next(part.value for part in app.markdown if 'INDICE-CORRIGÉ' in part.value)
    assert ':blue-background[INDICE-CORRIGÉ]' in correction_preview
    assert view['display'] == {'size': 'compact', 'highlight_color': 'blue',
                               'highlights': ['registre'], 'context': context}
    assert view['prompt'] == prompt and view['options'] == original_item['options']
    assert 'key' not in view and 'explanation' not in view
    assert 'INDICE-CORRIGÉ' not in json.dumps(view, ensure_ascii=False)
    assert db.load_quiz(quiz_id) == original_quiz

    _submit_editor(app)
    assert not app.error
    saved = db.load_quiz(quiz_id)
    assert saved['questions'][1:] == questions[1:]
    expected = {**view['display'], 'highlights': ['registre', 'INDICE-CORRIGÉ']}
    assert saved['questions'][0]['display'] == expected
    assert saved['questions'][0]['explanation'] == explanation
    assert not db.save_question_presentation(quiz_id, 0, questions[0], questions[0])
    item = cdpo.from_prepared_quiz(saved)[0]
    assert cdpo.public_questions([item])[0] == view
    graded = cdpo.grade([{'unknown': False, 'values': item['key']}], [item])[0]
    assert item['key'] == original_item['key'] and graded['score'] == 1
    assert graded['question']['display'] == expected
    assert cdpo.questions(datetime(2026, 1, 1), source=saved)[0] == original_item

    from utils import learner_db
    learner_db.init_learner_db.cache_clear()
    try:
        learner = learner_db.create_or_get_learner('Lecteur', f'lecture-{quiz_id}@example.invalid')
        title = f'Lisibilité {quiz_id}'
        attempt = learner_db.start_or_resume_learner_attempt(learner['id'], title)
        items = cdpo.from_prepared_quiz(saved)
        items[1]['explanation'] = explanation  # Same text on a question without presentation settings.
        results = cdpo.grade([{'unknown': False, 'values': q['key']} for q in items], items)
        learner_db.submit_graded_attempt(attempt, learner['id'], title, results, lambda _: 'Acquis')
        report = learner_db.get_attempt_answers(attempt)
        assert report[0]['explanation'] == correction_preview
        assert report[1]['explanation'] == explanation
        assert report[0]['question_snapshot_json']['explanation'] == explanation
        placeholder = '%s' if os.getenv('QUIZ_ACCESS_TEST_DSN') else '?'
        with learner_db.get_connection() as conn:
            raw = conn.execute(f'SELECT explanation FROM learner_answers WHERE attempt_id={placeholder} '
                               'AND question_index=1', (attempt,)).fetchone()
        assert raw['explanation'] == explanation
    finally:
        learner_db.init_learner_db.cache_clear()

    app.toggle[0].set_value(False).run()
    app.toggle[0].set_value(True).run()
    assert setting('Taille du texte').value == 'compact'
    assert setting('Couleur du surlignage').value == 'blue'
    assert _editor_text(app, 'Contexte à déplier').value == context


def test_display_highlights_escaped_literal_and_safe_defaults():
    from utils.question_display import highlighted_markdown, normalized_display, with_correction_highlights

    assert normalized_display(None) == {}
    assert normalized_display({'size': 'auto', 'context': '', 'highlights': []}) == {}
    text = '**Lire** Art. 7(1), REGISTRE et [<b>].'
    display = {'highlights': ['Art. 7(1)', 'registre', '[<b>]'], 'highlight_color': 'blue'}
    assert highlighted_markdown(text, {}) == text
    assert highlighted_markdown(text, display) == (
        r'**Lire** :blue-background[Art. 7\(1\)], :blue-background[REGISTRE] et '
        r':blue-background[\[\<b\>\]].')
    generic = {'explanation': text, 'question_snapshot_json': {'display': display}}
    assert with_correction_highlights(generic) == generic
    with pytest.raises(ValueError):
        normalized_display({'highlight_color': '<invalid>', 'highlights': ['registre']}, strict=True)
