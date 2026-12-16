"""Fresh loopback-only PG16 provided by CI. Never point tests at a hosted database."""
import os
from pathlib import Path
import secrets
from contextlib import nullcontext

import pytest

from utils import db_runtime, written_exam as exam


@pytest.mark.skipif(not os.getenv("QUIZ_ACCESS_TEST_DSN"), reason="requires disposable PostgreSQL")
def test_private_timed_writes(monkeypatch):
    from psycopg.conninfo import conninfo_to_dict
    dsn = os.environ["QUIZ_ACCESS_TEST_DSN"]
    target = conninfo_to_dict(dsn)
    assert target.get("host") in ("127.0.0.1", "::1") and target["dbname"] == "quiz_access_ci"
    assert not ({"service", "hostaddr"} & target.keys())
    monkeypatch.setenv("APP_DATABASE_MODE", "postgres")
    monkeypatch.setenv("DATABASE_URL", dsn)
    root = Path(__file__).resolve().parents[1]
    sql = (root / "deployment/cdpo_written_20261215.sql").read_text().replace(r"\set ON_ERROR_STOP on", "")
    for name in ("written_timing.sql", "written_review.sql"):
        sql = sql.replace(r"\ir ../utils/" + name, (root / "utils" / name).read_text())
    with db_runtime.get_connection() as conn:
        assert conn.info.hostaddr in ("127.0.0.1", "::1") and conn.info.dbname == "quiz_access_ci"
        for role in ("anon", "authenticated"):
            if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
                conn.execute("CREATE ROLE " + role)
        conn.execute("CREATE SCHEMA IF NOT EXISTS formation_ecrite")
        conn.execute("SET LOCAL search_path TO formation_ecrite,pg_catalog")
        for name in ("written_schema.sql", "enrol_schema.sql"):
            conn.execute((root / "utils" / name).read_text())
    with db_runtime.get_connection() as conn:
        conn.execute(sql)
        conn.execute(sql)
        scoped = conn.execute("SELECT to_regclass('formation_stagiaires.learners') AS t").fetchone()["t"]
        for table in ("written_reviews", "written_timing"):
            assert not conn.execute("SELECT to_regclass(%s) AS leaked", ("public."+table,)).fetchone()["leaked"]
            assert conn.execute("SELECT relrowsecurity FROM pg_class WHERE oid=%s::regclass",
                                ("formation_ecrite."+table,)).fetchone()["relrowsecurity"]
            for role in ("anon", "authenticated"):
                assert not conn.execute("SELECT has_table_privilege(%s,%s,'SELECT,INSERT,UPDATE,DELETE') AS allowed",
                                        (role,"formation_ecrite."+table)).fetchone()["allowed"]
    if not os.getenv("CDPO_DOSSIER"):
        return
    from utils import enrolment as users, written_catalog, written_review, written_timing, written_exchange
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "02,03")
    code = secrets.token_urlsafe(27)
    directory = Path(os.environ["CDPO_DOSSIER"])
    catalog = written_catalog.import_exams(directory, code)
    assert set(written_catalog.import_exams(directory, code).values()) == {"unchanged"}
    for slug in catalog:
        day = users.today()
        login = secrets.token_hex(5)
        users.cohort_settings(login, day, day, day, ["written:"+slug])
        invitation = users.invite("Test", login, login)
        account = users.account(login, code=invitation)
        with db_runtime.learner_records() if scoped else nullcontext():
            initial, token = users.open_paper(account, slug)
            written_timing.start(login, token)
            event = dict(copy=initial["id"], event="save", action="save", version=1,
                         answers={str(k): "Texte test" for k in range(1,13)}, scratch={"1":"Privé"})
            written_timing.save(login, token, event)
            written_timing.save(login, token, dict(event, action="submit", event="submit", version=2))
        args = (slug, code, initial["id"])
        with db_runtime.learner_records(trainer=True) if scoped else nullcontext():
            view = lambda: written_review.read(*args)
            def change(action, **kw):
                written_review.write(*args, view()["version"], action, **kw)
            change("prepare", answers=list(event["answers"].values()))
            p = view()["request"]["modele_retour"]
            for g in p["grades"]:
                for c in g["criteria"]:
                    c.update(points=0, justification="Test")
                g["comment"] = "Test"
            p["opinion"] = dict.fromkeys(p["opinion"], "Test")
            assert written_exchange.validate_proposal(view()["request"], p) == 0
            change("import", text=exam.encode(p))
            for i, g in enumerate(p["grades"]):
                change("decide", index=i, grade=g, note="Interne")
            change("approve", opinion=p["opinion"])
            assert not exam.learner_copy(login, token)["marks"]
            change("publish")
        with db_runtime.learner_records() if scoped else nullcontext():
            visible = users.returned_papers(account)
            assert len(visible) == 1 and visible[0][0]["marks"]["12"]["score"] == 0
            assert not visible[0][0]["correction"]
