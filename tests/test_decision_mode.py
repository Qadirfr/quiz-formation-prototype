"""Opt-in practice decisions; no real questions, people or data sources."""
import copy
import csv
import io
import json

import pytest

from utils import atelier_ui as a, domain_player as reader, decision_mode as d
from utils import table_import, decision_tools, resume_ui, choice_evaluation


def form():
    q = dict(type="single_choice", question="Lequel ?", options=["Un","Deux","Trois"],
             correct_answer="B", feedbacks={"A":"faux","B":"bien","C":"à reprendre"},
             explanation="Explication privée", domain="Test", points=1)
    return dict(training_scope="CDPO",quiz_title="Entraînement",questions=[q,dict(q,question="Et ici ?")])


def enabled():
    q = form()
    q["questions"][0]["decision"] = dict(confidence=True, justification="text", required=True,
                                         reflection="Après la correction seulement.")
    return d.prepare(q)


def validate_file(payload,name):
    f = io.BytesIO(payload)
    f.name = name
    quiz = table_import.read_quiz_table(f)
    assert table_import.validate_imported_quiz(quiz)["valid"]
    return quiz


def test_ingestion_and_generation():
    base=form()
    original=copy.deepcopy(base)
    assert not d.has_decisions(base)
    assert reader.reader(base) is None
    prepared=d.prepare(base,confidence_for_all=True)
    assert base==original and not d.has_decisions(base)
    assert all(q["decision"]["confidence"] for q in prepared["questions"])
    base["training_scope"]="ISO27001"
    base["questions"][0]["decision"]={"confidence":True}
    q=validate_file(json.dumps(base).encode(),"test.json")
    assert reader.reader(q)=="atelier"
    assert a.workshop_layout(q)["scope"]=="ISO27001"
    assert "decision" not in q["questions"][1]
    direct=validate_file(decision_tools.template(),"test.csv")
    assert reader.reader(direct)=="atelier"
    assert [r["decision"]["justification"] for r in direct["questions"]]==["choice","text"]
    assert d.validate_response(direct["questions"][0]["decision"],dict(confidence="high",justification=0))["justification"]==0
    assert a._mark(direct["questions"][0],reader.public_questions(direct["questions"])[0],
                   dict(unknown=False,values=[1],decision=dict(confidence="high",justification=0)),
                   choice_evaluation.evaluate_choice)["decision"]["justification"]=="La fréquence annoncée"


def test_excel():
    from openpyxl import Workbook
    w=Workbook()
    for row in csv.reader(io.StringIO(decision_tools.template().decode("utf-8-sig")),delimiter=";"):
        w.active.append(row)
    buffer=io.BytesIO()
    w.save(buffer)
    assert validate_file(buffer.getvalue(),"test.xlsx")["questions"]==validate_file(decision_tools.template(),"test.csv")["questions"]


@pytest.mark.parametrize("cfg", [
    {},dict(confidence=1),dict(justification="other"),dict(confidence=False),dict(required=True),
    dict(justification="choice", arguments=["un"," UN "]),dict(justification="choice",arguments=[True,False]),
    dict(justification="text",arguments=["a","b"]),dict(confidence=True,score=2),dict(prompt="x"*401)
])
def test_bad_options(cfg):
    with pytest.raises(ValueError):
        d.validate_config(cfg)


@pytest.mark.parametrize("extra", [
    {},dict(confidence="high"),dict(confidence="medium",justification=" \t "),
    dict(confidence=True,justification="abc"),dict(confidence="low",justification="x"*601),
    dict(confidence="low",justification=2),dict(confidence="high",justification="abc",score=1)
])
def test_bad_responses(extra):
    q=enabled()["questions"][0]
    with pytest.raises(ValueError):
        a._mark(q,reader.public_questions([q])[0],dict(unknown=False,values=[1],decision=extra),
                choice_evaluation.evaluate_choice)


def test_quiz_isolation():
    for changes in (dict(question_set_type="Examen blanc"),dict(quiz_title="Pré-assessment"),
                    dict(quiz_title="Évaluation préalable"),dict(training_scope="")):
        with pytest.raises(ValueError):
            d.prepare(dict(form(),**changes),confidence_for_all=True)
    q=form()
    q["questions"]*=40
    with pytest.raises(ValueError):
        d.prepare(q,confidence_for_all=True)
    q=enabled()
    q["questions"][0]["type"]="true_false"
    assert reader.reader(q)=="invalid"
    q=enabled()
    q["questions"][0]["question_set_type"]="Examen blanc"
    assert reader.reader(q)=="invalid"


