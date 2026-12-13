import pytest
from copy import deepcopy

from utils.append_visual_decision import append_visual_decision
from utils.interactive_scenarios import evaluate_scenario, replay_path
from utils.scenario_templates import example_rows as scenario_examples, rows_to_scenario_quiz
from utils.visual_hotspots import evaluate_visual
from utils.visual_templates import example_rows as visual_examples, rows_to_visual_quiz


def test_append_zone_preserves_other_targets_and_is_clickable():
    q = rows_to_visual_quiz(visual_examples())['questions'][0]
    before = deepcopy(q)
    values = dict(text='Contrôle additionnel', x=50, y=50, radius=3, correct=True, feedback='Contrôle attendu.')
    result = append_visual_decision(q, 'zone', values, pilot=False)
    assert q == before and result['hotspots'][:-1] == before['hotspots']
    answer = {'points': [{'x': spot['x_pct'], 'y': spot['y_pct']} for spot in result['hotspots'] if spot['is_target']]}
    assert evaluate_visual(result, answer)['score'] == 1
    with pytest.raises(ValueError, match='centre'):
        append_visual_decision(result, 'zone', {**values, 'text': 'Une autre zone'}, pilot=False)
    with pytest.raises(ValueError, match='bande'):
        append_visual_decision(result, 'zone', {**values, 'y': 55, 'text': 'Une autre bande'}, pilot=True)


def test_append_decision_adds_only_one_choice_and_rejects_cycles():
    q = rows_to_scenario_quiz(scenario_examples())['questions'][0]
    before = deepcopy(q)
    payload = dict(node='S1', text='Nouvelle décision', next='END', score=.5, consequence='Autre résultat.')
    result = append_visual_decision(q, 'decision', payload, pilot=False)
    node = next(n for n in result['scenario_nodes'] if n['id'] == 'S1')
    path = [{'node_id': 'S1', 'choice_id': node['choices'][-1]['id']}]
    assert q == before and replay_path(result, path)['complete']
    assert evaluate_scenario(result, {'path': path})['score'] == .5
    with pytest.raises(ValueError, match='Cycle'):
        append_visual_decision(q, 'decision', {**payload, 'next': 'S1'}, pilot=False)
