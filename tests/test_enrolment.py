from datetime import date, timedelta
from pathlib import Path
import pytest
from utils import enrolment as db, written_exam as exam


@pytest.fixture
def roster(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "training.sqlite"))
    return populate()


def populate():
    today = db.today()
    db.cohort_settings(
        "CDPO", today, today + timedelta(days=2), today + timedelta(days=5), ["pre", "written:n3"]
    )
    with exam._db(True) as run:
        run(
            "INSERT INTO written_exams VALUES(?,?,?,?,?,?)",
            (
                "n3",
                "Cas écrit",
                180,
                exam.encode([{"number": 1, "points": 5}]),
                exam.encode([{"model": "privé"}]),
                exam.digest("staff"),
            ),
        )
    return db.invite("Camille", "Camille", "CDPO")


def test_access_calendar_and_revocation(roster):
    code = roster
    assert not db.account("camille", code="incorrect")
    with pytest.raises(ValueError):
        db.invite("Autre", "CAMILLE", "CDPO")
    a = db.account("camille", code=code)
    assert a["activities"] == {"pre", "written:n3"}
    assert (
        db.account("camille", revision=a["revision"], day=db.today() + timedelta(days=3))["activities"]
        == set()
    )
    assert db.account("camille", code=code, day=db.today() + timedelta(days=6)) is None
    db.change_access("camille", a["revision"], "disable")
    assert not db.account("camille", revision=a["revision"]) and not db.account("camille", code=code)
    row = db.accounts("CDPO")[0]
    new = db.change_access("camille", row["revision"], "renew")
    assert db.account("camille", code=new) and not db.account("camille", code=code)
    assert not db.account("camille", revision=a["revision"])


def test_paper_follows_account_and_published_results_survive_closure(roster):
    a = db.account("camille", code=roster)
    assert exam.issue("n3", "staff", "camille", [15]) is None
    p, token = db.open_paper(a, "n3")
    assert p["limits"] == [15] and not p["correction"]
    assert db.open_paper(a, "n3")[0]["id"] == p["id"]
    exam.save_copy(
        "camille",
        token,
        dict(
            copy=p["id"], version=0, event="submission", action="submit", answers={"1": "A"}, scratch={}
        ),
    )
    exam.grade("n3", "staff", p["id"], 1, {"1": {"score": 4, "comment": "OK"}}, True)
    with pytest.raises(exam.ExamError):
        exam.issue("n3", "staff", "camille", [30])
    group = db.cohorts()[0]
    db.cohort_settings(
        "CDPO", db.today(), db.today(), db.today() + timedelta(days=1), [], group["revision"]
    )
    closed = db.account("camille", code=roster)
    with pytest.raises(ValueError):
        db.open_paper(closed, "n3")
    assert db.returned_papers(closed)[0][0]["marks"]["1"]["score"] == 4
    other = db.account("alex", code=db.invite("Alex", "alex", "CDPO"))
    assert not db.returned_papers(other)


@pytest.fixture
def login_app(monkeypatch, tmp_path, request):
    import streamlit as st

    st.cache_resource.clear()
    request.addfinalizer(st.cache_resource.clear)
    from streamlit.testing.v1 import AppTest
    from utils import learner_db, question_bank, database, session_db

    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "ui.sqlite"))
    monkeypatch.setenv("QUIZ_TRAINER_PASSWORD", "trainer-ui-only")
    for init in (
        database.init_quiz_history_db,
        learner_db.init_learner_db,
        question_bank.init_question_bank_db,
        session_db.init_session_db,
    ):
        init.cache_clear()
        request.addfinalizer(init.cache_clear)
    now = db.today()
    db.cohort_settings("Essai", now, now, now, [])
    path = str(Path(__file__).resolve().parents[1] / "app.py")

    def app():
        at = AppTest.from_file(path, default_timeout=45)
        at.secrets = {}
        at.run()
        assert not at.exception
        return at

    return app


