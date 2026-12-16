"""Only synthetic placeholders are stored in the repository. Real lot tests are opt-in."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from utils import written_catalog as catalog, written_exam as exam


@pytest.fixture
def local(tmp_path, monkeypatch):
    # pytest retains tmp_path for several runs. Do not retain private exams with it.
    with TemporaryDirectory(dir=tmp_path) as folder:
        path = Path(folder) / "recette.db"
        monkeypatch.setenv("APP_DATABASE_MODE", "sqlite")
        monkeypatch.setenv("SQLITE_DB_PATH", str(path))
        monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "02,03")
        monkeypatch.delenv("CDPO_RECETTE", raising=False)
        yield path, secrets.token_urlsafe(24)


@pytest.fixture
def lot(tmp_path, monkeypatch):
    root = tmp_path / "fake"
    pins = {}

    def add(name, value):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = (value if isinstance(value, str) else json.dumps(value)).encode()
        path.write_bytes(payload)
        pins[name] = hashlib.sha256(payload).hexdigest()

    add("03_Echanges/Consigne_DPO_Training_Coach.txt", "Consigne fictive.\r\n")
    for n in ("02", "03"):
        eid = f"CDPO-RED-{n}-V1"
        subject = dict(exam_id=eid, version="1.0", quiz_title=f"Fictif {n}",
                       subject_hash=hashlib.sha256(eid.encode()).hexdigest(),
                       duration_minutes=180, max_points=75, review_minutes=9, questions=[])
        key = dict(subject, questions=[])
        for i in range(1, 13):
            major = i in (1, 6, 8)
            q = dict(case_id=f"{eid}-Q{i:02}", type="long_answer", case_text=f"Situation {i}",
                     question=f"Consigne {i}", subdomain=f"Titre {i}", max_points=10 if major else 5,
                     domain=f"Domaine {1 if i <= 5 else 2 if i <= 7 else 3}", suggested_minutes=24 if major else 11)
            subject["questions"].append(q)
            count = (4 if n == "02" else 3) + int(major)
            points = [1] * (count - 1) + [q["max_points"] - count + 1]
            rubric = [dict(id=f"{i}-{j}", criterion="Fictif", max_points=p) for j, p in enumerate(points)]
            key["questions"].append(dict(
                q, question=q["case_text"] + "\n\n" + q["question"],
                prompt=q["question"], model_answer="Privé", rubric=rubric,
            ))
        add(f"01_Candidat/Sujet_{n}.json", subject)
        add(f"02_Formateur/Bareme_et_corrige_{n}.json", key)
    monkeypatch.setattr(catalog, "_PINS", pins)
    return root


def test_catalog_additive_idempotent_and_reversible_without_deletion(local, lot, monkeypatch):
    path, code = local
    with exam._db(True) as run:
        run("INSERT INTO written_exams VALUES(?,?,?,?,?,?)",
            ("old", "Historique", 180, "[]", "[]", exam.digest(code)))
        run("INSERT INTO written_copies(id,exam,login,token_hash,limits,state) VALUES(?,?,?,?,?,?)",
            ("sample", "old", "test", exam.digest(secrets.token_hex()), "[]", "published"))
    with pytest.raises(exam.ExamError, match="CDPO_RECETTE"):
        catalog.import_exams(lot, code)
    monkeypatch.setenv("CDPO_RECETTE", "1")
    first = catalog.import_exams(lot, code)
    assert len(first) == 2 and set(first.values()) == {"created"}
    with exam._db() as run:
        original = [tuple(r) for r in run("SELECT * FROM written_exams ORDER BY slug")]
        papers = [tuple(r) for r in run("SELECT * FROM written_copies")]
    assert len(original) == 3 and len(papers) == 1
    assert catalog.import_exams(lot, code) == dict.fromkeys(first, "unchanged")
    with pytest.raises(exam.ExamError, match="code formateur"):
        catalog.import_exams(lot, secrets.token_urlsafe(24))
    with exam._db() as run:
        assert original == [tuple(r) for r in run("SELECT * FROM written_exams ORDER BY slug")]
        assert papers == [tuple(r) for r in run("SELECT * FROM written_copies")]
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "off")
    assert [r["slug"] for r in exam.catalog()] == ["old"]
    monkeypatch.setenv("CDPO_WRITTEN_ENABLED", "02")
    assert {r["slug"] for r in exam.catalog()} == {"old", next(iter(first))}
    staff = exam.staff_exam(next(iter(first)), code)
    assert staff["correction"]["consigne"].endswith("\r\n")
    assert "Privé" not in str(staff["questions"])
    assert code.encode() not in path.read_bytes()


@pytest.mark.parametrize("filename", list(catalog._PINS))
def test_pinned_input_required_before_opening_database(local, lot, filename):
    path, code = local
    (lot / filename).write_bytes((lot / filename).read_bytes() + b" ")
    with pytest.raises(exam.ExamError, match="Empreinte"):
        catalog.import_exams(lot, code)
    assert not path.exists()


@pytest.mark.parametrize("aliased", (True, False))
def test_one_conflicting_identity_rejects_both_even_under_another_slug(local, lot, monkeypatch, aliased):
    _, code = local
    monkeypatch.setenv("CDPO_RECETTE", "1")
    previous = catalog._exam(lot, "03", "Ancienne consigne", exam.digest(code))
    previous["title"] = "Ancien"
    if aliased:
        previous["slug"] = "alias"
    with exam._db(True) as run:
        run("INSERT INTO written_exams VALUES(?,?,?,?,?,?)", tuple(previous.values()))
    with pytest.raises(exam.ExamError, match="CDPO-RED-03-V1.*titre"):
        catalog.import_exams(lot, code)
    with exam._db() as run:
        assert [r["title"] for r in run("SELECT title FROM written_exams")] == ["Ancien"]


def test_sql_failure_on_second_insert_rolls_back_first(local, lot, monkeypatch):
    _, code = local
    monkeypatch.setenv("CDPO_RECETTE", "1")
    with exam._db(True) as run:
        run("CREATE TRIGGER stop BEFORE INSERT ON written_exams WHEN NEW.slug LIKE 'cdpo-red-03-%' "
            "BEGIN SELECT RAISE(ABORT,'simulated'); END")
    with pytest.raises(sqlite3.IntegrityError, match="simulated"):
        catalog.import_exams(lot, code)
    assert not exam.catalog()


def test_refuse_runtime_settings_mismatch_before_open(local, lot, monkeypatch):
    path, code = local
    other = path.with_name("other.db")
    monkeypatch.setattr(catalog.db, "get_sqlite_path", lambda: other)
    with pytest.raises(exam.ExamError, match="SQLITE_DB_PATH"):
        catalog.import_exams(lot, code)
    assert not path.exists() and not other.exists()


@pytest.mark.parametrize("dsn", (
    "postgresql://db.invalid/quiz_access_ci", "postgresql://127.0.0.1/production",
    "postgresql://127.0.0.1/quiz_access_ci?hostaddr=192.0.2.1",
    "host=127.0.0.1 dbname=quiz_access_ci service=override",
))
def test_refuse_unsafe_postgres_before_pool_access(lot, monkeypatch, dsn):
    monkeypatch.setenv("APP_DATABASE_MODE", "postgres")
    monkeypatch.setenv("DATABASE_URL", dsn)
    monkeypatch.setattr(catalog.db, "_get_postgres_pool", lambda: pytest.fail("No network allowed"))
    with pytest.raises(exam.ExamError, match="bouclage"):
        catalog.import_exams(lot, secrets.token_urlsafe(24))


def test_cached_postgres_pool_and_actual_session_must_match(lot, monkeypatch):
    monkeypatch.setenv("APP_DATABASE_MODE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1/quiz_access_ci")
    for key in ("PGHOSTADDR", "PGSERVICE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(catalog.db, "_get_postgres_pool", lambda: SimpleNamespace(conninfo="other"))
    with pytest.raises(exam.ExamError, match="pool"):
        catalog.import_exams(lot, secrets.token_urlsafe(24))
    cursor = SimpleNamespace(connection=SimpleNamespace(info=SimpleNamespace(hostaddr="127.0.0.1")),
                             fetchone=lambda: {"name": "other"})
    with pytest.raises(exam.ExamError, match="connexion"):
        catalog._check_destination(lambda _: cursor, None)


def test_cli_hides_code_and_content(local, lot, monkeypatch, capsys):
    path, code = local
    monkeypatch.setattr(catalog.getpass, "getpass", lambda prompt: code)
    monkeypatch.setattr(sys, "argv", ["written_catalog", str(lot)])
    catalog.main()
    out, err = capsys.readouterr()
    assert out.count("créé") == 2 and not err
    assert "Privé" not in out and code not in out and not path.stat().st_mode & 0o077


@pytest.mark.skipif(not os.getenv("CDPO_DOSSIER"), reason="private, approved delivery not supplied")
def test_real_catalog_preserved_without_logging_the_private_content(local, monkeypatch):
    _, code = local
    root = Path(os.environ["CDPO_DOSSIER"])
    result = catalog.import_exams(root, code)
    assert list(result) == ["cdpo-red-02-v1-f3142a12", "cdpo-red-03-v1-6960fcd0"]
    monkeypatch.setenv("CDPO_RECETTE", "1")
    assert catalog.import_exams(root, code) == dict.fromkeys(result, "unchanged")
    for n, slug in zip(("02", "03"), result):
        staff = exam.staff_exam(slug, code)
        s = json.loads((root / f"01_Candidat/Sujet_{n}.json").read_bytes())
        key = json.loads((root / f"02_Formateur/Bareme_et_corrige_{n}.json").read_bytes())
        text = (root / "03_Echanges/Consigne_DPO_Training_Coach.txt").read_bytes().decode()
        intact = exam.encode(staff["correction"]) == exam.encode(dict(subject=s, key=key, consigne=text))
        assert intact
        assert staff["minutes"] == 180 and len(staff["questions"]) == 12
        for i, (q, source) in enumerate(zip(staff["questions"], s["questions"]), 1):
            aligned = q == dict(
                number=i, question_id=source["case_id"], exam_id=s["exam_id"], subject_hash=s["subject_hash"],
                context=source["case_text"], task=source["question"], points=source["max_points"],
                title=source["subdomain"], domain=source["domain"], suggested_minutes=source["suggested_minutes"],
            )
            assert aligned
