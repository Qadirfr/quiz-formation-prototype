"""Optional feedback after training, isolated by session. No grading or persistent store."""
import hashlib
import json
import re
import unicodedata

FORMAT = "qa-feedback-1"
PILOT = "CDPO-P20-1.0"
MAX_FILES = 30
MAX_BYTES = 2 * 1024 * 1024
TOPICS = {
    "difficulte": ("Niveau et rythme", "Quel exercice vous a semblé trop facile ou trop difficile ? Pourquoi ?"),
    "ambiguite": ("Question à revoir", "Quelle consigne, réponse ou correction vous paraît ambiguë ou erronée ?"),
    "aide": ("Aide attendue", "Quel exemple, document ou exercice vous aurait aidé à décider ?"),
    "question": ("Question en suspens", "Quelle question reste sans réponse ?"),
    "point_fort": ("À conserver", "Qu’est-ce qui vous a le plus aidé à comprendre ou à agir ?"),
    "priorite": ("Modification prioritaire", "Si vous changiez une seule chose pour la prochaine session, laquelle ?"),
}


def _text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError
    s = unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
    if any((unicodedata.category(c) in {"Cc", "Cs"} and c not in "\n\t") or
           unicodedata.bidirectional(c) in {"RLE", "LRE", "RLO", "LRO", "PDF", "RLI", "LRI", "FSI", "PDI"}
           for c in s):
        raise ValueError
    return s


def _scope(scope):
    s = " ".join(_text(scope, 120).upper().split())
    if not s:
        raise ValueError
    return s


def make_feedback(scope, topics, title="", number="", *, pilot=False):
    if not isinstance(topics, dict) or set(topics) - TOPICS.keys():
        raise ValueError
    notes = {k: _text(topics[k], 16000 if pilot else 1200) for k in TOPICS if k in topics}
    notes = {k: v for k, v in notes.items() if v}
    if not notes:
        raise ValueError
    num = _text(number, 4)
    if num and not re.fullmatch(r"[1-9][0-9]{0,3}", num):
        raise ValueError
    return dict(version=FORMAT, formation=_scope(scope), activite=_text(title, 120),
                numero=num, avis=notes)


def _mapping(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")


def parse_feedback(scope, raw):
    """Only take the voluntary assessment items from a pilot file. Never grade it."""
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_mapping)
    if not isinstance(obj, dict):
        raise ValueError
    if obj.get("version") == PILOT and _scope(scope) == "CDPO":
        answers = obj.get("avis")
        if not isinstance(answers, list) or len(answers) != 3:
            raise ValueError
        return make_feedback(scope, dict(zip(("difficulte", "ambiguite", "aide"), answers)), PILOT, pilot=True)
    if (set(obj) != {"version", "formation", "activite", "numero", "avis"}
            or obj["version"] != FORMAT or _scope(obj["formation"]) != _scope(scope)):
        raise ValueError
    return make_feedback(scope, obj["avis"], obj["activite"], obj["numero"])


def read_batch(scope, uploads):
    """A distinct submission is a distinct content, never a count of persons."""
    if len(uploads) > MAX_FILES:
        raise ValueError
    rows, seen, duplicates, ignored = [], set(), 0, []
    for pos, upload in enumerate(uploads, 1):
        try:
            if upload.size > MAX_BYTES:
                raise ValueError
            row = parse_feedback(scope, upload.getvalue())
        except (ValueError, RecursionError):
            ignored.append(pos)
            continue
        key = _dump(row)
        if key in seen:
            duplicates += 1
        else:
            rows.append(row)
            seen.add(key)
    return rows, duplicates, ignored


def reports(rows):
    if not rows or len({_scope(r["formation"]) for r in rows}) != 1:
        raise ValueError
    groups = {}
    counts = {}
    for key, (title, _) in TOPICS.items():
        bucket = [dict(retour=i, activite=r["activite"], numero=r["numero"], texte=r["avis"][key])
                  for i, r in enumerate(rows, 1) if key in r["avis"]]
        if bucket:
            groups[title] = bucket
        if len(bucket) >= 3:
            counts[title] = len(bucket)
    internal = dict(formation=rows[0]["formation"], retours_distincts=len(rows), par_theme=groups)
    aggregate = None
    if counts:
        # Fixed category labels and numbers only. No submitted title, identifier, topic text or number.
        aggregate = dict(version="qa-feedback-counts-1", retours_distincts=len(rows),
                         rubriques_renseignees=counts,
                         interpretation="Une contribution peut relever de plusieurs rubriques. "
                         "Les rubriques avec moins de trois contributions sont masquées. "
                         "Ces effectifs ne mesurent ni la satisfaction ni le nombre de personnes.")
    return internal, aggregate


def _prefix(scope):
    return "training_feedback_" + hashlib.sha256(_scope(scope).encode()).hexdigest()[:12]


