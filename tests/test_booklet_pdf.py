"""Synthetic reports only. No database or external exam material required."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

from PyPDF2 import PdfReader
import pytest

from utils.booklet_pdf import render_pdf


def _sample(collective=False):
    size = 5 if collective else 1

    def score(p, m):
        return dict(n=size, got=p * size, total=m * size, pct=p / m * 100)

    empty = dict(n=0, got=0, total=0, pct=None)
    labels = ["Notions et conformité", "Rôles et responsabilités", "Mesures techniques et organisationnelles"]
    domains = [dict(name=name, stages=[score(2, 4), score(3, 5), score(14, 20), empty],
                    paired=size, delta=20) for name in labels]
    questions, topics = [], []
    for i in range(80):
        subject = i % 29
        d = 1 + subject // 10
        q = dict(number=i + 1, domain=f"Domaine {d}", subdomain=f"Thème de révision {subject + 1}")
        if collective:
            q["score"] = score(.8 if i % 3 else 1, 1)
        else:
            answer = ("A", "B", "C", "Sans réponse", "Je ne sais pas encore")[i % 5]
            q.update(answer=answer, correct="A", points=int(answer == "A"),
                     question=f"Cas fictif {i+1}. Quel document décrit une méthode de travail ?",
                     options=["Une procédure détaillée.", "Une liste de contacts.", "Un inventaire de matériel."],
                     context="Une équipe révise sa documentation interne.",
                     explanation="La procédure explique les étapes à respecter. Les autres pièces ont un objectif différent.",
                     reference="Guide pratique de démonstration, fiche 4." if i else "")
        questions.append(q)
    for subject in sorted(range(29)):
        numbers = list(range(subject + 1, 81, 29))
        topics.append(dict(domain=1 + subject // 10, name=questions[subject]["subdomain"],
                           score=score(len(numbers) - subject % 2, len(numbers)), numbers=numbers))
    return dict(kind="group" if collective else "individual", title="QCM de démonstration · Série 1",
                name="Marqueur privé", period="Du 01/01/2026 au 05/01/2026", count=size,
                stages=[score(10, 20), score(20, 40), score(16, 80), empty], delta=-30, paired=size,
                domains=domains, topics=topics, questions=questions)


def test_navigation_full_text_and_long_inputs():
    report = _sample()
    q = report["questions"][1]
    q.update(context="Mise en situation <a> & spécifications. " * 33, question="Quel choix ? " * 80,
             domain="Domaine 2 · Lettre " * 20,
             options=["A" * 550, "Conseil " * 24, "Remarque " * 35],
             explanation="Explication sur plusieurs lignes.\n" * 35 + "Fin de démonstration.",
             reference="Sources de formation. " * 12)
    doc = PdfReader(BytesIO(render_pdf(report)))
    texts = [page.extract_text() for page in doc.pages]
    assert len(texts) >= 45
    assert "Marqueur privé" in texts[0] and "Fin de démonstration." in "\n".join(texts)
    assert "Cas fictif 80." in texts[-1]
    assert "Non renseignée dans la copie." in texts[5]
    assert len(doc.pages[4]["/Annots"]) >= 80
    for annot in doc.pages[4]["/Annots"]:
        target = annot.get_object()
        assert target["/Subtype"] == "/Link" and "/Dest" in target and "/A" not in target
    assert not doc.is_encrypted
    assert "Marqueur privé" not in str(doc.metadata)


def test_collective_anonymous_without_false_zeroes():
    report = _sample(True)
    report["questions"][0]["answer"] = "Donnée privée"
    doc = PdfReader(BytesIO(render_pdf(report)))
    text = "\n".join(p.extract_text() for p in doc.pages)
    assert len(doc.pages) == 5
    assert "Marqueur privé" not in text and "Donnée privée" not in text
    assert "Non diffusé" in text and "80 questions" in text
    report["questions"] = []
    doc = PdfReader(BytesIO(render_pdf(report)))
    assert len(doc.pages) == 4
    report["stages"][2]["n"] = 2
    with pytest.raises(ValueError, match="Effectif"):
        render_pdf(report)


def test_parallel_reports_are_isolated():
    def first_page(marker):
        report = _sample(False)
        report["name"] = marker
        return PdfReader(BytesIO(render_pdf(report))).pages[0].extract_text()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(first_page, ("Alpha Un", "Bêta Deux"))
    assert "Alpha Un" in a and "Bêta Deux" not in a
    assert "Bêta Deux" in b and "Alpha Un" not in b


def test_reject_incomplete():
    report = _sample()
    report["questions"].pop()
    with pytest.raises(ValueError, match="80"):
        render_pdf(report)
