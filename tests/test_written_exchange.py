"""Public synthetic examples and opt-in checks on a private, external delivery."""
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from utils import written_exchange as api
from utils.written_exam import ExamError


@pytest.fixture
def exam():
    questions = []
    for n in range(1, 13):
        questions.append(dict(case_id=f"q{n}", case_text="Situation", question="Consigne",
                              max_points=10 if n in (1, 6, 8) else 5, subdomain="Titre", domain="Thème"))
    subject = dict(exam_id="EX", version="1", subject_hash="a" * 64, quiz_title="Exemple",
                   max_points=75, questions=questions)
    key = deepcopy(subject)
    for q in key["questions"]:
        q.update(prompt=q["question"], model_answer="Attendu", reasoning="Motif", caution="",
                 source_excerpt="", rubric=[
                     dict(id=q["case_id"] + "a", criterion="Premier", max_points=1.0),
                     dict(id=q["case_id"] + "b", criterion="Second", max_points=q["max_points"] - 1),
                 ])
    paper = dict(id="attempt-123", login="private-login", scratch={"1": "private-scratch"},
                 started_at=1704067200, deadline=1704078000, submitted_at="2024-01-01T00:02:30Z",
                 submission_mode="manual", answers={str(n): f"Exemple cité {n}" for n in range(1, 13)})
    return subject, key, paper


@pytest.fixture
def exchange(exam):
    subject, key, paper = exam
    request = api.make_request(subject, key, api.make_copy(subject, paper), consigne="Consigne coach")
    proposal = deepcopy(request["modele_retour"])
    for grade in proposal["grades"]:
        grade["comment"] = "Détailler"
        for row in grade["criteria"]:
            row.update(points=0.29, excerpt="Exemple cité", justification="Justification")
    proposal["opinion"] = dict.fromkeys(proposal["opinion"], "Avis")
    return request, proposal


def test_make_copy_request_whitelist_and_reference(exam, exchange):
    subject, key, paper = exam
    request, proposal = exchange
    copy = api.make_copy(subject, paper)
    assert copy["elapsed_seconds"] == 150
    assert copy["submitted_at"] == paper["submitted_at"]
    encoded = json.dumps(request)
    assert not any(field in encoded for field in ("private-", "attempt-123", "submitted_at",
                                                  "session_code", "scratch", "candidate_code"))
    assert api.validate_proposal(request, proposal) == 6.96
    assert api.validate_grade(request, 0, proposal["grades"][0]) == 0.58
    assert api.reference(json.loads(json.dumps(key, sort_keys=True)), copy) == proposal["reference"]
    assert request["modele_retour"]["grades"][0]["criteria"][0]["points"] is None
    redacted = deepcopy(copy)
    redacted["answers"][0]["answer"] = "Exemple expurgé"
    changed = api.make_request(subject, key, redacted, consigne="Consigne coach")
    with pytest.raises(ExamError, match="référence"):
        api.validate_proposal(changed, proposal)
    proposal["reference"] = changed["modele_retour"]["reference"]
    with pytest.raises(ExamError, match="Q01.*extrait"):
        api.validate_proposal(changed, proposal)


def test_timing_blank_and_replay(exam, exchange):
    subject, key, paper = exam
    paper["answers"]["1"] = " \n  "
    with pytest.raises(ExamError, match="vide"):
        api.make_copy(subject, paper)
    paper["submission_mode"] = "timeout"
    with pytest.raises(ExamError, match="Horaires"):
        api.make_copy(subject, paper)
    paper["submitted_at"] = datetime.fromtimestamp(paper["deadline"], timezone.utc)
    copy = api.make_copy(subject, paper)
    assert copy["answers"][0]["word_count"] == 0
    assert copy["elapsed_seconds"] == 10800
    request = api.make_request(subject, key, copy, consigne="Consigne coach")
    proposal = exchange[1]
    proposal["reference"] = request["modele_retour"]["reference"]
    with pytest.raises(ExamError, match="vide"):
        api.validate_proposal(request, proposal)
    for criterion in proposal["grades"][0]["criteria"]:
        criterion.update(points=0, excerpt="")
    assert api.validate_proposal(request, proposal) == 6.38
    copy["answers"][0]["status"] = "answered"
    with pytest.raises(ExamError, match="Q01"):
        api.adapt_copy(subject, copy)


@pytest.mark.parametrize("value", [None, "0.29", True, -0.01, 1.01, 0.291, float("nan"), float("inf")])
def test_bad_points(exchange, value):
    request, proposal = exchange
    proposal["grades"][4]["criteria"][0]["points"] = value
    with pytest.raises(ExamError, match="Q05.*critère.*note"):
        api.validate_proposal(request, proposal)


@pytest.mark.parametrize("field,value", [
    ("excerpt", ""), ("excerpt", "Exemple …"), ("justification", "   "),
    ("id", "q1b"), ("score", 0), ("extra", True),
])
def test_criterion_exact_contract(exchange, field, value):
    request, proposal = exchange
    proposal["grades"][0]["criteria"][0][field] = value
    with pytest.raises(ExamError, match="Q01"):
        api.validate_proposal(request, proposal)


