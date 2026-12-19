from copy import deepcopy
import pytest
from utils.booklet_model import make_report


def fixture():
    copies, rows, papers = [], [], []
    for i, achieved in enumerate([20, 40, 60]):
        login = f"user-{i}@example.invalid"
        questions = [
            dict(number=n, question=f"Question protégée {n}", options=["Test A", "Test B", "Test C"],
                 answer="B" if n <= achieved else "A", correct="B", domain="Domaine 1",
                 subdomain="Thème privé", explanation="Réservé au livret", reference="Test", points=int(n<=achieved))
            for n in range(1,81)]
        q = dict(login=login, attempt_id=i, quiz_id=3, score=achieved, max_score=80,
                 quiz_title="CDPO Examen blanc QCM Série 2 (V5) · Nom privé",
                 finished_at="2026-03-10T12:00:00+00:00")
        copies.append(dict(q, questions=questions))
        row = dict(q, possible=80, points=achieved, domain="Domaine 1", subdomain="Thème privé")
        rows.extend([row, dict(row, attempt_id=100+i, finished_at="2026-03-11T12:00:00Z",
                               score=80, points=80)])
        if i < 2:
            papers.append(dict(row, state="published", published_at="2026-03-13T04:30:00Z",
                               score=37.5, max_score=75, points=37.5, possible=75))
        rows.extend([
            dict(row, attempt_id=200+i, quiz_title="CDPO · Pré-assessment", score=0, max_score=20,
                 possible=20, points=0, finished_at="2026-03-06T09:30:00Z"),
            dict(row, attempt_id=300+i, quiz_title="CDPO · Pré-assessment", score=20, max_score=20,
                 possible=20, points=20, finished_at="2026-03-06T10:30:00Z"),
            dict(row, attempt_id=400+i, quiz_title="CDPO · Domaine 4", score=2, max_score=5, possible=5, points=2),
            dict(row, attempt_id=500+i, quiz_title="CDPO · Jour 1", score=0, max_score=10, possible=10, points=0),
            dict(row, attempt_id=600+i, quiz_title="CDPO · Jour 1", score=3, max_score=10, possible=10,
                 points=3, finished_at="2026-03-11T02:00:00Z"),
        ])
    return dict(copies=copies, quizzes=rows, papers=papers, starts="2026-03-06", ends="2026-03-13")


def test_collective_anonymous_weighted_as_selected_not_latest():
    args = fixture()
    original = deepcopy(args)
    out = make_report(**args)
    assert original == args
    first, workshops, qcm, written = out["stages"]
    assert qcm["pct"] == out["delta"] == 50 and first["pct"] == 0
    assert workshops["got"] == 15 and workshops["total"] == 45 and workshops["n"] == 3
    assert written == dict(got=0,total=0,n=0,pct=None)
    assert out["domains"][1]["delta"] is None and out["paired"] == 3
    assert out["topics"][0]["numbers"] == list(range(1,81))
    assert out["questions"][25]["score"]["got"] == 2
    for secret in ("user-", "privé", "protégée", "answer", "Test B", "Réservé", "login"):
        assert secret not in str(out)
    assert out["title"] == "Examen blanc QCM · Série 2 · V5"


def test_personal_preserves_selected_and_keeps_unpublished_out():
    args = fixture()
    args["copies"] = args["copies"][:1]
    result = make_report(**args,name="A")
    assert result["count"] == 1 and result["name"] == "A"
    assert result["stages"][2]["got"] == 20
    assert result["stages"][3]["got"] == 37.5
    assert result["questions"][0]["answer"] == "B"
    assert result["questions"][-1]["answer"] == "A"
    args["papers"][0]["published_at"] = None
    assert make_report(**args,name="A")["stages"][3]["pct"] is None


@pytest.mark.parametrize("kind", ["small", "duplicate", "changed", "different", "mixed", "tampered"])
def test_reject_unsafe_selection(kind):
    args = fixture()
    c = args["copies"]
    if kind == "small":
        del c[0]
    elif kind == "duplicate":
        c[1] = c[0]
    elif kind == "changed":
        c[1]["finished_at"] = "2026-03-11"
    elif kind == "different":
        c[1]["quiz_id"] = 555
    elif kind == "mixed":
        args["name"] = "A"
    else:
        c[0]["questions"][0]["points"] = 0
    with pytest.raises(ValueError):
        make_report(**args)


def test_no_shared_question_number_when_archive_has_changed():
    args = fixture()
    args["copies"][0]["questions"][1]["question"] += " V2"
    for _ in range(2):
        out = make_report(**args)
        assert not out["questions"] and not out["topics"][0]["numbers"]
        assert out["stages"][2]["total"] == 240
        args["copies"][2].pop("questions", None)
    args["copies"] = args["copies"][-1:]
    with pytest.raises(ValueError):
        make_report(**args, name="C")
