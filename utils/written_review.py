"""Private, versioned review of a submitted CDPO paper. Never called by the learner UI.

The only publication path is a server-side transition from an approved snapshot.
The student record contains a whitelist of retained feedback, not the review.
"""
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import json
import math

from utils import written_exam as db, written_exchange as exchange
from utils.written_exam import ExamError

_FIELDS = ("summary", "strengths", "gaps", "plan")
_CONFLICT = "Correction modifiée dans un autre onglet. Rouvre la dernière version avant de poursuivre."


def _require(ok, message):
    if not ok:
        raise ExamError(message)


def _text(x):
    return isinstance(x, str) and len(x) <= 120000 and "\x00" not in x and not any(0xD800 <= ord(c) <= 0xDFFF for c in x)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _amount(values):
    values = list(values)
    if None in values:
        return None
    return float(sum(Decimal(str(v)) for v in values))


def _score(grade):
    return _amount(c["points"] for c in grade["criteria"])


def _packet(data, copy):
    return exchange.make_request(data["subject"], data["key"], copy, consigne=data["consigne"])


def _new(data, copy):
    template = _packet(data, copy)["modele_retour"]
    return dict(prepared=False, changes={}, grades=template["grades"], opinion=template["opinion"],
                review=dict(proposal=None, received=None, decisions=[None]*12,
                            notes=[""]*12, approval=None, history=[]))


def _materialize(data, copy, state, version):
    # Rebuild from immutable server-owned texts, never deserialize an uploaded request.
    for i, answer in state["changes"].items():
        row = copy["answers"][int(i)]
        row.update(answer=answer, status="answered" if answer.strip() else "blank", word_count=len(answer.split()))
    r = state["review"]
    proposal = r["proposal"]
    work = _amount(_score(g) for g in state["grades"])
    return dict(state, version=version, copy=copy,
                request=_packet(data, copy) if state["prepared"] else None,
                working_total=work, final_total=work if r["approval"] else None,
                proposed_total=_amount(_score(g) for g in proposal["grades"]) if proposal else None)


def _open(slug, code, ident):
    _require(db.timed(slug), "Cette copie relève du parcours écrit historique.")
    exam = db.staff_exam(slug, code)
    paper = db.staff_copy(slug, code, ident)
    data = exam["correction"]
    copy = exchange.make_copy(data["subject"], paper)
    with db._db() as run:
        row = run("SELECT payload FROM written_reviews WHERE copy_id=? AND revision=?",
                  (ident, paper["version"])).fetchone()
    state = json.loads(row["payload"]) if row else _new(data, copy)
    return data, paper, _materialize(data, copy, state, paper["version"])


def read(slug, code, copy_id):
    return _open(slug, code, copy_id)[2]


def _check_grade(q, answer, grade, i, *, complete, assisted):
    tag = f"Q{i+1:02d}"
    _require(isinstance(grade, dict) and set(grade) == {"question_id", "criteria", "comment"}
             and grade["question_id"] == q["case_id"] and _text(grade["comment"])
             and isinstance(grade["criteria"], list) and len(grade["criteria"]) == len(q["rubric"]),
             f"{tag} : vérifie la question, le commentaire et les critères.")
    for ref, c in zip(q["rubric"], grade["criteria"]):
        label = f"{tag} · {ref['id']}"
        _require(isinstance(c, dict) and set(c) == {"id", "points", "excerpt", "justification"}
                 and c["id"] == ref["id"] and _text(c["excerpt"]) and _text(c["justification"]),
                 f"{label} : critère incomplet ou déplacé.")
        pts = c["points"]
        if pts is not None:
            _require(type(pts) in (float, int) and 0 <= pts <= ref["max_points"] and math.isfinite(pts)
                     and Decimal(str(pts)) * 100 == int(Decimal(str(pts)) * 100),
                     f"{label} : note hors barème ou plus de deux décimales.")
            _require(not pts or answer.strip(), f"{label} : une réponse absente vaut zéro.")
        _require(not c["excerpt"] or c["excerpt"] in answer, f"{label} : extrait absent de la réponse.")
        if complete:
            _require(pts is not None, f"{label} : renseigne la note.")
            if assisted:
                _require(c["justification"].strip(), f"{label} : indique une justification.")
    if complete and assisted:
        _require(grade["comment"].strip(), f"{tag} : ajoute un commentaire pour le stagiaire.")


def _decision(grid, i, rejected):
    r = grid["review"]
    prop, grade = r["proposal"], grid["grades"][i]
    if rejected:
        _require(prop and r["notes"][i].strip(), "Pour écarter la proposition, précise ton motif interne.")
        status = "replaced"
    elif prop:
        status = "accepted" if prop["grades"][i] == grade else "amended"
    else:
        status = "manual"
    return dict(status=status, at=_now(), score=_score(grade), reason=r["notes"][i])


