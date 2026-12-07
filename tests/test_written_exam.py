import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from utils import written_exam as exam


class WrittenExamTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        environ = patch.dict(
            os.environ, APP_DATABASE_MODE="sqlite", SQLITE_DB_PATH=str(Path(temp.name) / "test.db")
        )
        environ.start()
        self.addCleanup(environ.stop)
        self.login, self.staff = "test", "staff-test"
        with exam._db(True) as run:
            run(
                "INSERT INTO written_exams VALUES(?,?,?,?,?,?)",
                (
                    "sample",
                    "Examen écrit",
                    180,
                    exam.encode([{"number": 1, "points": 10}]),
                    exam.encode([{"model": "Privé"}]),
                    exam.digest(self.staff),
                ),
            )
        self.code = exam.issue("sample", self.staff, self.login, [3])

    def test_isolation_locking_and_delayed_grade(self):
        paper = exam.learner_copy(self.login, self.code)
        ident = paper["id"]
        self.assertIsNone(paper["correction"])
        with self.assertRaises(exam.ExamError):
            exam.learner_copy("autre", self.code)
        draft = dict(
            copy=ident,
            event="A",
            version=0,
            action="save",
            answers={"1": "quatre mots pour tester"},
            scratch={"1": "privé"},
        )
        exam.save_copy(self.login, self.code, draft)
        exam.save_copy(self.login, self.code, draft)
        with self.assertRaises(exam.ExamError):
            exam.save_copy(self.login, self.code, dict(draft, event="B"))
        with self.assertRaises(exam.ExamError):
            exam.save_copy(
                self.login, self.code, dict(draft, version=1, event="C", action="submit")
            )
        exam.save_copy(
            self.login,
            self.code,
            dict(draft, version=1, event="D", action="submit", answers={"1": "réponse"}),
        )
        staff = exam.staff_copy("sample", self.staff, ident)
        self.assertNotIn("scratch", staff)
        self.assertEqual(staff["answers"], {"1": "réponse"})
        with self.assertRaises(exam.ExamError):
            exam.save_copy(self.login, self.code, dict(draft, event="E", version=2))
        marks = {"1": {"score": None, "comment": "En cours"}}
        with self.assertRaises(exam.ExamError):
            exam.grade("sample", self.staff, ident, 2, marks, True)
        marks["1"]["score"] = 8.5
        exam.grade("sample", self.staff, ident, 2, marks)
        self.assertIsNone(exam.learner_copy(self.login, self.code)["marks"])
        with self.assertRaises(exam.ExamError):
            exam.grade("sample", self.staff, ident, 2, marks, True)
        exam.grade("sample", self.staff, ident, 3, marks, True)
        final = exam.learner_copy(self.login, self.code)
        self.assertEqual(
            (final["state"], final["marks"], final["scratch"]), ("published", marks, {})
        )
        self.assertEqual(final["correction"][0]["model"], "Privé")
