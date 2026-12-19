"""Trainer controls for the optional decision layer on a workshop single choice."""


def eligible(quiz, question, mode, pilot):
    if (mode != "atelier" or pilot or question.get("type") != "single_choice"
            or question.get("training_mode") != "single"):
        return False
    from utils.decision_mode import check_workshop

    try:
        check_workshop(quiz)
    except ValueError:
        return False
    return True


def verify_deck(quiz, index, draft):
    """Adding or removing the last decision must not change the quiz reader."""
    from utils.domain_player import reader

    proposed = list(quiz["questions"])
    proposed[index] = draft
    if reader({**quiz, "questions": proposed}) != "atelier":
        raise ValueError("Cette modification changerait le lecteur de l’atelier. Vérifie sa configuration.")


def render_decision(question, form_key):
    """Return a draft; preview and persistence validate it independently."""
    import streamlit as st

    original = question.get("decision") or {}
    key = form_key + "_decision_"
    modes = {"none": "Aucune", "choice": "Choix d’un argument", "text": "Réponse rédigée"}
    with st.expander("Mise en situation décisionnelle", expanded=bool(original)):
        if not st.toggle("Activer pour cette question", value=bool(original), key=key + "on"):
            return None
        st.caption("Seule la réponse au QCM est notée. La confiance et la justification "
                   "servent au débriefing.")
        confidence = st.checkbox("Demander le degré de confiance", value=original.get("confidence", True),
                                 key=key + "confidence")
        kind = st.radio("Justification", list(modes), format_func=modes.get, horizontal=True,
                        index=list(modes).index(original.get("justification", "none")), key=key + "kind")
        prompt, arguments, required = "", [], False
        if kind != "none":
            prompt = st.text_input("Consigne de justification", value=original.get("prompt", ""),
                                   max_chars=400, placeholder="Quel élément a guidé ta décision ?",
                                   key=key + "prompt").strip()
            if kind == "choice":
                raw = st.text_area("Arguments proposés (un par ligne)",
                                   value="\n".join(original.get("arguments", [])), height=125,
                                   key=key + "arguments")
                st.caption("De 2 à 6 arguments distincts, 200 caractères chacun au maximum.")
                arguments = [line.strip() for line in raw.splitlines() if line.strip()]
            else:
                st.caption("Réponse limitée à 600 caractères, sans correction automatique.")
            required = st.checkbox("Exiger une justification", value=original.get("required", False),
                                   key=key + "required")
        reflection = st.text_area("Question de réflexion après correction (facultatif)",
                                  value=original.get("reflection", ""), max_chars=400, height=85,
                                  key=key + "reflection").strip()
        return dict(confidence=confidence, justification=kind, prompt=prompt,
                    arguments=arguments, required=required, reflection=reflection)
