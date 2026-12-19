"""Synthetic fixtures only. No Supabase connection or real examination files."""
import json

import pytest

from utils.progress_model import build_payload


def _record(**kw):
    fields = dict(login="private-id", attempt_id=7, quiz_id=None,
                  quiz_title="CDPO Pré-assessment", finished_at="2026-03-04 10:00:00",
                  score=1, max_score=1, points=1, possible=1,
                  domain="1 · Principes", subdomain="Droit d’accès", token="raw-key",
                  answer="raw-answer", paper_key="raw-key")
    return dict(fields, **kw)


def _personal(quizzes=(), written=()):
    members = [{"name": "A", "login": "private-id", "paper_key": "raw-key"}]
    data = build_payload("Promo", members, quizzes, written, trainer=False)
    assert data["role"] == "learner" and len(data["people"]) == 1
    text = json.dumps(data, allow_nan=False)
    assert all(v not in text for v in ("private-id", "raw-answer", "raw-key", "other-id"))
    return data["people"][0]["attempts"]


@pytest.mark.parametrize("title,stage,unit", [
    ("CDPO Pre-assessment · Essai interactif", 0, "initial"),
    ("CDPO - ÉvaluationPréalable", 0, "initial"),
    ("Pre assessment CDPO 20", 0, "initial"),
    ("CDPO – Domaine 1 · Concepts", 1, "J1"),
    ("CDPO · Domaine 2 · Atelier de 40 cas", 1, "J2"),
    ("CDPO Domaine 3", 1, "J3"),
    ("CDPO · Journée 4 · Atelier de 40 cas", 1, "J4"),
    ("CDPO – Examen blanc QCM · Série 2 · 80 questions", 2, "qcm:888"),
])
def test_category_is_not_tied_to_database_ids(title, stage, unit):
    a, = _personal([_record(quiz_title=title, quiz_id=888)])
    assert (a["stage"], a["unit"]) == (stage, unit)
    assert a["details"] == [{"d": 0, "topic": "Droits des personnes", "got": 1, "total": 1}]


def test_cross_domain_labels_no_duplicate_or_redistributed_points():
    rows = [_record(domain=d, subdomain=t, points=v, score=1.5, max_score=3)
            for d, t, v in (("Domaine 2", "AIPD", 1), ("3 · Sécurité", "Objectif de l’AIPD", .5),
                            ("D3", "AIPD avant mise en service", 0))]
    a, = _personal(rows)
    assert [(r["d"], r["got"], r["total"]) for r in a["details"]] == [(1, 1, 1), (2, .5, 2)]
    assert a["max"] == 3 and a["score"] == 1.5
    b, = _personal(rows[:1])
    assert b["details"] == [] and b["score"] == 1.5


def test_private_scope_mixed_ticket_and_malformed_grades():
    a, = _personal([_record(), _record(login="other-id", quiz_title="CDPO Domaine 2"),
                    _record(attempt_id=8, quiz_title="Auditeur Domaine 1"),
                    _record(attempt_id=9, score=float("nan")), _record(attempt_id=10, score=2)])
    assert a["unit"] == "initial"
    with pytest.raises(PermissionError):
        build_payload("Promo", [{"login": "a"}, {"login": "b"}], [], [], trainer=False)


def test_published_written_is_sorted_by_publication_not_submission():
    first = _record(quiz_id="paper", quiz_title="CDPO · Sujet écrit",
                    state="published", published_at="2026-12-01T10:00:00Z",
                    finished_at="2026-11-29T10:00:00Z", score=0, points=0)
    second = dict(first, attempt_id=8, published_at="2026-12-01T09:00:00Z",
                  finished_at="2026-11-30T10:00:00Z", score=1, points=1)
    results = _personal([_record()], [first, second])
    assert [r["stage"] for r in results] == [0, 3, 3]
    assert [r["score"] for r in results] == [1, 1, 0]
    assert results[-1]["details"][0]["got"] == 0


def test_unpublished_no_grades_and_expiration_is_not_a_submission():
    base = _record(quiz_id="written", quiz_title="CDPO Écrit",
                   started_at="2020-03-01T10:00:00Z", deadline="2020-03-01T13:00:00Z",
                   finished_at=None, state="draft")
    for row in [base, dict(base, state="submitted"), dict(base, state="published")]:
        paper, = _personal(written=[row])
        assert paper["details"] == [] and paper["score"] is None and paper["max"] is None
        if row["state"] == "draft":
            assert paper["elapsed"] and paper["state"] == "draft"
        else:
            assert paper["state"] == "submitted"
    quiz, = _personal([_record(finished_at=None)])
    assert quiz["state"] == "draft" and quiz["score"] is None and not quiz["details"]


def test_no_notes_no_fake_participant_retries_stay_separate():
    roster = [{"login": "a", "name": "Alex"}, {"login": "b", "name": "Alex"}]
    report = build_payload("Promo", roster, [_record(login="a", attempt_id=i) for i in [3, 5]],
                           [], trainer=True, locked=True)
    assert report["writtenLocked"]
    a, b = report["people"]
    assert a["name"] != b["name"] and len(a["attempts"]) == 2 and b["attempts"] == []
