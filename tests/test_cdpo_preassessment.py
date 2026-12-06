from concurrent.futures import ThreadPoolExecutor

import pytest

from utils import cdpo_preassessment as cdpo
from utils import learner_db as db


@pytest.fixture(autouse=True)
def sample_questions(monkeypatch):
    # Données fictives : les questions de formation corrigées restent dans le quiz préparé.
    modes = ["single", "sort", "image", "multiple", "match", "fill", "order"]
    items = []
    for i, case_id in enumerate(cdpo.CASE_IDS):
        mode = modes[i % len(modes)]
        item = dict(id=case_id, mode=mode, options=["A", "B"], prompt="Choisir.",
                    topic="Cas test", domain=str(1 if i < 6 else 2 if i < 12 else 3),
                    competency="Objectif", explanation="Explication.", source="Support",
                    learning_objective="Choisir", cognitive_level="Application",
                    key=[1, 0] if mode in {"multiple", "order", "match", "sort", "fill"} else [0])
        if mode in {"match", "sort", "fill"}:
            item["rows"] = ["X", "Y"]
        items.append(item)
    monkeypatch.setattr(cdpo, "questions", lambda: items)


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "pilot.sqlite"))
    db.init_learner_db.cache_clear()
    learner = db.create_or_get_learner("Pilote", "pilot@example.invalid", "TEST-CDPO")
    yield learner
    db.init_learner_db.cache_clear()


def solved():
    return [{"unknown": False, "values": q["key"].copy()} for q in cdpo.questions()]


def test_question_set_and_scoring():
    questions = cdpo.questions()
    assert len(questions) == 20
    assert len({q["mode"] for q in questions}) == 7
    assert [sum(q["domain"].startswith(n) for q in questions) for n in "123"] == [6, 6, 8]
    assert all("key" not in q and "explanation" not in q for q in cdpo.public_questions())
    answers = solved()
    multi_index = next(i for i, q in enumerate(questions) if q["mode"] == "multiple")
    answers[multi_index]["values"].reverse()
    assert sum(r["score"] for r in cdpo.grade(answers)) == 20
    answers[1] = {"unknown": True, "values": []}
    assert cdpo.grade(answers)[1]["user_answer"] == ["Je ne sais pas encore"]
    answers[multi_index]["values"] = [0, 0]
    with pytest.raises(ValueError):
        cdpo.grade(answers)


def test_submission_atomic_owned_and_idempotent(pilot):
    learner_id = pilot["id"]
    def start(_):
        return db.start_or_resume_learner_attempt(learner_id, cdpo.TITLE)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(start, range(2))
    assert a == b
    results = cdpo.grade(solved())
    def submit(owner, level):
        db.submit_graded_attempt(a, owner, cdpo.TITLE, results, level)
    with pytest.raises(ValueError):
        submit(learner_id + 1, str)
    def interrupted(percent):
        raise RuntimeError("interruption")
    with pytest.raises(RuntimeError):
        submit(learner_id, interrupted)
    assert db.get_attempt_answers(a) == []
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: submit(learner_id, str), range(2)))
    assert db.get_learner_attempt(a, learner_id)["percentage"] == 100
    assert db.get_learner_attempt(a, learner_id + 1) is None
    assert len(db.get_attempt_answers(a)) == 20
    assert len(db.get_progress_answers_for_learner_email(pilot["email"])) == 20
    assert start(None) != a
