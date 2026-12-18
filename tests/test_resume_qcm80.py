"""Timed QCM reader, draft lifecycle and unattended grading; synthetic data only."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from utils import db_runtime as db, domain_player, learner_db as records, qcm80, quiz_progress as drafts


def deck():
    return {
        "quiz_title": "CDPO – Examen blanc QCM · Série 1 (V3) · 80 questions",
        "training_scope": "CDPO", "question_set_type": "Examen blanc",
        "questions": [
            dict(type="single_choice", question=f"Choix {i + 1} ?", domain="D1", subdomain="D1.2",
                 options=["Je ne sais pas encore.", "Bleu", "Rouge", "Vert"], correct_answer="B",
                 explanation="Corrigé privé", feedbacks={"B": "Bravo", "C": "À revoir"})
            for i in range(80)
        ],
    }


def start(owner, minutes=180, quiz_id=8):
    return drafts.begin(owner, f"quiz:{quiz_id}", quiz_id, deck(), exam_minutes=minutes)


def event(p, **changes):
    return dict({"attempt": str(p["attempt_id"]), "revision": p["revision"], "event_id": uuid4().hex,
                 "action": "save", "position": 79, "answers": {"0": "B"}, "flags": [0, 79]}, **changes)


def freeze(monkeypatch, instant):
    # Patch only these modules, never the global clock shared by the DB driver.
    clock = SimpleNamespace(time=lambda: instant)
    monkeypatch.setattr(drafts, "time", clock)
    monkeypatch.setattr(qcm80, "time", clock)


@pytest.fixture
def owner(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "exam.sqlite"))
    records.init_learner_db.cache_clear()
    yield records.create_or_get_learner("Pilote", "qcm80@example.invalid", "Test")["id"]
    records.init_learner_db.cache_clear()


def test_explicit_opt_in_and_duration(monkeypatch):
    monkeypatch.setattr(db, "_streamlit_secret", lambda _k, default: default)
    monkeypatch.delenv("QCM80_ENABLED", raising=False)
    monkeypatch.delenv("QCM80_MINUTES", raising=False)
    assert not qcm80.enabled() and qcm80.minutes() == 180
    monkeypatch.setenv("QCM80_ENABLED", " YES ")
    assert qcm80.enabled()
    for raw in ("1", "480"):
        monkeypatch.setenv("QCM80_MINUTES", raw)
        assert qcm80.minutes() == int(raw)
    for raw in ("-1", "0", "481", "180.0", "True"):
        monkeypatch.setenv("QCM80_MINUTES", raw)
        with pytest.raises(ValueError):
            qcm80.minutes()


def test_selection_by_content_not_catalog_id():
    quiz = deck()
    for title in ("CDPO – Examen blanc QCM Série 2", "CDPO Mock exam"):
        assert qcm80.compatible(dict(quiz, quiz_title=title, question_set_type=""))
    assert not qcm80.compatible(dict(quiz, training_scope="ISO"))
    for title in ("CDPO · Pré-assessment", "CDPO · Atelier du domaine 1"):
        assert not qcm80.compatible(dict(quiz, quiz_title=title))
    for n in (12, 20, 40, 79, 81):
        assert not qcm80.compatible(dict(quiz, questions=(quiz["questions"] * 2)[:n]))
    quiz["questions"][-1]["training_mode"] = "single"
    assert not qcm80.candidate(quiz)


@pytest.mark.parametrize("changes", [
    {"type": "multiple_choice"}, {"options": ["Oui", "Non"]}, {"presentation_image": "ill.png"},
    {"options": ["Un", "Deux", "Trois", "Quatre"]}, {"correct_answer": None},
    {"correct_answer": "A"}, {"correct_answer": "Z"}, {"explanation": ["non textuel"]}, {"domain": {}},
    {"options": ["Je ne sais pas encore.", "A", "B", "C"], "correct_answer": "A"},
])
def test_one_unusable_question_rejects_the_whole_exam(changes):
    quiz = deck()
    quiz["questions"][-1].update(changes)
    assert not qcm80.compatible(quiz)
    with pytest.raises(ValueError):
        qcm80.public_items(quiz)
    with pytest.raises(ValueError):
        qcm80.grade(quiz, {})


def test_invalid_start_does_not_leave_an_ungradable_attempt(owner):
    quiz = deck()
    for duration in (0, 481, True, 2.5):
        with pytest.raises(ValueError):
            drafts.begin(owner, "quiz:8", 8, quiz, exam_minutes=duration)
    for activity in ("bank", "pre"):
        with pytest.raises(ValueError):
            drafts.begin(owner, activity, None, quiz, exam_minutes=180)
    quiz["questions"][-1]["correct_answer"] = None
    with pytest.raises(ValueError):
        drafts.begin(owner, "quiz:8", 8, quiz, exam_minutes=180)
    assert not records.get_attempts_summary()


def test_no_solution_or_feedback_in_widget_and_original_letters_are_graded():
    quiz = deck()
    quiz["questions"][0]["context"] = {"text": "Cas fictif", "private": "Réponse"}
    quiz["questions"][1]["options"] = ["Bleu", "Rouge", "Vert"]
    original = deepcopy(quiz)
    items = qcm80.public_items(quiz)
    assert len(items) == 80
    assert items[0] == {"text": "Cas fictif\n\nChoix 1 ?", "options": [
        {"key": "B", "text": "Bleu"}, {"key": "C", "text": "Rouge"}, {"key": "D", "text": "Vert"}]}
    assert items[1]["options"][0] == {"key": "A", "text": "Bleu"}
    # First displayed option is stored B on Q1 and A on Q2.
    graded = qcm80.grade(quiz, {"0": "B", "1": "A", "2": "C"})
    assert [r["question_index"] for r in graded] == list(range(1, 81))
    assert sum(r["score"] for r in graded) == 1
    assert graded[0]["user_answer"] == "B" and graded[0]["selected_feedback"] == "Bravo"
    assert graded[1]["user_answer"] == "A" and not graded[1]["is_correct"]
    assert graded[2]["selected_feedback"] == "À revoir"
    assert graded[-1]["user_answer"] == domain_player.UNKNOWN and graded[-1]["is_correct"] is False
    assert quiz == original


def test_comparison_uses_keys_not_normalized_punctuation_and_feedback_has_no_hidden_letter():
    quiz = deck()
    quiz["questions"][0].update(options=["Je ne sais pas encore.", "Durée < 72 h", "Durée > 72 h", "Autre"],
                                 correct_answer=" b ", explanation="", feedbacks={})
    row = qcm80.grade(quiz, {"0": "C"})[0]
    assert not row["is_correct"] and row["score"] == 0
    assert row["correct_answer"] == "B" and "Durée < 72 h" in row["correct_feedback"]
    assert "Durée > 72 h" in row["selected_feedback"]
    assert qcm80.grade(quiz, {"0": "B"})[0]["score"] == 1


def test_resume_preserves_original_snapshot_flags_position_clock_and_summary(owner, monkeypatch):
    freeze(monkeypatch, 1000)
    p = start(owner)
    assert p["exam"] == dict(started=1000, deadline=11800, flags=[], sealed=False)
    assert drafts.list_open(owner, ["quiz:8"])[0]["count"] == 0
    qcm80.save(p, owner, event(p, action="quit", deadline=99999, answers={"0": "B", "79": "C"}))
    freeze(monkeypatch, 7200)
    changed = deck()
    changed["questions"][0]["correct_answer"] = "C"
    resumed = drafts.begin(owner, "quiz:8", 8, changed, exam_minutes=1)
    assert resumed == drafts.load(owner, p["attempt_id"], "quiz:8")
    assert resumed["quiz"] == deck()
    assert resumed["entries"] == {"0": "B", "79": "C"}
    assert resumed["exam"] == dict(started=1000, deadline=11800, flags=[0, 79], sealed=False)
    assert resumed["position"] == 79 and resumed["revision"] == 1
    for summary in (drafts.list_open(owner, ["quiz:8"])[0], drafts.list_open_for_trainer()[0]):
        assert summary["count"] == 2 and summary["deadline"] == 11800
        assert not {"entries", "flags", "exam", "snapshot", "quiz"} & summary.keys()
    qcm80.save(resumed, owner, event(resumed, answers={}, flags=[], position=0))
    again = start(owner)
    assert again["position"] == 0 and not again["entries"] and not again["exam"]["flags"]
    assert again["exam"]["deadline"] == 11800 and not records.get_attempt_answers(p["attempt_id"])


def test_last_selection_replaces_the_previous_one_without_shifting_stored_letters(owner):
    quiz = deck()
    quiz["questions"][0].update(options=["Bleu", "Rouge", "Vert"], correct_answer="A")
    p = drafts.begin(owner, "quiz:8", 8, quiz, exam_minutes=180)
    qcm80.save(p, owner, event(p, answers={"0": "B", "1": "B"}))
    resumed = start(owner)
    qcm80.save(resumed, owner, event(resumed, answers={"0": "A", "1": "B"}, action="submit"))
    assert qcm80.expire_due() == 1
    assert records.get_learner_attempt(p["attempt_id"], owner)["score"] == 2
    first, second = records.get_attempt_answers(p["attempt_id"])[:2]
    assert first["user_answer_json"] == '"A"' and second["user_answer_json"] == '"B"'


def test_invalid_payloads_and_wrong_owner_never_mutate_a_draft(owner):
    p = start(owner)
    other = records.create_or_get_learner("Autre", "other@example.invalid")["id"]
    aid = p["attempt_id"]
    for change in ({"position": -1}, {"position": 80}, {"position": True}, {"revision": False},
                   {"action": "expire"}, {"flags": [0, 0]}, {"flags": [False]}, {"flags": [80]},
                   {"flags": "0"}, {"answers": {"-1": "B"}}, {"answers": {"80": "B"}},
                   {"answers": {"00": "B"}}, {"answers": {"_qcm80": {}}}, {"answers": {"0": "A"}},
                   {"answers": {"0": ["B"]}}, {"answers": {1: "B"}}, {"answers": None}):
        with pytest.raises(ValueError):
            qcm80.save(p, owner, event(p, **change))
    with pytest.raises(drafts.Conflict):
        qcm80.save(p, other, event(p, action="submit"))
    with pytest.raises(drafts.Conflict):
        qcm80.finish(other, aid, "quiz:8")
    with pytest.raises(drafts.Conflict):
        qcm80.finish(owner, aid, "quiz:9")
    assert drafts.load(other, aid, "quiz:8") is None
    assert drafts.load(owner, aid, "quiz:8") == p and p["revision"] == 0


def test_legacy_and_timed_drafts_cannot_be_converted_or_claimed_by_other_reader(owner):
    old = drafts.begin(owner, "quiz:8", 8, deck())
    drafts.checkpoint(owner, old["attempt_id"], 0, {"0": {"choice": 1}}, 1)
    resumed = start(owner)
    assert "exam" not in resumed and resumed["entries"] == {"0": {"choice": 1}}
    with pytest.raises(drafts.Conflict):
        qcm80.finish(owner, old["attempt_id"], "quiz:8")
    p = start(owner, quiz_id=9)
    aid = p["attempt_id"]
    assert drafts.begin(owner, "quiz:9", 9, deck()) == p
    with pytest.raises(drafts.Conflict):
        drafts.checkpoint(owner, aid, 0, {"0": "B"}, 1)
    with pytest.raises(drafts.Conflict):
        drafts.restart(owner, aid, 0)
    with pytest.raises(drafts.Conflict):
        records.submit_graded_attempt(aid, owner, p["quiz"]["quiz_title"], [], str, revision=0)
    assert drafts.load(owner, aid, "quiz:9") == p
    assert qcm80.expire_due() == 0


def test_two_tabs_one_winner_and_one_final_result(owner):
    p, tab = start(owner), start(owner)
    aid = p["attempt_id"]

    def write(pair):
        state, answer = pair
        try:
            qcm80.save(state, owner, event(state, answers={"0": answer}))
            return answer
        except drafts.Conflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        winner, = filter(None, pool.map(write, [(p, "B"), (tab, "C")]))
        current = start(owner)
        assert current["revision"] == 1 and current["entries"] == {"0": winner}
        with pytest.raises(drafts.Conflict):
            qcm80.finish(owner, aid, "quiz:8")
        qcm80.save(current, owner, event(current, answers={str(i): "B" for i in range(80)}, action="submit"))
        assert start(owner)["exam"]["sealed"]
        assert drafts.list_open_for_trainer()[0]["count"] == 80
        with pytest.raises(drafts.Conflict):
            qcm80.save(current, owner, event(current, answers={}))
        list(pool.map(lambda _: qcm80.finish(owner, aid, "quiz:8"), (1, 2)))
    qcm80.finish(owner, aid, "quiz:8")
    assert records.get_learner_attempt(aid, owner)["percentage"] == 100
    assert len(records.get_attempt_answers(aid)) == 80
    assert not drafts.list_open(owner, ["quiz:8"]) and qcm80.expire_due() == 0


def test_deadline_is_exclusive_last_accepted_snapshot_wins(owner, monkeypatch):
    p = start(owner, minutes=1)
    due = p["exam"]["deadline"]
    freeze(monkeypatch, due - .001)
    qcm80.save(p, owner, event(p, answers={str(i): "B" for i in range(79)}))
    assert not qcm80.due(p) and qcm80.expire_due() == 0
    freeze(monkeypatch, due)
    assert qcm80.due(p)
    for action in ("save", "quit", "submit"):
        with pytest.raises(drafts.Conflict):
            qcm80.save(p, owner, event(p, action=action, answers={"79": "B"}))
    altered = deepcopy(p)
    altered["exam"]["deadline"] += 180 * 60
    with pytest.raises(drafts.Conflict):
        qcm80.save(altered, owner, event(altered))
    assert qcm80.expire_due() == 1
    aid = p["attempt_id"]
    result = records.get_learner_attempt(aid, owner)
    assert (result["score"], result["max_score"], result["manual_count"]) == (79, 80, 0)
    answers = records.get_attempt_answers(aid)
    assert len(answers) == 80 and answers[-1]["score"] == 0 and not answers[-1]["is_correct"]
    assert answers[0]["domain"] == "D1" and answers[0]["subdomain"] == "D1.2"
    assert answers[0]["question_snapshot_json"]["domain_player"] is True
    assert qcm80.expire_due() == 0 and not drafts.load(owner, aid, "quiz:8")


def test_sweep_filters_by_owner_and_excludes_ordinary_drafts(owner, monkeypatch):
    other = records.create_or_get_learner("Autre", "other@example.invalid")["id"]
    a, b = start(owner, 1), start(other, 1)
    active = start(owner, 60, quiz_id=9)
    legacy = drafts.begin(owner, "pre", None, deck())
    freeze(monkeypatch, b["exam"]["deadline"] + 1)
    assert qcm80.expire_due(learner_id=owner) == 1
    assert drafts.load(other, b["attempt_id"], "quiz:8") == b
    assert qcm80.expire_due() == 1
    for learner, p in ((owner, a), (other, b)):
        result = records.get_learner_attempt(p["attempt_id"], learner)
        assert result["finished_at"] and result["score"] == 0 and result["max_score"] == 80
    assert drafts.load(owner, legacy["attempt_id"], "pre") == legacy
    assert drafts.load(owner, active["attempt_id"], "quiz:9") == active


def test_interrupted_submission_rolls_back_but_another_copy_still_finishes(owner, monkeypatch):
    a, b = start(owner), start(owner, quiz_id=9)
    qcm80.save(a, owner, event(a, action="submit"))
    qcm80.save(b, owner, event(b, action="submit", answers={}))
    aid = a["attempt_id"]
    original = qcm80.recommendation_from_percentage

    def fail_nonzero(percentage):
        if percentage:
            raise RuntimeError("interruption")
        return original(percentage)

    with monkeypatch.context() as patch:
        patch.setattr(qcm80, "recommendation_from_percentage", fail_nonzero)
        with pytest.raises(RuntimeError, match="1"):
            qcm80.expire_due()
    assert len(records.get_attempt_answers(b["attempt_id"])) == 80
    assert not records.get_attempt_answers(aid)
    rollback = drafts.load(owner, aid, "quiz:8")
    assert rollback["exam"]["sealed"] and rollback["entries"] == {"0": "B"}
    assert qcm80.expire_due() == 1 and len(records.get_attempt_answers(aid)) == 80


def test_expiry_worker_retries_after_failure_and_stops_when_disabled(monkeypatch, owner):
    from utils import qcm80_expiry

    p = start(owner)
    qcm80.save(p, owner, event(p, action="submit"))
    monkeypatch.setenv("QCM80_ENABLED", "1")
    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "1")
    sweep = qcm80.expire_due
    calls = []

    def interrupted_once():
        calls.append("sweep")
        if len(calls) == 1:
            raise RuntimeError("interruption")
        sweep()

    def wait(seconds):
        assert seconds > 0
        if len(calls) == 2:
            monkeypatch.setenv("QCM80_ENABLED", "0")
        if len(calls) > 2:
            pytest.fail("worker did not stop")

    monkeypatch.setattr(qcm80, "expire_due", interrupted_once)
    monkeypatch.setattr(qcm80_expiry, "Event", lambda: SimpleNamespace(wait=wait))
    qcm80_expiry._loop()
    assert calls == ["sweep", "sweep"]
    assert len(records.get_attempt_answers(p["attempt_id"])) == 80


def _temporary_postgres(monkeypatch):
    """Match the quiz_progress CI fixture. Require an explicit, local disposable DSN."""
    from psycopg.conninfo import conninfo_to_dict
    from utils import session_db

    dsn = os.environ["QUIZ_ACCESS_TEST_DSN"]
    spec = conninfo_to_dict(dsn)
    loopback = {"127.0.0.1", "::1"}
    if (spec.get("dbname") != "quiz_access_ci" or "service" in spec
            or spec.get("host") not in loopback | {"localhost"}
            or ("hostaddr" in spec and spec["hostaddr"] not in loopback)):
        pytest.fail("Only a local, disposable quiz_access_ci database is supported.")
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    monkeypatch.setenv("APP_DATABASE_MODE", "postgres")
    monkeypatch.setenv("DATABASE_URL", dsn)
    root = Path(__file__).resolve().parents[1]
    with db.get_connection() as conn:
        assert conn.execute("SELECT current_database() AS name").fetchone()["name"] == "quiz_access_ci"
        bootstrap = not conn.execute("SELECT to_regclass('formation_stagiaires.learners') AS t").fetchone()["t"]
    if bootstrap:
        records.init_learner_db.cache_clear()
        session_db.init_session_db.cache_clear()
        records.init_learner_db()
        session_db.init_session_db()
        with db.get_connection() as conn:
            for role in ("anon", "authenticated"):
                if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
                    conn.execute("CREATE ROLE " + role)
            conn.execute((root / "deployment/learner_access.sql").read_text().replace(
                r"\ir ../utils/enrol_schema.sql", (root / "utils/enrol_schema.sql").read_text()))
    with db.get_connection() as conn:
        conn.execute((root / "deployment/quiz_progress.sql").read_text())


@pytest.mark.skipif(not os.environ.get("QUIZ_ACCESS_TEST_DSN"), reason="requires disposable PostgreSQL")
def test_qcm80_private_postgres(monkeypatch):
    _temporary_postgres(monkeypatch)
    with db.learner_records():
        owner = records.create_or_get_learner("Pilote", "qcm80@example.invalid", "Test")["id"]
        p = start(owner)
        aid = p["attempt_id"]
        tab = start(owner)
        qcm80.save(p, owner, event(p))
        with pytest.raises(drafts.Conflict):
            qcm80.save(tab, owner, event(tab))
        with pytest.raises(drafts.Conflict):
            drafts.checkpoint(owner, aid, 1, {"1": "B"}, 2)
        with pytest.raises(drafts.Conflict):
            drafts.restart(owner, aid, 1)
        with pytest.raises(PermissionError):
            drafts.list_open_for_trainer()
        assert start(owner)["exam"] == p["exam"]
    with pytest.raises(PermissionError):
        qcm80.save(p, owner, event(p))
    with db.learner_records(trainer=True):
        summary, = [s for s in drafts.list_open_for_trainer() if s["attempt_id"] == aid]
        assert summary["count"] == 1 and summary["deadline"] == p["exam"]["deadline"]
        assert not {"entries", "flags", "exam", "snapshot", "quiz"} & summary.keys()
        with pytest.raises(PermissionError):
            qcm80.save(p, owner, event(p))
        with pytest.raises(PermissionError):
            qcm80.finish(owner, aid, "quiz:8")
    with db.learner_records():
        qcm80.save(p, owner, event(p, action="submit", answers={str(i): "B" for i in range(80)}))
        with pytest.raises(drafts.Conflict):
            qcm80.save(p, owner, event(p))
    assert qcm80.expire_due(learner_id=owner) == 1
    with db.learner_records():
        qcm80.finish(owner, aid, "quiz:8")
        assert records.get_learner_attempt(aid, owner)["score"] == 80
        late = start(owner)
        assert late["attempt_id"] != aid
        # Age just this test draft in CI. The CAS must reject even a payload
        # carrying the right revision and the actual (expired) database deadline.
        with db.get_connection() as conn:
            conn.execute("""UPDATE formation_stagiaires.quiz_progress
                            SET entries=jsonb_set(entries,'{_qcm80,deadline}','1'::jsonb)
                            WHERE attempt_id=%s AND learner_id=%s""", (late["attempt_id"], owner))
        late = start(owner)
        assert late["exam"]["deadline"] == 1
        with pytest.raises(drafts.Conflict):
            qcm80.save(late, owner, event(late))
    assert qcm80.expire_due(learner_id=owner) == 1
    assert qcm80.expire_due(learner_id=owner) == 0
    with db.learner_records(trainer=True):
        assert len(records.get_attempt_answers(aid)) == 80
        assert records.get_learner_attempt(late["attempt_id"], owner)["score"] == 0
    with db.get_connection() as conn:
        assert not conn.execute("SELECT 1 FROM public.quiz_attempts WHERE id=%s", (aid,)).fetchone()
        assert not conn.execute("SELECT 1 FROM formation_stagiaires.quiz_progress WHERE learner_id=%s",
                                (owner,)).fetchone()


def test_three_manual_points_are_server_snapshots_not_autosaves(owner, monkeypatch):
    freeze(monkeypatch, 1000)
    p = start(owner)
    ids = []
    for i in range(4):
        freeze(monkeypatch, 1000+i)
        qcm80.save(p, owner, event(p, manual=True, answers={str(i): "C"}, position=i, flags=[i, 79]))
        point = qcm80.points(p)[0]
        ids.append(point["id"])
        assert point == dict(id=point["id"], at=1000+i, count=1, position=i, flags_count=2)
    qcm80.save(p, owner, event(p, answers={"79": "D"}, flags=[], position=79))
    assert [r["id"] for r in qcm80.points(p)] == ids[::-1][:3]
    assert len(set(ids)) == 4
    resumed = start(owner)
    assert resumed == p
    with pytest.raises(ValueError):
        qcm80.save(p, owner, event(p, action="restore", checkpoint_id=ids[0]))
    assert start(owner) == p
    # Malformed client additions cannot modify a saved point, extend time or
    # replace the grading key. Only the authenticated ID and revision count.
    freeze(monkeypatch, p["exam"]["deadline"]-1)
    qcm80.save(p, owner, event(p, action="restore", checkpoint_id=ids[1],
                              answers={"0": "A"}, deadline=999999, flags=[], position=0))
    assert p["entries"] == {"1": "C"} and p["position"] == 1
    assert p["exam"]["flags"] == [1, 79] and p["exam"]["deadline"] == 11800
    assert start(owner) == p and p["revision"] == 6
    with pytest.raises(drafts.Conflict):
        qcm80.save(resumed, owner, event(resumed, action="restore", checkpoint_id=ids[2]))
    other = start(owner, quiz_id=9)
    with pytest.raises(ValueError):
        qcm80.save(other, owner, event(other, action="restore", checkpoint_id=ids[1]))
    freeze(monkeypatch, 11800)
    with pytest.raises(drafts.Conflict):
        qcm80.save(p, owner, event(p, action="restore", checkpoint_id=ids[3]))
    assert qcm80.expire_due() == 1
    assert not drafts.load(owner, p["attempt_id"], "quiz:8")
    answers = records.get_attempt_answers(p["attempt_id"])
    assert answers[1]["user_answer_json"] == '"C"'
    assert all("checkpoints" not in a["question_snapshot_json"] for a in answers)


def test_precise_receipts_and_no_unconfirmed_progress(owner, monkeypatch):
    from utils.qcm80_ui import _process
    p = start(owner)
    p["_scope"] = "run-one"
    payload = event(p, attempt="run-one", manual=True)
    _process(p, owner, {**payload, "attempt": "previous"})
    assert not p.get("_receipt")
    _process(p, owner, payload)
    _process(p, owner, payload)
    assert p["revision"] == 1 and len(qcm80.points(p)) == 1
    assert p["_receipt"]["ack"] == payload["event_id"] and not p["_receipt"]["error"]
    _process(p, owner, event(p, attempt="run-one", action="expire"))
    assert p["_receipt"]["error"] and not qcm80.due(p)
    with monkeypatch.context() as m:
        def fail(*args):
            raise OSError("no connection")
        m.setattr(qcm80, "save", fail)
        assert not _process(p, owner, event(p, attempt="run-one", action="quit", answers={}))
        assert p["_receipt"]["error"] and p["revision"] == 1 and p["entries"] == {"0": "B"}
    stale = deepcopy(p)
    assert _process(p, owner, event(p, attempt="run-one", action="quit", answers={})) == "leave"
    assert not _process(stale, owner, event(stale, attempt="run-one", action="submit"))
    assert stale["_receipt"]["conflict"]
    assert _process(stale, owner, event(stale, attempt="run-one", action="back")) == "leave"
    assert not start(owner)["entries"] and start(owner)["revision"] == 2


def test_editor_shows_only_three_choices_and_preserves_storage_and_open_copy(owner, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from utils import database
    import json
    monkeypatch.setenv("QCM80_ENABLED", "1")
    database.init_quiz_history_db.cache_clear()
    key = database.save_quiz(deck(), module="CDPO")
    before = start(owner, quiz_id=key)
    ui = AppTest.from_string("""
