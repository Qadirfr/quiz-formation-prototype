"""Synthetic QCM80 archives: safety, parity across stages and answer position mapping."""
import json
import os
import secrets
from contextlib import closing

import pytest

from utils import booklet_source as book, db_runtime as db, enrolment, learner_db as records, qcm80


TITLE = "CDPO · Examen blanc QCM · Série fictive"
GROUP = "Recette · livret"


def _seed(group, login):
    day = enrolment.today()
    enrolment.cohort_settings(group, day, day, day, [])
    enrolment.invite("Profil anonyme", login, group)
    with db.learner_records():
        return records.create_or_get_learner("Profil anonyme", login, group)["id"]


def _attempt(owner, *, offset=1, title=TITLE, remains_open=False):
    questions = []
    for i in range(80):
        q = dict(type="single_choice", domain="Domaine 1", subdomain="Thème",
                 context={"text": "Cas fictif"}, question=f"Choix {i + 1} ?",
                 options=["Je ne sais pas encore.", "Bleu", "Rouge", "Vert"],
                 correct_answer="B", explanation="Explication", articles_rgpd=[5, 6],
                 hidden="secret à exclure")
        questions.append(q)
    questions[1].update(options=["Bleu", "Rouge", "Vert"], correct_answer="C",
                        context=None, question="Contexte isolé\n\nChoix 2 ?", articles_rgpd=None,
                        source_excerpt="Référence enregistrée.")
    questions[2].update(correct_answer="D", question="Cas fictif\nChoix 3 ?")
    questions[3].update(options=["Bleu", "Je ne sais pas encore", "Vert", "Rouge"],
                        correct_answer="A", articles_rgpd=None)
    deck = dict(questions=questions, quiz_title=TITLE, training_scope="CDPO")
    results = qcm80.grade(deck, {"0": "B", "1": "A", "2": "D", "3": "C"})
    for result in results:
        result["question_index"] += offset - 1
    # Historic generic forms sometimes stored the label itself, an explicit
    # abstention key or an empty slot instead of the QCM80 timeout marker.
    results[4].update(user_answer="Vert", selected_feedback="Réponse choisie : Vert.")
    results[5].update(user_answer="A", selected_feedback="Abstention.")
    results[6].update(user_answer=None)
    attempt = records.start_attempt(owner, 5, title)
    if not remains_open:
        records.submit_graded_attempt(attempt, owner, title, results, lambda v: "-")
    return attempt


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "synthetic.sqlite"))
    records.init_learner_db.cache_clear()
    try:
        owner = _seed(GROUP, "sample-a")
        with db.learner_records():
            yield owner, _attempt(owner)
    finally:
        records.init_learner_db.cache_clear()


def test_refuse_without_trainer_even_with_exact_id(sample):
    _, ident = sample
    for context in ("formation_stagiaires", None):
        token = db._record_schema.set(context)
        try:
            with pytest.raises(PermissionError):
                book.list_copies(GROUP, ["sample-a"])
            with pytest.raises(PermissionError):
                book.load_copy(GROUP, "sample-a", ident)
        finally:
            db._record_schema.reset(token)


def test_scoped_to_roster_and_completed_exam_only(sample):
    owner, ident = sample
    other = _seed("Autre", "sample-b")
    with db.learner_records():
        wrong = _attempt(other)
        invalid = [_attempt(owner, title="Autre · Examen blanc QCM"),
                   _attempt(owner, title="CDPO · Pré-assessment"),
                   _attempt(owner, title="CDPO · Examen blanc écrit"),
                   _attempt(owner, remains_open=True)]
    with db.learner_records(trainer=True):
        assert book.list_copies(GROUP, []) == []
        assert book.list_copies(GROUP, "sample-a") == []
        assert book.list_copies(GROUP, ["sample-b", "' OR 1=1 --"]) == []
        result, = book.list_copies(GROUP, ["sample-a", "sample-a", "sample-b"])
        assert result["attempt_id"] == ident
        assert set(result) == {"login", "attempt_id", "quiz_id", "quiz_title", "finished_at", "score", "max_score"}
        for n in [*invalid, wrong, None, False, True, 0, "1 OR 1=1", 2**64]:
            with pytest.raises(ValueError) as exc:
                book.load_copy(GROUP, "sample-a", n)
            assert "sample-a" not in str(exc.value)
        with pytest.raises(ValueError):
            book.load_copy(GROUP, "sample-b", wrong)
        with pytest.raises(ValueError):
            book.load_copy("Autre", "sample-b", ident)