def test_wrong_documents_and_order(exchange):
    request, proposal = exchange
    with pytest.raises(ExamError, match="demande destinée au Coach"):
        api.validate_proposal(request, request)
    for kind in (api.CORRECTION, api.REVIEW):
        with pytest.raises(ExamError, match="Reprendre une correction"):
            api.validate_proposal(request, {"schema": kind})
    for update in (dict(total=6.96), dict(exam_id="other"), dict(subject_hash="c" * 64),
                   dict(reference="f" * 64), dict(opinion={"summary": "Résumé"}),
                   dict(grades=proposal["grades"][1:]), dict(grades=proposal["grades"][::-1])):
        with pytest.raises(ExamError):
            api.validate_proposal(request, {**proposal, **update})
    assert api.validate_proposal(request, api.loads(json.dumps(proposal))) == 6.96


@pytest.mark.parametrize("bad", [
    b"\xff", "[1]", '{"id": 0,"id": 1}', '{"x":NaN}', '{"x":1e9999}', '{"x":0.299999999999999999}',
    '{"x":', r'{"x":"\u0000"}', r'{"x":"\ud800"}', '{"x":' + "[" * 100 + "]" * 100 + "}",
])
def test_reject_bad_json(bad):
    with pytest.raises(ExamError):
        api.loads(bad)


def test_utf8_file_and_paste(exchange):
    request, proposal = exchange
    raw = json.dumps(proposal, ensure_ascii=False)
    assert api.loads(raw.encode("utf-8-sig")) == proposal
    assert api.loads("```json\n" + raw + "\n```") == proposal
    assert api.identify(proposal) == api.PROPOSAL
    assert api.identify(request) == api.REQUEST


def test_native_terminal_blanks_are_legacy_only(exam):
    subject, _, _ = exam
    legacy = dict(examen="Exemple", copie="test", remise="2024-01-01 10:00:00", questions=[
        dict(title="Titre", context="Situation", task="Consigne", domain="Thème",
             number=n, points=q["max_points"], reponse="Exemple" if n == 1 else "")
        for n, q in enumerate(subject["questions"], 1)
    ])
    assert api.identify(legacy) == api.NATIVE
    copy = api.adapt_copy(subject, legacy)
    assert sum(a["status"] == "blank" for a in copy["answers"]) == 11
    legacy["questions"][3]["context"] = "Autre situation"
    with pytest.raises(ExamError, match="Q04"):
        api.adapt_copy(subject, legacy)


@pytest.mark.skipif(not os.getenv("CDPO_DOSSIER"), reason="Dossier privé non monté")
@pytest.mark.parametrize("number", ["02", "03"])
def test_private_delivery(number):
    """No copies, reference answers or raw schema diagnostics in test output."""
    folder = Path(os.environ["CDPO_DOSSIER"])

    def read(pattern):
        return api.loads(next(folder.glob(pattern)).read_bytes())

    def schema(name, data):
        path = folder / "03_Echanges" / f"{name}_{number}.schema.json"
        validator = Draft202012Validator(json.loads(path.read_bytes(), parse_float=Decimal))
        return validator.is_valid(json.loads(json.dumps(data), parse_float=Decimal))

    try:
        subject = read(f"01_Candidat/Sujet_{number}.json")
        key = read(f"02_Formateur/Bareme_et_corrige_{number}.json")
        instructions = (folder / "03_Echanges/Consigne_DPO_Training_Coach.txt").read_text(encoding="utf-8")
        sample = f"04_Tests/Sujet_{number}/"
        copy = api.adapt_copy(subject, read(sample + "COPIE*.json"))
        expected = read(sample + "DEMANDE*.json")
        proposal = read(sample + ("REVUE*.json" if number == "02" else "PROPOSITION*.json"))
        generated = api.make_request(subject, key, copy, consigne=instructions)
        legacy = api.adapt_copy(subject, read(f"04_Tests/Compatibilite/EXPORT*_{number}.json"))
        success = (generated == expected and schema("Demande", generated) and schema("Proposition", proposal)
                   and api.validate_proposal(generated, proposal) == (57 if number == "02" else 0)
                   and sum(row["status"] == "blank" for row in legacy["answers"]) == 11)
        if number == "02":
            other = read("04_Tests/Compatibilite/PROPOSITION*.json")
            manual = read("04_Tests/Compatibilite/GRILLE*.json")
            success &= (api.identify(manual) == api.CORRECTION and schema("Proposition", other)
                        and api.validate_proposal(generated, other) == 57.5
                        and api.validate_grades(generated, manual["grades"]) == 57.5
                        and proposal["reference"] == other["reference"])
        with pytest.raises(ExamError):
            api.adapt_copy(subject, read(f"03_Echanges/Modele_copie_{number}.json"))
    except Exception as exc:
        pytest.fail(f"Échec du contrôle privé {number} ({type(exc).__name__})", pytrace=False)
    assert success