def _check_work(data, grid, *, complete=False):
    r = grid["review"]
    prop = r["proposal"]
    if prop:
        exchange.validate_proposal(grid["request"], prop)
    if complete:
        _require(all(r["decisions"]), "Valide les douze questions avant l’avis final.")
        exchange.validate_opinion(grid["opinion"])
    for i, q in enumerate(data["key"]["questions"]):
        decision = r["decisions"][i]
        _check_grade(q, grid["copy"]["answers"][i]["answer"], grid["grades"][i], i,
                     complete=decision is not None, assisted=bool(prop))
        if decision is not None:
            _require(isinstance(decision, dict), f"Q{i+1} : décision invalide.")
            expected = _decision(grid, i, decision.get("status") == "replaced")
            _require(isinstance(decision.get("at"), str)
                     and type(decision.get("score")) in (float, int)
                     and all(decision.get(k) == expected[k] for k in ("status", "reason", "score")),
                     f"Q{i+1} : décision incohérente. Vérifie la note et le motif.")
    return _amount(_score(grade) for grade in grid["grades"])


def _opinion(value):
    _require(isinstance(value, dict) and set(value) <= set(_FIELDS) and all(_text(v) for v in value.values()),
             "Vérifie les quatre rubriques de l’avis.")
    return {k: value.get(k, "") for k in _FIELDS}


def _restore(data, grid, obj):
    """The imported totals and approval cannot authorize publication."""
    kind = exchange.identify(obj)
    _require(kind in (exchange.CORRECTION, exchange.REVIEW), "Sélectionne ta grille de travail ou de revue.")
    src = exchange.adapt_copy(data["subject"], obj.get("copy"))
    for field in ("attempt_id", "submitted_at", "subject_hash", "answers", "submission_mode", "started_at", "deadline_at"):
        _require(src.get(field) == grid["copy"].get(field),
                 "Cette grille ne correspond pas à la copie ou aux textes préparés.")
    _require(isinstance(obj.get("grades"), list) and len(obj["grades"]) == 12,
             "Vérifie les douze notes de la grille.")
    grid["grades"] = obj["grades"]
    grid["opinion"] = _opinion(obj.get("opinion", {}))
    r = grid["review"]
    if kind == exchange.REVIEW:
        incoming = obj.get("review")
        _require(isinstance(incoming, dict) and isinstance(incoming.get("proposal"), dict)
                 and isinstance(incoming.get("history"), list),
                 "La proposition ou l’historique de revue est absent.")
        grid["request"] = _packet(data, grid["copy"])
        grid["prepared"] = True
        exchange.validate_proposal(grid["request"], incoming["proposal"])
        _require(not r["proposal"] or r["proposal"] == incoming["proposal"],
                 "Une proposition différente est déjà rattachée. Aucune décision remplacée.")
        r.update(proposal=incoming["proposal"], received=r["received"] or _now())
    else:
        _require(r["proposal"] is None, "Une grille manuelle ne remplace pas une revue assistée.")
        incoming = obj.get("manual_review", {"decisions": [None] * 12, "notes": [""] * 12})
    _require(isinstance(incoming, dict) and isinstance(incoming.get("notes"), list)
             and isinstance(incoming.get("decisions"), list) and len(incoming["notes"]) == len(incoming["decisions"]) == 12
             and all(_text(note) for note in incoming["notes"]), "Grille de décisions incomplète.")
    r.update(notes=incoming["notes"], decisions=incoming["decisions"], approval=None)
    score = _check_work(data, grid)
    # Keep only verified fields. Preserve local history; never trust an imported approval.
    for i, decision in enumerate(r["decisions"]):
        if decision:
            r["decisions"][i] = _decision(grid, i, decision["status"] == "replaced")
    if approval := incoming.get("approval"):
        _require(isinstance(approval, dict) and all(r["decisions"]) and approval.get("total") == score
                 and approval.get("opinion") == grid["opinion"], "Approbation du fichier incohérente.")


def _change(data, paper, grid, action, kw):
    r = grid["review"]
    previous = None
    if action == "prepare":
        _require(not r["proposal"] and not any(r["decisions"]),
                 "Une décision ou une proposition existe. Les réponses de référence sont figées.")
        answers = kw["answers"]
        _require(isinstance(answers, list) and len(answers) == 12, "Vérifie les douze textes.")
        changes = {}
        for i, text in enumerate(answers):
            original = paper["answers"].get(str(i+1), "")
            _require(_text(text) and bool(text.strip()) == bool(original.strip()),
                     f"Q{i+1} : l’expurgation ne peut ni ajouter ni supprimer une réponse.")
            if text != original:
                changes[str(i)] = text
        grid.update(prepared=True, changes=changes)
    elif action == "import":
        obj = exchange.loads(kw["text"])
        if exchange.identify(obj) != exchange.PROPOSAL:
            exchange.validate_proposal({}, obj)  # precise message for a request or a saved review
        _require(grid["request"], "Prépare d’abord la demande pour cette copie.")
        exchange.validate_proposal(grid["request"], obj)
        if r["proposal"] == obj:
            return False
        _require(not r["proposal"], "Une autre proposition existe déjà. Tes arbitrages sont conservés.")
        _require(not any(r["decisions"]), "Une correction est déjà engagée. Les décisions restent inchangées.")
        r.update(proposal=obj, received=_now())
    elif action == "resume":
        _restore(data, grid, exchange.loads(kw["text"]))
    elif action in ("decide", "save", "replace", "defer"):
        i = kw["index"]
        _require(type(i) is int and 0 <= i < 12 and _text(kw["note"]), "Numéro ou motif interne incorrect.")
        complete = action in ("decide", "replace")
        _check_grade(data["key"]["questions"][i], grid["copy"]["answers"][i]["answer"], kw["grade"], i,
                     complete=complete, assisted=bool(r["proposal"]))
        previous = r["decisions"][i]
        r["notes"][i] = kw["note"]
        grid["grades"][i] = kw["grade"]
        r["decisions"][i] = _decision(grid, i, action == "replace") if complete else None
    elif action in ("opinion", "approve"):
        grid["opinion"] = _opinion(kw["opinion"])
        if action == "approve":
            total = _check_work(data, grid, complete=True)
            r["approval"] = dict(at=_now(), total=total, opinion=deepcopy(grid["opinion"]))
    elif action == "publish":
        _require(r["approval"], "Valide d’abord la correction et l’avis final.")
        total = _check_work(data, grid, complete=True)
        _require(r["approval"]["total"] == total and r["approval"]["opinion"] == grid["opinion"],
                 "L’avis a changé. Valide de nouveau la correction.")
    else:
        raise ExamError("Action de revue inconnue.")
    if action not in ("approve", "publish"):
        r["approval"] = None
    r["history"].append(dict(at=_now(), action=action, question=kw.get("index", -1)+1 or None, previous=previous))
    return True


