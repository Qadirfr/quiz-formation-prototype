"""V24.9 — scénario local du formateur. Tests indépendants des vrais sujets."""
from copy import deepcopy
from pathlib import Path
import json
import os
import secrets
import sys
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils import written_exam as exam, written_review as review, written_exchange as exchange
from utils.written_review_ui import _series


SLUG = "cdpo-red-02-recette"
ANSWERS = {str(n): f"Exemple fictif, réponse {n}." for n in range(1, 13)}
GUIDE = "Guide fictif : utiliser le modèle de retour."
OPINION = dict(summary="Bilan", strengths="Acquis", gaps="À revoir", plan="Revoir le cas")


def _create_exam(code):
    """Deliberately omit subject_number to reproduce the V24.8 demo issue."""
    public, questions, private = [], [], []
    for n in range(1, 13):
        points = 10 if n in (1, 6, 8) else 5
        domain = "Domaine " + ("1" if n <= 5 else "2" if n <= 7 else "3")
        prompt = f"Que choisis-tu pour le cas {n} ?"
        title = f"Thème {n}"
        q = dict(domain=domain, case_id=f"Q{n:02}", subdomain=title,
                 case_text="Test", question=prompt, max_points=points)
        public.append(dict(number=n, domain=domain, title=title, task=prompt, context="Test", points=points))
        questions.append(q)
        private.append(dict(q, prompt=prompt, model_answer="Modèle fictif", reasoning="Test",
                            caution="Test", source_excerpt="Test", rubric=[
                                dict(id=f"C{n}", criterion="Argument", max_points=points)]))
    data = dict(questions=questions, max_points=75, version="1", subject_hash="a"*64,
                quiz_title="Examen fictif", exam_id="E02")
    correction = dict(subject=data, key=dict(data, questions=private), consigne=GUIDE)
    with exam._db(True) as run:
        run("INSERT INTO written_exams(slug,title,minutes,questions,correction,staff_hash) VALUES(?,?,?,?,?,?)",
            (SLUG, "Examen fictif", 180, exam.encode(public), exam.encode(correction), exam.digest(code)))
        run("""INSERT INTO written_copies(id,exam,login,token_hash,limits,state,answers,scratch,submitted_at)
               VALUES(?,?,?,?,?,'submitted',?,?,?)""",
            ("papier", SLUG, "exemple", exam.digest(secrets.token_hex()), exam.encode([0]*12),
             exam.encode(ANSWERS), exam.encode({"1": "BROUILLON_PRIVE"}), "2024-01-01T01:00:00+00:00"))
        run("""INSERT INTO written_timing(copy_id,started_at,deadline,submission_mode)
               VALUES('papier',1704067200,1704078000,'manual')""")


class WrittenTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, APP_DATABASE_MODE="sqlite", CDPO_WRITTEN_ENABLED="02",
                                     SQLITE_DB_PATH=str(Path(root) / "demo.sqlite3")))
        code = secrets.token_urlsafe(12)
        _create_exam(code)
        self.args = SLUG, code, "papier"

    def screen(self):
        app = AppTest.from_string("from utils.written_ui import trainer\ntrainer()", default_timeout=10)
        app.session_state["written_staff_" + SLUG] = self.args[1]
        app.run()
        self.assertFalse(app.exception)
        return app

    def click(self, app, label):
        next(x for x in app.button if x.label == label).click().run()
        self.assertFalse(app.exception)

    def test_filename_hint_does_not_change_exam(self):
        item = exam.staff_exam(*self.args[:2])
        self.assertEqual(_series(item), "02")
        self.assertNotIn("subject_number", item["correction"]["key"])
        item["correction"]["key"]["subject_number"] = 3
        self.assertEqual(_series(item), "03")
        item["correction"]["key"]["subject_number"] = "../../fake"
        self.assertEqual(_series(item), "02")

    def test_prepare_and_import_in_ui(self):
        app = self.screen()
        self.assertTrue(set(ANSWERS.values()) <= {x.value for x in app.text})
        self.click(app, "Grille et historique")
        self.assertIn("Exporter la grille JSON", [x.label for x in app.get("download_button")])
        self.click(app, "Échanges avec le Coach")
        self.assertTrue(set(ANSWERS.values()) <= {x.value for x in app.text_area})
        next(x for x in app.checkbox if x.label.startswith("J’ai relu")).check().run()
        self.click(app, "Préparer la demande")
        self.assertIn(GUIDE, [x.value for x in app.code])
        self.assertTrue({"Télécharger la demande JSON", "Télécharger la consigne"}
                        <= {x.label for x in app.get("download_button")})
        packet = review.read(*self.args)["request"]
        self.assertEqual(packet["schema"], exchange.REQUEST)
        self.assertEqual([q["answer"] for q in packet["questions"]], list(ANSWERS.values()))
        self.assertNotIn("BROUILLON_PRIVE", json.dumps(packet))
        proposal = deepcopy(packet["modele_retour"])
        proposal["opinion"] = OPINION
        for grade, answer in zip(proposal["grades"], ANSWERS.values()):
            grade["criteria"][0].update(points=1, excerpt=answer, justification="Test")
            grade["comment"] = "Retour"
        next(x for x in app.text_area if x.label == "Coller le JSON").set_value(json.dumps(proposal)).run()
        self.click(app, "Importer la proposition de mon agent")
        grid = review.read(*self.args)
        self.assertEqual(grid["proposed_total"], 12)
        self.assertIsNone(grid["final_total"])
        self.click(app, "Valider la proposition en l’état")
        self.assertEqual(review.read(*self.args)["review"]["decisions"][0]["status"], "accepted")
        # A second identical upload is a no-op; a different correction cannot overwrite a decision.
        original = review.read(*self.args)
        review.write(*self.args, original["version"], "import", text=json.dumps(proposal))
        proposal["grades"][0]["criteria"][0]["points"] = 0
        with self.assertRaises(exam.ExamError):
            review.write(*self.args, original["version"], "import", text=json.dumps(proposal))
        self.assertEqual(review.read(*self.args), original)
        for _ in range(11):
            self.click(app, "Valider la proposition en l’état")
        self.click(app, "Reprendre l’avis proposé")
        self.click(app, "Valider la correction finale")
        self.assertEqual(exam.staff_copy(*self.args)["state"], "submitted")
        next(x for x in app.checkbox if x.label.startswith("J’ai vérifié le destinataire")).check().run()
        self.click(app, "Publier la correction")
        published = exam.staff_copy(*self.args)
        self.assertEqual(published["state"], "published")
        self.assertEqual(published["opinion"], OPINION)
        self.assertEqual(sum(m["score"] for m in published["marks"].values()), 12)

    def test_refuse_archive_and_request_as_proposals(self):
        edited = list(ANSWERS.values())
        edited[0] = "Copie expurgée."
        review.write(*self.args, 0, "prepare", answers=edited)
        grid = review.read(*self.args)
        self.assertEqual(grid["request"]["questions"][0]["answer"], edited[0])
        self.assertEqual(exam.staff_copy(*self.args)["answers"], ANSWERS)
        for invalid in (grid["copy"], grid["request"], review.export_grid(exam.staff_exam(*self.args[:2]), grid)):
            with self.assertRaises(exam.ExamError):
                review.write(*self.args, 1, "import", text=json.dumps(invalid))
            self.assertEqual(review.read(*self.args), grid)

    def test_private_before_unlock(self):
        app = AppTest.from_string("from utils.written_ui import trainer\ntrainer()", default_timeout=10).run()
        self.assertFalse(app.exception)
        self.assertFalse(set(ANSWERS.values()) & {x.value for x in app.text})
        self.assertFalse(app.get("download_button"))
        with self.assertRaises(exam.ExamError):
            review.read(SLUG, "", "papier")

    def test_published_answers_and_history_are_read_only(self):
        grades = review.read(*self.args)["grades"]
        for i, grade in enumerate(grades):
            grade["criteria"][0]["points"] = 0
            review.write(*self.args, i, "decide", index=i, grade=grade, note="")
        review.write(*self.args, 12, "approve", opinion=OPINION)
        review.write(*self.args, 13, "publish")
        app = self.screen()
        self.assertTrue(set(ANSWERS.values()) <= {x.value for x in app.text})
        self.assertIn("Exporter la grille interne", [x.label for x in app.get("download_button")])
        self.assertFalse({"Échanges avec le Coach", "Valider mes notes", "Reprendre une correction"}
                         & {x.label for x in app.button})
        with self.assertRaises(exam.ExamError):
            review.write(*self.args, 14, "prepare", answers=list(ANSWERS.values()))
        self.assertEqual(exam.staff_copy(*self.args)["answers"], ANSWERS)
        # A published result belongs to both views. The private history and archive do not.
        public = exam.staff_copy(*self.args)
        public.update(title="Sujet", questions=exam.staff_exam(*self.args[:2])["questions"])
        app = AppTest.from_string(
            "from utils.written_ui import _timed_exam\nimport streamlit as st\n"
            "_timed_exam(None, None, st.session_state['paper'])", default_timeout=10)
        app.session_state["paper"] = public
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.get("download_button"))
        self.assertFalse(any("historique du formateur" in x.label for x in app.expander))


if __name__ == "__main__":
    unittest.main()
