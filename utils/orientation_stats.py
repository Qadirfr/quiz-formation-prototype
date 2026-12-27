"""Public numerical projection of a pre-authorised CDPO selection.

project() is server-only. Only the newly built object returned by build() is
suitable for the manual exchange. Never serialize names, activity titles,
catalogue keys, dates, comments, answers or free-form subdomain labels.
"""
from collections import Counter, defaultdict
from math import fsum, isclose, isfinite
import re

from utils import progress_model as model, booklet_model

_ORDER = ("Initial", "J1", "J2", "J3", "J4", "P20", "P20+", "QCM", "Écrit")
_STAGE = dict(zip(_ORDER, (0, 1, 1, 1, 1, 1, 1, 2, 3)))


def _code(item):
    unit = item.get("unit", "")
    if not isinstance(unit, str):
        return None
    if unit == "initial":
        code = "Initial"
    elif unit.startswith("qcm:"):
        code = "QCM"
    elif unit.startswith("written:"):
        code = "Écrit"
    elif unit in _ORDER[1:7]:
        code = unit
    else:
        return None
    return code if item.get("stage") == _STAGE[code] else None


def _valid(got, maximum):
    return (all(type(v) in (float, int) and isfinite(v) for v in (got, maximum))
            and maximum > 0 and 0 <= got <= maximum)


def _usable(a):
    if not isinstance(a, dict) or a.get("state") != "published" or not _code(a):
        return False
    # Guard the common roster against cross-course titles and unlabelled records.
    title = model._fold(a.get("title"))
    return bool(re.search(r"\bcdpo\b", title)
                and not re.search(r"\b(?:iso(?: iec)? ?27001|lead auditor|cisa)\b", title)
                and model._stamp(a.get("date")) and _valid(a.get("score"), a.get("max")))


def project(roster, quizzes, written):
    """Match the dashboard's learner projection, preserving catalogue boundaries.

    Call after checking trainer access and selecting the authorised accounts.
    Quizzes and written exams come from progress_quiz and progress_written.
    """
    people = {}
    for member in roster:
        login = member.get("login")
        if not login or login in people:
            raise ValueError("Vérifie les comptes distincts de la sélection.")
        people[login] = dict(name=model._text(member.get("name")) or "Stagiaire",
                             attempts=[])
    grouped = defaultdict(list)
    for paper, rows in ((False, quizzes), (True, written)):
        for row in rows:
            if row["login"] not in people or row.get("attempt_id") is None:
                continue
            grouped[row["login"], paper, row["attempt_id"]].append(row)
    for (login, paper, _), rows in grouped.items():
        first = rows[0]
        if (any(r.get("quiz_id") != first.get("quiz_id") or r.get("quiz_title") != first.get("quiz_title")
                for r in rows) or any(
                model._fold(r.get("training_scope") or "CDPO") != "cdpo" for r in rows)):
            continue
        attempt = model._attempt(rows, paper, counts=True)
        if _usable(attempt):
            attempt["_variant"] = first.get("quiz_id")
            people[login]["attempts"].append(attempt)
    for member in people.values():
        member["attempts"].sort(key=lambda a: a["date"])
    return list(people.values())


def _label(code, title):
    # Recognise only the small public series/sujet number, never a catalogue ID.
    if code not in ("QCM", "Écrit"):
        return code
    term = r"serie" if code == "QCM" else r"(?:redactionnel|ecrit(?: blanc)?|sujet)"
    match = re.search(r"\b" + term + r" *(?:n *)?([0-9]{1,2})\b", model._fold(title))
    if not match or not int(match[1]):
        return code
    return ("QCM · Série " if code == "QCM" else "Écrit ") + str(int(match[1]))


def _compact(value):
    v = round(float(value), 9)
    return int(v) if v.is_integer() else v


def _score(got, total):
    return dict(points=_compact(got), maximum=_compact(total), pct=round(100 * got / total, 2))


def _aggregate(rows):
    return _score(fsum(x["score"] for x in rows), fsum(x["max"] for x in rows))


def _breakdown(a):
    """Drop unverifiable detail. Preserve the authoritative overall grade."""
    rows = a.get("details") or []
    if not rows or any(not isinstance(d, dict) or type(d.get("d")) is not int
                       or not 0 <= d["d"] <= 2 or not _valid(d.get("got"), d.get("total"))
                       for d in rows):
        return []
    if not (isclose(fsum(d["got"] for d in rows), a["score"], abs_tol=1e-7)
            and isclose(fsum(d["total"] for d in rows), a["max"], abs_tol=1e-7)):
        return []
    return rows


