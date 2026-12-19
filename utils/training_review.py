"""Trainer-only QCM80 item review. No database access, networks or model calls.

The export is constructed from counters and allowlisted labels. Local option
letters are deliberately kept separate. Never serialize a source copy.
"""
from collections import Counter
import json

from utils import booklet_model as model, progress_model


_SIZE = 80
_BLANK = "Sans réponse"
_SKIP = "Je ne sais pas encore"
_INVALID = "Analyse indisponible. Vérifie les remises complètes, le barème et la version du sujet."
_DIVERGED = "Les sujets, les propositions, les clés ou les références diffèrent. Comparaison suspendue."
_INSTRUCTIONS = {
    "mission": "Préparer un débrief de cette seule série de QCM CDPO.",
    "travail": [
        "Repérer trois priorités en citant le numéro de question, le domaine, la base et les effectifs.",
        "Distinguer erreur, abstention déclarée et absence de réponse. Les effectifs des distracteurs sont triés par fréquence, sans identification du choix.",
        "Proposer pour chaque priorité une hypothèse à vérifier, une question orale et un contrôle pour la séance suivante.",
        "Examiner le biais de longueur à l’échelle de la série. La fréquence seule ne prouve ni une ambiguïté ni la maîtrise d’une compétence.",
    ],
    "limites": [
        "Aucune tentative individuelle, aucun énoncé et aucun corrigé ne sont fournis. Ne pas les reconstruire.",
        "Ne pas inférer de profils, de causes individuelles ou de diagnostic juridique.",
        "Ne pas modifier de note ou de clé. Les propositions restent soumises à la validation du formateur.",
    ],
    "sortie": ["constat_chiffré", "hypothèse", "relance_orale", "vérification", "décision_du_formateur"],
    "validation_humaine_obligatoire": True,
}


def _validate(copies):
    if not isinstance(copies, (list, tuple)) or len(copies) < model.MIN_GROUP:
        raise ValueError("Il faut au moins trois stagiaires distincts pour une même série.")
    series, owners, attempts = set(), set(), set()
    for c in copies:
        if not c["login"] or not c["finished_at"] or c["max_score"] != _SIZE:
            raise ValueError(_INVALID)
        axis = progress_model._axis(c, False)
        if not axis or axis[0] != 2:
            raise ValueError(_INVALID)
        series.add((c["quiz_id"], c["quiz_title"]))
        owners.add(c["login"])
        attempts.add(c["attempt_id"])
        rows = c["questions"]
        if len(rows) != _SIZE:
            raise ValueError(_INVALID)
        for i, q in enumerate(rows, 1):
            options = q["options"]
            if (q["number"] != i or not isinstance(options, list) or len(options) not in (3, 4)
                    or not isinstance(q["question"], str) or not q["question"].strip()
                    or any(not isinstance(o, str) or not o.strip() for o in options)
                    or len({o.strip().casefold() for o in options}) != len(options)):
                raise ValueError(_INVALID)
            letters = list("ABCD"[:len(options)])
            if (q["correct"] not in letters or q["answer"] not in [*letters, _BLANK, _SKIP]
                    or q["points"] != int(q["answer"] == q["correct"])):
                raise ValueError(_INVALID)
        if sum(q["points"] for q in rows) != c["score"]:
            raise ValueError(_INVALID)
    if len(owners) != len(copies) or len(attempts) != len(copies) or len(series) != 1:
        raise ValueError(_INVALID)


def _pct(number, total):
    return round(100 * number / total, 1) if total else None


