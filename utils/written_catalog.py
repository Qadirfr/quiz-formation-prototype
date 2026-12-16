"""Private, additive import of the two approved texts into an isolated test database.

Run as `python -m utils.written_catalog /path/to/Dossier_CDPO`. No exam or
answer key is bundled. Roll back by disabling the exams, never by deleting
records needed by started attempts. Do not run this importer from the web UI.
"""

import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import warnings

from utils import db_runtime as db
from utils.written_exam import ExamError, _db, digest, encode


# Pin the bytes of the approved delivery, not a mutable manifest beside it.
_PINS = {
    "01_Candidat/Sujet_02.json": "5a431ecd764ede657ef333b7f64e3202117bc6d276b265612dc98b71d41ca1a4",
    "01_Candidat/Sujet_03.json": "7e817c8666403c408be5c4e0e8c4329bbb7c276440aa8d6c087f71a532a061cd",
    "02_Formateur/Bareme_et_corrige_02.json": "5318f2b54cee70c19b874f314c1fdb53f605f744cb08d689ccdb2b01998a4291",
    "02_Formateur/Bareme_et_corrige_03.json": "cae0d598b346c45648d918313047a94814308ceba5e26d88bd6240b6dc5367d3",
    "03_Echanges/Consigne_DPO_Training_Coach.txt": "f20ecc09155793a6a039ebdce59ec2c2056b07b5ac15635c3605e4910fe91574",
}
_LOCAL = {"127.0.0.1", "::1"}


def _read(directory, name):
    path = directory / name
    try:
        if not path.is_file() or not path.resolve().is_relative_to(directory):
            raise OSError
        with path.open("rb") as stream:
            raw = stream.read(512 * 1024)
    except OSError:
        raise ExamError(f"Fichier absent ou inaccessible : {name}.") from None
    if hashlib.sha256(raw).hexdigest() != _PINS[name]:
        raise ExamError(f"Empreinte non conforme : {name}. Utilise le lot original.")
    text = raw.decode("utf-8")
    return json.loads(text) if name.endswith(".json") else text


def _exam(directory, number, instruction, staff_hash):
    subject = _read(directory, f"01_Candidat/Sujet_{number}.json")
    key = _read(directory, f"02_Formateur/Bareme_et_corrige_{number}.json")
    exam_id = f"CDPO-RED-{number}-V1"
    if (
        subject["exam_id"] != exam_id or subject["version"] != "1.0"
        or any(key[k] != v for k, v in subject.items() if k != "questions")
        or len(subject["questions"]) != 12 or len(key["questions"]) != 12
        or (subject["duration_minutes"], subject["review_minutes"], subject["max_points"]) != (180, 9, 75)
    ):
        raise ExamError(f"Identité ou modalités incohérentes : sujet {number}.")
    public = []
    criteria = []
    for i, (q, k) in enumerate(zip(subject["questions"], key["questions"]), 1):
        major = i in (1, 6, 8)
        if (
            q["case_id"] != f"{exam_id}-Q{i:02}" or q["type"] != "long_answer"
            or any(k[field] != value for field, value in q.items() if field != "question")
            or k["prompt"] != q["question"]
            or q["domain"] != f"Domaine {1 if i <= 5 else 2 if i <= 7 else 3}"
            or q["suggested_minutes"] != (24 if major else 11)
            or q["max_points"] != (10 if major else 5)
            or sum(r["max_points"] for r in k["rubric"]) != q["max_points"]
        ):
            raise ExamError(f"Énoncé ou barème incohérent : sujet {number}, question {i}.")
        criteria.extend(r["id"] for r in k["rubric"])
        public.append(dict(
            number=i, context=q["case_text"], task=q["question"], points=q["max_points"],
            domain=q["domain"], title=q["subdomain"], suggested_minutes=q["suggested_minutes"],
            question_id=q["case_id"], exam_id=subject["exam_id"], subject_hash=subject["subject_hash"],
        ))
    if len(set(criteria)) != len(criteria) or len(criteria) != {"02": 51, "03": 39}[number]:
        raise ExamError(f"Identifiants de critères incohérents : sujet {number}.")
    # Keep the original JSON key order for the Coach's reference calculation.
    return dict(
        slug=exam_id.lower() + "-" + subject["subject_hash"][:8],
        title=subject["quiz_title"], minutes=subject["duration_minutes"],
        questions=encode(public), correction=encode(dict(subject=subject, key=key, consigne=instruction)),
        staff_hash=staff_hash,
    )


def _test_database():
    """Require explicit settings, no implicit Streamlit secrets or production fallbacks."""
    mode = os.environ.get("APP_DATABASE_MODE")
    if mode not in ("sqlite", "postgres") or db.get_database_mode() != mode:
        raise ExamError("Indique explicitement APP_DATABASE_MODE=sqlite ou postgres pour la recette.")
    if mode == "sqlite":
        path = db.get_sqlite_path().resolve()
        target = os.environ.get("SQLITE_DB_PATH")
        if (not target or (db.PROJECT_ROOT / target).resolve() != path
                or path.is_relative_to(db.PROJECT_ROOT.resolve())):
            raise ExamError("Indique SQLITE_DB_PATH vers une base de recette hors du dépôt.")
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            # Do not silently adopt a file created since the preflight.
            path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            if not path.is_file() or os.environ.get("CDPO_RECETTE") != "1":
                raise ExamError("Base existante : CDPO_RECETTE=1 requis sur une copie de recette.") from None
        return path

    from psycopg.conninfo import conninfo_to_dict

    url = os.environ.get("DATABASE_URL")
    if not url or url != db.get_database_url():
        raise ExamError("Indique explicitement la base PostgreSQL locale de test.")
    try:
        params = conninfo_to_dict(url)
    except Exception:
        raise ExamError("Configuration PostgreSQL invalide.") from None
    if (
        params.get("host") not in _LOCAL or params.get("dbname") != "quiz_access_ci"
        or not params.get("port", "5432").isdigit()
        or "hostaddr" in params or "service" in params
        or any(os.environ.get(k) for k in ("PGHOSTADDR", "PGSERVICE"))
    ):
        raise ExamError("PostgreSQL réservé à quiz_access_ci sur une adresse de bouclage.")
    if db._get_postgres_pool().conninfo != url:
        raise ExamError("Le pool PostgreSQL actif ne correspond pas à la cible de recette.")
    return None


