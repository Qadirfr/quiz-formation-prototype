"""Resumable training on isolated SQLite files; no catalog content or credentials."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from utils import db_runtime as db, learner_db as records, quiz_progress as draft


def quiz(n=80):
    return {"quiz_title": "QCM", "questions": [
        {"question": f"Quelle couleur {i} ?", "type": "single_choice", "correct_answer": "B",
         "options": ["Jaune", "Bleu", "Rouge"], "explanation": "Correction réservée"}
        for i in range(n)
    ]}


@pytest.fixture
def owner(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "training.sqlite"))
    records.init_learner_db.cache_clear()
    learner = records.create_or_get_learner("Stagiaire", "test@example.invalid", "Groupe")
    yield learner["id"]
    records.init_learner_db.cache_clear()


def test_explicit_feature_switch_is_off_by_default(monkeypatch, owner):
    monkeypatch.delenv("QUIZ_RESUME_ENABLED", raising=False)
    monkeypatch.setattr(db, "_streamlit_secret", lambda _k, default: default)
    assert not draft.enabled()
    for setting in ["0", "false", "inconnu", "1", "True", " ON "]:
        monkeypatch.setenv("QUIZ_RESUME_ENABLED", setting)
        assert draft.enabled() == (setting in ["1", "True", " ON "])
    # Simply importing the module/checking the flag must never initialize tables.
    with db.get_connection() as conn:
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='quiz_progress'").fetchone()


@pytest.mark.parametrize("activity,quiz_id", [("pre", None), ("bank", None), ("quiz:81", 81)])
def test_resume_on_another_connection_with_original_questions_and_atomic_per_index_changes(
        owner, activity, quiz_id):
    deck = quiz()
    original = draft.begin(owner, activity, quiz_id, deck)
    aid = original["attempt_id"]
    assert original["entries"] == {} and original["revision"] == 0
    assert draft.checkpoint(owner, aid, 0, {"0": {"a": 1}, "79": ["Blue", None]}, 2) == 1
    assert draft.checkpoint(owner, aid, 1, {"0": {"b": None}, "37": False}, 3) == 2
    assert draft.checkpoint(owner, aid, 2, {"79": None}, 4) == 3
    assert draft.checkpoint(owner, aid, 3, {}, 5) == 4
    deck["questions"][0]["question"] = "Une nouvelle version"
    deck["quiz_title"] = "Modifié"
    current = draft.begin(owner, activity, quiz_id, deck)
    assert current == draft.load(owner, aid, activity)
    assert current["attempt_id"] == aid and current["revision"] == 4
    assert current["quiz"] == quiz() and current["position"] == 5
    assert current["entries"] == {"0": {"b": None}, "37": False}
    assert records.get_attempt_answers(aid) == []
    summary, = draft.list_open(owner, {activity})
    assert summary["count"] == 2 and summary["total"] == 80 and summary["title"] == "QCM"
    assert summary["updated_at"] == current["updated_at"]
    assert summary["revision"] == current["revision"]
    assert "entries" not in summary and "quiz" not in summary and "snapshot" not in summary
    assert draft.list_open_for_trainer() == [
        dict(summary, learner_name="Stagiaire", group_name="Groupe")
    ]
    assert draft.list_open(owner, []) == [] and draft.list_open(owner, ["quiz:82"]) == []


def test_a_full_batch_of_80_three_choice_answers_can_be_restored(owner):
    aid = draft.begin(owner, "quiz:65", 65, quiz())["attempt_id"]
    batch = {str(i): {"unknown": False, "values": [i % 3]} for i in range(80)}
    assert draft.checkpoint(owner, aid, 0, batch, 79) == 1
    assert draft.load(owner, aid, "quiz:65")["entries"] == batch
    assert draft.list_open(owner, ["quiz:65"])[0]["count"] == 80
    assert draft.checkpoint(owner, aid, 1, dict.fromkeys(batch), 0) == 2
    assert draft.load(owner, aid, "quiz:65")["entries"] == {}


def test_wrong_owner_activity_and_stale_clients_cannot_overwrite_or_discard(owner):
    other = records.create_or_get_learner("Autre", "other@example.invalid")["id"]
    aid = draft.begin(owner, "quiz:8", 8, quiz())["attempt_id"]
    assert not draft.list_open(other, {"quiz:8"})
    assert not draft.load(other, aid, "quiz:8")
    assert not draft.load(owner, aid, "quiz:9")
    with pytest.raises(draft.Conflict):
        draft.checkpoint(other, aid, 0, {}, 2)
    with pytest.raises(draft.Conflict):
        draft.restart(other, aid, 0)
    draft.checkpoint(owner, aid, 0, {"4": 1}, 5)
    with pytest.raises(draft.Conflict):
        draft.restart(owner, aid, 0)
    with pytest.raises(draft.Conflict):
        draft.checkpoint(owner, aid, 0, {"4": 2}, 6)
    assert draft.load(owner, aid, "quiz:8")["entries"] == {"4": 1}
    draft.restart(owner, aid, 1)
    assert not draft.load(owner, aid, "quiz:8")
    assert records.get_learner_attempt(aid, owner)["finished_at"] is None
    assert draft.begin(owner, "quiz:8", 8, quiz())["attempt_id"] != aid


def test_distinct_activities_and_invalid_indexes(owner):
    aid = draft.begin(owner, "quiz:8", 8, quiz())["attempt_id"]
    draft.begin(owner, "quiz:9", 9, quiz())
    draft.begin(owner, "bank", None, quiz())
    assert len(draft.list_open(owner, {"quiz:8", "quiz:9", "bank"})) == 3
    for changes, pos in [({"0": 1, "80": 2}, 1), ({"-1": 2}, 3), ({"07": 2}, 4),
                         ({1: 0}, 0), ({}, True), ({}, -1), ({}, 80)]:
        with pytest.raises(ValueError):
            draft.checkpoint(owner, aid, 0, changes, pos)
    with pytest.raises(ValueError):
        draft.begin(owner, "quiz:8", 9, quiz())
    assert draft.load(owner, aid, "quiz:8")["revision"] == 0


def test_concurrent_launch_and_write_have_a_single_winner(owner):
    def save(i):
        try:
            draft.checkpoint(owner, aid, 0, {"0": i}, 1)
            return True
        except draft.Conflict:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(lambda _: draft.begin(owner, "quiz:8", 8, quiz()), (1, 2))
        aid = a["attempt_id"]
        assert aid == b["attempt_id"]
        assert len(records.get_attempts_summary()) == 1
        assert sum(pool.map(save, (0, 1))) == 1
    assert draft.load(owner, aid, "quiz:8")["revision"] == 1


def test_submission_conflicts_rollback_then_retry_and_no_duplicated_grades(owner):
    started = draft.begin(owner, "quiz:8", 8, quiz())
    aid = started["attempt_id"]
    rev = draft.checkpoint(owner, aid, 0, {str(i): "B" for i in range(80)}, 79)
    results = [dict(question=q, question_index=i, user_answer="B", correct_answer="B",
                    is_correct=True, score=1) for i, q in enumerate(started["quiz"]["questions"], 1)]

    def submit(revision, level):
        records.submit_graded_attempt(aid, owner, "QCM", results, level, revision=revision)

    with pytest.raises(draft.Conflict):
        submit(0, str)

    def interrupted(_):
        raise RuntimeError("interruption")

    with pytest.raises(RuntimeError):
        submit(rev, interrupted)
    assert records.get_attempt_answers(aid) == []
    assert len(draft.load(owner, aid, "quiz:8")["entries"]) == 80
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: submit(rev, str), range(2)))
    assert not draft.list_open(owner, ["quiz:8"])
    assert len(records.get_attempt_answers(aid)) == 80
    assert records.get_learner_attempt(aid, owner)["percentage"] == 100
    with pytest.raises(draft.Conflict):
        draft.checkpoint(owner, aid, rev, {"2": "A"}, 4)
    with pytest.raises(draft.Conflict):
        draft.restart(owner, aid, rev)


def test_off_mode_never_claims_a_saved_preassessment(owner, monkeypatch):
    first = draft.begin(owner, "pre", None, quiz(1))["attempt_id"]
    draft.checkpoint(owner, first, 0, {"0": "A"}, 0)
    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "0")
    previous = records.start_or_resume_learner_attempt(owner, "QCM")
    assert previous != first
    assert records.start_or_resume_learner_attempt(owner, "QCM") == previous
    results = [dict(question=quiz(1)["questions"][0], question_index=1,
                    user_answer="B", correct_answer="B", is_correct=True, score=1)]
    records.submit_graded_attempt(previous, owner, "QCM", results, str)
    assert [r["id"] for r in records.get_attempts_summary(completed_only=True)] == [previous]
    assert not records.get_attempt_answers(first)
    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "1")
    restored = draft.begin(owner, "pre", None, quiz(1))
    assert restored["attempt_id"] == first and restored["entries"] == {"0": "A"}


def test_legacy_preassessment_submission_during_rollback_does_not_block_reactivation(owner):
    # Simulate the original, unpatched code which could reuse the same id.
    first = draft.begin(owner, "pre", None, quiz(1))["attempt_id"]
    results = [dict(question=quiz(1)["questions"][0], question_index=1,
                    user_answer="B", correct_answer="B", is_correct=True, score=1)]
    records.submit_graded_attempt(first, owner, "QCM", results, str)
    assert draft.load(owner, first, "pre") is None
    assert draft.begin(owner, "pre", None, quiz(1))["attempt_id"] != first
    assert len(records.get_attempt_answers(first)) == 1
    assert records.get_learner_attempt(first, owner)["percentage"] == 100
