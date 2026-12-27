"""Draft a private trainer review and a separate, editable learner message.

Only consumes the authorised numeric projection from orientation_stats. No
roster, answers, original question labels, publication or network access.
"""
from collections import defaultdict
from math import fsum
import re


_DAYS = ("J1", "J2", "J3", "J4")
_WORKSHOPS = ("P20", "P20+")
_CODES = ("Initial", *_DAYS, *_WORKSHOPS, "QCM", "Écrit")
_DOMAINS = {"D1": "Concepts et conformité", "D2": "Rôles et responsabilités",
            "D3": "Mesures de protection"}

# Original practice prompts. Each includes something the learner can show or check.
_DRILLS = {
    "Principes RGPD": "Une bibliothèque demande la profession pour prêter un livre. Proposez un formulaire réduit et justifiez chaque champ conservé.",
    "Droits des personnes": "Un client veut consulter son dossier, puis corriger son adresse. Rédigez deux réponses distinctes et soulignez les mots qui justifient chaque décision.",
    "Bases juridiques": "Un site utilise une adresse pour livrer une commande puis annoncer une promotion. Distinguez les deux finalités et défendez un fondement pour chacune.",
    "Données personnelles": "Un service reçoit des numéros de dossier. Montrez comment un rapprochement pourrait permettre une identification, puis retirez la donnée qui le rend possible.",
    "Champ d’application": "Un site étranger est accessible en France. Il propose ensuite la livraison en France. Énumérez les faits à vérifier avant de conclure dans chaque cas.",
    "Catégories particulières": "Comparez un justificatif d’absence et un certificat détaillé. Relevez les informations sensibles et proposez une façon de limiter leur collecte.",
    "Transferts internationaux": "Un prestataire héberge un fichier en France et assure la maintenance depuis un autre pays. Tracez les flux et les accès, puis indiquez les vérifications à mener.",
    "Transparence": "Une nouvelle utilisation des données est annoncée en trois lignes. Rédigez une notice courte et faites reformuler sa finalité par un collègue.",
    "Principe de responsabilité": "Une procédure de suppression existe. Choisissez une trace permettant de vérifier son application sur un dossier et expliquez ce qu’elle prouve.",
    "Données pénales": "Un recruteur souhaite conserver un extrait de casier. Listez les vérifications préalables, puis défendez votre décision sur la conservation du document.",
    "Cookies et traceurs": "Un site utilise un panier et un outil publicitaire. Dressez une fiche par traceur avec sa finalité et la justification du choix proposé à l’utilisateur.",
    "Appels téléphoniques": "Un centre enregistre les appels pour former ses équipes. Comparez deux fréquences d’enregistrement et justifiez les limites proposées.",
    "Fonction du DPO": "Le service marketing demande au DPO un avis, puis une autorisation de lancement. Distinguez les deux rôles et expliquez qui doit arbitrer.",
    "Acteurs du RGPD": "Un hébergeur traite des fichiers pour son client, puis les réutilise pour son propre service. Pour chaque usage, précisez qui fixe la finalité et justifiez le rôle retenu.",
    "Sous-traitance": "Un prestataire confie une partie du support à un tiers. Proposez deux contrôles avant l’ouverture des accès et la preuve à obtenir pour chacun.",
    "Registre et gouvernance": "Une application change de destinataires. Corrigez sa fiche de registre et désignez la personne qui confirmera la mise à jour.",
    "Analyse d’impact (AIPD)": "Une entreprise envisage de géolocaliser sa flotte. Comparez un suivi continu et un relevé ponctuel. Justifiez les risques retenus et les mesures proposées.",
    "Sensibilisation": "Après deux erreurs d’envoi, concevez une mise en situation. Choisissez un comportement observable pour vérifier que le bon réflexe est adopté.",
    "Prestataires": "Un fournisseur réclame un accès permanent à distance. Proposez une solution de remplacement et une preuve permettant de vérifier les accès réels.",
    "Gestion des risques": "Un dossier est transmis au mauvais destinataire. Décrivez le dommage possible pour la personne, sa vraisemblance et l’effet attendu d’une mesure.",
    "Sécurité technique": "Un poste partagé permet d’exporter des dossiers. Décrivez un abus possible, proposez une protection et rédigez un test de son efficacité.",
    "Protection dès la conception": "Un nouvel espace client rend les profils visibles dès l’inscription. Dessinez un autre parcours et indiquez comment vérifier les réglages par défaut.",
    "Gestion des risques de sécurité": "Un compte partagé donne accès à des dossiers sensibles. Reliez un scénario d’abus à une mesure puis expliquez comment la tester.",
    "Pseudonymisation et sécurité": "Un fichier codé et sa table de correspondance sont stockés ensemble. Dessinez une séparation des accès et testez qui peut encore identifier une personne.",
    "Continuité et résilience": "Un portail restauré permet la consultation, mais bloque les commandes. Définissez un test de bout en bout et la preuve d’une reprise effective.",
    "Violations de données": "Un dossier est envoyé à un tiers. Rédigez la chronologie, puis justifiez les mesures immédiates et les informations qui manquent pour décider des suites.",
    "Audit de conformité": "Une procédure prévoit une purge mensuelle. Formulez le contrôle, précisez la trace à examiner et rédigez la conclusion que cette trace autorise.",
    "Indicateurs et surveillance": "Une équipe clôture davantage de demandes mais en reçoit deux fois plus. Construisez un indicateur avec un dénominateur et expliquez ce qu’il révèle.",
    "Amélioration continue": "Une mesure corrective est annoncée comme terminée. Proposez un test de son efficacité et une décision si le problème réapparaît.",
    "Concepts et conformité": "Une inscription à un événement sert aussi à la prospection. Séparez les finalités et justifiez le traitement de chaque donnée.",
    "Rôles et responsabilités": "Un projet associe un client, un fournisseur et un DPO. Distinguez qui conseille, qui décide et qui exécute. Justifiez chaque rôle par un fait.",
    "Mesures de protection": "Un service revient après une panne. Définissez un risque pour les personnes, une mesure de protection et une preuve de son efficacité.",
}