import streamlit as st
from utils.quiz_editor_ui import render_editor
render_editor(st.session_state["quiz_id"], None)
""", default_timeout=10)
    ui.session_state["quiz_id"] = key
    ui.run()
    assert not ui.exception and any(b.label == "Tester les 80 questions" for b in ui.button)
    ui.toggle(key=f"edit_quiz_{key}").set_value(True).run()
    assert not ui.exception
    choices = [(x.label, x.value) for x in ui.text_area if x.label.startswith("Choix ")]
    assert choices == [("Choix A", "Bleu"), ("Choix B", "Rouge"), ("Choix C", "Vert")]
    assert next(r for r in ui.radio if r.label == "Bonne réponse").value == 0
    next(x for x in ui.text_area if x.label == "Choix B").input("Rouge foncé")
    next(r for r in ui.radio if r.label == "Bonne réponse").set_value(1)
    next(b for b in ui.button if b.label == "Aperçu stagiaire").click().run()
    assert not ui.exception and not ui.error
    preview = json.loads(ui.get("component_instance")[0].proto.json_args)
    assert preview["preview"] and preview["questions"][0]["options"][1]["text"] == "Rouge foncé"
    assert "correct_answer" not in str(preview)
    assert database.load_quiz(key)["questions"][0]["correct_answer"] == "B"
    next(b for b in ui.button if b.label.startswith("Enregistrer pour les prochaines")).click().run()
    assert not ui.exception and not ui.error
    q = database.load_quiz(key)["questions"][0]
    assert q["correct_answer"] == "C" and q["options"] == ["Je ne sais pas encore.", "Bleu", "Rouge foncé", "Vert"]
    assert start(owner, quiz_id=key) == before
    database.init_quiz_history_db.cache_clear()