def test_unassigned_history_and_zero_based_indexes_preserved(sample):
    owner, ident = sample
    with db.learner_records():
        second = _attempt(owner, offset=0)
    # No live quiz table, and no active assignment. The archive is unchanged.
    path = db.get_sqlite_path()
    with closing(db.get_sqlite_connection()) as conn, conn:
        conn.execute("UPDATE enrol_accounts SET active=0 WHERE login='sample-a'")
    previous = path.read_bytes()
    with db.learner_records(trainer=True):
        assert [r["attempt_id"] for r in book.list_copies(GROUP, ["sample-a"])] == [ident, second]
        copy = book.load_copy(GROUP, "sample-a", ident)
        assert copy["questions"] == book.load_copy(GROUP, "sample-a", second)["questions"]
    assert path.read_bytes() == previous
    assert "secret à exclure" not in json.dumps(copy, ensure_ascii=False)
    assert copy["score"] == 2 and copy["max_score"] == 80
    questions = copy["questions"]
    assert [q["number"] for q in questions] == list(range(1, 81))
    assert questions[0] == dict(number=1, context="Cas fictif", question="Choix 1 ?",
                                 options=["Bleu", "Rouge", "Vert"], correct="A", answer="A",
                                 domain="Domaine 1", subdomain="Thème", explanation="Explication",
                                 reference="5 ; 6", points=1.0)
    assert questions[1]["context"] == "Contexte isolé" and questions[1]["question"] == "Choix 2 ?"
    assert (questions[1]["correct"], questions[1]["answer"]) == ("C", "A")
    assert questions[1]["reference"] == "Référence enregistrée."
    assert questions[2]["context"] == "" and questions[2]["correct"] == questions[2]["answer"] == "C"
    assert questions[3]["reference"] == "" and questions[3]["answer"] == "B"
    assert questions[4]["answer"] == "C" and questions[5]["answer"] == "Je ne sais pas encore"
    assert all(q["answer"] == "Sans réponse" for q in questions[6:])


@pytest.mark.parametrize("modification", [
    "UPDATE learner_answers SET question_snapshot_json=NULL WHERE question_index=1",
    "UPDATE learner_answers SET question_snapshot_json='non-json' WHERE question_index=1",
    "UPDATE learner_answers SET question_type='multiple_choice' WHERE question_index=1",
    "UPDATE learner_answers SET question_text='Modifié' WHERE question_index=1",
    """UPDATE learner_answers SET user_answer_json='"Z"' WHERE question_index=1""",
    """UPDATE learner_answers SET correct_answer_json='"C"' WHERE question_index=1""",
    "UPDATE learner_answers SET question_index=2 WHERE question_index=1",
    "UPDATE learner_answers SET is_correct=NULL WHERE question_index=1",
    "DELETE FROM learner_answers WHERE question_index=1",
    "UPDATE quiz_attempts SET score=80",
    "UPDATE quiz_attempts SET max_score=79",
    "UPDATE learners SET group_name='Nouveau'",
])
def test_corrupt_copies_never_return_partial_or_recomputed_grades(sample, modification):
    _, ident = sample
    with closing(db.get_sqlite_connection()) as conn, conn:
        conn.execute(modification)
    with db.learner_records(trainer=True), pytest.raises(ValueError) as exc:
        book.load_copy(GROUP, "sample-a", ident)
    assert "Choix 1" not in str(exc.value) and "sample-a" not in str(exc.value)


def test_no_database_bootstrap(monkeypatch, tmp_path):
    path = tmp_path / "not-created.sqlite"
    monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(path))
    with db.learner_records(trainer=True):
        assert book.list_copies(GROUP, ["example"]) == []
        with pytest.raises(ValueError):
            book.load_copy(GROUP, "example", 1)
    assert not path.exists()


@pytest.mark.skipif(not os.environ.get("QUIZ_ACCESS_TEST_DSN"), reason="requires disposable PostgreSQL")
def test_private_postgres_archive_only(monkeypatch):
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
    with db.get_connection() as conn:
        assert conn.info.hostaddr in loopback and conn.info.dbname == "quiz_access_ci"
        if not conn.execute("SELECT to_regclass('formation_stagiaires.learners') AS t").fetchone()["t"]:
            pytest.skip("run test_enrolment_postgres first")
    key = "test-booklet-" + secrets.token_hex(6)
    records.init_learner_db.cache_clear()
    try:
        owner = _seed(key, key)
        public = records.create_or_get_learner("Pilote", key, key)
        _attempt(public["id"], title=TITLE + " public")
        with db.learner_records():
            ident = _attempt(owner)
        with db.learner_records(trainer=True):
            copy, = book.list_copies(key, [key])
            assert copy["attempt_id"] == ident and copy["quiz_title"] == TITLE
            result = book.load_copy(key, key, ident)
            assert result["quiz_title"] == TITLE and result["questions"][0]["answer"] == "A"
            assert result["questions"][1]["reference"] == "Référence enregistrée."
    finally:
        records.init_learner_db.cache_clear()