def _num(v):
    return f"{round(v, 2):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _pct(r):
    return _num(r["pct"]) + " %"


def _ratio(r):
    return _num(r["points"]) + "/" + _num(r["maximum"])


def _label(a):
    # No free-text activity title ever flows into a draft.
    code = a["code"]
    pattern = {"QCM": r"QCM(?: · Série [1-9][0-9]?)?", "Écrit": r"Écrit(?: [1-9][0-9]?)?"}.get(code, re.escape(code))
    raw = a["libelle"]
    return raw if re.fullmatch(pattern + r"(?: · variante [1-9][0-9]*)?", raw) else code


def _check(r, minimum, maximum):
    if (type(r["n"]) is not int or not minimum <= r["n"] <= maximum or
            not 0 <= r["points"] <= r["maximum"] or not r["maximum"] > 0 or
            not abs(r["pct"] - 100 * r["points"] / r["maximum"]) < .0051):
        raise ValueError("Chiffres incohérents pour cette restitution.")


def _validate(stats, collective):
    n = stats["effectif"]
    minimum = 3 if collective else 1
    if (type(collective) is not bool or stats["mode"] != ("collectif" if collective else "individuel")
            or type(n) is not int or (n < 3 if collective else n != 1)
            or not stats["activites"]):
        raise ValueError("Périmètre incompatible avec le message demandé.")
    for row in stats["activites"]:
        if row["code"] not in _CODES or (collective and row.get("essais")):
            raise ValueError("Vérifiez les évaluations sélectionnées.")
        _check(row, minimum, n)
        for attempt in row.get("essais", ()):
            _check(dict(attempt, n=1), 1, 1)
        for group in ("domaines", "themes"):
            for part in row.get(group, ()):
                _check(part, minimum, row["n"])
    for pair in stats.get("ecarts", ()):
        if (type(pair["n"]) is not int or not minimum <= pair["n"] <= n or
                not 0 <= pair["initial_pct"] <= 100 or not 0 <= pair["qcm_pct"] <= 100 or
                not abs(pair["ecart_points"] - (pair["qcm_pct"] - pair["initial_pct"])) <= .011):
            raise ValueError("Écart incohérent pour cette restitution.")


def _display(a, collective, *, points=False):
    if points:
        result = _ratio(a) + " (" + _pct(a) + ")"
    else:
        result = _pct(a)
    if collective:
        result += f" · {a['n']} pers."
    return result


