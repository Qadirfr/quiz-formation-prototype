"""Lecture seule des repères du parcours, sans contenu des copies.

Les autres séries et les écrits restent accessibles dans les vues détaillées.
Les tentatives ne sont jamais rapprochées à partir d'un prénom ou d'un libellé
de promotion. Les clés des comptes ne quittent pas le traitement serveur.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hmac
import json
from math import fsum, isclose
import re
import secrets

import streamlit as st

from utils import (booklet_model, db_runtime, enrolment, progress_model as model,
                   progress_quiz, quiz_progress)


DOMAINS = {
    "CDPO": booklet_model._DOMAINS,
    "ISO27001_LA": ("Fondamentaux du SMSI", "Exigences du SMSI",
                     "Principes d’audit", "Préparation de la mission",
                     "Réalisation de l’audit", "Clôture et actions",
                     "Programme et suivi"),
}
STAGES = ("Initial", "Jour 1", "Jour 2", "Jour 3", "Jour 4", "Examen")
# Conserver l'index 5 pour l'examen A et les anciens consommateurs.
ISO_STAGES = (*STAGES[:5], "Examen A", "P20+", "Examen B")
ISO_ORDER = (0, 1, 2, 3, 4, 6, 5, 7)
ISO_CODES = ("Initial", "J1", "J2", "J3", "J4", "Examen A", "P20+", "Examen B")


def stage_names(scope):
    return ISO_STAGES if scope == "ISO27001_LA" else STAGES
_DENIED = "Accès au parcours indisponible pour cette sélection."
_INITIAL = re.compile(r"\b(?:pre ?assessment|pre ?test|evaluation (?:initiale|prealable)|positionnement initial)\b")
_DAY = re.compile(r"\b(?:journee|jour|atelier|j) *(?:n *)?0?([1-4])\b")
_DOMAIN = re.compile(r"^(?:(?:domaine|domain|d) *)?0?([1-7])(?: |$)")
_SCOPE = {"CDPO": re.compile(r"\bcdpo\b"),
          "ISO27001_LA": re.compile(r"\biso *(?:iec *)?27001 *(?:lead auditor|la)\b")}
_EXAM = {"CDPO": re.compile(r"\bserie *(?:n *)?0?1\b"),
         "ISO27001_LA": re.compile(r"\b(?:examen blanc|serie|sujet) *(?:qcm *)?a\b")}


def _stage(scope, row):
    """Filtrer les libellés historiques sans charger la banque courante."""
    name = model._fold(row.get("quiz_title"))
    if not _SCOPE[scope].search(name):
        return None
    if (re.search(r"\b(?:ecrit|redactionnel|cisa)\b", name)
            or (scope == "CDPO" and (re.search(r"\b(?:iso *(?:iec *)?27001|lead auditor)\b", name)
                                    or re.search(r"\bp *20\b", name)))
            or (scope == "ISO27001_LA" and _SCOPE["CDPO"].search(name))):
        return None
    if scope == "ISO27001_LA" and re.search(r"\bp *20\b", name):
        return 6 if row.get("max_score") == 20 else None
    if _INITIAL.search(name):
        return 0
    if re.search(r"\bexam(?:en)?\b", name):
        if row.get("max_score") == 80 and _EXAM[scope].search(name):
            return 5
        if (scope == "ISO27001_LA" and row.get("max_score") == 80
                and re.search(r"\b(?:examen blanc|serie|sujet) *(?:qcm *)?b\b", name)):
            return 7
        return None
    day = _DAY.search(name)
    if not day and scope == "CDPO":
        day = re.search(r"\bdomaine *0?([1-4])\b", name)
    return int(day[1]) if day else None


def _breakdown(parts, total, count):
    """Indivisible. [0, 0] = domaine absent, None = détail inexploitable."""
    buckets = [[] for _ in range(count)]
    for row in parts:
        domain = _DOMAIN.match(model._fold(row.get("domain")))
        got, maximum = model._number(row.get("points")), model._number(row.get("possible"))
        if not domain or int(domain[1]) > count or not model._valid(got, maximum):
            return None
        buckets[int(domain[1]) - 1].append((got, maximum))
    marks = [[fsum(v[i] for v in group) for i in (0, 1)] for group in buckets]
    if not all(isclose(fsum(v[i] for v in marks), total[i], abs_tol=1e-7) for i in (0, 1)):
        return None
    return marks


def _choose(scope, members, records):
    """Sélection interne commune, avec les détails historiques retenus."""
    groups = defaultdict(list)
    for row in records:
        attempt_id = row.get("attempt_id")
        if row.get("login") in members and type(attempt_id) is int:
            groups[(row["login"], attempt_id)].append(row)
    attempts = defaultdict(dict)
    for (login, attempt_id), parts in groups.items():
        first = parts[0]
        if (any(p.get("training_scope") and p["training_scope"] != scope for p in parts)
                or any(p.get("state", "published") != "published" for p in parts)
                or any(p.get(k) != first.get(k) for p in parts for k in
                       ("quiz_id", "quiz_title", "score", "max_score", "finished_at"))):
            continue
        step = _stage(scope, first)
        finished = model._stamp(first.get("finished_at"))
        total = [model._number(first.get(x)) for x in ("score", "max_score")]
        if step is None or not finished or not model._valid(*total):
            continue
        # À horodatage égal, l'identifiant local départage les tentatives.
        key = (finished, attempt_id)
        previous = attempts[login].get(step)
        if previous and (key >= previous[0] if step == 0 else key <= previous[0]):
            continue
        attempts[login][step] = (key, total, _breakdown(parts, total, len(DOMAINS[scope])), parts)
    return attempts


def _project(scope, cohort, roster, records, *, personal=False):
    """Une seule note par compte et étape. Les blancs restent des absences."""
    members = {member["login"]: member for member in roster}
    attempts = _choose(scope, members, records)
    counts = Counter()
    people = []
    for login, member in members.items():
        name = "Moi" if personal else model._text(member.get("name"))
        if not personal and (not name or "@" in name or name.casefold() == login.casefold()):
            name = "Stagiaire"
        counts[name] += 1
        if counts[name] > 1:
            name += f" ({counts[name]})"
        chosen = attempts[login]
        ordered = [chosen.get(i) for i in range(len(stage_names(scope)))]
        people.append(dict(name=name, cohort="" if personal else cohort,
                           totals=[v[1] if v else None for v in ordered],
                           stages=[v[2] if v else None for v in ordered],
                           paired=bool(0 in chosen and 5 in chosen and chosen[0][0] < chosen[5][0])))
        if scope == "ISO27001_LA":
            people[-1]["paired_b"] = bool(0 in chosen and 7 in chosen and chosen[0][0] < chosen[7][0])
            people[-1]["paired_ab"] = bool(5 in chosen and 7 in chosen and chosen[5][0] < chosen[7][0])
        if not personal and "uid" in member:
            people[-1]["uid"] = member["uid"]
    return people


def _check_groups(scope, groups):
    quiz_progress._private_context(trainer=True)
    if (st.session_state.get("role") != "trainer" or not st.session_state.get("trainer_proof")
            or scope not in DOMAINS):
        raise PermissionError(_DENIED)
    from utils import nav_scope
    if not set(groups).issubset(nav_scope.groups(scope)):
        raise PermissionError(_DENIED)


def _members(scope, cohort):
    excluded = {x.strip().casefold() for x in
                (db_runtime.get_setting("QA_PROGRESS_TEST_LOGINS", "") or "").split(",")}
    # Jeton local pour distinguer les homonymes. Il ne vaut jamais un droit
    # de lecture ou de publication et ne doit pas servir de clé durable.
    secret = st.session_state.setdefault("_nav_roster_secret", secrets.token_bytes(32))
    result = []
    for m in enrolment.accounts(cohort):
        if not m["active"] or m["login"].casefold() in excluded:
            continue
        msg = json.dumps([scope, cohort, m["login"], m["revision"], m["name"]]).encode()
        uid = hmac.new(secret, msg, "sha256").hexdigest()
        result.append(dict(m, uid=uid))
    return result


def roster(scope, cohort):
    """Formateur. Réservé au serveur et à revérifier avant chaque envoi."""
    _check_groups(scope, [cohort])
    return _members(scope, cohort)


def _personal(scope, groups, account, learner):
    state = st.session_state
    identity = state.get("learner") or {}
    today = enrolment.today().isoformat()
    if (state.get("role") != "learner" or not account or not learner
            or state.get("trainer_proof") or state.get("pilot_authenticated")
            or state.get("_nav_scope", scope) != scope
            or account.get("continuation_only") or account.get("login") == enrolment.PILOT
            or groups != [account.get("cohort")]
            or type(identity.get("id")) is not int or identity["id"] <= 0
            or identity.get("email") != account.get("login")
            or identity.get("group_name") != account.get("cohort")
            or any(identity.get(k) != learner.get(k) for k in ("id", "email", "group_name"))
            or type(account.get("revision")) is not int or type(state.get("enrol_revision")) is not int
            or account["revision"] != state.get("enrol_revision")
            or not account.get("starts", "z") <= today <= account.get("results_until", "")):
        raise PermissionError(_DENIED)
    records = progress_quiz.learner_quiz_records(account, identity["id"])
    return _project(scope, "", [account], records, personal=True)


def build(scope, cohorts, account=None, learner=None):
    """Les totaux font foi sans filtre. Les filtres exigent un détail complet.

    Pour calculer un écart, limiter les deux séries aux mêmes personnes dont
    paired est vrai et dont les deux dénominateurs filtrés sont positifs.
    """
    if (not isinstance(scope, str) or scope not in DOMAINS or not isinstance(cohorts, (list, tuple))
            or any(not isinstance(g, str) or not g.strip() for g in cohorts)):
        raise ValueError("Vérifie la formation et la sélection de sessions.")
    groups = list(dict.fromkeys(cohorts))
    personal = account is not None or learner is not None
    if personal:
        quiz_progress._private_context()
        people = _personal(scope, groups, account, learner)
    else:
        _check_groups(scope, groups)
        people = []
        for group in groups:
            members = _members(scope, group)
            records = progress_quiz.quiz_records(group, logins=[m["login"] for m in members])
            people.extend(_project(scope, group, members, records))
    return dict(people=people, domains=list(DOMAINS[scope]), stages=list(stage_names(scope)))
