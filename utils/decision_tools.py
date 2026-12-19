"""Trainer-only preparation, and review for the owner of the recorded attempt."""
from hashlib import sha256
import json
from utils import decision_mode as dm


def render_report(rows):
    import streamlit as st
    counts, urgent = dm.confidence_summary(rows)
    total = sum(v["total"] for v in counts.values())
    if not total:
        return
    st.markdown("### Décisions et confiance")
    st.caption("Réponses correctes parmi les décisions avec une confiance déclarée. "
               "La confiance et la justification ne modifient pas la note.")
    cols = st.columns(3)
    for col, (key, name) in zip(cols, dm.LEVELS.items()):
        n = counts[key]["total"]
        col.metric("Confiance " + name.lower(), f"{counts[key]['right']} / {n}" if n else "—")
    if urgent:
        st.warning("Erreurs avec confiance élevée à revoir en priorité : " + ", ".join(f"Q{i}" for i in urgent) + ".")


def report_answer(record):
    """Render learner text as plain text, then give the existing renderer the native key."""
    import streamlit as st
    info = dm.read_record(record)
    if not info:
        return record
    key, raw, data = info
    if data["confidence"]:
        st.text("Confiance : " + data["confidence"] + " · " + data["diagnosis"])
    if data["justification"]:
        cfg = record["question_snapshot_json"]["decision"]
        st.markdown("**Justification hors barème**")
        if cfg.get("prompt"):
            st.text(cfg["prompt"])
        st.text(data["justification"])
    if data["reflection"]:
        st.text("Pour aller plus loin : " + data["reflection"])
    return dict(record, user_answer_json=json.dumps(key, ensure_ascii=False))


def template():
    import csv, io
    headers = ["quiz_title", "training_scope", "question_set_type", "case_id", "type", "domain", "subdomain",
               "question", "option_a","option_b","option_c","correct_answer", "explanation",
               "decision_confidence","decision_justification","decision_required",
               "decision_prompt","decision_arguments","decision_reflection"]
    meta = ["Atelier de décision · Prise en main", "CDPO", "Entraînement"]
    item = ["single_choice","Exercice fictif","Sélection d’une preuve"]
    buf = io.StringIO(newline="")
    writer = csv.writer(buf,delimiter=";")
    writer.writerow(headers)
    writer.writerow(meta+["DEMO-01"]+item+[
        "Un contrôle mensuel est prévu. Quelle pièce prouve qu’il a été réalisé en juin ?",
        "Le planning annuel.", "La fiche de contrôle datée de juin et signée.", "Le modèle vierge.", "B",
        "La fiche renseignée est la seule des trois pièces qui documente l’exécution en juin.",
        "oui","choix","non","Sur quoi as-tu fondé ta décision ?",
        "La fréquence annoncée|La trace du contrôle réalisé|La forme du support",
        "Quelle autre preuve chercherais-tu si la fiche était incomplète ?"])
    writer.writerow(meta+["DEMO-02"]+item+[
        "Le délai cible est de deux heures. Un incident débute à 9 h et se termine à 11 h 15. Quel est l’écart ?",
        "15 minutes de retard.", "15 minutes d’avance.", "Aucun écart.", "A",
        "La cible était 11 h. Le dépassement est de 15 minutes.",
        "oui","texte","non","Explique ton calcul.","",""])
    return buf.getvalue().encode("utf-8-sig")


def import_help():
    import streamlit as st
    with st.expander("Importer un atelier de décision"):
        st.caption("Entraînements à choix unique uniquement. Utilise le même en-tête pour Excel, "
                   "ou un objet « decision » dans le JSON. Une ligne sans ces paramètres reste classique.")
        st.download_button("Modèle CSV · Décisions et confiance", template(), "Modele_decision.csv",
                           mime="text/csv", key="decision_import_model", on_click="ignore")


def creator(quiz):
    """Prepare a separate in-memory version; no save or bank write on this action."""
    import streamlit as st
    from utils import cdpo_preassessment
    items = quiz.get("questions") or []
    if dm.has_decisions(quiz):
        n = sum("decision" in q for q in items)
        st.caption(f"Mode décision · {n} question(s) configurée(s). Après enregistrement, "
                   "teste le parcours dans « 6. Historique quiz ».")
        return
    if not items or len(items) == 80 or cdpo_preassessment.is_prepared_pilot(quiz) or dm.protected_title(quiz):
        return
    if not all(isinstance(q, dict) and (q.get("type") == "single_choice" or q.get("training_mode")) for q in items):
        return
    if not any(q.get("type") == "single_choice" for q in items):
        return
    source = quiz.get("quiz_title") or "Entraînement"
    identifier = sha256(str((source, len(items), items[0].get("question"))).encode()).hexdigest()[:14]
    existing_scope = quiz.get("training_scope") or items[0].get("training_scope") or ""
    with st.expander("Créer une variante décisionnelle"):
        st.caption("Prépare un nouveau brouillon. Le quiz source et la banque ne sont pas modifiés. "
                   "Chaque QCM à choix unique demandera le degré de confiance. Les justifications "
                   "se règlent ensuite question par question dans l’historique.")
        code = st.text_input("Code de formation", value=existing_scope, disabled=bool(existing_scope),
                             placeholder="CDPO", key="decision_scope_" + identifier)
        title = st.text_input("Nom de la variante", value="Atelier de décision · " + source,
                              key="decision_title_" + identifier)
        if st.button("Préparer la variante", key="decision_prepare_" + identifier):
            if not title.strip() or title.strip().casefold() == source.strip().casefold():
                st.error("Donne un titre distinct à la nouvelle variante.")
                return
            try:
                draft = dm.prepare(quiz, confidence_for_all=True, scope=code, title=title)
            except ValueError as exc:
                st.error(str(exc))
                return
            st.session_state.quiz = draft
            st.session_state.last_saved_id = None
            st.rerun()
