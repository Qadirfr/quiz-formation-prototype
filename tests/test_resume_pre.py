"""Resumable pre-assessment, using only private synthetic questions."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from utils import cdpo_preassessment as cdpo
from utils import quiz_progress, resume_pre, resume_ui


@pytest.fixture
def runtime(monkeypatch):
    items = [
        dict(id=str(i), mode=mode, options=["A", "B", "C"], prompt="Choisis.",
             topic="Cas test", domain="TEST", competency="Objectif",
             explanation="Corrigé privé", source="Support", learning_objective="Choisir",
             cognitive_level="Application", key=[1] if mode == "single" else [1, 0],
             **({"rows": ["X", "Y"]} if mode in {"match", "fill", "sort"} else {}))
        for i, mode in enumerate(["single", "multiple", "match", "order", "fill", "sort", "image"])
    ]
    progress = {"activity": "pre", "attempt_id": 11, "entries": {}, "revision": 0, "position": 0,
                "quiz": {"quiz_title": cdpo.TITLE, "questions": items}}
    session = {}
    widget = Mock(return_value=None)
    monkeypatch.setattr(resume_pre.st, "session_state", session)
    monkeypatch.setattr(resume_pre.components, "declare_component", lambda *a, **kw: widget)

    def store(p, learner, changes, position):
        assert learner == 17
        for key, answer in changes.items():
            if answer is None:
                p["entries"].pop(key, None)
            else:
                p["entries"][key] = answer
        p["revision"] += 1
        p["position"] = position

    monkeypatch.setattr(resume_ui, "checkpoint", Mock(side_effect=store))
    monkeypatch.setattr(resume_ui, "leave", Mock())
    assert resume_pre.render(progress, 17) is None
    props = widget.call_args.kwargs
    assert "Corrigé privé" not in str(props)
    assert all("key" not in item for item in props["questions"])

    def event(**kw):
        session[props["key"]] = dict({
            "request": "one", "scope": props["resume"]["scope"], "attempt_id": 11,
            "action": "save", "revision": 0, "changes": {}, "position": 0
        }, **kw)
        return resume_pre.render(progress, 17)

    return event, progress, widget


def answer(*choices):
    return {"unknown": False, "values": list(choices)}


def test_pre_partial_save_replay_clear_and_resume_from_another_tab(runtime):
    send, p, widget = runtime
    delta = {"2": answer(None, 1), "1": answer(2), "3": answer(0), "0": {"unknown": True, "values": []}}
    assert send(changes=delta, position=3) is None
    assert p["revision"] == 1 and p["entries"] == delta
    assert resume_pre.render(p, 17) is None  # same value on an unrelated rerun
    resume_ui.checkpoint.assert_called_once()
    assert send(request="two", revision=1, changes={"3": None}, position=2) is None
    assert "3" not in p["entries"]
    old_scope = p.pop("_pre")["scope"]
    assert resume_pre.render(p, 17) is None
    saved = widget.call_args.kwargs["resume"]
    assert saved["scope"] != old_scope and saved["position"] == 2 and saved["revision"] == 2
    assert saved["entries"] == {"0": delta["0"], "1": delta["1"], "2": delta["2"]}


@pytest.mark.parametrize("bad", [
    {"scope": "stale"}, {"attempt_id": 33}, {"action": "invalid"}, {"position": 7},
    {"changes": {"-1": answer(1)}}, {"changes": {"02": answer(1)}},
    {"changes": {"0": answer(True)}}, {"changes": {"0": answer(3)}},
    {"changes": {"1": answer(1, 1)}}, {"changes": {"2": answer(1, 1, 1)}},
    {"changes": {"0": {**answer(0), "score": 1}}}, {"changes": {"6": answer(1, None)}},
    {"changes": {"0": {"unknown": True, "values": [0]}}},
])
def test_pre_bad_events_do_not_write(runtime, bad):
    send, p, widget = runtime
    assert send(**bad) is None
    resume_ui.checkpoint.assert_not_called()
    assert widget.call_args.kwargs["resume"]["error"]
    assert p["revision"] == 0


def test_pre_retry_then_save_before_quitting(runtime, monkeypatch):
    send, p, widget = runtime
    with monkeypatch.context() as m:
        m.setattr(resume_ui, "checkpoint", Mock(side_effect=RuntimeError("private message")))
        assert send(changes={"0": answer(2)}, action="leave") is None
        resume_ui.leave.assert_not_called()
        receipt = widget.call_args.kwargs["resume"]
        assert receipt["error"] and "private message" not in receipt["error"]
        assert not p["entries"]
    assert send(request="retry", changes={"0": answer(2)}, action="leave") is None
    assert p["entries"] == {"0": answer(2)}
    resume_ui.leave.assert_called_once()


def test_pre_conflict_requires_reopening(runtime):
    send, p, widget = runtime
    resume_ui.checkpoint.side_effect = quiz_progress.Conflict()
    assert send(changes={"0": answer(1)}) is None
    assert widget.call_args.kwargs["resume"]["conflict"]
    assert send(request="two", action="reopen") is None
    resume_ui.checkpoint.assert_called_once()
    resume_ui.leave.assert_called_once()


def test_pre_finish_requires_all_answers_and_explicit_submit(runtime):
    send, p, widget = runtime
    assert send(action="finish") is None
    assert widget.call_args.kwargs["resume"]["error"]
    originals = deepcopy(p["quiz"])
    complete = {str(i): answer(*q["key"]) for i, q in enumerate(originals["questions"])}
    assert send(request="two", changes=complete) is None
    assert p["quiz"] == originals
    assert send(action="finish", request="old", revision=0) is None
    assert widget.call_args.kwargs["resume"]["conflict"]
    results = send(action="finish", request="last", revision=1)
    assert len(results) == 7 and all(row["score"] == 1 for row in results)
    assert resume_pre.render(p, 17) == results  # retry final SQL after outage
    resume_ui.checkpoint.assert_called_once()
