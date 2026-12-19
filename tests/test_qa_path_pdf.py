"""Livrets de parcours : tests en mémoire, sans base ni données réelles."""
from io import BytesIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils import booklet_model, booklet_pdf

try:
    from pypdf import PdfReader
except ImportError:
    try:
        from PyPDF2 import PdfReader
    except ImportError:
        PdfReader = None


PERIOD = {"starts": "2026-12-14", "ends": "2026-12-18"}


def attempt(day, unit, points, *, state="published", d=0, topic="Principes RGPD"):
    stage = {"initial": 0, "qcm": 2, "written": 3}.get(unit.split(":")[0], 1)
    maximum = (20, 20, 80, 75)[stage]
    published = state == "published"
    return dict(stage=stage, unit=unit, title="CDPO TITRECONFIDENTIEL",
                date=f"2026-12-{day:02d}T12:00:00.000000+00:00", state=state,
                score=points if published else None, max=maximum if published else None,
                details=[dict(d=d, topic=topic, got=points, total=maximum)] if published else [])


class PathPdfTests(unittest.TestCase):
    def test_supplements_only_preserve_long_answers_in_order(self):
        private = [{"title": "Atelier de décision",
                    "questions": [{"title": "Q01 · Étude de cas", "lines": [
                        ("Réponse remise", "AvantRéponse " + "Une longue réponse. " * 1200 + "FinRéponse"),
                        ("Commentaire du formateur", "Reformuler le besoin.")]}]}]
        paths = [[attempt(16, "P20+", 15)]]
        report = booklet_model.path_report(paths=paths, name="ProfilDemo", sections=(),
                                            supplements=private, **PERIOD)
        self.check_pdf(report, required=("AvantRéponse", "FinRéponse", "Reformuler le besoin."),
                       forbidden=("Conseils pour la suite", "Résultats par domaine"))
        with self.assertRaises(ValueError):
            booklet_model.path_report(paths=paths * 3, supplements=private, **PERIOD)

    def test_separate_series_per_attempt_and_distinct_correction_links(self):
        a = dict(attempt(14, "qcm:1", 0), title="Examen blanc QCM série 1 · trois propositions")
        b = dict(attempt(15, "qcm:2", 0), title="Examen blanc QCM série 1 · 4 choix")
        qs = [dict(number=i, domain="Domaine 1", subdomain="Sujet", points=0, question="Quel choix ?",
                   options=["Un", "Deux", "Trois"], correct="A", answer="B", explanation="Commentaire.",
                   reference="Guide.") for i in range(1,81)]
        annexes = [dict(kind="individual", title=r["title"], name="ProfilDemo", questions=qs) for r in [a,b]]
        report = booklet_model.path_report(paths=[[a,b]], name="ProfilDemo", annexes=annexes, **PERIOD)
        self.assertEqual(len(report["units"]), 2)
        self.assertIn("3 propositions", report["units"][0]["title"])
        self.assertIn("4 propositions", report["units"][1]["title"])
        data = booklet_pdf.render_path_pdf(report)
        if PdfReader is not None:
            doc = PdfReader(BytesIO(data))
            grids = [p for p in doc.pages if len(p.get("/Annots", [])) >= 81]
            self.assertEqual(len(grids), 2)
            targets = [p["/Annots"][1].get_object()["/Dest"][0].idnum for p in grids]
            self.assertNotEqual(targets[0], targets[1])

    def check_pdf(self, report, *, required=(), forbidden=()):
        data = booklet_pdf.render_path_pdf(report)
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))
        if PdfReader is not None:
            doc = PdfReader(BytesIO(data))
            text = " ".join(" ".join(page.extract_text() or "" for page in doc.pages).split())
            self.assertIn("qa services", text.casefold())
            for label in required:
                self.assertIn(label, text)
            for label in forbidden:
                self.assertNotIn(label, text + str(doc.metadata))

    def test_one_workshop_zero_is_not_missing_and_no_exam_required(self):
        report = booklet_model.path_report(paths=[[attempt(15, "J2", 0)]],
                                           name="ProfilDemo", **PERIOD)
        self.assertEqual([s["pct"] for s in report["stages"]], [None, 0, None, None])
        self.assertIsNone(report["delta"])
        self.check_pdf(report, required=("ProfilDemo",))

    def test_written_alone_can_be_selected(self):
        report = booklet_model.path_report(paths=[[attempt(17, "written:02", 60)]],
                                           name="ProfilDemo", sections={"synthese"}, **PERIOD)
        self.assertEqual([s["pct"] for s in report["stages"]], [None, None, None, 80])
        self.check_pdf(report)

    def test_first_initial_latest_per_workshop_and_exam_published_only(self):
        path = [attempt(14, "initial", 5), attempt(15, "initial", 20),
                attempt(15, "J1", 0), attempt(16, "J1", 13),
                attempt(16, "P20", 10), attempt(16, "P20+", 7),
                attempt(16, "qcm:1", 40), attempt(16, "written:02", 55),
                attempt(17, "qcm:2", 60), attempt(17, "written:03", 45),
                attempt(18, "qcm:2", None, state="draft"),
                attempt(18, "written:02", None, state="submitted")]
        report = booklet_model.path_report(paths=[path], name="ProfilDemo", **PERIOD)
        self.assertEqual([(s["got"], s["total"]) for s in report["stages"]],
                         [(5, 20), (30, 60), (60, 80), (45, 75)])
        self.assertAlmostEqual(report["delta"], 50)

    def test_group_masks_small_cells_and_free_text(self):
        paths = [[attempt(14, "initial", 10, topic="SUJETCONFIDENTIEL"),
                  attempt(17, "qcm:1", 60)] for _ in range(3)]
        for path in paths[:2]:
            path.append(attempt(18, "written:02", 41, d=1, topic="Fonction du DPO"))
        report = booklet_model.path_report(paths=paths, **PERIOD)
        self.assertEqual(report["stages"][2]["n"], 3)
        self.assertIsNone(report["stages"][3]["pct"])
        self.assertIsNone(report["domains"][1]["stages"][3]["pct"])
        hidden = ("TITRECONFIDENTIEL", "SUJETCONFIDENTIEL")
        for token in hidden:
            self.assertNotIn(token, repr(report))
        self.check_pdf(report, forbidden=hidden)

    def test_change_only_compares_the_same_people(self):
        paths = [[attempt(14, "initial", 10), attempt(18, "qcm:1", 60)] for _ in range(3)]
        paths += [[attempt(14, "initial", 20)], [attempt(18, "qcm:1", 0)]]
        report = booklet_model.path_report(paths=paths, **PERIOD)
        self.assertEqual(report["paired"], 3)
        self.assertAlmostEqual(report["delta"], 25)
        # Trois résultats à chaque étape, mais seulement deux personnes communes.
        smaller = booklet_model.path_report(paths=paths[1:], **PERIOD)
        self.assertEqual([smaller["stages"][i]["n"] for i in (0, 2)], [3, 3])
        self.assertIsNone(smaller["delta"])


if __name__ == "__main__":
    unittest.main()
