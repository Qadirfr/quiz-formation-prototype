"""V24.14 — same events in the two histories, without modifying original grades."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils import results_hub as view

Q = dict(id=14, quiz_title="CDPO · Domaine 1 · Concepts", score=3, max_score=4,
         finished_at="2026-03-01T10:00:00+01:00", percentage=75)
W = dict(id="14", slug="subject", kind="written", state="published", score=48,
         max_score=75, quiz_title="CDPO · Examen blanc rédactionnel n° 2",
         published_at="2026-03-01T09:05:00Z", finished_at="2026-03-01T08:00:00Z")
P = dict(W, state="submitted", published_at=None, finished_at="2026-03-01T08:00:00Z")


class ResultsHub(unittest.TestCase):
    def test_published_replaces_pending_not_quiz(self):
        for feed in ([P,W], [W,W,P]):
            results = view.merge([Q,Q], feed)
            self.assertEqual(len(results),2)
            self.assertEqual(results[0]["state"],"published")
            self.assertEqual(view._score(results[0]),"48 / 75 · 64 %")
            self.assertEqual(view._score(results[1]),"3 / 4 · 75 %")
            self.assertNotEqual(view.identity(Q),view.identity(W))

    def test_same_title_different_attempts_do_not_collapse(self):
        rows = view.merge([Q,dict(Q,id=15)],[W,dict(W,slug="other")])
        self.assertEqual(len(rows),4)
        self.assertEqual(len({view.identity(r) for r in rows}),4)

    def test_simultaneous_results_keep_the_same_order(self):
        second = dict(W, id="15", slug="subject-03")
        self.assertEqual(view.merge([], [W, second]), view.merge([], [second, W]))

    def test_pending_never_scores(self):
        original = copy.deepcopy(P)
        pending = view.merge([], [P])[0]
        self.assertEqual(P,original)
        self.assertIsNone(pending["score"])
        self.assertIsNone(pending["percentage"])
        self.assertEqual(view._score(pending),"—")
        self.assertEqual(view._state(pending),"En correction")
        self.assertEqual(view._score(dict(W,score=0)),"0 / 75 · 0 %")

    def test_publication_date_wins_over_original_submission(self):
        self.assertEqual(view.merge([Q],[P])[0]["kind"],"quiz")
        self.assertEqual(view.merge([Q],[W])[0]["kind"],"written")
        self.assertEqual(view._when(W), "01/03/2026 · 10:05")

    def test_shared_classification(self):
        self.assertEqual(view.modality(Q,str),"Ateliers")
        self.assertEqual(view.modality(W,str),"Examen blanc écrit")
        self.assertEqual(view.modality(dict(Q,quiz_title="CDPO · Examen blanc QCM"),str),"Examen blanc QCM")
        self.assertEqual(view.modality(dict(Q,quiz_title="CDPO · Pré-assessment"),str),"Pré-assessment")


    def test_positions_are_bounded_and_duplicates_count_once(self):
        self.assertEqual(view._indices(["w", "q"], [1, -1, 0, 0, 3, 1, None, False, "1"]), ["q", "w"])

    def test_project_one_per_attempt_and_no_pending(self):
        w2 = dict(W, id=22, state="submitted", score=None)
        quiz, = view.merge([Q], [])
        rows = [dict(is_correct=True, score=1) for _ in range(3)] + [dict(is_correct=False, score=0)]
        info = {view.identity(quiz): rows, view.identity(W): [
            dict(is_correct=False, score=48, max_points=75, question_type="written")]}
        attempts, items = view._projection([quiz, W, W, w2], info)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(len(items), 5)
        self.assertEqual(sum(r["score"] for r in attempts), 51)
        self.assertEqual(sum(r["max_score"] for r in attempts), 79)
        self.assertEqual({q["attempt_id"] for q in items}, {a["id"] for a in attempts})
        self.assertNotIn("attempt_id", rows[0])

    def test_incomplete_breakdown_never_counted_as_zero(self):
        attempts, items = view._projection([W], {view.identity(W): [dict(score=0, is_correct=False)]})
        self.assertTrue(attempts[0]["missing_detail"])
        self.assertEqual(attempts[0]["score"], 48)
        self.assertEqual(items, [])

    def test_batch_does_not_mix_papers_or_unselected_quizzes(self):
        from unittest.mock import patch
        rows = view.merge([Q], [dict(W, breakdown=[{"score":48}])])
        with patch.object(view.learner_db, "get_selected_progress_answers",
                          return_value=[dict(attempt_id=14, score=1), dict(attempt_id=17, score=0)]) as load:
            details = view._breakdowns(rows, None)
        self.assertEqual(list(load.call_args.args[0]), [14])
        self.assertEqual(set(details), {view.identity(Q), view.identity(W)})
        self.assertEqual(details[view.identity(W)], [{"score":48}])
        self.assertEqual(details[view.identity(Q)], [dict(attempt_id=14, score=1)])


if __name__ == "__main__":
    unittest.main()
