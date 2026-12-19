"""Private, synthetic written exams. No live database, identities or exam material."""
from datetime import timedelta
import json
import os
import secrets

import pytest

from utils import db_runtime, enrolment, progress_written as view, written_exam as exam


@pytest.fixture
def roster(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "synthetic.sqlite"))
    now = enrolment.today()
    assigned = ["written:mock", "written:other"]
    enrolment.cohort_settings("Class", now, now, now, assigned)
    enrolment.cohort_settings("Outside", now, now, now, [])
    accounts = {}
    for login, group in (("l1", "Class"), ("l2", "Class"), ("l3", "Outside")):
        token = enrolment.invite("Sample", login, group)
        accounts[login] = enrolment.account(login, code=token)
    questions = [
        dict(number=1, domain="Domaine 1", title="A", points=5, task="private question"),
        dict(number=2, domain="Domaine 2", title="B", points=10, task="private question"),
    ]
    with exam._db(True) as run:
        for slug in ("mock", "other", "hidden"):
            run("INSERT INTO written_exams VALUES(?,?,?,?,?,?)",
                (slug, "CDPO " + slug, 180, exam.encode(questions), "private key", exam.digest(slug+"-staff")))
    return accounts


def _seed(account, slug="mock", state="published", *, unrelated=False, invalid=False):
    key = "x" if unrelated else enrolment.written_token(account, slug)
    copy_id = slug + "-" + account["login"] + ("-independent" if unrelated else "")
    public = state == "published"
    grades = {"1": {"score": 0, "comment": "private text"},
              "2": {"score": 9.25, "criteria": ["private criteria"]},
              "_opinion": {"summary": "private opinion"}}
    if invalid:
        grades.pop("2")
    with exam._db(True) as run:
        run("""INSERT INTO written_copies
               (id,exam,login,token_hash,limits,state,answers,scratch,marks,submitted_at,published_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (copy_id, slug, account["login"], exam.digest(key), "[0,0]", state, "private answers",
             "private draft", exam.encode(grades),
             None if state == "draft" else "2025-01-02T03:00:00Z",
             "2025-01-03T03:00:00Z" if public else None))
        run("INSERT INTO written_timing(copy_id,started_at,deadline) VALUES(?,?,?)",
            (copy_id, 1735776000, 1735786800))
    return copy_id


def test_private_namespaces_and_per_subject_authority(roster):
    _seed(roster["l1"])
    _seed(roster["l1"], "other")
    _seed(roster["l2"])
    _seed(roster["l3"])
    codes = {"mock": "mock-staff", "other": "mock-staff"}
    with pytest.raises(PermissionError):
        view.learner_records(roster["l1"])
    with db_runtime.learner_records():
        with pytest.raises(PermissionError):
            view.trainer_records("Class", codes, logins=list(roster))
        with pytest.raises(PermissionError):
            view.trainer_choices("Class", codes)
    with db_runtime.learner_records(trainer=True):
        with pytest.raises(PermissionError):
            view.learner_records(roster["l1"])
        assert view.trainer_choices("Class", {}) == [
            dict(slug=s, title="CDPO "+s, unlocked=False) for s in ("mock", "other")]
        assert [x["unlocked"] for x in view.trainer_choices("Class", codes)] == [True, False]
        assert view.trainer_records("Class", {}, logins=list(roster)) == []
        assert view.trainer_records("Class", codes, logins=[]) == []
        assert view.trainer_records("Class", codes, logins="l1") == []
        rows = view.trainer_records("Class", codes, logins=["l1", "l1", "l3", "x' OR 1=1 --"])
    assert [r["login"] for r in rows] == ["l1", "l1"]
    assert {r["quiz_id"] for r in rows} == {"mock"}
    assert [r["score"] for r in rows] == [9.25, 9.25]
    assert [r["points"] for r in rows] == [0, 9.25]
    assert [r["possible"] for r in rows] == [5, 10]
    assert [r["subdomain"] for r in rows] == ["A", "B"]
    assert rows[0]["max_score"] == 15
    assert "private" not in json.dumps(rows)
    assert not set(rows[0]) & {"token_hash", "staff_hash", "answers", "limits", "paper_key", "marks", "scratch"}


def test_archived_subjects_clear_choices_preserve_ids(roster):
    archive = "cdpo-ecrit-02-v1"
    with exam._db(True) as run:
        run("INSERT INTO written_exams VALUES(?,?,?,?,?,?)",
            (archive, "CDPO mock", 180, "[]", "{}", exam.digest("archive-staff")))
    day = enrolment.today()
    enrolment.cohort_settings("Class", day, day, day, ["written:mock", "written:"+archive], revision=1)
    with db_runtime.learner_records(trainer=True):
        assert view.trainer_choices("Class", {archive: "archive-staff"}) == [
            dict(slug="mock", title="CDPO mock", unlocked=False),
            dict(slug=archive, title="Archive · CDPO mock", unlocked=True),
        ]


def test_user_token_and_dates_retired_assignment_revocation(roster, monkeypatch):
    a = roster["l1"]
    _seed(a)
    _seed(a, "other", unrelated=True)
    _seed(roster["l2"])
    now = enrolment.today()
    enrolment.cohort_settings("Class", now, now, now, [], revision=1)
    account = enrolment.account(a["login"], revision=a["revision"])
    assert not account["activities"]
    with db_runtime.learner_records():
        rows = view.learner_records(account)
        assert [r["attempt_id"] for r in rows] == ["mock-l1", "mock-l1"]
        assert rows[0]["published_at"].startswith("2025-01-03")
        assert "private" not in json.dumps(rows)
        for changes in (dict(login="l2"), dict(revision=0), dict(cohort="Outside"), dict(continuation_only=True)):
            assert not view.learner_records(dict(account, **changes))
        with monkeypatch.context() as patch:
            patch.setattr(enrolment, "today", lambda: now + timedelta(days=1))
            assert not view.learner_records(account)
        enrolment.change_access("l1", a["revision"], "disable")
        assert not view.learner_records(account)
    with db_runtime.learner_records(trainer=True):
        assert "mock" in {r["slug"] for r in view.trainer_choices("Class", {})}
        codes = {"mock": "mock-staff", "other": "other-staff"}
        rows = view.trainer_records("Class", codes, logins=["l1"])
        assert [r["attempt_id"] for r in rows] == ["mock-l1", "mock-l1"]


def test_no_expiry_on_read_no_partial_grades(roster):
    a = roster["l1"]
    _seed(a, state="draft")
    _seed(a, "other", state="submitted")
    bad = _seed(roster["l2"])
    _seed(roster["l2"], "other", invalid=True)
    with exam._db(True) as run:
        run("UPDATE written_copies SET published_at=NULL WHERE id=?", (bad,))
    path = db_runtime.get_sqlite_path()
    before = path.read_bytes()
    with db_runtime.learner_records(trainer=True):
        rows = view.trainer_records("Class", {"mock": "mock-staff", "other": "other-staff"},
                                    logins=list(roster))
    with db_runtime.learner_records():
        assert view.learner_records(a) == rows[:2]
        assert len(view.learner_records(dict(a, activities=set()))) == 1
    assert path.read_bytes() == before
    assert [r["state"] for r in rows] == ["draft", "submitted", "submitted", "submitted"]
    assert rows[0]["started_at"] and rows[0]["deadline"] and not rows[0]["finished_at"]
    assert all(not set(r) & {"points", "score", "domain", "possible", "max_score"} for r in rows)
    assert "private" not in json.dumps(rows)


def test_empty_history_does_not_create_database(tmp_path, monkeypatch):
    empty = tmp_path / "empty.sqlite"
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(empty))
    with db_runtime.learner_records(trainer=True):
        assert not view.trainer_choices("Class", {})
        assert not view.trainer_records("Class", {"mock": "mock-staff"}, logins=["l1"])
    assert not empty.exists()


@pytest.mark.skipif(not os.environ.get("QUIZ_ACCESS_TEST_DSN"), reason="requires disposable PostgreSQL")
def test_private_postgres_written_dashboard(monkeypatch):
    """Run on the disposable CI database after enrolment and written migrations."""
    from psycopg.conninfo import conninfo_to_dict
    dsn = os.environ["QUIZ_ACCESS_TEST_DSN"]
    target = conninfo_to_dict(dsn)
    loopback = {"127.0.0.1", "::1"}
    assert target.get("host") in loopback and target["dbname"] == "quiz_access_ci"
    assert not {"service", "hostaddr"} & target.keys()
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    monkeypatch.setenv("APP_DATABASE_MODE", "postgres")
    monkeypatch.setenv("DATABASE_URL", dsn)
    with db_runtime.get_connection() as conn:
        assert conn.info.hostaddr in loopback and conn.info.dbname == "quiz_access_ci"
        for table in ("formation_ecrite.written_timing", "formation_stagiaires.learners"):
            if not conn.execute("SELECT to_regclass(%s) AS t", (table,)).fetchone()["t"]:
                pytest.skip("Run test_enrolment_postgres and test_written_postgres first")
    key = "test-w-" + secrets.token_hex(8)
    code = secrets.token_urlsafe(24)
    day = enrolment.today()
    enrolment.cohort_settings(key, day, day, day, [])
    accounts = []
    for login in (key + "-a", key + "-b"):
        invitation = enrolment.invite("Sample", login, key)
        accounts.append(enrolment.account(login, code=invitation))
    with exam._db(True) as run:
        qs = [{"number": 1, "domain": "Domaine 1", "title": "A", "points": 5},
              {"number": 2, "domain": "Domaine 2", "title": "B", "points": 10}]
        run("INSERT INTO written_exams VALUES(?,?,?,?,?,?)",
            (key, "CDPO mock", 180, exam.encode(qs), "{}", exam.digest(code)))
    _seed(accounts[0], key)
    _seed(accounts[1], key, state="submitted")
    members = [a["login"] for a in accounts]
    with db_runtime.learner_records(trainer=True):
        assert not view.trainer_choices(key, {})[0]["unlocked"]
        assert view.trainer_choices(key, {key: code})[0]["unlocked"]
        assert not view.trainer_records(key, {key: "wrong"}, logins=members)
        rows = view.trainer_records(key, {key: code}, logins=members)
        assert [r.get("points") for r in rows] == [0, 9.25, None]
        assert [r["state"] for r in rows] == ["published", "published", "submitted"]
    with db_runtime.learner_records():
        assert view.learner_records(accounts[0]) == rows[:2]
        assert view.learner_records(accounts[1]) == rows[2:]
        assert not view.learner_records(dict(accounts[0], login=members[1]))
