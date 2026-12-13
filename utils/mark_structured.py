"""Corrigés des exercices structurés du pré-assessment CDPO."""


def matching_options(question):
    """Stable trainer order, including choices that no row currently uses."""
    labels = [pair['right'] for pair in question['pairs']]
    return list(dict.fromkeys([*question.get('matching_options', []), *labels]))


def structured_mark(question):
    """The option indices refer to the displayed trainer form before submission."""
    # Older imports can lack an answer specification. The trainer can still
    # edit the question's wording while no usable key is available to edit.
    try:
        return _describe(question)
    except (KeyError, TypeError, IndexError, ValueError, StopIteration):
        return None


def _describe(question):
    kind = question.get('type')
    if kind == 'matching':
        options = matching_options(question)
        rows = [pair['left'] for pair in question['pairs']]
        key = [options.index(pair['right']) for pair in question['pairs']]
        mode = 'match'
    elif kind == 'fill_blank':
        options = question['word_bank']
        key = [options.index(answer) for answer in question['correct_answers']]
        rows = [f'Emplacement {n + 1}' for n in range(len(key))]
        mode = 'fill'
    elif kind == 'ordering':
        items = question['items']
        labels = [item['label'] for item in items]
        options = [item['text'] for item in items]
        key = [labels.index(answer) for answer in question['correct_order']]
        rows = [f'Rang {n + 1}' for n in range(len(key))]
        mode = 'order'
    elif kind == 'image_hotspots':
        options = [spot['label'] for spot in question['hotspots']]
        key = [i for i, spot in enumerate(question['hotspots']) if spot['is_target']]
        rows = []
        mode = 'image'
    elif kind == 'branching_scenario' and question.get('scenario_start') != 'Choix':
        nodes = question['scenario_nodes']
        options = [c['label'] for c in nodes[0]['choices']]
        rows = [node['prompt'] for node in nodes]
        key = [options.index(next(c['label'] for c in node['choices'] if c['score'] > 0))
               for node in nodes]
        mode = 'sort'
    else:
        return None
    return {'mode': mode, 'options': options, 'rows': rows, 'key': key}


def with_structured_mark(question, indices, *, original=None):
    """Apply indices to the renamed draft; text edits retain each option's identity."""
    form = structured_mark(original if original is not None else question)
    current = structured_mark(question)
    if form is None or current is None or form['mode'] != current['mode']:
        raise ValueError('Le corrigé de cette activité ne peut pas être modifié ici.')
    mode = form['mode']
    options = current['options']
    if not isinstance(indices, (list, tuple)) or not indices or len(options) != len(form['options']):
        raise ValueError('Sélectionne les réponses attendues avant de continuer.')
    if any(type(i) is not int or not 0 <= i < len(options) for i in indices):
        raise ValueError('Sélectionne une proposition valide pour chaque réponse.')
    key = list(indices)
    if mode != 'image' and len(key) != len(form['rows']):
        raise ValueError('Complète toutes les positions du corrigé.')
    if mode in ('order', 'image') and len(set(key)) != len(key):
        raise ValueError('Chaque élément ne peut être retenu qu’une fois dans ce corrigé.')
    if mode == 'image':
        key.sort()
    if key == current['key']:
        return question

    if mode == 'match':
        return {**question, 'matching_options': options, 'pairs': [
            {**pair, 'right': options[i]} for pair, i in zip(question['pairs'], key)
        ]}
    if mode == 'fill':
        return {**question, 'correct_answers': [options[i] for i in key]}
    if mode == 'order':
        return {**question, 'correct_order': [question['items'][i]['label'] for i in key]}
    if mode == 'image':
        return {**question, 'hotspots': [
            {**spot, 'is_target': i in key} for i, spot in enumerate(question['hotspots'])
        ]}
    nodes = []
    for node, idx in zip(question['scenario_nodes'], key):
        choices = node['choices']
        old = next(c for c in choices if c['score'] > 0)
        selected = next((c for c in choices if c['label'] == options[idx]), None)
        if selected is None:
            raise ValueError('Cette catégorie est indisponible pour l’un des éléments à trier.')
        if old is not selected:
            # Keep scoring weights and the branch destinations of each existing node.
            weights = {selected['label']: old['score'], old['label']: selected['score']}
            choices = [{**c, 'score': weights.get(c['label'], c['score'])} for c in choices]
        nodes.append({**node, 'choices': choices})
    return {**question, 'scenario_nodes': nodes}
