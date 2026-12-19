"""V24.1: turn authorised historical rows into a small, read-only CDPO report.

Use saved labels, not the current question bank. Do not copy identity keys, SQL
IDs, submission bodies, review text, expected answers or credentials to the frame.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from math import fsum, isclose, isfinite
import re
import unicodedata


def _text(value):
    return " ".join(str(value or "").split())


def _fold(value):
    text = unicodedata.normalize("NFKD", _text(value).casefold())
    return re.sub("[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))).strip()


def _axis(row, written):
    """Recognise CDPO activities, including historical attempts without a quiz_id."""
    name = _fold(row.get("quiz_title"))
    if not re.search(r"\bcdpo\b", name):
        return None
    if written:
        return 3, "written:" + str(row.get("quiz_id") or name)
    if re.search(r"\b(?:pre ?assessment|evaluation ?(?:initiale|prealable)|positionnement initial)\b", name):
        return 0, "initial"
    if re.search(r"\b(?:qcm|exam(?:en)? blanc)\b", name) and re.search(r"\bexam(?:en)?\b", name):
        if not re.search(r"\b(?:ecrit|redactionnel)\b", name):
            return 2, "qcm:" + str(row.get("quiz_id") or name)
        return None
    if re.search(r"\bp\s*20\b", name):
        plus = re.search(r"\bp\s*20\s*\+", _text(row.get("quiz_title")), re.I)
        return 1, "P20+" if plus else "P20"
    match = re.search(r"\b(?:journee|jour|atelier|j) *(?:n *)?0?([1-4])\b", name)
    if not match:
        match = re.search(r"\bdomaine *0?([1-4])\b", name)
    if match:
        return 1, "J" + match[1]
    return None


def _domain(value):
    item = re.match(r"^(?:(?:domaine|domain|d) *)?0?([1-3])(?: |$)", _fold(value))
    return int(item[1]) - 1 if item else None


# A small, explicit crosswalk, deliberately restricted to the same domain.
# Unrecognised topics (including case titles) remain separate; no inferred
# reassignment across domains, distribution by theme, or duplicated points.
_TOPICS = {
    0: {
        "Principes RGPD": ("minimisation",),
        "Droits des personnes": ("droit d acces", "droit de rectification"),
        "Bases juridiques": ("finalite et base legale", "base juridique", "base legale"),
        "Données personnelles": ("donnee personnelle",),
        "Principe de responsabilité": ("accountability",),
    },
    1: {
        "Fonction du DPO": ("fonction dpo", "independance du dpo", "missions du dpo"),
        "Acteurs du RGPD": ("acteurs rgpd", "repartition des roles", "responsable du traitement"),
        "Sous-traitance": ("sous traitant ulterieur",),
        "Analyse d’impact (AIPD)": ("aipd", "analyse d impact"),
    },
    2: {
        "Protection dès la conception": ("privacy by design",),
        "Gestion des risques de sécurité": ("gestion des risques securite",),
        "Continuité et résilience": ("verifier l efficacite d une sauvegarde",),
        "Violations de données": ("violation de donnees", "alerte en cas de violation"),
        "Analyse d’impact (AIPD)": ("aipd", "aipd avant mise en service", "objectif de l aipd"),
    },
}
_ALIASES = {(axis, word): label for axis, items in _TOPICS.items()
            for label, other in items.items() for word in (_fold(label), *other)}


def _topic(index, text):
    return _ALIASES.get((index, _fold(text)), _text(text))


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        n = float(value)
        return n if isfinite(n) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _valid(got, total):
    return total is not None and total > 0 and got is not None and 0 <= got <= total


def _details(rows, score, maximum, *, counts=False, written=False):
    """Do not show a partial/contradictory ventilation as the official grade."""
    groups = defaultdict(list)
    for row in rows:
        d = _domain(row.get("domain"))
        got = _number(row.get("points"))
        possible = _number(row.get("possible"))
        if d is None or not _valid(got, possible):
            return []
        groups[(d, _topic(d, row.get("subdomain")))].append((got, possible))
    results = [{"d": d, "topic": topic, "got": fsum(p for p, _ in vals),
                "total": fsum(m for _, m in vals)}
               for (d, topic), vals in sorted(groups.items())]
    if counts:
        for r in results:
            if written:
                r["count"] = len(groups[(r["d"], r["topic"])])
            elif r["total"].is_integer():
                # This projection's denominator comes from COUNT(learner_answers.id).
                r["count"] = int(r["total"])
    if (not isclose(fsum(x["total"] for x in results), maximum, abs_tol=1e-7)
            or not isclose(fsum(x["got"] for x in results), score, abs_tol=1e-7)):
        return []
    return results


def _stamp(value):
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (ValueError, OverflowError):
        return ""


def _attempt(rows, written, *, counts=False):
    first = rows[0]
    axis = _axis(first, written)
    if not axis:
        return None
    stage, unit = axis
    state = first.get("state") if written else ("published" if first.get("finished_at") else "draft")
    if state not in {"published", "submitted", "draft"}:
        return None
    if written and state == "published" and not first.get("published_at"):
        state = "submitted"
    stamp = first.get("finished_at") or first.get("started_at")
    if written and state == "published":
        stamp = first.get("published_at")
    result = dict(stage=stage, unit=unit, title=_text(first.get("quiz_title")),
                  date=_stamp(stamp), state=state, score=None, max=None, details=[])
    if written and state == "draft" and first.get("started_at"):
        deadline = _stamp(first.get("deadline"))
        if deadline and deadline <= _stamp(datetime.now(timezone.utc)):
            # An elapsed deadline is not proof of submission. No write on read.
            result["elapsed"] = True
    if state == "published":
        score = _number(first.get("score"))
        maximum = _number(first.get("max_score"))
        if not _valid(score, maximum):
            return None
        result.update(score=score, max=maximum, details=_details(rows, score, maximum, counts=counts, written=written))
    return result


def build_payload(cohort, roster, quizzes, written, *, trainer, locked=False, counts=False):
    """Roster is determined server-side. Anonymous IDs in the UI are position only."""
    indexed = {a["login"]: a for a in roster if a.get("login")}
    if not trainer and len(indexed) != 1:
        raise PermissionError("Un seul profil personnel est autorisé.")
    by_id = defaultdict(list)
    for is_written, records in ((False, quizzes), (True, written)):
        for row in records:
            login = row["login"]
            if login in indexed and row.get("attempt_id") is not None:
                by_id[(login, is_written, row["attempt_id"])].append(row)
    attempts = defaultdict(list)
    for (login, is_written, _), records in by_id.items():
        candidate = _attempt(records, is_written, counts=counts)
        if candidate:
            attempts[login].append(candidate)
    counts, people = Counter(), []
    for login, member in indexed.items():
        name = _text(member.get("name")) or "Stagiaire"
        counts[name] += 1
        if counts[name] > 1:
            name += " (" + str(counts[name]) + ")"
        people.append({"name": name, "attempts": sorted(attempts[login], key=lambda x: x["date"])})
    return {"role": "trainer" if trainer else "learner", "cohort": _text(cohort),
            "people": people, "writtenLocked": bool(trainer and locked)}