def _workshop_sum(rows):
    # Individual points across the four days. Never combine group denominators
    # (different attendance) or add grades from concurrent variants of a day.
    points = fsum(x["points"] for x in rows)
    maximum = fsum(x["maximum"] for x in rows)
    return dict(points=points, maximum=maximum, pct=100 * points / maximum, n=1)


def _profiles(acts, collective, qcm, domains=False):
    buckets = defaultdict(list)
    for a in acts:
        for t in a.get("domaines" if domains else "themes", ()):
            label = _DOMAINS.get(t["domaine"]) if domains else t.get("theme")
            if label in _DRILLS and t["domaine"] in _DOMAINS:
                buckets[(t["domaine"], label)].append((a, t))
    result = []
    for (domain, name), entries in buckets.items():
        daily = [(a, t) for a, t in entries if a["code"] in _DAYS]
        other = [(a, t) for a, t in entries if a["code"] in _WORKSHOPS]
        tests = [(a, t) for a, t in entries if a["code"] == "QCM"]
        final = next(((a, t) for a, t in tests if a is qcm), None)
        if not final and tests and not collective:
            # When a theme is absent from the last exam, identify the actual series.
            final = tests[-1]
        workshop = None
        if daily:
            if not collective and len({a["code"] for a, _ in daily}) == len(daily) > 1:
                days = [_label(a) for a, _ in daily]
                workshop = ("Ateliers " + ", ".join(days[:-1]) + " et " + days[-1],
                            _workshop_sum([t for _, t in daily]))
            else:
                workshop = max(((_label(a), t) for a, t in daily), key=lambda x:x[1]["maximum"])
        if not workshop and other:
            workshop = (_label(other[-1][0]), other[-1][1])
        first = next(((_label(a), t) for a, t in entries if a["code"] == "Initial"), None)
        written = [(_label(a), t) for a, t in entries if a["code"] == "Écrit"]
        exam = (_label(final[0]), final[1]) if final else None
        marks = [r for r in (first, workshop, exam, written[-1] if written else None) if r]
        if not marks:
            continue
        result.append(dict(name=name, domain=domain, marks=marks, practice=workshop,
                           exam=exam, tests=tests, first=first, written=written))
    return result


def _strength_key(p):
    # Prefer broad, corroborated performance over an isolated perfect result.
    evidence = [m for m in p["marks"] if m != p["first"]]
    if not evidence or evidence[-1][1]["pct"] < 75:
        return ()
    if len(evidence) < 2 and evidence[-1][1]["maximum"] < 3 * evidence[-1][1]["n"]:
        return ()
    if any(v["pct"] < 70 for _, v in evidence):
        return ()
    # Two perfect answers to one question each are not enough for a broad claim.
    if all(v.get("questions") is not None and v["questions"] <= v["n"] for _, v in evidence):
        return ()
    return (min(v["pct"] for _, v in evidence) >= 75, len(evidence),
            bool(p["first"]) and p["first"][1]["pct"] < 50,
            evidence[-1][1]["maximum"] >= 3 * evidence[-1][1]["n"],
            evidence[-1][1]["pct"], sum(v["maximum"] for _, v in evidence))


