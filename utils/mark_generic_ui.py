"""Streamlit form controls for ordinary graded exercise formats."""
import streamlit as st

from utils.mark_generic import generic_mark


def render_generic_mark(question, form_key):
    state = generic_mark(question)
    if not state:
        return None
    mode, original = state["mode"], state["key"]
    options, rows = state["options"], state["rows"]
    st.markdown("**Corrigé de l’exercice**")
    if mode == "branching_scenario":
        st.caption("Le score du parcours est la moyenne des points obtenus aux décisions traversées.")
        key = [st.number_input(f"Points · {row}", min_value=0., max_value=1., step=.1, value=score,
                               format="%.6f", key=f"{form_key}_score_{i}")
               for i, (row, score) in enumerate(zip(rows, original))]
    elif mode == "image_hotspots":
        key = [i for i, label in enumerate(options)
               if st.checkbox(f"Zone attendue · {label}", value=i in original, key=f"{form_key}_zone_{i}")]
        with st.expander("Explications associées aux zones"):
            feedback = [st.text_area(label, value=text, key=f"{form_key}_zone_feedback_{i}")
                        for i, (label, text) in enumerate(zip(options, state["feedback"]))]
        if feedback != state["feedback"] or key != original:
            return {"key": key, "feedback": feedback}
    else:
        key = [st.selectbox(f"Réponse attendue · {row}", range(len(options)), index=start,
                            format_func=options.__getitem__, key=f"{form_key}_expected_{i}")
               for i, (row, start) in enumerate(zip(rows, original))]
        if mode == "fill_blank":
            with st.expander("Autres formulations acceptées"):
                st.caption("Une formulation par ligne. Changer la réponse principale retire ses anciennes variantes. "
                           "Renseigne ici celles à accepter avec la nouvelle réponse.")
                aliases = []
                for i, group in enumerate(state["aliases"]):
                    text = st.text_area(f"Variantes · {rows[i]}", value="\n".join(group),
                                        key=f"{form_key}_aliases_{i}")
                    aliases.append([line.strip() for line in text.splitlines() if line.strip()])
            if aliases != state["aliases"] or key != original:
                return {"key": key, "aliases": aliases}
    return {"key": key} if key != original else None