def _details(chosen, minimum):
    domains, topics = defaultdict(list), defaultdict(list)
    for person, a in chosen.items():
        for d in _breakdown(a):
            level = "D" + str(d["d"] + 1)
            domains[level].append((person, d))
            raw = model._topic(d["d"], d.get("topic"))
            name = booklet_model._PUBLIC_TOPICS.get(model._fold(raw))
            if name and name != "Non renseigné":
                topics[(level, name)].append((person, d))

    def summarise(groups, detail):
        result = []
        for label, rows in sorted(groups.items()):
            n = len({person for person, _ in rows})
            if n < minimum:
                continue
            count = [d.get("count") for _, d in rows]
            volume = sum(count) if all(type(k) is int and k > 0 for k in count) else None
            names = (dict(domaine=label[0], theme=label[1]) if detail else dict(domaine=label))
            result.append(dict(**names, n=n, questions=volume, **_score(
                fsum(d["got"] for _, d in rows), fsum(d["total"] for _, d in rows))))
        return result

    return summarise(domains, False), summarise(topics, True)


def _pairings(groups, minimum):
    pairs = []
    for depart, initial in groups["Initial"]:
        for end, final in groups["QCM"]:
            # An initial assessment recorded afterwards cannot measure a trajectory.
            same = sorted(i for i in initial.keys() & final.keys()
                          if model._stamp(initial[i]["date"]) < model._stamp(final[i]["date"]))
            if len(same) < minimum:
                continue
            # Releasing both subgroup percentages and the totals can disclose the
            # score of one or two unpaired participants by subtraction.
            if any(0 < len(items) - len(same) < minimum for items in (initial, final)):
                continue
            def rate(items):
                return 100 * fsum(items[i]["score"] for i in same) / fsum(items[i]["max"] for i in same)
            before, after = rate(initial), rate(final)
            pairs.append(dict(depart=depart, arrivee=end, n=len(same),
                              initial_pct=round(before, 2), qcm_pct=round(after, 2),
                              ecart_points=round(after - before, 2)))
    return pairs


def build(people, *, collective):
    """One result per person and distinct activity. No zero imputation."""
    if type(collective) is not bool or not isinstance(people, (list, tuple)):
        raise ValueError("Précise le type de bilan et les participants.")
    minimum = booklet_model.MIN_GROUP if collective else 1
    if len(people) < minimum or (not collective and len(people) != 1):
        raise ValueError("Choisis un seul parcours individuel ou un groupe d’au moins trois participants.")
    groups = defaultdict(lambda: defaultdict(list))
    covered = set()
    for person, member in enumerate(people):
        for a in member.get("attempts", []):
            if not _usable(a):
                continue
            # Compare only the same stage, exact title, scale and catalogue
            # record. Legacy records without IDs must not join modern records.
            key = (_code(a), a["unit"], model._text(a["title"]), a["max"], str(a.get("_variant")))
            groups[key][person].append(a)
            covered.add(person)

    available = []
    for (code, _, title, _, _), histories in groups.items():
        if len(histories) < minimum:
            continue
        for items in histories.values():
            items.sort(key=lambda a: model._stamp(a["date"]))
        chosen = {i: items[0 if code == "Initial" else -1] for i, items in histories.items()}
        label = _label(code, title)
        order = label if collective else model._stamp(next(iter(chosen.values()))["date"])
        available.append((code, label, order, histories, chosen))
    if not available:
        raise ValueError("Aucune activité CDPO ne réunit assez de résultats publiés pour ce bilan.")
    counts = Counter(item[1] for item in available)
    seen, selected, activities = Counter(), defaultdict(list), []
    for code, label, _, histories, chosen in sorted(available, key=lambda x: (_ORDER.index(x[0]), x[2])):
        if counts[label] > 1:
            seen[label] += 1
            label = f"{label} · variante {seen[label]}"
        selected[code].append((label, chosen))
        domains, themes = _details(chosen, minimum)
        history = [] if collective else [_score(a["score"], a["max"]) for a in histories[0]]
        activities.append(dict(code=code, libelle=label, n=len(chosen),
                               **_aggregate(list(chosen.values())), essais=history,
                               domaines=domains, themes=themes))
    return dict(mode="collectif" if collective else "individuel", effectif=len(covered),
                activites=activities, ecarts=_pairings(selected, minimum))