def _check_destination(run, path):
    if path is not None:
        actual = run("PRAGMA database_list").fetchone()["file"]
        if not actual or Path(actual).resolve() != path:
            raise ExamError("La connexion SQLite ne correspond pas à la cible de recette.")
    else:
        cursor = run("SELECT current_database() AS name")
        if cursor.connection.info.hostaddr not in _LOCAL or cursor.fetchone()["name"] != "quiz_access_ci":
            raise ExamError("La connexion PostgreSQL ne correspond pas à la cible de recette.")
        # One preflight for both subjects, serialized against simultaneous imports.
        run("LOCK TABLE written_exams IN SHARE ROW EXCLUSIVE MODE")


def _same_identity(row, exam_id):
    """Match versioned aliases, not an unrelated legacy title or a free-text mention."""
    slug = row["slug"].upper()
    if slug == exam_id or slug.startswith(exam_id + "-"):
        return True
    try:
        private = json.loads(row["correction"])
        public = json.loads(row["questions"])
    except (ValueError, RecursionError):
        raise ExamError(f"Vérifie les données existantes associées à {exam_id} avant import.") from None
    candidates = []
    if isinstance(private, dict):
        candidates.extend((private, private.get("subject"), private.get("key")))
    if isinstance(public, list):
        candidates.extend(public)
    return any(isinstance(c, dict) and c.get("exam_id") == exam_id for c in candidates)


def _differences(row, expected):
    names = {
        "slug": "autre identifiant de catalogue", "title": "titre", "minutes": "durée",
        "questions": "questions", "correction": "corrigé ou consigne", "staff_hash": "code formateur",
    }
    return [label for field, label in names.items() if row[field] != expected[field]]


def import_exams(directory, staff_code):
    """Return {slug: 'created'|'unchanged'}; a conflicting identity cancels the entire lot."""
    if not isinstance(staff_code, str) or not staff_code.strip():
        raise ExamError("Le code formateur est obligatoire.")
    root = Path(directory).resolve()
    instruction = _read(root, "03_Echanges/Consigne_DPO_Training_Coach.txt")
    staff_hash = digest(staff_code)
    exams = [_exam(root, n, instruction, staff_hash) for n in ("02", "03")]
    path = _test_database()
    result = {}
    with _db(write=True) as run:
        _check_destination(run, path)
        conflicts = []
        for exam in exams:
            slug = exam["slug"]
            exam_id = slug.rsplit("-", 1)[0].upper()
            rows = run(
                "SELECT slug,title,minutes,questions,correction,staff_hash FROM written_exams "
                "WHERE UPPER(slug) LIKE ? OR correction LIKE ? OR questions LIKE ?",
                (exam_id + "%", "%" + exam_id + "%", "%" + exam_id + "%"),
            ).fetchall()
            for row in rows:
                if not _same_identity(row, exam_id):
                    continue
                diff = _differences(row, exam)
                if diff:
                    conflicts.append(f"{exam_id} : " + ", ".join(diff))
                else:
                    result[slug] = "unchanged"
        if conflicts:
            raise ExamError("Lot non importé. Écarts : " + " ; ".join(conflicts) + ".")
        for exam in exams:
            if exam["slug"] not in result:
                run(
                    "INSERT INTO written_exams(slug,title,minutes,questions,correction,staff_hash) "
                    "VALUES(?,?,?,?,?,?)",
                    (exam["slug"], exam["title"], exam["minutes"], exam["questions"],
                     exam["correction"], exam["staff_hash"]),
                )
                result[exam["slug"]] = "created"
    return {exam["slug"]: result[exam["slug"]] for exam in exams}


def main():
    parser = argparse.ArgumentParser(description="Installer les écrits CDPO 02 et 03 en recette locale.")
    parser.add_argument("directory", type=Path, help="Dossier_CDPO extrait, hors du dépôt")
    args = parser.parse_args()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            code = getpass.getpass("Code formateur de recette (16 caractères minimum) : ")
            if len(code.strip()) < 16 or code != getpass.getpass("Confirme le code : "):
                raise ExamError("Code trop court ou confirmation incorrecte.")
        result = import_exams(args.directory, code)
    except ExamError as exc:
        parser.exit(1, f"{exc}\n")
    except (getpass.GetPassWarning, EOFError):
        parser.exit(1, "Utilise un terminal avec saisie masquée.\n")
    except Exception:
        parser.exit(1, "Import interrompu. Vérifie la base de recette et ses migrations.\n")
    for slug, status in result.items():
        print(slug, "créé" if status == "created" else "inchangé")


if __name__ == "__main__":
    main()
