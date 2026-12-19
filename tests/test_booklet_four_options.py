"""Synthetic CDPO archive regressions, without credentials or current bank content."""
from io import BytesIO

import pytest
from PyPDF2 import PdfReader

from utils import booklet_model, booklet_pdf, booklet_source, progress_model


def _row(number=1, key="D", answer="D"):
    options = ["Premier choix", "Autre choix", "Option intermédiaire", f"Option finale {number}."]
    q = dict(type="single_choice", question=f"Cas fictif {number}.\n\nQuel choix retenir ?",
             options=options, correct_answer=key, domain="Domaine 1", subdomain="Principes RGPD",
             reference=f"Repère enregistré {number}.", explanation=f"Règle générale {number}.",
             remediation=f"Vérification complémentaire {number}.", qcm80_feedback_v=1,
             feedbacks={c: f"Justification {c} du cas {number}." for c in "ABCD"})
    return dict(question_snapshot_json=q, question_type=q["type"], question_text=q["question"],
                correct_answer_json=key, user_answer_json=answer, points=int(key == answer),
                is_correct=key == answer, explanation=q["explanation"], domain=q["domain"],
                subdomain=q["subdomain"], correct_feedback=q["feedbacks"][key],
                selected_feedback=q["feedbacks"].get(answer, "Sans réponse."))


def test_stored_fourth_choice_and_abstention_are_distinct():
    actual = booklet_source._question(_row(), 1)
    assert actual["correct"] == actual["answer"] == booklet_pdf._answer(actual) == "D"
    assert actual["options"][-1] == "Option finale 1."
    wrong = booklet_source._question(_row(key="A"), 1)
    assert wrong["points"] == 0 and booklet_pdf._answer(wrong) == "D"
    assert booklet_pdf._answer(booklet_source._question(_row(answer=None), 1)) == "—"
    old = _row()
    old["question_snapshot_json"].pop("qcm80_feedback_v")
    old["question_snapshot_json"]["options"][1] = "Je ne sais pas encore."
    remapped = booklet_source._question(old, 1)
    assert len(remapped["options"]) == 3
    assert remapped["answer"] == remapped["correct"] == "C"
    old.update(user_answer_json="B", is_correct=False, points=0, selected_feedback="Abstention.")
    assert booklet_pdf._answer(booklet_source._question(old, 1)) == "NSP"


def test_reject_inconsistent_keys_and_fifth_choice():
    row = _row()
    row["correct_answer_json"] = "B"
    with pytest.raises(ValueError):
        booklet_source._question(row, 1)
    row = _row()
    row["question_snapshot_json"]["options"].append("Autre")
    with pytest.raises(ValueError):
        booklet_source._question(row, 1)


def _attempts():
    for i, series in enumerate(["1 (V3)", "2 (V4)", "1 (V5)", "2 (V5)", "2", "3", "4"], 1):
        yield dict(login="a", attempt_id=i, quiz_id=i + 10, finished_at=f"2026-12-0{i}T12:15:00Z",
                   quiz_title=f"CDPO · Examen blanc QCM · Série {series} · 80 questions",
                   score=73+i, max_score=80, points=73+i, possible=80, domain="Domaine 1",
                   subdomain="Principes RGPD")


def test_seven_independent_attempts_and_private_pdf():
    rows = list(_attempts())
    payload = progress_model.build_payload("Démo", [{"login": "a"}], rows, [], trainer=True)
    records = payload["people"][0]["attempts"]
    assert len(records) == len({r["unit"] for r in records}) == 7
    assert all(r["stage"] == 2 for r in records)
    copy = dict(rows[-2], questions=[
        booklet_source._question(_row(i, key="B" if i == 1 else "D"), i)
        for i in range(1, 81)
    ])
    report = booklet_model.make_report(copies=[copy], quizzes=rows, papers=[],
                                       starts="2026-12-01", ends="2026-12-07", name="Exemple")
    assert report["stages"][2]["got"] == 79
    assert report["title"] == "Examen blanc QCM · Série 3"
    pdf = PdfReader(BytesIO(booklet_pdf.render_pdf(report)))
    content = "\n".join(p.extract_text() for p in pdf.pages)
    assert content.count("Option finale ") == 80
    assert content.count("Justification D du cas 80.") == 1
    assert content.count("Règle générale 80.") == 1
    assert content.count("Repère enregistré 80.") == 1
    assert "Votre réponse : D" in content and "Bonne réponse : D" in content


def test_collective_does_not_mix_series_with_same_title():
    row = next(_attempts())
    copies = [dict(row, login=login, quiz_id=i) for i, login in enumerate("abc", 1)]
    with pytest.raises(ValueError, match="une seule série"):
        booklet_model.make_report(copies=copies, quizzes=copies, papers=[],
                                  starts="2026-12-01", ends="2026-12-07")
