"""Synthetic and credential-free tests of the trainer-only aggregate."""
from contextlib import nullcontext
import json

import pytest

from utils import training_review as review, booklets_ui as ui, db_runtime as db


def copies(n=5):
    group = []
    for i in range(n):
        qs = []
        for j in range(1, 81):
            choice = ("A", "A", "Je ne sais pas encore", "Sans réponse", "D")[i % 5] if j == 1 else "D"
            qs.append(dict(number=j, context="PRIVATE_contexte", question=f"PRIVATE_{j} ?",
                           options=["Un", "Deux", "Trois", "Option PRIVATE très longue"],
                           correct="D", answer=choice, points=int(choice == "D"),
                           domain="Domaine 1", subdomain="PRIVATE_theme",
                           explanation=f"PRIVATE_{i}", reference="PRIVATE_source"))
        group.append(dict(login=f"PRIVATE_{i}", finished_at="2026-12-19T10:00:00Z", quiz_id=123456,
                          quiz_title="CDPO – Examen blanc QCM · Série 2 (PRIVATE)", attempt_id=i+1,
                          max_score=80, score=sum(q["points"] for q in qs), questions=qs))
    return group


def test_restricted_aggregate_and_local_choice_counts():
    result, local = review.analyse(copies())
    encoded = json.dumps(result, ensure_ascii=False)
    assert all(x not in encoded for x in ("PRIVATE", "123456", "2026-12", "Série 2", "A ×", '"D"', "login"))
    assert result["consigne_agent"]["validation_humaine_obligatoire"]
    assert result["effectif"] == 5 and result["petit_effectif"]
    assert result["priorites_explication"] == [1]
    assert len(result["questions"]) == 80
    q = result["questions"][0]
    assert (q["bonnes_reponses"], q["erreurs"], q["abstentions"], q["sans_reponse"]) == (1, 2, 1, 1)
    assert q["effectifs_distracteurs"] == [2, 0, 0]
    assert q["reussite_pct"] == 20.0 and q["reussite_hors_abstentions_et_vides_pct"] == 33.3
    assert local[0]["Distracteurs choisis"] == "A × 2"
    assert result["longueur"]["alerte"] and result["longueur"]["repere_equiprobable_pct"] == 25.0


def test_blanks_missing_feedback_and_ties():
    group = copies(3)
    for c in group:
        c["score"] = 0
        for q in c["questions"]:
            q.update(answer="Sans réponse", points=0, options=["Un", "Deux", "Cinq", "Sept"], reference="")
    group[0]["questions"][0]["explanation"] = None
    result, _ = review.analyse(group)
    assert result["copies_sans_choix"] == 3 and result["reussite_pct"] == 0
    assert not result["longueur"]["alerte"] and result["longueur"]["taux_pct"] is None
    first = result["questions"][0]
    assert first["explication_incomplete"] and first["reference_absente"]
    assert first["reussite_hors_abstentions_et_vides_pct"] is None
    assert first["erreurs"] == 0 and first["sans_reponse"] == 3


def test_three_choices_distractor_threshold():
    group = copies(10)
    for c in group:
        for q in c["questions"]:
            q.update(options=["Un", "Deux", "Trois"], correct="C", answer="C" if q["points"] else q["answer"])
    result, _ = review.analyse(group)
    assert not result["petit_effectif"] and result["longueur"]["repere_equiprobable_pct"] == 33.3
    assert "Relire les distracteurs" in result["questions"][1]["pistes"]
    assert "Relire les distracteurs" not in result["questions"][0]["pistes"]


@pytest.mark.parametrize("bad", [
    lambda g:g.clear(), lambda g:g.pop(), lambda g:g[0].update(login=g[1]["login"]),
    lambda g:g[0].update(attempt_id=g[1]["attempt_id"]), lambda g:g[0].update(quiz_id=2),
    lambda g:g[0].update(quiz_title="CDPO Examen blanc autre série"), lambda g:g[0].update(score=12),
    lambda g:g[0].update(questions=[]), lambda g:g[0]["questions"][1].update(context="PRIVATE_CHANGED"),
    lambda g:g[0]["questions"][1].update(reference="PRIVATE_CHANGED"),
    lambda g:g[0]["questions"][1].update(answer="PRIVATE_CHANGED"),
    lambda g:g[0]["questions"][1].update(correct="C"),
])
def test_fail_closed(bad):
    group = copies(3)
    bad(group)
    with pytest.raises(ValueError) as err:
        review.analyse(group)
    assert "PRIVATE" not in str(err.value)