def _priority(p):
    # These are drafting heuristics, never pass marks. Contrast opportunities
    # across settings and distinguish thin evidence from a repeated difficulty.
    prac, exam = p["practice"], p["exam"]
    written = p["written"][-1] if p["written"] else None
    if prac and exam:
        w, e = prac[1], exam[1]
        items = e.get("questions")
        short = items is not None and items <= e["n"]
        if short and e["pct"] >= 90 and w["pct"] < 70 and w["maximum"] >= 5 * w["n"]:
            return (6, -w["pct"], w["maximum"]), "sample"
        if e["n"] > 1 and e["pct"] < 80 and e["maximum"] >= 3 * e["n"]:
            # Prioritise a well-covered group issue before a standout single item.
            return (6, e["maximum"] - e["points"], e["maximum"]), ("contrast" if w["pct"] > e["pct"] else "practice")
        if e["pct"] <= 60 and w["pct"] >= 75 and e["maximum"] >= 2 * e["n"]:
            recurring = sum(t["pct"] <= 60 for a, t in p["tests"]) >= 2
            return (5, recurring, w["pct"]-e["pct"], e["maximum"]), "contrast"
        if e["pct"] <= 70 and w["pct"] <= 70:
            return (4, e["maximum"] >= 2*e["n"], -e["pct"], w["maximum"]), "repeat"
        if e["pct"] < 80 and w["pct"] >= 80:
            return (4, e["maximum"] >= 2*e["n"], -e["pct"], e["maximum"]), "contrast"
    if written and exam and written[1]["pct"] < 70 and exam[1]["pct"] >= 80:
        return (5, False, exam[1]["pct"]-written[1]["pct"], written[1]["maximum"]), "written"
    recent = p["marks"][-1][1]
    if recent["pct"] < 75:
        return (3, recent["maximum"] >= 3 * recent["n"], -recent["pct"], recent["maximum"]), "practice"
    if prac and prac[1]["pct"] < 60:
        return (2, prac[1]["maximum"], -prac[1]["pct"]), "confirm"
    return (), ""


def _evidence(p, collective, strength=False):
    rows = p["marks"]
    if not strength and len(rows) > 2:
        rows = [r for r in rows if r != p["first"]]
    # Select points with the named source, never an unlabeled inferred change.
    def source(label):
        if label == "Initial":
            return "au départ"
        if label.startswith("J"):
            return "en " + label
        if label.startswith("Ateliers"):
            return "sur les ateliers" + label[len("Ateliers"):]
        if label.startswith("Écrit"):
            return "à l’" + label.lower()
        if label in _WORKSHOPS:
            return "à l’atelier " + label
        return "au " + label.replace(" · Série ", " série ")
    return ", ".join(f"{_ratio(row)} {source(label)}" + (f" ({row['n']} pers.)" if collective else "")
                     for label, row in rows)


def _choose(profiles):
    strengths = [(k, p) for p in profiles if (k := _strength_key(p))]
    best = max(strengths, key=lambda x:x[0])[1] if strengths else None
    candidates = []
    for p in profiles:
        key, reason = _priority(p)
        if key and p != best:
            candidates.append((key, p, reason))
    selected = []
    for _, item, reason in sorted(candidates, key=lambda x:x[0], reverse=True):
        if all(p["name"] != item["name"] for p, _ in selected):
            selected.append((item, reason))
        if len(selected) == 2:
            break
    return best, selected


_REASONS = {
    "sample": "Une seule question au QCM laisse un doute. Je vous propose de vérifier votre méthode.",
    "contrast": "Reprenez ce point dans une autre situation.",
    "repeat": "Les deux exercices laissent une marge de progression. Reprenez le raisonnement avant de lire les choix.",
    "written": "Passez de la reconnaissance d’une réponse à sa justification par écrit.",
    "practice": "Voici un cas pour exercer votre jugement.",
    "confirm": "Reprenez une difficulté de l’atelier sur un cas différent.",
}


def _pair(stats, qcm, collective):
    if not qcm:
        return None
    pairings = [e for e in stats.get("ecarts", ()) if e["arrivee"] == _label(qcm)
                and (3 if collective else 1) <= e["n"] <= qcm["n"]]
    return max(pairings, key=lambda x:x["n"]) if pairings else None


def _opening(match, qcm, collective):
    if not match:
        return ("Je vous propose de préparer la suite à partir des activités évaluées. "
                "Les résultats disponibles ne permettent pas de mesurer un écart entre le début et l’examen blanc.")
    who = f"Pour les {match['n']} participants évalués aux deux étapes, le taux de réussite" if collective else "Votre résultat"
    before, after = _num(match["initial_pct"]), _num(match["qcm_pct"])
    diff = match["ecart_points"]
    delta = "sans écart"
    if diff:
        unit = "point" if abs(diff) == 1 else "points"
        delta = (f"soit une {'hausse' if diff > 0 else 'baisse'} de {_num(abs(diff))} {unit}")
    return (f"{who} passe de {before} % au positionnement initial à {after} % "
            f"pour « {_label(qcm)} », {delta}. La difficulté des épreuves peut varier. "
            "Voici les points que je vous conseille de travailler en priorité.")


