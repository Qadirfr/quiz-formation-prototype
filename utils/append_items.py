"""Extend a saved exercise without mutating its source question or its existing rows."""

import re
from string import ascii_uppercase

from utils.choice_labels import choice_labels, correct_choice_indices
from utils.interactive_lot2 import parse_word_bank, usable_word_bank
from utils.mark_generic import generic_mark
from utils.mark_structured import matching_options, structured_mark
from utils.question_schema import normalize_text


def _text(values, name):
    value = values.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Renseigne tous les libellés de l’élément à ajouter.")
    return value.strip()


def _identity(text):
    return normalize_text(text) or text.casefold().strip()


def _distinct(value, existing):
    if any(_identity(value) == _identity(old) for old in existing):
        raise ValueError("Ce libellé existe déjà. Choisis un texte distinct.")


def _shift_feedback(fields, position, size, key_for):
    # The shared abstention can occupy the last slot of a stored pilot quiz.
    # Move its letter-indexed feedback, and clear unused feedback at the new slot.
    for i in range(size, position - 1, -1):
        key = key_for(i)
        previous = key_for(i - 1) if i > position else None
        if previous in fields:
            fields[key] = fields[previous]
        else:
            fields.pop(key, None)


def _append_choice(question, values, pilot):
    labels = choice_labels(question, is_pilot=pilot)
    options = question.get('options') or []
    if not labels or len(options) >= len(ascii_uppercase):
        raise ValueError("Ce QCM ne dispose pas d’une position supplémentaire entre A et Z.")
    correct = values.get('correct')
    if type(correct) is not bool:
        raise ValueError("Précise si la nouvelle proposition est correcte.")
    if not correct and not correct_choice_indices(question, is_pilot=pilot):
        raise ValueError("Sélectionne la bonne réponse de ce QCM avant d’ajouter un distracteur.")
    label = _text(values, 'text')
    _distinct(label, options)
    if pilot and _identity(label) == _identity('Je ne sais pas encore'):
        raise ValueError("Le bouton « Je ne sais pas encore » est déjà prévu pour le stagiaire.")
    pos = len(labels)
    result = {**question, 'options': [*options[:pos], label, *options[pos:]]}
    if correct:
        result['correct_answer'] = ascii_uppercase[pos]
    if isinstance(question.get('feedbacks'), dict):
        feedbacks = dict(question['feedbacks'])
        _shift_feedback(feedbacks, pos, len(options), ascii_uppercase.__getitem__)
        result['feedbacks'] = feedbacks
    _shift_feedback(result, pos, len(options), lambda i: 'feedback_' + ascii_uppercase[i].lower())
    return result


def _append_pair(question, values, pilot):
    pairs = question.get('pairs')
    if not isinstance(pairs, list) or not all(isinstance(p, dict) and isinstance(p.get('left'), str)
                                               and isinstance(p.get('right'), str) for p in pairs):
        raise ValueError("Vérifie les deux colonnes de cette association.")
    left, right = _text(values, 'left'), _text(values, 'right')
    _distinct(left, (p['left'] for p in pairs))
    targets = matching_options(question) if pilot else [p['right'] for p in pairs]
    right = next((t for t in targets if _identity(t) == _identity(right)), right)
    pairs = [*pairs, {'left': left, 'right': right}]
    result = {**question, 'pairs': pairs}
    if pilot and 'matching_options' in question and right not in targets:
        result['matching_options'] = [*targets, right]
    if not pilot or 'correct_answer' in question:
        result['correct_answer'] = {p['left']: p['right'] for p in pairs}
    return result


def _append_step(question, values, pilot):
    model = structured_mark(question) if pilot else generic_mark(question)
    if not model or not model['key']:
        raise ValueError("Vérifie l’ordre des étapes existantes avant d’en ajouter une.")
    text = _text(values, 'text')
    _distinct(text, model['options'])
    rank = values.get('rank')
    if type(rank) is not int or not 0 <= rank <= len(model['key']):
        raise ValueError("Choisis un rang valide pour la nouvelle étape.")
    field = 'ordering_items' if not pilot and question.get('ordering_items') else 'items'
    items = question[field]
    labels = [str(item['label']) for item in items]
    used = {label.upper() for label in labels}
    new_id = next((letter for letter in ascii_uppercase if letter not in used), None)
    if new_id is None:
        raise ValueError("Ce classement utilise déjà toutes les lettres de A à Z.")
    order = [labels[i] if pilot else labels[i].upper() for i in model['key']]
    order.insert(rank, new_id)
    result = {**question, field: [*items, {'label': new_id, 'text': text}], 'correct_order': order}
    if 'expected_order' in question:
        result['expected_order'] = order
    if not pilot or 'correct_answer' in question:
        result['correct_answer'] = ' → '.join(order)
    return result


def _append_word(question, values, pilot):
    text = _text(values, 'text')
    words = parse_word_bank(question.get('word_bank'))
    model = structured_mark(question) if pilot else generic_mark(question)
    if not words or not model or (not pilot and not usable_word_bank(words, [model['options'][i] for i in model['key']])):
        raise ValueError("Cette question doit déjà proposer une liste de mots utilisable par le stagiaire.")
    _distinct(text, words)
    return {**question, 'word_bank': [*words, text]}


_BLANK = re.compile(r'\[\s*(?:\.\.\.|…+)\s*\]')


def _append_blank(question, values, pilot):
    sentence = _text(values, 'sentence')
    if len(_BLANK.findall(sentence)) != 1:
        raise ValueError("La phrase à ajouter doit contenir exactement un emplacement [...].")
    answer = _text(values, 'answer')
    model = structured_mark(question) if pilot else generic_mark(question)
    prompt = question.get('question', '')
    if not model or not isinstance(prompt, str) or not model['key'] or len(_BLANK.findall(prompt)) != len(model['key']):
        raise ValueError("Vérifie les emplacements et les réponses de la question existante.")
    words = parse_word_bank(question.get('word_bank'))
    answer = next((w for w in words if _identity(w) == _identity(answer)), answer)
    previous = [model['options'][i] for i in model['key']]
    answers = [*previous, answer]
    new_prompt = prompt.rstrip() + '\n\n' + _BLANK.sub('[...]', sentence)
    result = {**question, 'question': new_prompt, 'correct_answers': answers}
    if not pilot or 'correct_answer' in question:
        result['correct_answer'] = ' | '.join(answers)
    blanks = question.get('blanks')
    if isinstance(blanks, list) and len(blanks) == len(previous):
        result['blanks'] = [*blanks, {'correct_answer': answer, 'accepted_answers': [answer]}]
    if question.get('accepted_answers') == previous:
        result['accepted_answers'] = answers
    if words and (answer not in words or not pilot and words.count(answer) < answers.count(answer)):
        # A pilot dropdown can reuse an option, but ordinary word cards are single-use.
        result['word_bank'] = [*words, answer]
    return result


def append_item(question, operation, values, *, pilot):
    if not isinstance(values, dict):
        raise ValueError("Renseigne l’élément à ajouter.")
    kind = question.get('type')
    if operation == 'choice' and kind == 'single_choice':
        return _append_choice(question, values, pilot)
    if operation == 'pair' and kind == 'matching':
        return _append_pair(question, values, pilot)
    if operation == 'step' and kind == 'ordering':
        return _append_step(question, values, pilot)
    if operation == 'word' and kind == 'fill_blank':
        return _append_word(question, values, pilot)
    if operation == 'blank' and kind == 'fill_blank':
        return _append_blank(question, values, pilot)
    raise ValueError("Cet ajout ne correspond pas au format de la question.")