def render_learner(scope):
    """Call once from an authenticated participant page, outside an active test."""
    import streamlit as st
    scope = _scope(scope)
    key = _prefix(scope) + "_learner_"
    with st.expander("Donner mon avis ou signaler une question"):
        st.text("Formation · " + scope)
        st.caption("Retour facultatif, hors barème. Remplissez seulement les rubriques utiles. "
                   "Ne citez ni nom, ni coordonnées, ni dossier réel. La saisie passe par le serveur de "
                   "l’application. Le fichier ne contient aucun identifiant de compte. Le texte et le "
                   "canal de partage peuvent permettre de vous reconnaître.")
        activity = st.text_input("Titre ou version de l’activité (facultatif)", key=key+"title", max_chars=120)
        number = st.text_input("N° de la question (facultatif)", key=key+"number", max_chars=4)
        notes = {k: st.text_area(prompt, max_chars=1200, height=85, key=key+k)
                 for k, (_, prompt) in TOPICS.items()}
        if not any(t.strip() for t in notes.values()):
            st.caption("Renseignez au moins une rubrique pour préparer votre fichier.")
            return
        try:
            review = make_feedback(scope, notes, activity, number)
        except ValueError:
            st.warning("Vérifiez votre texte et le numéro éventuel de la question, entre 1 et 9 999.")
            return
        st.write("**Relisez votre retour avant partage**")
        st.text(" · ".join(t for t in [scope, review["activite"], "Q"+review["numero"] if review["numero"] else ""] if t))
        for k, value in review["avis"].items():
            st.text(TOPICS[k][0] + "\n" + value)
        st.download_button("Télécharger mon avis", _dump(review), "Avis_formation.json",
                           "application/json", key=key+"save", on_click="ignore")
        st.caption("Aucun envoi automatique. Si vous le souhaitez, remettez ce fichier au formateur "
                   "par le canal convenu. Sur un poste partagé, déconnectez-vous et retirez votre copie locale.")


def render_trainer(scope):
    """Call only from a route where the trainer's credential has just been checked."""
    import streamlit as st
    if not st.session_state.get("trainer_proof"):
        return
    scope = _scope(scope)
    key = _prefix(scope) + "_trainer_"
    with st.expander("Recueillir les avis et les signalements"):
        st.text("Formation · " + scope)
        st.caption("Chargez les avis d’une seule session. Au maximum 30 fichiers JSON de 2 Mo chacun. "
                   "Le traitement utilise la session en cours. Aucun avis n’est versé dans les notes.")
        if scope == "CDPO":
            st.caption("Les fichiers de remise P20 v1.0 sont aussi acceptés. Le fichier entier est transmis "
                       "à l’application, qui ne restitue ici que les trois champs d’avis. "
                       "Pour séparer avis et copie, privilégiez le fichier Avis_formation.json.")
        files = st.file_uploader("Avis à relire", type=["json"], accept_multiple_files=True, key=key+"files")
        if not files:
            return
        if len(files) > MAX_FILES:
            st.warning("Sélectionnez 30 fichiers au maximum.")
            return
        rows, duplicates, ignored = read_batch(scope, files)
        st.caption(f"{len(rows)} retour(s) distinct(s) · {duplicates} contenu(s) identique(s) écarté(s) "
                   f"· {len(ignored)} fichier(s) ignoré(s). Ces chiffres ne comptent pas des participants.")
        if ignored:
            st.warning("Fichiers ignorés dans l’ordre du chargement · " + ", ".join(map(str, ignored)) +
                       " (sans avis, autre formation, format ou taille non pris en charge).")
        if not rows:
            return
        internal, aggregate = reports(rows)
        groups = internal["par_theme"]
        category = st.selectbox("Rubrique à examiner", list(groups),
                                format_func=lambda label: f"{label} · {len(groups[label])}", key=key+"cat")
        for item in groups[category]:
            heading = [f"Retour {item['retour']}", item["activite"], "Q"+item["numero"] if item["numero"] else ""]
            st.text(" · ".join(t for t in heading if t))
            st.text(item["texte"])
        st.caption("L’export interne contient les commentaires. Réservez-le au formateur. "
                   "Vérifiez chaque anomalie dans la version concernée avant d’ajuster un corrigé.")
        st.download_button("Télécharger la synthèse interne", _dump(internal), "Avis_interne.json",
                           "application/json", key=key+"internal", on_click="ignore")
        if aggregate:
            st.caption("Seuls les nombres de contributions par rubrique renseignée au moins trois fois "
                       "sont exportés avec le total, sans texte libre. Les avis peuvent couvrir plusieurs rubriques. "
                       "Contrôlez le fichier et le risque d’identification avant partage.")
            st.download_button("Télécharger les comptages pour analyse", _dump(aggregate),
                               "Avis_comptages.json", "application/json", key=key+"counts", on_click="ignore")
        else:
            st.caption("Comptages réservés au formateur. Aucune rubrique ne réunit trois retours distincts.")
