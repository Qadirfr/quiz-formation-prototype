"""V24.15 · vérification des cumuls sur un jeu de quiz entièrement fictif."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils import db_runtime, learner_db


class SelectedAnswers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = Path(temp.name) / "données test.sqlite"
        env = patch.dict(os.environ, APP_DATABASE_MODE="sqlite", SQLITE_DB_PATH=str(cls.path))
        env.start()
        cls.addClassCleanup(env.stop)
        learner_db.init_learner_db.cache_clear()
        cls.addClassCleanup(learner_db.init_learner_db.cache_clear)
        learner_db.init_learner_db()
        with closing(sqlite3.connect(cls.path)) as conn:
            conn.execute("INSERT INTO learners(id,name,email) VALUES(1,'A','alice'), (2,'B','bob')")
            conn.executemany("""
                INSERT INTO quiz_attempts(id,learner_id,quiz_id,quiz_title,started_at,finished_at,percentage)
                VALUES(?,?,42,'Même quiz','2026-12-10',?,50)
            """, [(i, 2 if i == 451 else 1, None if i == 452 else "2026-12-11")
                  for i in range(1,453)])
            conn.executemany("""
                INSERT INTO learner_answers(attempt_id, question_index, question_type, score, is_correct,
                    domain, subdomain, cognitive_level, question_text, user_answer_json, correct_answer_json,
                    selected_feedback, question_snapshot_json)
                VALUES(?,?,'qcm',?,?,'Domaine 1','Principes','Application',
                       'Énoncé privé','Réponse privée','Clé privée','Commentaire privé','Archive privée')
            """, ((i,j,j%2,j%2) for i in range(1,453) for j in range(12,0,-1)))
            conn.execute("UPDATE learner_answers SET is_correct=NULL WHERE attempt_id=451 AND question_index=2")
            conn.commit()

    def test_selected_only_no_duplicates_and_same_projection(self):
        with db_runtime.learner_records():
            get = learner_db.get_selected_progress_answers
            actual = get([2,1,1,451,452,78_000], learner_email=" ALICE ")
            reference = learner_db.get_progress_answers_for_learner_email("alice",limit=24)
            self.assertEqual(actual, reference)
            self.assertEqual({r["attempt_id"] for r in actual}, {1,2})
            self.assertNotIn("privé",str(actual))
            self.assertFalse({"learner_name","learner_email","question_text","user_answer_json",
                              "question_snapshot_json","correct_answer_json"}.intersection(actual[0]))
            self.assertIs(actual[0]["is_correct"], True)
            self.assertIs(actual[1]["is_correct"], False)
            self.assertIsInstance(actual[0]["score"], float)

    def test_more_than_5000_rows_without_per_attempt_queries_or_writes(self):
        before = self.path.read_bytes()
        queries = []
        connect = sqlite3.connect

        def watch(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(queries.append)
            return db

        with patch.object(learner_db,"init_learner_db",side_effect=AssertionError("Bootstrap interdit")), \
                patch.object(sqlite3,"connect",side_effect=watch), db_runtime.learner_records(trainer=True):
            rows = learner_db.get_selected_progress_answers(range(452,0,-1))
        self.assertEqual(len(rows),451*12)
        self.assertEqual(sum(r["score"] for r in rows),451*6)
        self.assertEqual([r["attempt_id"] for r in rows[::12]],list(range(1,452)))
        self.assertIsNone(rows[-11]["is_correct"])
        self.assertEqual(len([s for s in queries if " AS attempt_id" in s]),2)
        self.assertEqual(self.path.read_bytes(), before)

    def test_request_role_and_login_are_checked(self):
        get = learner_db.get_selected_progress_answers
        with self.assertRaises(PermissionError):
            get([1])
        with db_runtime.learner_records():
            with self.assertRaises(PermissionError):
                get([1])
            self.assertEqual(get([1,2], learner_email="bob"), [])
            self.assertEqual(get([1], learner_email="   "), [])
            self.assertEqual(get([1], learner_email="x' OR 1=1 --"), [])
        with db_runtime.learner_records(trainer=True):
            with self.assertRaises(PermissionError):
                get([1], learner_email="alice")
            for value in (True, 1.0, 0, -3, 2**63, "1) OR 1=1 --"):
                with self.assertRaises(ValueError):
                    get([1,value])

    def test_empty_selection_and_uninitialised_database(self):
        missing = self.path.with_name("absent.sqlite")
        with db_runtime.learner_records(trainer=True):
            get = learner_db.get_selected_progress_answers
            self.assertEqual(get([]), [])
            self.assertEqual(get([452]), [])
            with patch.dict(os.environ, SQLITE_DB_PATH=str(missing)):
                self.assertEqual(get([1]), [])
                self.assertFalse(missing.exists())
                missing.touch()
                self.assertEqual(get([1]), [])
                self.assertEqual(missing.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
