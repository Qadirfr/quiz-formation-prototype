"""Depuis app avec PYTHONPATH incluant app. Données de test exclusivement fictives."""
from hashlib import sha256
import json

import pytest
from streamlit.testing.v1 import AppTest
from utils import training_memo as memo


STUDENT = dict(role="learner", learner={"id": 8}, enrol_revision=42,
               learner_page_v21_4="Passer un quiz / s’entraîner",
               learner_training_mode_v23_perf="Quiz préparé")
APP = "import streamlit as st\nfrom utils.training_memo import render\nrender('test')"
HTML = b"<!doctype html><title>Index TEST</title>"


@pytest.fixture
def resources(tmp_path, monkeypatch):
    folder = tmp_path / "TEST"
    folder.mkdir()
    monkeypatch.setenv("QA_RESOURCES_DIR", str(tmp_path))
    (folder / "index.html").write_bytes(HTML)
    data = {"scope": "TEST", "version": 1, "html_sha256": sha256(HTML).hexdigest(),
            "topics": [{"domain": "D1", "title": "Territoire", "reflex": "Conseil A",
                        "reference": "Article 3", "articles": ["3"], "keywords": "établissement",
                        "links": [{"title": "CNIL · Art. 3", "url": "https://example.org/article3"}],
                        "guide": "Cahier de révision", "toolkit": "GDPR-TK-10",
                        "tip": "Suivre le parcours", "exercises": ["AT-123"]},
                       {"domain": "D2", "title": "Sécurité", "reflex": "Conseil B",
                        "articles": ["35"]}]}
    (folder / "memo.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def _app(**changes):
    app = AppTest.from_string(APP)
    for k, v in {**STUDENT, **changes}.items():
        app.session_state[k] = v
    app.run()
    assert not app.exception
    return app


@pytest.mark.parametrize("changes", [
    {"role": None}, {"role": "trainer"}, {"learner": None}, {"enrol_revision": None},
    {"learner_page_v21_4": "Bilan"}, {"learner_training_mode_v23_perf": "Examen écrit"},
    {"learner_training_mode_v23_perf": "Session dirigée"},
    {"active_attempt_id": 8}, {"_learner_progress": {"exam": True}}, {"cdpo_pilot_attempt": 10}
])
def test_closed(resources, changes):
    app = _app(**changes)
    assert not app.expander and not app.get("download_button") and not app.text


def test_search(resources):
    topics, html = memo._load("TEST")
    assert html == HTML
    for term in ("art. 3", "3", "article 3", "cnil", "territoire", "etablissement", "revision",
                 "gdpr tk 10", "AT-123", "parcours"):
        assert [memo._matches(t, term) for t in topics] == [True, False]


def test_ui(resources):
    app = _app()
    assert app.expander[0].label == "Mes repères"
    assert len(app.get("download_button")) == len(app.get("link_button")) == 1
    assert len(app.selectbox[1].options) == 2
    app.selectbox[1].select("D2 · Sécurité").run()
    assert app.text[0].value == "Conseil B"
    app.text_input[0].set_value("art. 3").run()
    assert not app.exception and app.selectbox[1].options == ["D1 · Territoire"]
    app.selectbox[0].select("D2").run()
    assert app.info and not app.text
    app.text_input[0].set_value("securite").run()
    assert not app.exception and app.text[0].value == "Conseil B"


def test_invalid(resources):
    assert memo._load("../TEST") == memo._load("OTHER") == ([], None)
    (resources / "index.html").write_bytes(b"NOT TRUSTED")
    app = _app()
    assert not app.expander and not app.get("download_button")
    (resources / "memo.json").write_text("{}", encoding="utf-8")
    assert not _app().expander


def test_standalone(resources):
    data = json.loads((resources / "memo.json").read_text())
    del data["html_sha256"]
    (resources / "memo.json").write_text(json.dumps(data), encoding="utf-8")
    app = _app(learner_training_mode_v23_perf="Banque de questions")
    assert app.expander and not app.get("download_button")
    data["topics"][0]["links"][0]["url"] = "file:///local"
    (resources / "memo.json").write_text(json.dumps(data), encoding="utf-8")
    assert not _app().expander