def _path(acts, collective, pair):
    lines = ["Le parcours du groupe" if collective else "Votre parcours"]
    initial = [a for a in acts if a["code"] == "Initial"]
    if not pair or len(initial) != 1 or initial[0]["n"] != pair["n"]:
        lines.extend(f"Positionnement {_label(a).lower()} · {_display(a, collective, points=True)}"
                     for a in initial)
    daily = [a for a in acts if a["code"] in _DAYS]
    if daily:
        cells = []
        for day in _DAYS:
            rows = [a for a in daily if a["code"] == day]
            cells.extend([f"{_label(a)} · {_display(a, collective)}" for a in rows] or [f"{day} · —"])
        lines.append("   /   ".join(cells))
    if not daily:
        lines.append("Les scores de J1 à J4 ne sont pas disponibles dans ce bilan.")
    elif len({a["code"] for a in daily}) < 4:
        lines.append("Une journée sans résultat disponible ne compte pas comme un zéro.")
    if collective and len({a["n"] for a in daily}) > 1:
        lines.append("L’effectif varie selon les journées. Les taux décrivent les remises de chaque atelier.")
    elif len(daily) >= 3 and max(a["pct"] for a in daily) - min(a["pct"] for a in daily) >= 10:
        low = min(daily, key=lambda a:a["pct"])
        lines.append(f"Reprenez en premier les cas de {_label(low)}. Les thèmes varient d’un jour à l’autre.")
    for a in acts:
        if a["code"] in ("Initial", *_DAYS):
            continue
        label = _label(a)
        tries = a.get("essais") or []
        if not collective and len(tries) > 1:
            line = (f"{label} · {_ratio(tries[0])} au premier essai, {_display(a, False, points=True)} "
                    f"au dernier ({len(tries)} essais)")
        else:
            line = f"{label} · {_display(a, collective, points=True)}"
        lines.append(line)
    return "\n".join(lines)


def _cross_check(acts, qcm, collective):
    written = [a for a in acts if a["code"] == "Écrit"]
    if not written or not qcm:
        return ""
    if collective:
        return ("L’écrit et le QCM sollicitent des raisonnements différents. "
                "Pour vous entraîner, justifiez une décision en trois phrases avant de lire les réponses proposées.")
    paper = written[-1]
    if qcm["pct"] > paper["pct"]:
        return (f"Votre résultat au QCM ({_pct(qcm)}) dépasse celui du dernier écrit publié ({_pct(paper)}). "
                "Pour travailler la rédaction, formulez votre décision, le fait qui la justifie et l’action à mener.")
    return ("Pour relier le travail écrit au QCM, formulez d’abord votre décision, "
            "puis expliquez pourquoi les autres choix vous semblent moins adaptés.")


