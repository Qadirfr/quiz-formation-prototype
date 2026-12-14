"""Regression tests for the D1/D2 answer review, using synthetic choices."""
from unittest import TestCase

from utils import atelier_feedback as af, domain_player as player


class TestWorkshopTeachingSections(TestCase):
    def setUp(self):
        titles = ["Réponse attendue", "Raisonnement", "Références et portée",
                  "Domaine d’évaluation", "À retenir pour l’examen", "Point de vigilance du DPO"]
        self.question = {
            "case_id": "CDPO-D2-AT-000", "training_mode": "single",
            "type": "single_choice", "question": "Exercice de test",
            "options": [player.UNKNOWN, "Exemple 1", "Exemple 2"], "correct_answer": "B",
            "explanation": "\n\n".join(f"**{h}**\nTexte de test" for h in titles),
        }

    def test_only_send_sections_after_validation(self):
        q = self.question
        shown = player.public_questions([q])[0]
        self.assertNotIn("Texte de test", repr(shown))
        for answer, score, label in [("B", 1, "Exemple 1"), ("C", 0, "Exemple 2"),
                                     ("A", 0, player.UNKNOWN)]:
            mark = af.feedback(q, shown, answer, {"is_correct": bool(score), "score": score})
            self.assertEqual(len(mark["sections"]), 6)
            self.assertEqual(mark["given"], [label])
            self.assertEqual(mark["score"], score)

    def test_keep_existing_formats(self):
        self.assertTrue(af.teaching_sections(dict(self.question, case_id="CDPO-D1-AT-000")))
        self.assertFalse(af.teaching_sections(dict(self.question, case_id="other")))
        self.assertFalse(af.teaching_sections(dict(self.question, training_mode="")))
        legacy = dict(self.question, explanation="Texte libre", domain="Exemple")
        mark = af.feedback(legacy, {"mode": "single"}, "B", {"is_correct": True, "score": 1})
        self.assertNotIn("sections", mark)
        self.assertEqual(mark["context_label"], "Exemple")
        self.assertEqual(mark["explanation"], "Texte libre")
