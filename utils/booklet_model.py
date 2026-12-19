"""CDPO PDF view models: one chosen QCM per person, never a live question-bank lookup."""
from collections import defaultdict
from datetime import date
from math import fsum, isclose
import re

from utils import progress_model as model


MIN_GROUP = 3
_DOMAINS = ("Concepts, RGPD et conformité", "Rôles et responsabilités",
            "Mesures techniques et organisationnelles")

# The anonymous export must not copy free-form trainer content, personal
# case titles, names, email addresses, questions or answer payloads.
_PUBLIC_TOPICS = {model._fold(text): text for text in (
    "Principes RGPD", "Droits des personnes", "Bases juridiques", "Données personnelles",
    "Champ d’application", "Catégories particulières", "Transferts internationaux",
    "Transparence", "Principe de responsabilité", "Données pénales", "Cookies et traceurs",
    "Appels téléphoniques", "Fonction du DPO", "Acteurs du RGPD", "Sous-traitance",
    "Registre et gouvernance", "Analyse d’impact (AIPD)", "Sensibilisation", "Prestataires",
    "Gestion des risques", "Sécurité technique", "Protection dès la conception",
    "Gestion des risques de sécurité", "Pseudonymisation et sécurité", "Continuité et résilience",
    "Violations de données", "Audit de conformité", "Indicateurs et surveillance",
    "Amélioration continue", "Non renseigné")}


def _period(starts, ends):
    start, end = date.fromisoformat(str(starts)), date.fromisoformat(str(ends))
    return f"Du {start:%d/%m/%Y} au {end:%d/%m/%Y}"


def _title(text):
    series = re.search(r"\bserie\s*(?:n\s*)?(\d{1,2})\b", model._fold(text))
    ver = re.search(r"\bv\s*(\d{1,3})\b", model._fold(text))
    count = re.search(r"\b(3|4|trois|quatre) (?:choix|propositions)\b", model._fold(text))
    variant = ("3" if count[1] in {"3", "trois"} else "4") if count else ""
    return "Examen blanc QCM" + (" · Série " + series[1] if series else "") + (
        " · V" + ver[1] if ver else "") + (" · " + variant + " propositions" if variant else "")


def _paths(copies, quizzes, papers):
    roster = [{"login": r["login"]} for r in copies]
    chosen = {r["login"]: r["attempt_id"] for r in copies}
    rows = []
    for row in quizzes:
        if row["login"] not in chosen:
            continue
        axis = model._axis(row, False)
        if axis and (axis[0] != 2 or chosen[row["login"]] == row["attempt_id"]):
            rows.append(row)
    data = model.build_payload("", roster, rows, papers, trainer=True)
    paths = []
    for person, c in zip(data["people"], copies):
        selected = {}
        for record in person["attempts"]:
            if record["state"] != "published":
                continue
            if record["stage"] == 0:
                selected.setdefault("initial", record)
            elif record["stage"] == 1:
                selected[record["unit"]] = record
            else:
                selected[record["stage"]] = record
        qcm = selected.get(2)
        if (not qcm or qcm["max"] != 80 or not isclose(qcm["score"], c["score"])
                or qcm["unit"] != model._axis(c, False)[1]
                or qcm["date"] != model._stamp(c["finished_at"])):
            raise ValueError("Le résultat sélectionné a changé ou n’est plus disponible.")
        paths.append(list(selected.values()))
    return paths


def _score(pairs, minimum):
    pairs = [(p, m) for p, m in pairs if m > 0]
    if len(pairs) < minimum:
        return dict(n=0, got=0, total=0, pct=None)
    got = round(fsum(v[0] for v in pairs), 9)
    total = round(fsum(v[1] for v in pairs), 9)
    return dict(n=len(pairs), got=got, total=total, pct=100 * got / total)


def _per_person(path, step, domain=None, topic=None):
    rows = [r for r in path if r["stage"] == step]
    if domain is None:
        return fsum(r["score"] for r in rows), fsum(r["max"] for r in rows)
    details = [d for r in rows for d in r["details"] if d["d"] == domain
               and (topic is None or (d["topic"] or "Non renseigné") == topic)]
    return fsum(r["got"] for r in details), fsum(r["total"] for r in details)


def _progress(paths, minimum, domain=None):
    matrix = [[_per_person(p, step, domain) for p in paths] for step in range(4)]
    paired = [(a, b) for a, b in zip(matrix[0], matrix[2]) if a[1] and b[1]]
    delta = None
    if len(paired) >= minimum:
        before, after = (_score(group, minimum) for group in zip(*paired))
        delta = after["pct"] - before["pct"]
    return dict(stages=[_score(pairs, minimum) for pairs in matrix],
                delta=delta, paired=len(paired) if delta is not None else 0)


def _topic_key(q):
    d = model._domain(q["domain"])
    return d, model._topic(d, q.get("subdomain")) or "Non renseigné"