def test_trainer_guard_and_download(monkeypatch):
    monkeypatch.setenv("QA_BOOKLETS_V243", "1")
    monkeypatch.setattr(ui.st, "session_state", {"trainer_proof": True})
    with db.learner_records(trainer=False), pytest.raises(PermissionError):
        review.render(copies())
    downloaded = []
    monkeypatch.setattr(ui.st, "expander", lambda *a, **k:nullcontext())
    for method in ("caption", "info", "warning", "write", "dataframe"):
        monkeypatch.setattr(ui.st, method, lambda *a, **k:None)
    monkeypatch.setattr(ui.st, "download_button", lambda label, data, **kw:downloaded.append((data, kw)))
    with db.learner_records(trainer=True):
        review.render(copies(2))
        assert not downloaded
        review.render(copies(3))
    assert len(downloaded) == 1
    data, kw = downloaded[0]
    assert b"PRIVATE" not in data and json.loads(data)["effectif"] == 3
    assert kw["mime"] == "application/json"


def test_suppress_small_secondary_denominator():
    group = copies(3)
    result, _ = review.analyse(group)
    first = result["questions"][0]
    assert first["reussite_hors_abstentions_et_vides_pct"] is None
    assert first["reussite_pct"] == 0


def test_collective_sqlite_delivery(monkeypatch, tmp_path):
    """Run the actual grouped loader, PDF and local JSON via disposable SQLite."""
    from utils import enrolment, learner_db as records, qcm80
    monkeypatch.setenv("QA_BOOKLETS_V243", "1")
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "synthetic.sqlite"))
    monkeypatch.setattr(ui.st, "session_state", {"trainer_proof": True})
    monkeypatch.setattr(ui.st, "expander", lambda *a, **k:nullcontext())
    for method in ("caption", "info", "warning", "write", "dataframe"):
        monkeypatch.setattr(ui.st, method, lambda *a, **k:None)
    files = {}
    monkeypatch.setattr(ui.st, "download_button", lambda label, data, **kw:files.update({kw["mime"]:data}))
    group = "PRIVATE_group"
    names = {f"demo-{i}": f"PRIVATE_{i}" for i in range(3)}
    title = "CDPO · Examen blanc QCM · Série 2 PRIVATE"
    deck = dict(questions=[dict(type="single_choice", domain="Domaine 1", subdomain="Principes RGPD",
                                question=f"PRIVATE {i} ?", options=["Un","Deux","Trois","PRIVATE quatre"],
                                correct_answer="D", explanation="PRIVATE feedback",
                                reference="PRIVATE source") for i in range(80)],
                quiz_title=title, training_scope="CDPO")
    records.init_learner_db.cache_clear()
    try:
        day = enrolment.today()
        enrolment.cohort_settings(group, day, day, day, [])
        with db.learner_records():
            for login, name in names.items():
                enrolment.invite(name, login, group)
                owner = records.create_or_get_learner(name, login, group)["id"]
                attempt = records.start_attempt(owner, 5, title)
                answers = qcm80.grade(deck, {"0":"D", "1":"B"})
                records.submit_graded_attempt(attempt, owner, title, answers, lambda v:"-")
        with db.learner_records(trainer=True):
            rows = ui.source.list_copies(group, list(names))
            assert len(rows) == 3
            ui._deliver(ui._GROUP, names, rows, group, {}, None)
        assert files["application/pdf"].startswith(b"%PDF-")
        blob = files["application/json"]
        assert b"PRIVATE" not in blob and b"demo-" not in blob
        data = json.loads(blob)
        assert data["questions"][0]["bonnes_reponses"] == 3
        assert data["questions"][1]["erreurs"] == 3
    finally:
        records.init_learner_db.cache_clear()