def _build(copies):
    _validate(copies)
    n = len(copies)
    items, local = [], []
    longest, ties, baseline = 0, 0, 0
    blank_copies = sum(all(q["answer"] in (_BLANK, _SKIP) for q in c["questions"]) for c in copies)
    for i, group in enumerate(zip(*(c["questions"] for c in copies)), 1):
        first = group[0]
        if any(model._signature(q) != model._signature(first)
               or q.get("reference") != first.get("reference") for q in group[1:]):
            raise ValueError(_DIVERGED)
        # Explanations can be personalised to the chosen distractor. Count
        # missing coverage without transferring or comparing these texts.
        missing = any(not (q.get("explanation") or "").strip() for q in group)
        unsourced = not (first.get("reference") or "").strip()
        d, raw_topic = model._topic_key(first)
        topic = model._PUBLIC_TOPICS.get(progress_model._fold(raw_topic), "Autre thème")
        domain = "D" + str(d + 1) if d is not None else "Non classé"
        lengths = [len(t.strip()) for t in first["options"]]
        key = first["correct"]
        if lengths.count(max(lengths)) == 1:
            longest += lengths[ord(key) - 65] == max(lengths)
            baseline += 1 / len(lengths)
        else:
            ties += 1
        counts = Counter(q["answer"] for q in group)
        bad = {letter: counts[letter] for letter in "ABCD"[:len(lengths)] if letter != key}
        wrong = sum(bad.values())
        skipped, blank = counts[_SKIP], counts[_BLANK]
        answered = n - skipped - blank
        priority = []
        if missing or unsourced:
            priority.append("Compléter le corrigé")
        if wrong >= 2 and wrong / n >= .4:
            priority.append("Expliquer le raisonnement")
        if skipped + blank >= 2 and (skipped + blank) / n >= .25:
            priority.append("Vérifier la consigne et le temps")
        if answered >= 10 and 0 in bad.values():
            priority.append("Relire les distracteurs")
        item = dict(numero=i, domaine=domain, theme=topic, choix=len(lengths),
                    bonnes_reponses=counts[key], erreurs=wrong, abstentions=skipped, sans_reponse=blank,
                    reussite_pct=_pct(counts[key], n),
                    reussite_hors_abstentions_et_vides_pct=(_pct(counts[key], answered)
                                                          if answered >= model.MIN_GROUP else None),
                    effectifs_distracteurs=sorted(bad.values(), reverse=True),
                    explication_incomplete=missing, reference_absente=unsourced, pistes=priority)
        items.append(item)
        local.append({"N°": i, "Domaine": domain, "Thème": topic, "Réussite (%)": item["reussite_pct"],
                      "Erreurs": wrong, "Abstentions": skipped, "Sans réponse": blank,
                      "Distracteurs choisis": " · ".join(f"{letter} × {count}" for letter, count in bad.items() if count) or "—",
                      "Distracteurs non choisis": sum(v == 0 for v in bad.values()),
                      "À examiner": " · ".join(priority) or "—"})
    comparable = _SIZE - ties
    # A descriptive editorial check, not a significance test.
    alert = comparable >= 20 and round(longest - baseline, 9) >= .15 * comparable
    priority_ids = [q["numero"] for q in sorted(items, key=lambda x: (-x["erreurs"], x["bonnes_reponses"], x["numero"]))
                    if "Expliquer le raisonnement" in q["pistes"]]
    result = dict(format="qa-cdpo-revue-collective-v1", effectif=n,
                  derniere_remise_par_personne=True, une_seule_serie=True,
                  copies_sans_choix=blank_copies, petit_effectif=n < 10,
                  reussite_pct=_pct(sum(q["bonnes_reponses"] for q in items), _SIZE * n),
                  priorites_explication=priority_ids,
                  longueur=dict(cle_strictement_la_plus_longue=longest, egalites_exclues=ties,
                                base=comparable, taux_pct=_pct(longest, comparable),
                                repere_equiprobable_pct=_pct(baseline, comparable), alerte=alert),
                  regles=[
                      "Explication prioritaire à partir de deux erreurs et de 40 % des remises.",
                      "Consigne ou temps à examiner à partir de deux abstentions ou omissions cumulées et de 25 % des remises.",
                      "Distracteur jamais choisi à relire à partir de dix choix exprimés.",
                      "Alerte de longueur dès 20 questions sans égalité et 15 points au-dessus du repère équiprobable.",
                      "Le taux hors abstentions et omissions est masqué pour moins de trois choix exprimés.",
                      "Sous dix remises, utiliser ces constats pour le débrief uniquement.",
                  ],
                  questions=items, consigne_agent=_INSTRUCTIONS)
    local.sort(key=lambda row: (-row["Erreurs"], row["Réussite (%)"], row["N°"]))
    return result, local


def analyse(copies):
    """Authenticated caller supplies one roster-restricted set, already projected by booklet_source."""
    try:
        return _build(copies)
    except (TypeError, KeyError, AttributeError, IndexError, OverflowError):
        raise ValueError(_INVALID) from None


def render(copies):
    from utils import booklets_ui
    booklets_ui._guard()
    st = booklets_ui.st
    with st.expander("Analyse pédagogique et export", expanded=False):
        try:
            result, rows = analyse(copies)
        except ValueError as exc:
            st.warning(str(exc))
            return
        n = result["effectif"]
        st.caption(f"{n} remises · Une seule série · Dernière remise de chaque stagiaire sélectionné. "
                   "Les résultats enregistrés restent inchangés.")
        if result["petit_effectif"]:
            st.warning("Moins de dix copies. Utilise ces observations pour le débrief. "
                       "Attends d’autres sessions avant de conclure sur la difficulté.")
        if result["copies_sans_choix"]:
            st.info(f"Copies sans choix exprimé comprises dans le calcul : {result['copies_sans_choix']}. "
                    "Vérifie les conditions de passation avant toute conclusion.")
        ids = result["priorites_explication"]
        if ids:
            st.write("**À expliquer en premier** · " + ", ".join(f"Q{i:02}" for i in ids[:8]))
        else:
            st.write("Aucune question ne franchit le seuil de priorité d’explication.")
        size = result["longueur"]
        if size["base"]:
            fmt = lambda x: str(x).replace(".", ",")
            note = (f"La réponse correcte est la plus longue pour {size['cle_strictement_la_plus_longue']} "
                    f"des {size['base']} questions sans égalité ({fmt(size['taux_pct'])} %). "
                    f"Le repère à choix équiprobables est de {fmt(size['repere_equiprobable_pct'])} %.")
            if size["alerte"]:
                st.warning(note + " Relis la longueur des options avant une autre session.")
            else:
                st.caption(note)
        else:
            st.caption("Égalité de longueur sur toutes les questions. Aucun indice calculable.")
        st.caption("Une erreur correspond à un mauvais choix. L’abstention est explicite. Une réponse vide reste distincte. "
                   "Pour chaque ligne, la réussite est calculée sur toutes les remises.")
        st.dataframe(rows, hide_index=True, width="stretch")
        for rule in result["regles"][:-1]:
            st.caption(rule)
        st.caption("Le JSON contient les indicateurs du groupe et une consigne pour un agent pédagogique. "
                   "Il exclut les identités, les copies, les textes des sujets, les lettres et les corrigés. "
                   "Aucun envoi automatique. Le formateur valide les propositions avant usage.")
        st.download_button("Télécharger l’analyse agrégée (JSON)",
                           json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8"),
                           file_name="CDPO_analyse_collective.json", mime="application/json", on_click="ignore")