def test_pilot_requires_an_explicit_code(login_app, monkeypatch):
    from secrets import token_urlsafe

    monkeypatch.delenv("QUIZ_LEARNER_CODE", raising=False)
    for default in (None, ""):
        if default is not None:
            monkeypatch.setenv("QUIZ_LEARNER_CODE", default)
        at = login_app()
        assert at.text_input(key="login_learner_code") and at.text_input(key="login_trainer_password")
        assert not any(field.label == "Code d’accès au pilote" for field in at.text_input)
        assert not any(button.label == "Entrer dans le pilote" for button in at.button)

    code = token_urlsafe()
    monkeypatch.setenv("QUIZ_LEARNER_CODE", code)
    at = login_app()
    next(field for field in at.text_input if field.label == "Code d’accès au pilote").input(code)
    next(button for button in at.button if button.label == "Entrer dans le pilote").click().run()
    assert not at.exception and at.session_state.pilot_authenticated
    assert at.session_state.learner["email"] == db.PILOT


def test_streamlit_invite_login_and_revoke(login_app):
    staff = login_app()
    staff.text_input(key="login_trainer_password").input("trainer-ui-only")
    next(b for b in staff.button if b.label == "Entrer comme formateur").click().run()
    next(r for r in staff.radio if r.label == "Espace de travail").set_value("Mes stagiaires").run()
    next(r for r in staff.text_input if r.label == "Nom du stagiaire").input("Aya")
    next(r for r in staff.text_input if r.label == "Email ou identifiant du stagiaire").input("aya")
    next(b for b in staff.button if b.label == "Créer l’invitation").click().run()
    assert not staff.exception
    code = staff.code[-1].value.splitlines()[-1].split()[-1]
    learner = login_app()
    learner.text_input(key="login_learner_email").input("aya")
    learner.text_input(key="login_learner_code").input(code)
    next(b for b in learner.button if b.label == "Entrer comme apprenant").click().run()
    assert not learner.exception and any(
        h.value == "Mes résultats et restitutions" for h in learner.subheader
    )
    next(b for b in staff.button if b.label == "Désactiver l’accès").click().run()
    learner.run()
    assert not learner.exception and learner.text_input(key="login_learner_email")


def test_new_writtens_in_actual_login_shell(login_app, monkeypatch):
    """Affiliation via the existing app, not an independent prototype login."""
    from utils import written_catalog
    import os
    import secrets
    if not os.getenv("CDPO_DOSSIER"):
        pytest.skip("External dossier required")
    monkeypatch.setenv("CDPO_RECETTE", "1")
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "02,03")
    monkeypatch.setenv("QUIZ_RESUME_ENABLED", "1")
    staff_code = secrets.token_urlsafe(27)
    slugs = written_catalog.import_exams(os.environ["CDPO_DOSSIER"], staff_code)
    db.cohort_settings("Essai", db.today(), db.today(), db.today(),
                       ["written:" + slug for slug in slugs], 1)
    invitation = db.invite("Participante", "test-cdpo", "Essai")
    trainee = login_app()
    trainee.text_input(key="login_learner_email").input("test-cdpo")
    trainee.text_input(key="login_learner_code").input(invitation)
    next(b for b in trainee.button if b.label == "Entrer comme apprenant").click().run()
    assert not trainee.exception and len(next(s for s in trainee.selectbox if s.label=="Mon épreuve").options) == 2
    next(b for b in trainee.button if b.label == "Démarrer les 3 heures").click().run()
    assert not trainee.exception and len(trainee.get("component_instance")) == 1
    staff = login_app()
    staff.text_input(key="login_trainer_password").input("trainer-ui-only")
    next(b for b in staff.button if b.label == "Entrer comme formateur").click().run()
    next(r for r in staff.radio if r.label == "Espace de travail").set_value("Copies à corriger").run()
    next(t for t in staff.text_input if t.label == "Code formateur de l’épreuve").input(staff_code)
    next(b for b in staff.button if b.label == "Accéder aux copies").click().run()
    assert not staff.exception and any("Aucune copie remise" in i.value for i in staff.info)
    db.change_access("test-cdpo", 1, "disable")
    trainee.run()
    assert not trainee.exception and trainee.text_input(key="login_learner_email")
