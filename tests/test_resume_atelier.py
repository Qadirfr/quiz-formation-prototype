"""One workshop checkpoint per locked case; no answer keys before acknowledgement."""
import json
from copy import deepcopy
from unittest.mock import Mock

import pytest

from utils import atelier_ui as ui


def grade(question, answer):
    ok = answer == question["correct_answer"]
    return {"is_correct": ok, "score": float(ok), "correct_answer": question["correct_answer"]}


@pytest.fixture
def workshop(monkeypatch):
    from utils import resume_ui

    questions = [
        dict(case_id=str(i), type="single_choice", training_mode="single", question=f"Cas {i}",
             options=["Un", "Deux", "Trois"], correct_answer="B", explanation=f"Correction privée {i}")
        for i in range(3)
    ]
    quiz = dict(questions=questions, quiz_title="Atelier")
    progress = dict(attempt_id=55, activity="quiz:13", quiz=quiz, entries={}, revision=0, position=0)
    component = Mock()
    st = Mock(session_state={})
    st.button.return_value = False
    monkeypatch.setattr(ui, "st", st)
    monkeypatch.setattr(ui.components, "declare_component", lambda *a, **k: component)

    def commit(record, learner_key, changes, position):
        assert record is progress and learner_key == 42
        assert len(changes) == 1
        assert not changes.keys() & st.session_state[ui.ATTEMPT]["marks"].keys()
        record["entries"].update(deepcopy(changes))
        record["revision"] += 1
        record["position"] = position

    save = Mock(side_effect=commit)
    leave = Mock()
    monkeypatch.setattr(resume_ui, "checkpoint", save)
    monkeypatch.setattr(resume_ui, "leave", leave)

    def draw(attempt_id=55, data=progress):
        ui.render(quiz, grade, attempt_id=attempt_id, learner_key=42, progress=data)
        return deepcopy(component.call_args.kwargs)

    def send(action="mark", index=0, values=(1,), **overrides):
        args = component.call_args.kwargs
        event = dict(action=action, request=str(component.call_count), attempt_id=55, version=args["version"],
                     index=index, answer={"unknown": not values, "values": list(values), "ok": True})
        st.session_state[args["key"]] = {**event, **overrides}
        return draw()

    return progress, draw, send, st, save, leave


def test_resume_on_another_device_uses_first_gap_and_grades_the_frozen_answers(workshop):
    progress, draw, send, st, save, leave = workshop
    initial = draw()
    assert initial["resumable"] and "Correction privée" not in json.dumps(initial, ensure_ascii=False)
    assert send(index=2)["marks"]["2"]["ok"]
    assert progress["position"] == 0
    assert not send(values=(0,))["marks"]["0"]["ok"]
    assert progress["entries"] == {"2": {"unknown": False, "values": [1]}, "0": {"unknown": False, "values": [0]}}
    send(action="leave")
    leave.assert_called_once_with()
    st.session_state.clear()
    resumed = draw()
    assert resumed["scope"] != initial["scope"] and resumed["resume_at"] == 1
    assert resumed["marks"]["0"]["score"] == 0 and resumed["marks"]["2"]["score"] == 1
    assert "Correction privée 1" not in json.dumps(resumed, ensure_ascii=False)
    assert send(index=0, values=(1,))["marks"] == resumed["marks"]  # cannot change a lock
    assert save.call_count == 2  # no re-save on reconnect, exit or replay
    final = send(index=1, values=())
    assert len(final["marks"]) == 3 and save.call_count == 3
    st.session_state.clear()
    assert draw()["marks"] == final["marks"]
    state = st.session_state[ui.ATTEMPT]
    answers = ui.process(dict(action="finish", request="finish", attempt_id=55, version=final["version"]),
                         state, progress["quiz"]["questions"], final["questions"], grade,
                         version=final["version"], attempt_id=55, learner_key=42, progress=progress)
    assert answers == {1: "A", 2: ui.player.UNKNOWN, 3: "B"}


@pytest.mark.parametrize("reason", ["retry", "conflict"])
def test_failed_write_never_reveals_correction_and_retry_is_safe(workshop, reason):
    from utils.quiz_progress import Conflict

    progress, draw, send, _, save, _ = workshop
    draw()
    commit = save.side_effect
    save.side_effect = Conflict() if reason == "conflict" else OSError("internal detail")
    failure = send()
    assert failure["save_error"] == reason and failure["error"]
    assert "internal detail" not in str(failure) and "Correction privée" not in str(failure)
    assert not failure["marks"] and not progress["entries"]
    save.side_effect = commit
    assert draw() == failure and save.call_count == 1
    assert send()["marks"]["0"]["ok"]
    assert save.call_count == 2 and progress["revision"] == 1


def test_invalid_events_previews_and_legacy_attempts_never_checkpoint(workshop):
    progress, draw, send, st, save, leave = workshop
    draw()
    for kwargs in ({"attempt_id": 78}, {"version": "bad"}, {"index": -1},
                   {"values": (98,)}, {"action": "reset"}, {"action": "finish"}):
        assert send(**kwargs)["error"]
    assert send(action="leave", attempt_id=99)["error"]
    assert "resumable" not in draw(attempt_id=0)
    assert "resumable" not in draw(data=None)
    save.assert_not_called()
    leave.assert_not_called()
    progress["entries"]["3"] = {"unknown": True, "values": []}
    draw()
    st.error.assert_called_once()