def _public(data, grid):
    marks = {"_opinion": grid["opinion"]}
    for i, (q, grade) in enumerate(zip(data["key"]["questions"], grid["grades"]), 1):
        criteria = [dict(label=ref["criterion"], max_points=ref["max_points"], points=c["points"],
                         justification=c["justification"]) for ref, c in zip(q["rubric"], grade["criteria"])]
        marks[str(i)] = dict(score=_score(grade), comment=grade["comment"], criteria=criteria)
    return marks


def write(slug, code, copy_id, version, action, **kw):
    data, paper, grid = _open(slug, code, copy_id)
    _require(type(version) is int and version == grid["version"] and paper["state"] == "submitted", _CONFLICT)
    if not _change(data, paper, grid, action, kw):
        return
    snapshot = {k: grid[k] for k in ("grades", "opinion", "review", "changes", "prepared")}
    publish = action == "publish"
    marks = db.encode(_public(data, grid)) if publish else None
    with db._db(True) as run:
        changed = run(
            """UPDATE written_copies SET version=version+1,marks=COALESCE(?,marks),state=?,
               published_at=CASE WHEN ?=1 THEN CURRENT_TIMESTAMP ELSE published_at END
               WHERE id=? AND exam=? AND state='submitted' AND version=? AND EXISTS
               (SELECT 1 FROM written_exams WHERE slug=? AND staff_hash=?)""",
            (marks, "published" if publish else "submitted", int(publish), copy_id, slug, version, slug, db.digest(code)),
        )
        _require(changed.rowcount == 1, _CONFLICT)
        run("INSERT INTO written_reviews(copy_id,revision,operation,payload) VALUES(?,?,?,?)",
            (copy_id, version+1, action, db.encode(snapshot)))


def export_grid(exam, grid):
    key = exam["correction"]["key"]
    r = grid["review"]
    assisted = bool(r["proposal"])
    approved = grid["final_total"] is not None
    comparison = dict(exam=key["exam_id"], candidate=grid["copy"]["candidate_code"],
                      tentative=grid["copy"]["attempt_id"], simulation=False, opinion=grid["opinion"],
                      domains=[], questions=[])
    for q, a, g in zip(key["questions"], grid["copy"]["answers"], grid["grades"]):
        comparison["questions"].append(dict(
            question_id=q["case_id"], title=q["subdomain"], context=q["case_text"], task=q["prompt"],
            answer=a["answer"], expected=q["model_answer"], references=q["source_excerpt"],
            criteria=[dict(c, **row) for c, row in zip(q["rubric"], g["criteria"])],
            comment=g["comment"], score=_score(g), max_points=q["max_points"]))
    for d in ("Domaine 1", "Domaine 2", "Domaine 3"):
        rows = [g for q, g in zip(key["questions"], grid["grades"]) if q["domain"] == d]
        comparison["domains"].append(dict(domain=d, points=_amount(_score(g) for g in rows),
                                           max_points=sum(q["max_points"] for q in key["questions"] if q["domain"] == d)))
    result = dict(schema=exchange.REVIEW if assisted else exchange.CORRECTION,
                  copy=grid["copy"], grades=grid["grades"], opinion=grid["opinion"],
                  comparison=comparison, opinion_status="approved" if approved else "draft",
                  proposed_total=grid["proposed_total"], working_total=grid["working_total"],
                  final_total=grid["final_total"], max_points=75,
                  total=grid["final_total"] if assisted else grid["working_total"])
    if assisted:
        result.update(status="validated_by_trainer" if approved else "pending_human_review", review=r)
    else:
        result.update(status="marked" if grid["working_total"] is not None else "in_progress", manual_review=r)
    return result
