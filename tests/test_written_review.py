"""Private acceptance against the signed-off delivery, never live papers or a hosted database."""
import json
import os
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import secrets

import pytest

from utils import enrolment as users, written_exam as db, written_review as review
from utils import written_catalog, written_receipt, written_timing as clock


def test_archive_labels_only_change_trainer_display():
    from utils.written_labels import trainer_labels
    rows = [{"slug": slug, "title": title} for slug, title in (
        ("cdpo-ecrit-02-v1", "Premier"), ("cdpo-ecrit-03-v1", "Second"),
        ("cdpo-red-02-test", "Actuel"), ("another-course", "Autre"))]
    original = deepcopy(rows)
    labels = trainer_labels(rows)
    assert list(labels.items()) == [
        ("cdpo-red-02-test", "Actuel"), ("another-course", "Autre"),
        ("cdpo-ecrit-02-v1", "Archive · Premier"), ("cdpo-ecrit-03-v1", "Archive · Second")]
    assert rows == original


@pytest.mark.parametrize("mode", ["manual", "timeout"])
def test_receipt_downloads_are_trainer_only(mode):
    """Public CI: exercise both screens with fictional data, no backend or private lot."""
    from streamlit.testing.v1 import AppTest

    questions = [dict(number=i, title=f"Cas {i}", context="Exposé fictif", task="Question",
                      domain="A", points=10 if i in (1, 6, 8) else 5,
                      exam_id="test", subject_hash="a"*64, question_id=f"q{i}") for i in range(1, 13)]
    subject = dict(exam_id="test", subject_hash="a"*64, questions=[
        dict(case_id=q["question_id"], max_points=q["points"]) for q in questions])
    exam = dict(title="Fictif", questions=questions, correction={"subject": subject})
    paper = dict(id="test-paper", state="submitted", started_at=1735689600, deadline=1735700400,
                 submitted_at="2025-01-01T03:00:00+00:00", submission_mode=mode,
                 answers={str(i): "Réponse test" for i in range(1, 13)})

    def screen(view):
        app = AppTest.from_string("""
import streamlit as st
from utils import written_ui as ui
exam, paper, view = st.session_state["fixture"]
if view == "trainer":
    ui._trainer_exports(exam, paper)
elif view == "results":
    ui.report(dict(paper, title=exam["title"], questions=exam["questions"]))
else:
    ui._timed_exam({}, "", dict(paper, title=exam["title"], questions=exam["questions"]))
""", default_timeout=20)
        app.session_state["fixture"] = (exam, paper, view)
        app.run()
        assert not app.exception
        return app

    pending = screen("learner")
    assert "Copie verrouillée" in pending.success[0].value
    assert pending.info[0].value == "En attente de correction."
    assert not pending.get("download_button")
    assert len(screen("trainer").get("download_button")) == 2
    paper.update(state="published", opinion=dict.fromkeys(written_receipt.OPINION, "Avis"),
                 marks={str(i): dict(score=1, comment="Retour", criteria=[]) for i in range(1, 13)})
    for view in ("learner", "results"):
        page = screen(view)
        assert not page.get("download_button")
        assert page.metric[0].value == "12 / 75"
        assert len(page.expander) == 12
    assert len(screen("trainer").get("download_button")) == 3


@pytest.fixture(params=["02", "03"])
def case(request, monkeypatch, tmp_path):
    if not os.environ.get("CDPO_DOSSIER"):
        pytest.skip("Approved external dossier required")
    root = Path(os.environ["CDPO_DOSSIER"])
    n = request.param
    directory = root / "04_Tests" / ("Sujet_" + n)
    source = json.loads(next(directory.glob("COPIE*.json")).read_text(encoding="utf-8"))
    proposal = json.loads(next(directory.glob("REVUE*.json" if n == "02" else "PROPOSITION*.json")).read_text(encoding="utf-8"))
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "test.sqlite"))
    monkeypatch.setenv("CDPO_RECETTE", "1")
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "02,03")
    code = secrets.token_urlsafe(27)
    slugs = written_catalog.import_exams(root, code)
    slug = next(s for s in slugs if s.startswith("cdpo-red-" + n))
    login = "learner-" + secrets.token_hex(4)
    today = users.today()
    users.cohort_settings(login, today, today, today, ["written:" + slug])
    account = users.account(login, code=users.invite("Test", login, login))
    ident = source["attempt_id"]
    # Preserve the exact fictitious attempt and timestamps. Do NOT rebind a proposal.
    with monkeypatch.context() as m:
        m.setattr(secrets, "token_hex", lambda _: ident)
        initial, token = users.open_paper(account, slug)
    assert initial["id"] == ident
    now = [datetime.fromisoformat(source["started_at"].replace("Z", "+00:00")).timestamp()]
    monkeypatch.setattr(clock, "_now", lambda: now[0])
    clock.start(login, token)
    now[0] = datetime.fromisoformat(source["submitted_at"].replace("Z", "+00:00")).timestamp()
    answers = {str(r["number"]): r["answer"] for r in source["answers"]}
    clock.save(login, token, dict(copy=ident, version=1, event="submit", action="submit", answers=answers,
                                  scratch={"1": "NON_EXPORTABLE"}, flags=[2, 8]))
    args = (slug, code, ident)
    read = lambda: review.read(*args)
    def write(action, **kw):
        review.write(*args, read()["version"], action, **kw)
    return dict(n=n, account=account, read=read, write=write, args=args, proposal=proposal, source=source,
                answers=list(answers.values()), learner=lambda: db.learner_copy(login, token))


