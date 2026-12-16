"""Timed written papers: the browser is not the clock and cannot choose the owner."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from utils import enrolment as roster, written_exam as exam, written_timing as timed


SLUG = "cdpo-red-02-v1-f3142a12"
LOGIN = "lea"
STAFF = "test-staff"
START = 1797379200.347
DEADLINE = START + 10800
COMPLETE = {str(n): f"Réponse {n}" for n in range(1, 13)}


@pytest.fixture
def clock(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "written.sqlite"))
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "02,03")
    now = [START]
    monkeypatch.setattr(timed, "_now", lambda: now[0])
    day = roster.today()
    roster.cohort_settings("A", day, day, day, ["written:" + SLUG])
    roster.cohort_settings("B", day, day, day, [])
    with exam._db(True) as run:
        run(
            "INSERT INTO written_exams(slug,title,minutes,questions,correction,staff_hash) VALUES(?,?,?,?,?,?)",
            (SLUG, "Test écrit", 180, exam.encode([{"number": n, "points": 5} for n in range(1, 13)]),
             exam.encode([{"model": "Privé"}] * 12), exam.digest(STAFF)),
        )
    return now


def invite(login=LOGIN):
    code = roster.invite("Test", login, "A")
    account = roster.account(login, code=code)
    paper, token = roster.open_paper(account, SLUG)
    return paper, token


def event(paper, **changes):
    return {
        "copy": paper["id"], "version": paper["version"], "event": "request-1", "action": "save",
        "answers": {"1": "Texte enregistré"}, "scratch": {"2": "Mon brouillon privé"},
        "position": 8, "filter": "flagged", "flags": [8, 10], **changes,
    }


def opened():
    paper, token = invite()
    assert paper["deadline"] is None and paper["started_at"] is None and not paper["version"]
    timed.start(LOGIN, token)
    return exam.learner_copy(LOGIN, token), token


def active(login=LOGIN):
    with exam._db() as run:
        return timed.active_slugs(run, login)


def timestamp(value):
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc).timestamp()


def test_explicit_start_and_single_clock_across_reconnections(clock):
    paper, token = invite()
    assert paper["deadline"] is None and not active()
    with pytest.raises(exam.ExamError):
        timed.save(LOGIN, token, event(paper))
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: timed.start(LOGIN, token), range(2)))
    clock[0] += 60
    timed.start(LOGIN, token)
    p = exam.learner_copy(LOGIN, token)
    assert (p["started_at"], p["deadline"], p["server_now"]) == (START, DEADLINE, START + 60)
    assert p["version"] == 1 and p["submission_mode"] is None and active() == {SLUG}
    assert (p["position"], p["flags"], p["filter"]) == (1, [], "all")
    assert not p["marks"] and not p["correction"]
    with pytest.raises(exam.ExamError):
        exam.issue(SLUG, STAFF, LOGIN, [2] * 12)


def test_save_navigation_replay_and_stale_tabs(clock):
    p, token = opened()
    sent = event(p, deadline=DEADLINE + 50000, server_now=1, submission_mode="manual")
    exam.save_copy(LOGIN, token, sent)
    exam.save_copy(LOGIN, token, sent)
    with pytest.raises(exam.ExamError):
        timed.save(LOGIN, token, dict(sent, answers={"1": "Texte non enregistré"}))
    new = exam.learner_copy(LOGIN, token)
    assert (new["version"], new["last_event"]) == (2, sent["event"])
    assert (new["deadline"], new["submission_mode"]) == (DEADLINE, None)
    for k in ("answers", "scratch", "position", "flags", "filter"):
        assert new[k] == sent[k]
    with pytest.raises(exam.ExamError):
        timed.save(LOGIN, token, event(p, event="other-tab", answers={}))
    for invalid in (
        {"flags": [True]}, {"flags": [1, 1]}, {"position": 13}, {"position": False},
        {"filter": "invalid"}, {"answers": {"13": "x"}}, {"scratch": {"0": "x"}},
        {"answers": {"2": "x" * 120001}}, {"action": "publish"}, {"copy": "other"},
        {"version": True}, {"event": " "},
    ):
        with pytest.raises(exam.ExamError):
            timed.save(LOGIN, token, {**event(new, event="invalid"), **invalid})
    assert exam.learner_copy(LOGIN, token)["answers"] == sent["answers"]
    assert exam.learner_copy(LOGIN, token)["version"] == 2


def test_manual_submission_limits_blanks_and_idempotence(clock):
    p, token = invite()
    with exam._db(True) as run:
        run("UPDATE written_copies SET limits=? WHERE id=?", (exam.encode([2] + [0] * 11), p["id"]))
    timed.start(LOGIN, token)
    p = exam.learner_copy(LOGIN, token)
    oversized = {**COMPLETE, "1": "un deux trois"}
    timed.save(LOGIN, token, event(p, answers=oversized))
    p = exam.learner_copy(LOGIN, token)
    assert p["answers"] == oversized
    for invalid, match in [(oversized, "2 mots"), ({"1": "seule"}, "Q12"), ({**COMPLETE, "8": "\u00a0\n "}, "Q8")]:
        with pytest.raises(exam.ExamError, match=match):
            timed.save(LOGIN, token, event(p, event="refused", action="submit", answers=invalid))
    clock[0] = DEADLINE - 0.001
    sent = event(p, event="send", action="submit", answers=COMPLETE)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: timed.save(LOGIN, token, sent), range(2)))
    final = exam.learner_copy(LOGIN, token)
    assert (final["state"], final["submission_mode"], final["version"]) == ("submitted", "manual", 3)
    assert timestamp(final["submitted_at"]) == round(clock[0], 3)
    assert not final["scratch"] and not final["flags"] and final["answers"] == COMPLETE
    assert not active() and not final["marks"] and not final["correction"]
    assert len(exam.submissions(SLUG, STAFF)) == 1
    assert "scratch" not in exam.staff_copy(SLUG, STAFF, p["id"])
    with pytest.raises(exam.ExamError):
        timed.save(LOGIN, token, event(final, event="rewrite"))
    with pytest.raises(exam.ExamError):
        timed.start(LOGIN, token)


def test_expiry_by_browser_or_staff_is_atomic_and_uses_actual_deadline(clock):
    p, token = opened()
    other, other_token = invite("eva")
    timed.start("eva", other_token)
    timed.save(LOGIN, token, event(p, action="expire", answers=COMPLETE))
    assert exam.learner_copy(LOGIN, token)["version"] == 1
    timed.save(LOGIN, token, event(p))
    clock[0] = DEADLINE
    assert not active()
    with pytest.raises(exam.ExamError):
        timed.save(LOGIN, token, event(p, action="submit", event="late", version=2, answers=COMPLETE))
    with exam._db() as run:
        row = run("SELECT state,version FROM written_copies WHERE id=?", (p["id"],)).fetchone()
        assert row["state"] == "submitted" and row["version"] == 3
    clock[0] += 4000
    timed.save(LOGIN, token, event(p, action="expire"))
    with exam._db(True) as run:
        assert timed.expire_due(run, login=LOGIN) == 0
        assert timed.expire_due(run, token_hash=exam.digest("bad")) == 0
        assert timed.expire_due(run, slug="legacy") == 0
    assert {r["id"] for r in exam.submissions(SLUG, STAFF)} == {p["id"], other["id"]}
    for login, key, expected in ((LOGIN, token, event(p)["answers"]), ("eva", other_token, {})):
        final = exam.learner_copy(login, key)
        assert timestamp(final["submitted_at"]) == DEADLINE
        assert final["state"] == "submitted" and final["submission_mode"] == "timeout"
        assert not final["scratch"] and not final["flags"] and final["answers"] == expected
    with exam._db(True) as run:
        assert timed.expire_due(run) == 0


def test_timeout_preserves_oversized_answers_and_discards_late_payload(clock):
    p, token = invite()
    with exam._db(True) as run:
        run("UPDATE written_copies SET limits=? WHERE id=?", (exam.encode([1] * 12), p["id"]))
    timed.start(LOGIN, token)
    timed.save(LOGIN, token, event(p, version=1))
    clock[0] = DEADLINE + 1
    timed.save(LOGIN, token, event(p, version=2, event="expire", action="expire", answers=COMPLETE))
    result = exam.learner_copy(LOGIN, token)
    assert result["answers"] == event(p)["answers"]
    assert result["submission_mode"] == "timeout" and not result["scratch"]


def test_real_account_activity_and_hmac_required_at_every_write(clock):
    p, token = opened()
    _, other_token = invite("zoe")
    code = roster.invite("Test", "other", "B")
    outsider = roster.account("other", code=code)
    with pytest.raises(ValueError):
        roster.open_paper(outsider, SLUG)
    for login, bad_token in ((LOGIN, "bad"), ("other", token), (LOGIN, other_token)):
        with pytest.raises(exam.ExamError):
            timed.start(login, bad_token)
        with pytest.raises(exam.ExamError):
            timed.save(login, bad_token, event(p))
    with exam._db(True) as run:
        run("UPDATE written_copies SET token_hash=? WHERE id=?", (exam.digest("unbound"), p["id"]))
    with pytest.raises(exam.ExamError):
        timed.save(LOGIN, "unbound", event(p))
    with exam._db(True) as run:
        run("UPDATE written_copies SET token_hash=? WHERE id=?", (exam.digest(token), p["id"]))
        run("UPDATE enrol_cohorts SET activities='[]' WHERE name='A'")
    assert not active()
    with pytest.raises(exam.ExamError):
        timed.save(LOGIN, token, event(p))
    with exam._db(True) as run:
        run("UPDATE enrol_cohorts SET activities=? WHERE name='A'", (exam.encode(["written:" + SLUG]),))
    roster.change_access(LOGIN, 1, "disable")
    assert not active()
    with pytest.raises(exam.ExamError):
        timed.save(LOGIN, token, event(p))


def test_calendar_and_flag_only_gate_new_starts(clock, monkeypatch):
    p, token = opened()
    _, other = invite("zoe")
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "0")
    assert active() == {SLUG}
    assert roster.account(LOGIN, revision=1)["activities"] == {"written:" + SLUG}
    assert not roster.account("zoe", revision=1)["activities"]
    with pytest.raises(exam.ExamError):
        timed.start("zoe", other)
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "02,03")
    tomorrow = roster.today() + timedelta(days=1)
    monkeypatch.setattr(roster, "today", lambda: tomorrow)
    fresh = roster.account(LOGIN, revision=1)
    assert fresh["activities"] == {"written:" + SLUG}
    assert roster.open_paper(fresh, SLUG)[0]["id"] == p["id"]
    assert roster.account("zoe", revision=1) is None
    with pytest.raises(exam.ExamError):
        timed.start("zoe", other)
    timed.start(LOGIN, token)
    timed.save(LOGIN, token, event(p))
    assert active() == {SLUG}
    assert exam.learner_copy(LOGIN, token)["deadline"] == DEADLINE
    clock[0] = DEADLINE
    assert not active()
    assert not active("zoe")
    assert roster.account(LOGIN, revision=1) is None
    assert exam.staff_copy(SLUG, STAFF, p["id"])["submission_mode"] == "timeout"


def test_two_writers_one_revision_and_no_partial_commit(clock, monkeypatch):
    p, token = opened()

    def write(label):
        try:
            timed.save(LOGIN, token, event(p, event=label, answers={"1": label}))
            return label
        except exam.ExamError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        winners = [v for v in pool.map(write, ("tab-a", "tab-b")) if v]
    assert len(winners) == 1
    new = exam.learner_copy(LOGIN, token)
    assert new["answers"] == {"1": winners[0]} and new["version"] == 2

    def fail(*args):
        raise RuntimeError("simulate failed clock update")

    monkeypatch.setattr(timed, "_submit_clock", fail)
    with pytest.raises(RuntimeError):
        timed.save(LOGIN, token, event(new, event="done", action="submit", answers=COMPLETE))
    assert exam.learner_copy(LOGIN, token) == new


def test_parallel_candidates_have_separate_copies(clock):
    users = [f"practice-{n}" for n in range(8)]
    tokens = {login: invite(login)[1] for login in users}

    def take_exam(login):
        token = tokens[login]
        timed.start(login, token)
        p = exam.learner_copy(login, token)
        timed.save(login, token, event(p, answers={"8": login}, scratch={"10": login}))
        p = exam.learner_copy(login, token)
        assert p["answers"] == {"8": login} and p["scratch"] == {"10": login}
        timed.save(login, token, event(p, event="send", answers={**COMPLETE, "8": login}, action="submit"))
        return p["id"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        copy_ids = list(pool.map(take_exam, users))
    assert len(set(copy_ids)) == len(exam.submissions(SLUG, STAFF)) == len(users)
    for login, copy_id in zip(users, copy_ids):
        final = exam.staff_copy(SLUG, STAFF, copy_id)
        assert final["login"] == final["answers"]["8"] == login
        assert "scratch" not in final


def test_restore_in_an_isolated_database_and_disable_starts(clock, monkeypatch, tmp_path):
    import os
    import sqlite3
    from contextlib import closing
    p, token = opened()
    timed.save(LOGIN, token, event(p))
    original = os.environ["SQLITE_DB_PATH"]
    other = tmp_path / "verified-backup.sqlite"
    with closing(sqlite3.connect(original)) as db, closing(sqlite3.connect(other)) as snapshot:
        db.backup(snapshot)
    # A backup is verified separately. Rollback must not overwrite more recent work.
    timed.save(LOGIN, token, event(p, version=2, event="later", answers={"3": "Travail plus récent"}))
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "off")
    assert SLUG not in {e["slug"] for e in exam.catalog()}
    assert SLUG in active()
    monkeypatch.setenv("SQLITE_DB_PATH", str(other))
    prior = exam.learner_copy(LOGIN, token)
    assert prior["answers"]["1"] == "Texte enregistré" and prior["flags"] == [8, 10]
    monkeypatch.setenv("SQLITE_DB_PATH", original)
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "02")
    saved = exam.learner_copy(LOGIN, token)
    assert saved["answers"]["3"] == "Travail plus récent" and saved["deadline"] == prior["deadline"]


def test_pilot_catalog_is_scoped_and_can_close(monkeypatch):
    monkeypatch.setattr(exam, "get_setting", lambda name: None)
    monkeypatch.setattr(exam, "get_database_mode", lambda: "sqlite")
    assert not exam.is_enabled(SLUG)
    monkeypatch.setattr(exam, "get_database_mode", lambda: "postgres")
    assert exam.is_enabled(SLUG) and exam.is_enabled("cdpo-red-03-v1-6960fcd0")
    assert not exam.is_enabled("cdpo-red-02-v2-other")
    monkeypatch.setattr(exam, "get_setting", lambda name: "off")
    assert not exam.is_enabled(SLUG)
    assert exam.is_enabled("cdpo-ecrit-02-v1")