def test_no_feedback_leak_and_single_commit(monkeypatch):
    form=enabled()
    qs=form["questions"]
    public=a.public_deck(qs,False)
    assert "Après la correction" not in repr(public)
    assert "Explication privée" not in repr(public)
    assert "decision" not in public[1]
    version=reader.question_version(public)
    p=dict(attempt_id=3,entries={},revision=0)
    state=dict(marks={})
    def checkpoint(progress,owner,patch,pos):
        assert owner==25 and pos==1
        progress["entries"].update(patch)
        progress["revision"]+=1
    monkeypatch.setattr(resume_ui,"checkpoint",checkpoint)
    def event(action,**args):
        return a.process(dict(action=action,attempt_id=3,version=version,request="test",**args),
                         state,qs,public,choice_evaluation.evaluate_choice,
                         version=version,attempt_id=3,progress=p,learner_key=25)
    answer=dict(unknown=False,values=[0],decision=dict(confidence="high",justification="Voilà <b>un fait</b>."))
    event("mark",index=0,answer=answer)
    event("mark",index=0,answer=dict(answer,values=[1]))
    assert p["revision"]==1 and p["entries"]["0"]["values"]==[0]
    assert state["marks"]["0"]["decision"]["reflection"]=="Après la correction seulement."
    assert a._restore(p["entries"],qs,public,choice_evaluation.evaluate_choice)==state["marks"]
    with pytest.raises(ValueError):
        event("finish")
    event("mark",index=1,answer=dict(unknown=False,values=[1]))
    result=event("finish")
    assert result[2]=="B"
    records=resume_ui._grade_native(qs,result,choice_evaluation.evaluate_choice,True,None)
    assert [r["score"] for r in records]==[0,1]
    rows=[dict(question_snapshot_json=r["question"],user_answer_json=json.dumps(r["user_answer"]),
               question_index=r["question_index"],is_correct=r["is_correct"]) for r in records]
    assert d.read_record(rows[0])[2]["justification"]=="Voilà <b>un fait</b>."
    assert d.read_record(rows[1]) is None
    counts,urgent=d.confidence_summary(rows)
    assert urgent==[1] and counts["high"]==dict(total=1,right=0)
    assert "Voilà" not in str(qs)


def test_skip_without_fabricated_confidence():
    q=enabled()["questions"][0]
    public=reader.public_questions([q])[0]
    raw=dict(unknown=True,values=[])
    mark=a._mark(q,public,raw,choice_evaluation.evaluate_choice)
    assert not mark["ok"] and "decision" not in mark
    assert d.final_answer(q,raw,reader.UNKNOWN)==reader.UNKNOWN
    with pytest.raises(ValueError):
        a._mark(q,public,dict(raw,decision=dict(confidence="high")),choice_evaluation.evaluate_choice)



@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_decision_round_trip(backend, tmp_path, monkeypatch):
    from utils import db_runtime as db, learner_db as records, quiz_progress as draft
    import os
    import secrets
    database = os.environ.get("QUIZ_ACCESS_TEST_DSN")
    monkeypatch.setenv("APP_DATABASE_MODE", backend)
    if backend == "postgres":
        if not database:
            pytest.skip("Disposable quiz_access_ci only")
        monkeypatch.setenv("DATABASE_URL", database)
        with db.get_connection() as conn:
            assert conn.execute("SELECT current_database() AS name").fetchone()["name"] == "quiz_access_ci"
            if not conn.execute("SELECT to_regclass('formation_stagiaires.quiz_progress') AS t").fetchone()["t"]:
                pytest.skip("Install the test progress schema first")
    else:
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "decisions.db"))
    records.init_learner_db.cache_clear()
    quiz=enabled()
    label="test-decision-" + secrets.token_hex(4)
    activity="quiz:917"
    with db.learner_records():
        owner=records.create_or_get_learner("Test",label+"@example.invalid","Fictif")["id"]
        state=draft.begin(owner,activity,917,quiz)
        aid=state["attempt_id"]
        raw={"0":dict(unknown=False,values=[0],decision=dict(confidence="high",justification="Un fait.")),
             "1":dict(unknown=False,values=[1])}
        revision=draft.checkpoint(owner,aid,state["revision"],raw,1)
        restored=draft.begin(owner,activity,917,{"quiz_title":"Autre version"})
        assert restored["entries"] == raw and restored["quiz"]==quiz
        qs=quiz["questions"]
        shown=a.public_deck(qs,False)
        marks=a._restore(restored["entries"],qs,shown,choice_evaluation.evaluate_choice)
        version=reader.question_version(shown)
        answers=a.process(dict(action="finish",attempt_id=aid,version=version,request="test"),
                          dict(marks=marks),qs,shown,choice_evaluation.evaluate_choice,
                          version=version,attempt_id=aid)
        results=resume_ui._grade_native(qs,answers,choice_evaluation.evaluate_choice,True,None)
        for _ in range(2):
            records.submit_graded_attempt(aid,owner,quiz["quiz_title"],results,str,revision=revision)
        assert not draft.load(owner,aid,activity)
        assert records.get_learner_attempt(aid,owner)["score"]==1
    with db.learner_records(trainer=True):
        details=records.get_attempt_answers(aid)
        assert len(details)==2
        assert d.read_record(details[0])[2]["justification"]=="Un fait."
        assert d.confidence_summary(details)[1]==[1]
    records.init_learner_db.cache_clear()