def test_assisted_complete_and_publish(case):
    read, write, args, prop = (case[k] for k in ("read", "write", "args", "proposal"))
    expected = 57 if case["n"] == "02" else 0
    exam = db.staff_exam(*args[:2])
    student = case["learner"]
    assert student()["state"] == "submitted"
    assert not student()["scratch"] and not student()["correction"]
    assert "NON_EXPORTABLE" not in db.encode(written_receipt.final_copy(student()))
    assert not set(db.staff_copy(*args)).intersection({"scratch", "flags"})
    with pytest.raises(db.ExamError):
        db.grade(*args, read()["version"], {}, True)
    with pytest.raises(db.ExamError):
        review.read(args[0], "invalid", args[2])
    with pytest.raises(db.ExamError):
        review.read(args[0], args[1], "not-this-paper")
    write("prepare", answers=case["answers"])
    packet = read()["request"]
    assert packet["modele_retour"]["reference"] == prop["reference"]
    assert not any(key in db.encode(packet) for key in ("NON_EXPORTABLE", "submitted_at", "attempt_id", "candidate_code"))
    v = read()["version"]
    with pytest.raises(db.ExamError, match="demande destinée au Coach"):
        write("import", text=db.encode(packet))
    with pytest.raises(db.ExamError):
        write("import", text="{")
    assert read()["version"] == v
    write("import", text=db.encode(prop))
    write("import", text=db.encode(prop))
    assert read()["version"] == v + 1 and read()["proposed_total"] == expected
    assert read()["working_total"] is None and read()["final_total"] is None
    assert not any(read()["review"]["decisions"])
    with pytest.raises(db.ExamError):
        write("approve", opinion=prop["opinion"])
    with pytest.raises(db.ExamError):
        write("replace", index=0, grade=prop["grades"][0], note="")
    for i, g in enumerate(prop["grades"]):
        write("decide", index=i, grade=g, note="PRIVE")
    assert read()["working_total"] == expected and read()["final_total"] is None
    with pytest.raises(db.ExamError):
        write("approve", opinion=dict(prop["opinion"], gaps=""))
    write("approve", opinion=prop["opinion"])
    assert read()["final_total"] == expected
    assert student()["marks"] is None and "opinion" not in student()
    grid = review.export_grid(exam, read())
    assert grid["final_total"] == expected and grid["total"] == expected
    # Reading an exported approval never counts as permission to publish.
    write("resume", text=db.encode(grid))
    assert read()["final_total"] is None
    write("approve", opinion=prop["opinion"])
    changed = deepcopy(prop["grades"][7])
    changed["comment"] = "AVIS RETENU"
    write("save", index=7, grade=changed, note="PRIVE")
    assert not read()["review"]["decisions"][7] and read()["final_total"] is None
    with pytest.raises(db.ExamError):
        write("publish")
    write("decide", index=7, grade=changed, note="PRIVE")
    assert read()["review"]["decisions"][7]["status"] == "amended"
    write("replace", index=7, grade=changed, note="PRIVE")
    assert read()["review"]["decisions"][7]["status"] == "replaced"
    assert read()["review"]["proposal"] == prop
    write("approve", opinion=prop["opinion"])
    write("publish")
    with pytest.raises(db.ExamError):
        write("publish")
    result = student()
    assert result["state"] == "published" and result["correction"] is None
    assert "PRIVE" not in db.encode(result) and "model_answer" not in db.encode(result)
    assert result["marks"]["8"]["comment"] == "AVIS RETENU"
    assert len(users.returned_papers(case["account"])) == 1
    assert sum(v[0] for v in written_receipt.domains(result).values()) == expected
    assert "PRIVE" not in written_receipt.printable(result, result=True)
    from utils.written_ui import progress
    summary, details = progress(result)
    assert summary["percentage"] == (76 if expected else 0) and len(details) == 12


