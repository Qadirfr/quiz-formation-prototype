"""V24.15 — restitution commune des écrits. Aucun sujet ni compte réel."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" if (ROOT / "app" / "utils").is_dir() else ROOT))


def _paper():
    questions, marks = [], {}
    for n in range(1, 13):
        major = n in (1, 6, 8)
        questions.append(dict(number=n, domain=f"Domaine {(n - 1) // 4 + 1}",
                              title=f"Thème {n}", task=f"Consigne {n}", points=10 if major else 5))
        marks[str(n)] = dict(score=7 if major else 3, comment="Retour validé", criteria=[])
    return dict(id="test", state="published", published_at="2026-03-20T13:15:00Z",
                title="CDPO · écrit fictif", questions=questions, marks=marks,
                answers={"1": "Texte rendu"}, scratch={"1": "BROUILLON_PRIVÉ"},
                opinion=dict(summary="Avis final", strengths="Acquis", gaps="À revoir", plan="Suite"))


class WrittenGraphics(unittest.TestCase):
    def run_report(self, paper, *, trainer=False, twice=False):
        initial = deepcopy(paper)
        screen = AppTest.from_string(
            "import streamlit as st\nfrom utils.written_ui import report\n"
            + f"report(st.session_state['copie'], trainer={trainer})\n" * (2 if twice else 1),
            default_timeout=20,
        )
        screen.session_state["copie"] = paper
        screen.run()
        self.assertFalse(screen.exception)
        self.assertEqual(paper, initial)
        self.assertNotIn("BROUILLON_PRIVÉ", [x.value for x in screen.text])
        self.assertFalse(screen.get("download_button"))
        return screen

    @staticmethod
    def images(app):
        return len(app.get("image")) + len(app.get("imgs"))

    def test_published_in_both_roles(self):
        for trainer in (True, False):
            with self.subTest(trainer=trainer):
                app = self.run_report(_paper(), trainer=trainer)
                self.assertEqual({m.label: m.value for m in app.metric},
                                 {"Score global": "64 %", "Note publiée": "48 / 75"})
                self.assertEqual(self.images(app), 2)
                headings = [m.value for m in app.markdown]
                order = [headings.index(label) for label in (
                    "#### Répartition des points obtenus", "#### Radar par domaine",
                    "#### Réussite par sous-domaine", "### Résultat par domaine",
                    "### Bilan du formateur", "### Correction détaillée")]
                self.assertEqual(order, sorted(order))
                self.assertNotIn("#### Compétences cognitives", headings)
                self.assertEqual(len(app.get("html")), 1)
                self.assertEqual(len(app.expander), 12)
                self.assertIn("**Réponse remise**" if trainer else "**Ta réponse**", headings)
                self.assertIn("Texte rendu", [item.value for item in app.text])
                self.assertIn("Avis final", [item.value for item in app.text])

    def test_archive_uses_original_scale_and_no_widget_collision(self):
        paper = _paper()
        paper.pop("opinion")
        paper["questions"] = [paper["questions"][i] for i in (0, 4, 8)]
        paper["correction"] = [dict(model="Corrigé", reasoning="Principe", rubric=[],
                                    references="Référence") for _ in paper["questions"]]
        app = self.run_report(paper, twice=True)
        self.assertEqual([x.value for x in app.metric if x.label == "Note publiée"],
                         ["13 / 20", "13 / 20"])
        self.assertEqual(self.images(app), 4)
        self.assertEqual(len(app.expander), 6)

    def test_unpublished_is_not_an_assessment(self):
        for state in ("submitted", "draft"):
            app = self.run_report(dict(_paper(), state=state, published_at=None))
            self.assertFalse(app.metric)
            self.assertEqual(self.images(app), 0)
            self.assertFalse(app.expander)
            self.assertFalse(app.text)

    def test_zero_is_scored_but_not_a_pie(self):
        paper = _paper()
        for mark in paper["marks"].values():
            mark["score"] = 0
        app = self.run_report(paper)
        self.assertEqual(self.images(app), 1)
        self.assertIn("0 / 75", [x.value for x in app.metric])
        self.assertIn("Aucun point obtenu à répartir.", [x.value for x in app.info])

    def test_single_domain_keeps_subdomains(self):
        paper = _paper()
        for q in paper["questions"]:
            q["domain"] = "Domaine 1"
        app = self.run_report(paper)
        self.assertEqual(self.images(app), 0)
        self.assertIn("#### Réussite du domaine", [x.value for x in app.markdown])
        self.assertEqual(len(app.get("html")), 1)


if __name__ == "__main__":
    unittest.main()
