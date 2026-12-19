"""Contrôles en mémoire des graphiques historiques (formateur et stagiaire)."""
import ast
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from utils.subdomain_chart import chart_html, display_rows, summarize


def answer(score, maximum=1, topic="Contrôle", domain="Domaine 1", **other):
    return dict(domain=domain, subdomain=topic, score=score, max_points=maximum,
                is_correct=None if score is None else score == maximum, **other)


class ResultChartTests(unittest.TestCase):
    def test_points_weighted_not_mean_and_untouched_inputs(self):
        data = [answer(6.5, 10, question_type="written"), answer(.25),
                answer(None), answer(1, question_type="self_assessment")]
        original = copy.deepcopy(data)
        row, = summarize(display_rows(data))
        self.assertEqual((row["got"], row["total"], row["count"], row["pending"], row["pct"]),
                         (6.75, 11., 2, 1, 61.4))
        self.assertEqual(data, original)

    def test_unscored_missing_and_zero_are_distinct(self):
        data = [answer(0), answer(None, topic="En cours"), answer(0, 0, topic="Non noté")]
        rows = summarize(data)
        self.assertEqual([x["pct"] for x in rows], [0, None, None])
        body = chart_html(rows)
        self.assertEqual(body.count("Non évalué"), 2)
        self.assertIn("0 %", body)
        self.assertIn("0 / 1 pt", body)
        self.assertEqual(summarize([answer(1, question_type="self_assessment")]), [])

    def test_recognised_cdpo_aliases_never_cross_domains_or_modules(self):
        rows = [answer(1, topic="AIPD", domain="2 · Acteurs"),
                answer(0, topic="Analyse d’impact (AIPD)", domain="Domaine 2"),
                answer(1, topic="AIPD", domain="Domaine 3")]
        self.assertEqual(len(summarize(display_rows(rows, "Autre module"))), 3)
        out = summarize(display_rows(rows, "CDPO · Atelier"))
        self.assertEqual([(x["domain"], x["pct"]) for x in out],
                         [("Domaine 2", 50), ("Domaine 3", 100)])

    def test_snapshot_fallback_and_no_leakage(self):
        rows = [answer(1, domain="", topic="", question_snapshot_json={
            "sous_domaine": "Sous-traitance", "domaine": "D2", "question": "PRIVÉE"}),
                answer(1, topic="", user_answer_json="TEXTE_CONFIDENTIEL"),
                answer(1, domain="<script>test</script>", topic='<img src=x onerror="test()">')]
        body = chart_html(summarize(display_rows(rows, "CDPO")))
        self.assertIn("Sous-traitance", body)
        self.assertIn("Sous-domaine non renseigné", body)
        self.assertIn("&lt;img", body)
        for token in ("<script", "<img", "PRIVÉE", "TEXTE_CONFIDENTIEL"):
            self.assertNotIn(token, body)

    def test_p20_keeps_saved_domains_and_subdomains(self):
        rows = [answer(i % 2, domain="Domaine 1", topic=f"Exemple {i%4}") for i in range(20)]
        out = summarize(display_rows(rows, "P20+ · Décisions et confiance"))
        self.assertEqual(sum(r["count"] for r in out), 20)
        self.assertEqual(sum(r["got"] for r in out), 10)
        self.assertFalse(any("non renseigné" in r["topic"] for r in out))

    def test_bars_follow_domain_visuals_in_both_views(self):
        # Vérifier le branchement sans importer ni démarrer le serveur de production.
        tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8-sig"))
        functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for name in ("render_global_progress", "render_attempt_report"):
            self.assertIn("render_result_visuals(", ast.unparse(functions[name]))
        for module, name in (("results_visuals", "render_result_visuals"), ("written_ui", "report")):
            code = ast.parse((ROOT / "utils" / (module + ".py")).read_text(encoding="utf-8-sig"))
            functions[name] = next(n for n in code.body if isinstance(n, ast.FunctionDef) and n.name == name)
        self.assertIn("render_result_visuals(", ast.unparse(functions["report"]))
        for module, name in (("results_visuals", "render_result_visuals"), ("written_ui", "report")):
            code = ast.parse((ROOT / "utils" / (module + ".py")).read_text(encoding="utf-8-sig"))
            functions[name] = next(n for n in code.body if isinstance(n, ast.FunctionDef) and n.name == name)
        self.assertIn("render_result_visuals(", ast.unparse(functions["report"]))
        body = ast.unparse(functions["render_result_visuals"])
        names = ["render_pie_chart(", "render_radar_chart(", "render_subdomains(",
                 "render_domain_table(", "render_cognitive_bar_chart("]
        uses = [body.index(n) for n in names]
        self.assertEqual(uses, sorted(uses))


if __name__ == "__main__":
    unittest.main()