def _signature(q):
    return (_topic_key(q), q["number"], q.get("context", ""), q["question"],
            tuple(q["options"]), q["correct"])


def _questions(copies, private):
    sets = [c.get("questions") or [] for c in copies]
    for c, questions in zip(copies, sets):
        if not questions and not private:
            continue
        if ([q["number"] for q in questions] != list(range(1, 81))
                or any(not 0 <= q["points"] <= 1 for q in questions)
                or not isclose(fsum(q["points"] for q in questions), c["score"])):
            raise ValueError("Les réponses historiques ne concordent pas avec la note.")
    if private:
        return [{k: q[k] for k in ("number", "domain", "subdomain", "question", "options",
                                   "answer", "correct", "explanation", "reference", "points")}
                | {"context": q.get("context", "")} for q in sets[0]]
    if any(not qs for qs in sets):
        return []
    result = []
    for questions in zip(*sets):
        first = questions[0]
        if any(_signature(q) != _signature(first) for q in questions[1:]):
            return []
        d, topic = _topic_key(first)
        result.append(dict(number=first["number"], domain=f"Domaine {d+1}" if d is not None else "—",
                           subdomain=_PUBLIC_TOPICS.get(model._fold(topic), "Autre thème"),
                           score=_score([(q["points"], 1) for q in questions], MIN_GROUP)))
    return result


def make_report(*, copies, quizzes, papers, starts, ends, name=None):
    """No name => only aggregates. Titles are generated, never taken from an account."""
    private = name is not None
    minimum = 1 if private else MIN_GROUP
    if len(copies) < minimum or private and len(copies) != 1:
        raise ValueError("Sélection insuffisante ou incohérente pour ce document.")
    if len({c["login"] for c in copies}) != len(copies):
        raise ValueError("Ne retiens qu’une tentative par stagiaire.")
    units = {model._axis(c, False) for c in copies}
    if len(units) != 1 or None in units or next(iter(units))[0] != 2:
        raise ValueError("Sélectionne une seule série d’examen blanc.")
    paths = _paths(copies, quizzes, papers)
    questions = _questions(copies, private)
    numbers = defaultdict(list)
    if questions:
        for q in copies[0]["questions"]:
            numbers[_topic_key(q)].append(q["number"])
    topics = []
    labels = {(d["d"], d["topic"] or "Non renseigné") for path in paths for r in path
              if r["stage"] == 2 for d in r["details"]}
    for d, label in sorted(labels):
        score = _score([_per_person(path, 2, d, label) for path in paths], minimum)
        if not score["n"]:
            continue
        visible = label if private else _PUBLIC_TOPICS.get(
            model._fold(label), f"Autre thème {len(topics)+1}")
        topics.append(dict(domain=d + 1, name=visible, score=score, numbers=numbers[(d, label)]))
    return dict(kind="individual" if private else "group", name=name or "",
                title=_title(copies[0]["quiz_title"]), period=_period(starts, ends),
                count=len(copies), **_progress(paths, minimum),
                domains=[dict(name=label, **_progress(paths, minimum, d))
                         for d, label in enumerate(_DOMAINS)],
                topics=topics, questions=questions)


# Consolidated reports consume the same authorised attempts as the dashboard.
# A series is an activity, not an additional vote in the QCM or written score.
_PATH_SECTIONS = ("synthese", "parcours", "domaines", "themes", "conseils")
_WORKSHOPS = {
    "J1": "J1 · Concepts et conformité",
    "J2": "J2 · Rôles et responsabilités",
    "J3": "J3 · Mesures de protection",
    "J4": "J4 · Incidents, surveillance et audit",
    "P20": "P20 · Atelier de décision",
    "P20+": "P20+ · Décisions et confiance",
}


def _unit_title(activity):
    # Never use an arbitrary quiz title in an anonymous group document.
    stage = activity["stage"]
    if stage == 0:
        return "Positionnement initial"
    if stage == 1:
        return _WORKSHOPS[activity["unit"]]
    if stage == 2:
        return _title(activity.get("title"))
    match = re.search(r"\b(?:redactionnel|ecrit|serie|sujet)\s*(?:n\s*)?(\d{1,2})\b",
                      model._fold(activity.get("title")))
    return "Examen blanc écrit" + (" · n° " + str(int(match[1])) if match else "")


def _path_units(path):
    from utils import evaluation_scope
    selected = evaluation_scope.path(path)
    for item in selected:
        stage, unit = item["stage"], item["unit"]
        if (stage not in range(4) or (stage == 1 and unit not in _WORKSHOPS)
                or not model._valid(model._number(item["score"]), model._number(item["max"]))):
            raise ValueError("Évaluation incomplète ou modalité inconnue.")
    return selected


def _main_path(path):
    selected = {}
    for item in path:
        stage = item["stage"]
        # Match the four stages in progress_widget/model.js.
        if stage == 0 and stage in selected:
            continue
        selected[item["unit"] if stage == 1 else stage] = item
    return list(selected.values())


