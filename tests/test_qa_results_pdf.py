"""Private selection in Results. No network, accounts or credentials needed."""
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils import booklets_ui, results_pdf, written_history
from utils.results_hub import identity

try:
    from pypdf import PdfReader
except ImportError:
    try:
        from PyPDF2 import PdfReader
    except ImportError:
        PdfReader = None


A = dict(learner_name="Stagiaire A", learner_email="NOT_PRINTED", group_name="Equipe", id=4,
         quiz_title="QCM", score=3, max_score=5, state="published", kind="quiz",
         finished_at="2026-03-15T08:30:00Z")
B = dict(A, quiz_title="Examen écrit", kind="written", slug="x", score=6.5, max_score=10,
         published_at="2026-04-04T15:00:00Z")
ANS = {
    identity(A): [dict(domain="Sujet A", subdomain="Notion A", score=3, max_points=5, is_correct=False,
                       user_answer_json="NOT_PRINTED", explanation="NOT_PRINTED")],
    identity(B): [dict(domain="Sujet B", subdomain="Notion B", score=6.5, max_points=10, is_correct=False,
                       question_text="NOT_PRINTED", comment="NOT_PRINTED")],
    "another": [dict(domain="NOT_PRINTED", score=20, max_points=20, is_correct=True)],
}


class TestResultsPdf(unittest.TestCase):
    def test_exact_attempts_selected(self):
        report = results_pdf._report([B, A, B], ANS)
        self.assertEqual([x["title"] for x in report["history"]], ["QCM", "Examen écrit"])
        self.assertEqual(report["score"], {"got": 9.5, "total": 15, "pct": 63.3})
        self.assertEqual([row["topic"] for row in report["topics"]], ["Notion A", "Notion B"])
        self.assertEqual(report["missing"], 0)
        data = results_pdf.render_pdf([A, B], ANS)
        self.assertTrue(data.startswith(b"%PDF-"))
        if PdfReader:
            doc = PdfReader(BytesIO(data))
            text = doc.pages[0].extract_text() or ""
            self.assertNotIn("NOT_PRINTED", text + str(doc.metadata))
            for expected in ("15/03/2026", "04/04/2026", "9,5 / 15", "63,3 %", "+5 pts",
                             "Notion A", "Notion B", "6,5 / 10"):
                self.assertIn(expected, text)

    def test_duplicate_label_is_still_a_retake(self):
        again = dict(A, id=22, score=0)
        report = results_pdf._report([A, again], ANS)
        self.assertEqual(report["score"]["pct"], 30)
        self.assertEqual(len(report["history"]), 2)
        self.assertEqual(report["missing"], 1)

    def test_single_zero_and_inconsistent_breakdown(self):
        report = results_pdf._report([dict(A, score=0)], ANS)
        self.assertEqual(report["score"]["pct"], 0)
        self.assertEqual(report["topics"], [])
        self.assertEqual(report["missing"], 1)

    def test_unpublished_and_mixed_people_never_export(self):
        for invalid in [dict(B, state="submitted"), dict(B, learner_email="other"),
                        dict(B, group_name="other"), dict(B, score=None), dict(B, score=11)]:
            with self.assertRaises(ValueError):
                results_pdf.render_pdf([A, invalid], ANS)

    def test_relocked_paper_and_no_request(self):
        with patch.object(booklets_ui, "_guard"), patch.object(results_pdf, "st") as ui, \
                patch.object(written_history, "trainer_attempts", return_value=[]) as grants:
            ui.button.return_value = False
            results_pdf.render_download([B], ANS, key="q")
            grants.assert_not_called()
            ui.button.return_value = True
            results_pdf.render_download([B], ANS, key="q")
            grants.assert_called_once()
            ui.download_button.assert_not_called()
            grants.return_value = [B]
            results_pdf.render_download([B], ANS, key="q")
            ui.download_button.assert_called_once()


if __name__ == "__main__":
    unittest.main()