def test_manual_concurrent_and_escaped_feedback(case):
    read, write, args = case["read"], case["write"], case["args"]
    original = read()
    for i, grade in enumerate(original["grades"]):
        for c in grade["criteria"]:
            c["points"] = 0
        grade["comment"] = "<script>alert(1)</script>"
        write("decide", index=i, grade=grade, note="PRIVE")
    with pytest.raises(db.ExamError):
        review.write(*args, original["version"], "opinion", opinion={})
    assert not read()["review"]["proposal"] and not read()["request"]
    grid = review.export_grid(db.staff_exam(*args[:2]), read())
    assert grid["schema"] == "qa.cdpo.correction.v1"
    write("resume", text=db.encode(grid))
    write("approve", opinion=case["proposal"]["opinion"])
    assert read()["final_total"] == 0
    write("opinion", opinion=dict(read()["opinion"], summary="Avis révisé"))
    assert not read()["review"]["approval"]
    write("approve", opinion=read()["opinion"])
    write("publish")
    raw = written_receipt.printable(case["learner"](), result=True)
    assert "<script>" not in raw and "&lt;script&gt;" in raw and "PRIVE" not in raw


def test_redaction_invalidates_previous_reference_and_import_is_atomic(case):
    read, write, prop = case["read"], case["write"], case["proposal"]
    write("prepare", answers=["texte expurgé"] + case["answers"][1:])
    assert case["learner"]()["answers"]["1"] == case["answers"][0]
    with pytest.raises(db.ExamError, match="référence"):
        write("import", text=db.encode(prop))
    write("prepare", answers=case["answers"])
    v = read()["version"]
    for field in ("reference", "exam_id", "score", "citation", "duplicate"):
        wrong = deepcopy(prop)
        items = wrong["grades"][0]["criteria"]
        if field in ("reference", "exam_id"):
            wrong[field] = "e" * 64
        elif field == "score":
            items[0]["points"] = 100
        elif field == "citation":
            items[0]["excerpt"] = "texte absent de cette copie"
        else:
            items[0]["id"] = items[1]["id"]
        with pytest.raises(db.ExamError):
            write("import", text=db.encode(wrong))
    assert read()["version"] == v
    write("import", text=db.encode(prop))
    different = deepcopy(prop)
    different["grades"][0]["comment"] += " Nouveau."
    with pytest.raises(db.ExamError, match="autre proposition"):
        write("import", text=db.encode(different))
    assert read()["review"]["proposal"] == prop


def test_app_shell_results_are_private_until_publication(case, request):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    from utils import learner_db, question_bank, database, session_db

    st.cache_resource.clear()
    request.addfinalizer(st.cache_resource.clear)
    for init in (database.init_quiz_history_db, learner_db.init_learner_db,
                 question_bank.init_question_bank_db, session_db.init_session_db):
        init.cache_clear()
        request.addfinalizer(init.cache_clear)
    login = case["account"]["login"]
    access = users.change_access(login, case["account"]["revision"], "renew")
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=45)
    app.secrets = {}
    app.run()
    app.text_input(key="login_learner_email").input(login)
    app.text_input(key="login_learner_code").input(access)
    next(b for b in app.button if b.label=="Entrer comme apprenant").click().run()
    next(r for r in app.radio if r.label=="Navigation").set_value("Mes résultats et restitutions").run()
    assert not app.exception and not any(m.label == "Score global" for m in app.metric)
    prop, write = case["proposal"], case["write"]
    write("prepare", answers=case["answers"])
    write("import", text=db.encode(prop))
    for i, g in enumerate(prop["grades"]):
        write("decide", index=i, grade=g, note="PRIVE")
    write("approve", opinion=prop["opinion"])
    app.run()
    assert not app.exception and not any(m.label == "Score global" for m in app.metric)
    write("publish")
    app.run()
    assert not app.exception
    percent = 76 if case["n"]=="02" else 0
    assert float(next(m.value for m in app.metric if m.label=="Score global").rstrip("%")) == percent
    next(r for r in app.radio if r.label=="Affichage").set_value("Vue par tentative").run()
    assert not app.exception and len(next(s for s in app.selectbox if s.label=="Choisir une tentative à afficher").options)==1
    assert any(m.label=="Note publiée" for m in app.metric)
    assert not app.get("download_button")