def _unit_rows(paths, minimum):
    groups = defaultdict(list)
    for path in paths:
        for record in path:
            groups[record["stage"], record["unit"]].append(record)
    counts, rows = defaultdict(int), []
    for attempts in sorted(groups.values(), key=lambda items: (
            items[0]["stage"] if minimum > 1 else 0,
            min(a.get("date", "") for a in items), _unit_title(items[0]))):
        if len(attempts) < minimum:
            continue
        item = attempts[-1]
        title = _unit_title(item)
        counts[title] += 1
        if counts[title] > 1:
            title += f" · épreuve {counts[title]}"
        rows.append(dict(title=title, stage=item["stage"], date=item.get("date", "") if minimum == 1 else "",
                         score=_score([(r["score"], r["max"]) for r in attempts], minimum)))
    return rows


def _topic_rows(paths, minimum):
    by_topic = defaultdict(lambda: [defaultdict(list) for _ in range(4)])
    counts = defaultdict(list)
    for i, path in enumerate(paths):
        for r in path:
            for d in r["details"]:
                key = d["d"], d["topic"] or "Non renseigné"
                by_topic[key][r["stage"]][i].append((d["got"], d["total"]))
                if minimum == 1:
                    counts[key, r["stage"]].append(d.get("count"))
    topics = []
    for (domain, name), per_stage in sorted(by_topic.items()):
        # The threshold counts PEOPLE, not the number of questions or ateliers.
        stages = [_score([(fsum(g for g, _ in vals), fsum(m for _, m in vals))
                          for vals in people.values()], minimum) for people in per_stage]
        if not any(score["n"] for score in stages):
            continue
        if minimum > 1:
            name = _PUBLIC_TOPICS.get(model._fold(name), f"Autre thème {len(topics)+1}")
        else:
            for idx, score in enumerate(stages):
                values = counts[(domain, name), idx]
                if values and all(type(n) is int and n > 0 for n in values):
                    score["questions"] = sum(values)
        topics.append(dict(domain=domain+1, name=name, stages=stages))
    return topics


def _annex(annex, name):
    private = name is not None
    questions = annex["questions"]
    if (annex["kind"] != ("individual" if private else "group")
            or private and annex["name"] != name
            or [q["number"] for q in questions] != list(range(1, 81))):
        raise ValueError("Annexe incompatible avec le livret sélectionné.")
    if not private:
        if annex["count"] < MIN_GROUP or any(q["score"]["n"] < MIN_GROUP for q in questions):
            raise ValueError("Effectif insuffisant pour l’annexe collective.")
        questions = [{"number": q["number"], "score": q["score"]} for q in questions]
    return {"title": _title(annex["title"]), "questions": questions}


def _supplement(item):
    """Only authorised display labels/lines. Never retain the backing record."""
    def display(text):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Le libellé de l’annexe est incomplet.")
        return text.strip()

    questions = []
    for q in item["questions"]:
        lines = []
        for label, value in q["lines"]:
            if not isinstance(value, str):
                raise ValueError("Une ligne de corrigé n’est pas du texte.")
            lines.append((display(label), value or "—"))
        if not lines:
            raise ValueError("Une question du corrigé est vide.")
        questions.append(dict(title=display(q["title"]), lines=lines))
    if not questions:
        raise ValueError("L’annexe ne contient aucune question.")
    return dict(title=display(item["title"]), questions=questions)


def path_report(*, paths, starts, ends, name=None, annexes=(), sections=None, supplements=()):
    """One path per distinct authorised member; no database identifiers in output."""
    minimum = MIN_GROUP if name is None else 1
    choices = set(_PATH_SECTIONS if sections is None else sections)
    if supplements and name is None:
        raise ValueError("Les réponses individuelles ne figurent jamais dans un bilan collectif.")
    if not choices.issubset(_PATH_SECTIONS) or not choices and not annexes and not supplements:
        raise ValueError("Sélectionne au moins une rubrique ou un corrigé.")
    paths = [_path_units(path) for path in paths]
    if (name is not None and len(paths) != 1) or sum(bool(path) for path in paths) < minimum:
        raise ValueError("Nombre insuffisant de parcours avec des résultats publiés.")
    summary = [_main_path(path) for path in paths]
    totals = _progress(summary, minimum)
    if not any(s["n"] for s in totals["stages"]):
        raise ValueError("Aucune étape ne réunit assez de résultats pour ce bilan.")
    return dict(kind="individual" if name is not None else "group", name=name or "",
                title="Parcours CDPO", count=sum(bool(path) for path in paths), period=_period(starts, ends),
                sections=[key for key in _PATH_SECTIONS if key in choices],
                units=_unit_rows(paths, minimum), **totals,
                domains=[dict(name=label, **_progress(summary, minimum, d))
                         for d, label in enumerate(_DOMAINS)],
                topics=_topic_rows(summary, minimum), questions=[],
                annexes=[_annex(item, name) for item in annexes],
                supplements=[_supplement(item) for item in supplements])
