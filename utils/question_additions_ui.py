"""Draft additions are submitted by the same preview/save buttons as wording edits."""

import streamlit as st

from utils.append_visual_decision_ui import visual_decision_form
from utils.choice_labels import choice_labels
from utils.mark_generic import generic_mark
from utils.mark_structured import structured_mark


def addition_controls(question, form_key, *, pilot):
    kind = question.get("type")
    additions = []
    prefix = f"{form_key}_add"
    single_choice = kind == "single_choice" and choice_labels(question, is_pilot=pilot)
    multiple_choice = pilot and kind == "branching_scenario" and question.get("scenario_start") == "Choix"
    if single_choice or multiple_choice:
        with st.expander("Ajouter une proposition"):
            text = st.text_area("Nouvelle proposition", key=prefix + "_choice")
            correct = st.checkbox("Cette nouvelle proposition est correcte", key=prefix + "_correct")
            if text or correct:
                additions.append(("choice", {"text": text, "correct": correct}))
    elif kind == "matching":
        with st.expander("Ajouter une paire"):
            left = st.text_area("Nouvel élément à associer", key=prefix + "_left")
            right = st.text_area("Réponse de la nouvelle paire", key=prefix + "_right")
            if left or right:
                additions.append(("pair", {"left": left, "right": right}))
    elif pilot and kind == "branching_scenario":
        mark = structured_mark(question)
        if mark and mark["mode"] == "sort":
            with st.expander("Ajouter une carte"):
                text = st.text_area("Nouvelle carte", key=prefix + "_card")
                options = [*mark["options"], "Nouvelle catégorie…"]
                target = st.selectbox("Catégorie de la nouvelle carte", range(len(options)),
                                      index=None, placeholder="Choisis la catégorie attendue",
                                      format_func=options.__getitem__, key=prefix + "_target")
                category = st.text_input("Nouvelle catégorie (facultatif)", key=prefix + "_category")
                if category:
                    additions.append(("category", {"text": category}))
                if text or target == len(mark["options"]):
                    additions.append(("card", {"text": text, "target": target}))
    elif kind == "ordering":
        mark = structured_mark(question) if pilot else generic_mark(question)
        if mark:
            with st.expander("Ajouter une étape"):
                text = st.text_area("Nouvelle étape", key=prefix + "_step")
                count = len(mark["key"]) + 1
                position = st.number_input("Rang attendu de la nouvelle étape", min_value=1,
                                           max_value=count, value=count, step=1, key=prefix + "_rank")
                if text:
                    additions.append(("step", {"text": text, "rank": position - 1}))
    elif kind == "fill_blank":
        with st.expander("Ajouter un texte à compléter"):
            sentence = st.text_area("Nouvelle phrase avec un trou […]", key=prefix + "_sentence",
                                    help="Place [...] à l’endroit où le stagiaire doit compléter la phrase.")
            answer = st.text_input("Réponse du nouveau trou", key=prefix + "_answer")
            if sentence or answer:
                additions.append(("blank", {"sentence": sentence, "answer": answer}))
        if question.get("word_bank"):
            with st.expander("Ajouter un mot à la liste"):
                text = st.text_input("Nouvelle proposition dans la liste de mots", key=prefix + "_word")
                if text:
                    additions.append(("word", {"text": text}))
    elif kind in ("image_hotspots", "branching_scenario"):
        additions = visual_decision_form(question, form_key, pilot=pilot)
    return additions
