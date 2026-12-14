"""Edit flat activities without exposing their storage graph to the trainer."""
from string import ascii_uppercase

import streamlit as st

from utils import domain_player
from utils.question_schema import normalize_text


def _fields(question):
    """Use positions in the displayed first node, never a case or catalog ID."""
    nodes = question["scenario_nodes"]
    first = nodes[0]["choices"]
    fields = {f"option_{i}": c["label"] for i, c in enumerate(first)}
    if question["training_mode"] == "multiple":
        fields.update({f"why_{i}": c.get("rationale") or "" for i, c in enumerate(first)})
        key = [i for i, c in enumerate(first) if float(c["score"]) == 1]
    else:
        key = []
        for i, node in enumerate(nodes):
            fields[f"card_{i}"] = node["prompt"]
            correct = next(j for j, c in enumerate(node["choices"]) if float(c["score"]) == 1)
            key.append(correct)
            fields[f"why_{i}"] = node["choices"][correct].get("rationale") or ""
    return fields, key


def render_flat_controls(question, form_key):
    """One checkbox per choice or one simultaneous set of categories per card."""
    original, key = _fields(question)
    options = question["scenario_nodes"][0]["choices"]
    edits, selected = {}, []

    def field(name, label):
        text = st.text_area(label, value=original[name], height=80, key=f"{form_key}_flat_{name}")
        if text != original[name]:
            edits[name] = text
        return text

    if question["training_mode"] == "multiple":
        st.markdown("**Sélection multiple · Corrigé attendu**")
        counter = st.empty()
        for i in range(len(options)):
            letter = ascii_uppercase[i]
            field(f"option_{i}", f"Choix {letter}")
            if st.checkbox(f"Le choix {letter} est correct", value=i in key,
                           key=f"{form_key}_correct_{i}"):
                selected.append(i)
        counter.caption(f"Bonnes réponses cochées : {len(selected)} / {len(key)}")
        with st.expander("Justifications par choix"):
            for i in range(len(options)):
                field(f"why_{i}", f"Justification du choix {ascii_uppercase[i]}")
    else:
        st.markdown("**Catégories du tri**")
        labels = [field(f"option_{j}", f"Catégorie {ascii_uppercase[j]}") for j in range(len(options))]
        st.markdown("**Cartes · Corrigé attendu**")
        for i, correct in enumerate(key):
            field(f"card_{i}", f"Carte {i + 1}")
            selected.append(st.radio(
                f"Catégorie attendue pour la carte {i + 1}", range(len(labels)),
                index=correct, horizontal=True, format_func=labels.__getitem__,
                key=f"{form_key}_category_{i}"))
        with st.expander("Justifications par carte"):
            for i in range(len(key)):
                field(f"why_{i}", f"Justification de la carte {i + 1}")
    if selected != key:
        st.caption("Le corrigé a changé. Vérifie les justifications et l’explication avant d’enregistrer.")
    return edits, selected if selected != key else None


def with_flat_controls(question, edits, indices):
    """Apply edits only to known text fields and to the existing binary scores."""
    if not domain_player.can_show_question(question):
        raise ValueError("Vérifie la structure de cette activité avant de modifier le corrigé.")
    original, key = _fields(question)
    if edits is None:
        edits = {}
    if not isinstance(edits, dict) or not edits.keys() <= original.keys() or not all(
        isinstance(value, str) and value.strip() for value in edits.values()
    ):
        raise ValueError("Renseigne chaque libellé et chaque justification modifiée.")
    fields = {**original, **edits}
    nodes = question["scenario_nodes"]
    first = nodes[0]["choices"]
    multiple = question["training_mode"] == "multiple"
    selection = key if indices is None else indices
    if (not isinstance(selection, (list, tuple)) or len(selection) != len(key)
            or any(type(i) is not int or i < 0 or i >= len(first) for i in selection)
            or (multiple and len(set(selection)) != len(key))):
        if multiple:
            raise ValueError(f"Coche exactement {len(key)} bonnes réponses distinctes.")
        raise ValueError("Choisis une catégorie pour chacune des cartes.")
    labels = [fields[f"option_{i}"] for i in range(len(first))]
    if len(set(map(normalize_text, labels))) != len(labels):
        raise ValueError("Utilise un libellé distinct pour chaque proposition ou catégorie.")
    position = {c["id"]: i for i, c in enumerate(first)}
    updated = []
    for row, node in enumerate(nodes):
        choices = []
        for c in node["choices"]:
            i = position[c["id"]]
            correct = i in selection if multiple else i == selection[row]
            choice = {**c, "label": labels[i]}
            if (float(c["score"]) == 1) != correct:
                choice["score"] = int(correct)
            why = f"why_{i if multiple else row}"
            if why in edits:
                # The closing nodes of a multiple-choice exercise may also
                # repeat the rationale as their consequence. Keep navigation
                # instructions and any distinct consequences intact.
                if c.get("consequence") == c.get("rationale"):
                    choice["consequence"] = edits[why]
                choice["rationale"] = edits[why]
            choices.append(choice)
        result = {**node, "choices": choices}
        if not multiple:
            result["prompt"] = fields[f"card_{row}"]
        updated.append(result)
    draft = {**question, "scenario_nodes": updated}
    if not domain_player.can_show_question(draft):
        raise ValueError("Le corrigé ne correspond plus à la structure de l’activité.")
    return draft
