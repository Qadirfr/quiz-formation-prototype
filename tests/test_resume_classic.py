"""Resumable classic reader: partial gestures, private drafts, and 80-item QCM."""
import json
from unittest.mock import Mock

import pytest
import streamlit as st

from utils import domain_player as player, learner_db, quiz_progress as db, resume_ui


def picked(*values):
    return {"unknown": False, "values": list(values)}


@pytest.fixture
def exam():
    return {"quiz_title": "Entraînement 80 QCM", "questions": [
        dict(case_id=f"q-{i}", question=f"Question {i}", options=["Un", "Deux", "Trois"],
             type="single_choice", correct_answer="B", explanation="Réservé au corrigé")
        for i in range(80)
    ]}


def test_real_checkpoint_reopen_conflict_and_final_conversion(tmp_path, monkeypatch, exam):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "draft.sqlite"))
    learner_db.init_learner_db.cache_clear()
    try:
        learner_db.init_learner_db()
        owner = learner_db.create_or_get_learner("Test", "test@example.invalid")["id"]
        draft = db.begin(owner, "quiz:8", 8, exam)
        attempt = draft["attempt_id"]
        views = player.public_questions(exam["questions"])
        version = player.question_version(views)
        answers = [picked(i % 3) for i in range(80)]
        event = dict(action="save", request="a", attempt_id=attempt, version=version, revision=0,
                     position=79, changes={str(i): a for i, a in enumerate(answers)})
        reply = {}
        ack = player._resume_args(event, views, version, draft, owner, reply)
        assert ack["revision"] == 1 and ack["request"] == "a"
        assert set(ack) == {"revision", "request", "entries", "position"}
        assert player._resume_args(dict(event, delivery=2), views, version, draft, owner, reply) == ack
        restored = db.load(owner, attempt, "quiz:8")
        assert restored["position"] == 79 and restored["entries"] == event["changes"]
        payload = dict(submission=1, attempt_id=attempt, version=version,
                       answers=[restored["entries"][str(i)] for i in range(80)])
        assert player.decode_submission(exam["questions"], attempt, payload) == {
            i + 1: "ABC"[i % 3] for i in range(80)
        }
        edit = dict(event, request="b", revision=1, changes={"3": picked(), "4": None}, position=3)
        player._save_draft(edit, views, version, restored, owner)
        assert player._resume_args(edit, views, version, draft, owner, reply)["conflict"]
        newest = db.load(owner, attempt, "quiz:8")
        assert newest["revision"] == 2 and newest["position"] == 3 and len(newest["entries"]) == 78
    finally:
        learner_db.init_learner_db.cache_clear()


@pytest.mark.parametrize("event", [
    {"attempt_id": 2}, {"version": "old"}, {"revision": True}, {"position": 1},
    {"position": -1}, {"changes": {"00": None}}, {"changes": {"0": picked(True)}},
    {"changes": {"0": picked(3)}}, {"changes": {"0": picked(1, 2)}},
    {"changes": {"0": dict(picked(0), correct_answer="A")}},
])
def test_bad_event_never_writes_or_leaves(monkeypatch, event):
    write, leave = Mock(), Mock()
    monkeypatch.setattr(resume_ui, "checkpoint", write)
    monkeypatch.setattr(resume_ui, "leave", leave)
    view = {"mode": "single", "options": ["A", "B", "C"]}
    base = dict(action="leave", attempt_id=1, version="v1", revision=1, changes={}, position=0)
    with pytest.raises(ValueError):
        player._save_draft({**base, **event}, [view], "v1", base, 5)
    write.assert_not_called()
    leave.assert_not_called()


def test_partial_drafts_never_weaken_grading():
    view = {"mode": "sort", "options": ["A", "B"], "rows": [1, 2, 3]}
    assert player._draft_answer(view, picked(1, None, 1)) == picked(1, None, 1)
    assert player._draft_answer(view, picked(None)) is None
    with pytest.raises(ValueError):
        player._draft_answer(dict(view, mode="match"), picked(1, None, 1))
    assert player._draft_answer(dict(view, mode="fill", slots=2), picked(None, 0)) == picked(None, 0)
    chain = dict(mode="scenario", start="a", nodes=[
        {"id": "a", "choices": [{"id": "go", "next": "b"}]},
        {"id": "b", "choices": [{"id": "done", "next": "END"}]},
    ])
    assert player._draft_answer(chain, picked("go")) == picked("go")
    with pytest.raises(ValueError):
        player._decode({}, chain, picked("go"))
    with pytest.raises(ValueError):
        player._draft_answer(chain, picked("done"))
    with pytest.raises(ValueError):
        player._draft_answer(dict(mode="image", needed=2), picked({"x": float("nan"), "y": 2}))


def test_leave_waits_for_durable_write_and_can_retry(monkeypatch):
    write, leave = Mock(side_effect=[OSError("private"), None]), Mock()
    monkeypatch.setattr(resume_ui, "checkpoint", write)
    monkeypatch.setattr(resume_ui, "leave", leave)
    progress = dict(attempt_id=6, revision=1, position=0, entries={})
    view = [{"mode": "order", "options": ["a", "b"]}]
    event = dict(action="leave", request="a", attempt_id=6, revision=1, version="v",
                 changes={"0": picked(1)}, position=0)
    reply = {}
    ack = player._resume_args(event, view, "v", progress, 2, reply)
    assert ack["error"] and "private" not in ack["error"] and not leave.called
    player._resume_args(dict(event, request="b"), view, "v", progress, 2, reply)
    assert leave.called and write.call_count == 2 and "error" not in reply


def test_private_widget_scope_is_fresh_and_legacy_unaffected(monkeypatch, exam):
    widget = Mock(return_value=None)
    monkeypatch.setattr(player, "_component", lambda: widget)
    monkeypatch.setattr(st, "session_state", {})
    monkeypatch.setattr(st, "error", Mock())
    player.render(exam, 5, learner_key=8)
    assert "resume" not in widget.call_args.kwargs
    draft = dict(attempt_id=5, position=0, entries={}, revision=3, quiz=exam)
    player.render(exam, 5, learner_key=8, progress=draft.copy())
    args = widget.call_args.kwargs
    assert args["title"] == exam["quiz_title"] and args["resume"]["revision"] == 3
    assert "correct_answer" not in json.dumps(args) and "Réservé" not in json.dumps(args, ensure_ascii=False)
    widget.return_value = dict(attempt_id=5, version=args["version"], revision=2,
                               submission=1, answers=[picked(0)] * 80)
    assert player.render(exam, 5, learner_key=8, progress=draft.copy()) is None
    assert widget.call_args.kwargs["scope"] != args["scope"] and st.error.called
