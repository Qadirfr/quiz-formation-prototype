"""Controls for adding a clickable area or one decision to a saved question."""

import streamlit as st

from utils.cdpo_preassessment import CASE_IDS, WIDGET
from utils.interactive_scenarios import validate_scenario
from utils.visual_hotspots import MAX_HOTSPOTS, image_url, load_visual_image, validate_visual_question


def _zone(question, key, pilot):
    zones = question['hotspots']
    if len(zones) >= MAX_HOTSPOTS:
        st.caption(f"L’image comporte déjà le maximum de {MAX_HOTSPOTS} zones.")
        return []
    with st.expander("Ajouter une zone sur l’image"):
        try:
            if pilot and question.get('case_id') in CASE_IDS:
                source = WIDGET / 'images' / f"{question['case_id']}.png"
                if not source.is_file():
                    raise ValueError('Illustration du pré-assessment indisponible.')
            else:
                source = load_visual_image(image_url(question))
            st.image(source, width='stretch')
        except ValueError as exc:
            st.warning(str(exc))
            return []
        label = st.text_input('Libellé de la nouvelle zone', key=key + '_label')
        if pilot:
            centres = ', '.join(f"{float(z['y_pct']):g} %" for z in zones)
            st.caption('Choisis un élément déjà visible sur l’image. Une bande cliquable occupe 17 % de sa hauteur. '
                       f'Centres des bandes existantes, depuis le haut : {centres}.')
            x, radius = 50., 8.5
            y = st.number_input('Centre de la nouvelle bande depuis le haut (%)',
                                min_value=8.5, max_value=91.5, value=None, key=key + '_y')
        else:
            st.caption('Les coordonnées sont exprimées en pourcentage de l’image, à partir de son coin supérieur gauche.')
            x = st.number_input('Centre depuis la gauche (%)', min_value=0., max_value=100., value=None, key=key + '_x')
            y = st.number_input('Centre depuis le haut (%)', min_value=0., max_value=100., value=None, key=key + '_y')
            radius = st.number_input('Rayon de la zone (%)', min_value=2., max_value=25., value=7., key=key + '_radius')
        target = st.checkbox('La nouvelle zone est une réponse correcte', key=key + '_target')
        feedback = st.text_area('Explication de la nouvelle zone', key=key + '_feedback')
    if not (label or feedback or target or y is not None or (not pilot and x is not None)):
        return []
    return [('zone', dict(text=label, x=x, y=y, radius=radius, correct=target, feedback=feedback))]


def _decision(question, key):
    nodes = question['scenario_nodes']
    names = {node['id']: f"{node['id']} · {node['prompt']}" for node in nodes}
    available = [node['id'] for node in nodes if len(node['choices']) < 4]
    if not available:
        st.caption('Chaque étape de ce scénario comporte déjà quatre décisions.')
        return []
    with st.expander('Ajouter une décision à une étape'):
        node = st.selectbox('Étape à compléter', available, format_func=names.__getitem__, key=key + '_node')
        text = st.text_area('Texte de la nouvelle décision', key=key + '_text')
        consequence = st.text_area('Conséquence expliquée au stagiaire', key=key + '_consequence')
        score = st.number_input('Points de la nouvelle décision', min_value=0., max_value=1., step=.1,
                                value=0., key=key + '_score')
        names['END'] = 'Fin du scénario'
        target = st.selectbox('Suite de la décision', ['END', *(n['id'] for n in nodes)],
                              format_func=names.__getitem__, key=key + '_next')
    return [('decision', dict(node=node, text=text, consequence=consequence, score=score,
                              next=target))] if text or consequence else []


def visual_decision_form(question, form_key, *, pilot):
    if question.get('type') == 'image_hotspots' and not validate_visual_question(question):
        return _zone(question, form_key + '_add_zone', pilot)
    if question.get('type') == 'branching_scenario' and not pilot and not validate_scenario(question):
        return _decision(question, form_key + '_add_decision')
    return []