def _critique(acts, qcm, pair, best, chosen, collective):
    lines = ["Note privée · Points à vérifier"]
    if pair:
        group = f"{pair['n']} personnes évaluées aux deux étapes" if collective else "même parcours"
        lines.append(f"Positionnement et {_label(qcm)} · {group}. "
                     f"Écart de {_num(pair['ecart_points'])} points. "
                     "Distinguer écart de score et progression des compétences.")
    else:
        lines.append("Aucun rapprochement exploitable entre le positionnement et un QCM. "
                     "S’en tenir aux résultats observés par activité.")
    daily = [a for a in acts if a["code"] in _DAYS]
    if daily:
        low = min(daily, key=lambda a:a["pct"])
        lines.append(f"{_label(low)} · {_display(low, collective, points=True)}. "
                     "Vérifier la couverture des thèmes et la difficulté des cas avant d’interpréter ce résultat."
                     + (" Comparer les effectifs par activité." if collective else ""))
    missing = [d for d in _DAYS if not any(a["code"] == d for a in daily)]
    if missing:
        lines.append("Sans résultat exploitable pour " + ", ".join(missing) + ". Ne pas attribuer zéro.")
    retries = [a for a in acts if len(a.get("essais") or []) > 1]
    if retries:
        lines.append("Nouvelles tentatives sur une même activité · " + ", ".join(
            f"{_label(a)} ({len(a['essais'])} essais)" for a in retries) +
            ". Faire justifier une réponse sur un cas inédit pour écarter un effet de familiarité.")
    if collective and qcm:
        lines.append("Un seul résultat retenu par personne pour chaque série. "
                     "Le taux collectif ne distingue pas les reprises des premiers essais.")
    if best:
        lines.append(f"Appui possible · {best['name']} · {_evidence(best, collective, True)}. "
                     "Demander un exemple qui fait varier un fait.")
    for p, why in chosen:
        signal = {
            "sample": "Une seule question par personne au QCM. Demander la justification sur un cas inédit avant de conclure.",
            "contrast": "Reprendre un exercice comparable. Vérifier si le choix tient au raisonnement ou au libellé.",
            "repeat": "Tester le raisonnement oralement avant de conclure à une difficulté persistante.",
            "written": "Faire expliciter la décision sans proposer de réponses.",
            "practice": "Contrôler la formulation et le corrigé, puis demander une justification indépendante.",
            "confirm": "Faire reprendre le point d’atelier sur un cas nouveau.",
        }[why]
        recurrences = [(_label(a), row) for a, row in p["tests"] if row["pct"] < 70]
        if len(recurrences) >= 2 and not collective:
            signal += " Vérifier les difficultés retrouvées sur " + " et ".join(
                f"{label} ({_ratio(row)})" for label, row in recurrences[-2:]) + "."
        lines.append(f"{p['name']} · {_evidence(p, collective)}. {signal}")
    if not chosen:
        lines.append("Aucune priorité thématique suffisamment étayée. Vérifier le transfert sur un exemple inédit.")
    if qcm and any(a["code"] == "Écrit" for a in acts):
        lines.append("Contrôler la justification dans les écrits publiés. Les modalités diffèrent du QCM.")
    lines.append("Les scores seuls ne démontrent ni la cause d’une erreur ni une anomalie du questionnaire. "
                 "Vérifier les copies et corrigés concernés avant tout arbitrage.")
    return "\n\n".join(lines)


def draft(stats: dict, *, collective: bool) -> tuple[str, str]:
    """Return (trainer-only analysis, learner-facing draft) for a single scope."""
    _validate(stats, collective)
    acts = stats["activites"]
    tests = [a for a in acts if a["code"] == "QCM"]
    # One comparable group series. An individual's last completed QCM is shown
    # separately from retries of an earlier series. Never mix a group's series.
    qcm = (max(tests, key=lambda x:x["n"]) if collective else tests[-1]) if tests else None
    pair = _pair(stats, qcm, collective)
    profiles = _profiles(acts, collective, qcm)
    best, chosen = _choose(profiles)
    if not profiles:
        best, chosen = _choose(_profiles(acts, collective, qcm, domains=True))
    private = _critique(acts, qcm, pair, best, chosen, collective)
    parts = ["Bonjour à toutes et à tous," if collective else "Bonjour,",
             _opening(pair, qcm, collective), _path(acts, collective, pair)]
    if best:
        parts.append(f"Point d’appui\n{best['name']} · {_evidence(best, collective, True)}. "
                     "Expliquez votre démarche de mémoire avant de consulter le corrigé.")
    if tip := _cross_check(acts, qcm, collective):
        parts.append(tip)
    for i, (p, reason) in enumerate(chosen, 1):
        parts.append(f"{i}. {p['name']} · {25 if i == 1 else 20} min\n"
                     f"{_evidence(p, collective)}. {_REASONS[reason]} {_DRILLS[p['name']]}")
    if not chosen:
        parts.append("1. Justifier une décision · 20 min\n"
                     "Choisissez un cas abordé en formation. Sans le corrigé, notez la décision, les deux faits qui "
                     "la justifient et l’information qui vous ferait changer d’avis. Confrontez ensuite votre réponse au support.")
    parts.append("Dans 48 heures · 10 min\n"
                 "Sans vos notes, changez un fait du cas et reprenez votre réponse. "
                 "Vous aurez réussi si vous pouvez citer le fait décisif et expliquer pourquoi votre décision change ou reste valable.")
    parts.append("Bonne préparation,\nVotre formateur")
    public = "\n\n".join(parts)
    if max(len(private), len(public)) > 9000:
        raise ValueError("Trop d’activités pour un message lisible. Réduis la sélection.")
    return private, public
