from utils import training_tools as t, item_check as m
from types import SimpleNamespace
import pytest


def test_practice_rejects_mixed_and_assessment():
    q=dict(question_set_type="Entraînement",training_scope="CDPO",questions=[dict(training_scope="CDPO")])
    assert t.practice_scope(q)=="CDPO"
    assert t.practice_scope(dict(q,quiz_title="Pré-assessment"))==""
    assert t.practice_scope(dict(q,quiz_title="Examen blanc"))==""
    assert t.practice_scope(dict(q,questions=q["questions"]*80))==""
    assert t.practice_scope(dict(q,questions=[dict(training_scope="DPO")]))==""
    assert t.practice_scope(dict(q,training_scope="../Autre"))==""
    assert t.practice_scope(dict(q,question_set_type="Examen blanc"))==""
    assert not t.practice_scope(None)


def test_scoped_resource(tmp_path,monkeypatch):
    monkeypatch.setenv("QA_RESOURCES_DIR",str(tmp_path))
    (tmp_path/"CDPO").mkdir()
    (tmp_path/"CDPO"/"P20_Participant.html").write_bytes(b"demo")
    assert t.resource("CDPO","P20_Participant.html")==b"demo"
    assert t.resource("other","P20_Participant.html") is None
    assert t.resource("CDPO","../Pretest.json") is None
    assert t.resource("../CDPO","P20_Participant.html") is None


def test_controls_do_not_overwrite_sources():
    a=dict(type="single_choice",question="Où vérifier le contrat ?",options=["A"*35,"B"*33,"C"],correct_answer="A",
           learning_objective="Établir le périmètre du contrat")
    b=dict(a,options=list(reversed(a["options"])),correct_answer="C")
    counts,rows=m.check(dict(questions=[a,b,dict(b,question="Quel justificatif complémentaire ?")]))
    assert counts["Énoncé"]==1 and counts["Objectif"]==2 and counts["Options réordonnées"]==2
    assert counts["items"]==3 and counts["long"]==3
    assert rows[0]["Énoncé"]=="Lot Q01"
    assert b["correct_answer"]=="C"


def test_access_closed_or_draft(monkeypatch):
    from utils import database
    monkeypatch.setenv("QA_TRAINING_V245","1")
    monkeypatch.setattr(database,"load_quiz",lambda _:pytest.fail("unauthorized load"))
    for acts,drafts,num in [([],[],20),(["quiz:1"],["quiz:2"],20),(["quiz:1"],[],80)]:
        t.selected_practice({"activities":acts},{"id":1,"question_count":num},drafts)
