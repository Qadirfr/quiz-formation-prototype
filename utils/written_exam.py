"""Private written exams. Candidate and staff capabilities stay on the server."""

from contextlib import contextmanager, closing
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import secrets

from utils.db_runtime import get_connection, get_database_mode, get_setting


class ExamError(ValueError):
    pass


def timed(slug):
    return slug.startswith("cdpo-red-")


def is_enabled(slug):
    if not timed(slug):
        return True
    # Production pilot: only the two pinned versions can be assigned by the
    # trainer when the deployment setting is absent. No implicit enrolment:
    # each start also requires the account, cohort, window and assigned slug.
    explicit = get_setting("CDPO_WRITTEN_ENABLED")
    if explicit is None:
        return get_database_mode() == "postgres" and slug in {
            "cdpo-red-02-v1-f3142a12", "cdpo-red-03-v1-6960fcd0"
        }
    enabled = {s.strip() for s in explicit.split(",")}
    return slug.split("-")[2] in enabled.intersection({"02", "03"})


def digest(code):
    return hashlib.sha256(code.strip().encode()).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


@lru_cache(maxsize=8)
def _sqlite_schema(path):
    with closing(get_connection()) as conn:
        for name in ("written_schema.sql", "enrol_schema.sql", "written_timing.sql", "written_review.sql"):
            conn.executescript(Path(__file__).with_name(name).read_text())


@contextmanager
def _db(write=False):
    pg = get_database_mode() == "postgres"
    if not pg:
        from utils.db_runtime import get_sqlite_path

        _sqlite_schema(str(get_sqlite_path()))
    with get_connection() if pg else closing(get_connection()) as conn:
        try:
            if write and not pg:
                conn.execute("BEGIN IMMEDIATE")

            def execute(sql, params=()):
                if pg:
                    for table in (
                        "written_exams",
                        "written_copies",
                        "written_timing",
                        "written_reviews",
                        "enrol_accounts",
                        "enrol_cohorts",
                        "enrol_owner",
                    ):
                        sql = sql.replace(table, "formation_ecrite." + table)
                    sql = sql.replace("?", "%s")
                return conn.execute(sql, params)

            yield execute
            if write:
                conn.commit()
        finally:
            if not pg:
                if conn.in_transaction:
                    conn.rollback()


def _unpack(row):
    if row is None:
        raise ExamError("Cette copie ou ce code ne correspond pas à cet accès.")
    d = dict(row)
    for k in ("questions", "correction", "limits", "answers", "scratch", "marks"):
        if k in d and d[k] is not None:
            d[k] = json.loads(d[k])
    return d


def catalog(*, include_disabled=False):
    with _db() as run:
        return [
            dict(r) for r in run("SELECT slug,title,minutes FROM written_exams ORDER BY title").fetchall()
            if include_disabled or is_enabled(r["slug"])
        ]


def staff_exam(slug, code):
    with _db() as run:
        return _unpack(
            run(
                "SELECT slug,title,minutes,questions,correction FROM written_exams "
                "WHERE slug=? AND staff_hash=?",
                (slug, digest(code)),
            ).fetchone()
        )


def issue(slug, staff_code, login, limits):
    exam = staff_exam(slug, staff_code)
    login = login.strip().lower()
    if not login or len(login) > 320:
        raise ExamError("Indique l’identifiant utilisé pour la connexion apprenant.")
    if len(limits) != len(exam["questions"]) or any(
        type(n) is not int or not 0 <= n <= 10000 for n in limits
    ):
        raise ExamError("La limite doit être comprise entre 0 et 10 000 mots.")
    if not is_enabled(slug):
        raise ExamError("Les nouveaux départs sont désactivés pour cet écrit.")
    token = secrets.token_urlsafe(18)
    with _db(True) as run:
        account = run("SELECT paper_key FROM enrol_accounts WHERE login=?", (login,)).fetchone()
        if not account and timed(slug):
            raise ExamError("Crée d’abord le compte du stagiaire et affecte l’écrit à sa promotion.")
        if account:
            from utils.enrolment import written_token

            token = written_token(account, slug)
            paper = run(
                "INSERT INTO written_copies AS existing(id,exam,login,token_hash,limits) VALUES(?,?,?,?,?) "
                "ON CONFLICT(token_hash) DO UPDATE SET limits=excluded.limits "
                "WHERE existing.state='draft' AND existing.version=0 RETURNING id",
                (secrets.token_hex(12), slug, login, digest(token), encode(limits)),
            ).fetchone()
            if not paper:
                raise ExamError("Cette copie a déjà été commencée.")
            return None
        run(
            "INSERT INTO written_copies(id,exam,login,token_hash,limits) VALUES(?,?,?,?,?)",
            (secrets.token_hex(12), slug, login, digest(token), encode(limits)),
        )
    return token


def learner_copy(login, token):
    # Do not send internal corrections or private reviews to the candidate.
    from utils import written_timing
    login, hashed = login.strip().lower(), digest(token)
    with _db(True) as run:
        info = run("SELECT exam FROM written_copies WHERE login=? AND token_hash=?", (login, hashed)).fetchone()
        if not info:
            raise ExamError("Cette copie ou ce code ne correspond pas à cet accès.")
        current = timed(info["exam"])
        if current:
            written_timing.expire_due(run, login=login, token_hash=hashed)
        paper = _unpack(run(
            """
            SELECT c.id,c.state,c.version,c.last_event,c.limits,c.answers,c.scratch,c.updated_at,
                   c.submitted_at,c.published_at,e.title,e.minutes,e.questions,e.slug,
                   CASE WHEN c.state='published' THEN c.marks END AS marks,
                   CASE WHEN c.state='published' AND ?=0 THEN e.correction END AS correction
            FROM written_copies c JOIN written_exams e ON e.slug=c.exam
            WHERE c.login=? AND c.token_hash=?""" + (
                " FOR SHARE OF c" if current and get_database_mode() == "postgres" else ""
            ),
            (int(current), login, hashed),
        ).fetchone())
        if current:
            written_timing.enrich(run, paper)
            if paper["state"] == "published":
                paper["opinion"] = paper["marks"].pop("_opinion")
        return paper


def _validate_texts(values, count):
    if not isinstance(values, dict) or any(
        k not in {str(n) for n in range(1, count + 1)} or not isinstance(v, str) or len(v) > 120000
        or "\x00" in v or any(0xD800 <= ord(c) <= 0xDFFF for c in v)
        for k, v in values.items()
    ):
        raise ExamError("La saisie doit contenir du texte pour les questions de cette copie.")


def save_copy(login, token, event):
    with _db() as run:
        source = run("SELECT exam FROM written_copies WHERE login=? AND token_hash=?",
                     (login.strip().lower(), digest(token))).fetchone()
    if source and timed(source["exam"]):
        from utils.written_timing import save
        return save(login, token, event)
    paper = learner_copy(login, token)
    if not isinstance(event, dict) or event.get("copy") != paper["id"]:
        raise ExamError("La saisie ne correspond pas à cette copie.")
    eid = event.get("event")
    if not isinstance(eid, str) or not 1 <= len(eid) <= 80:
        raise ExamError("Enregistrement non identifié.")
    if eid == paper["last_event"]:
        return
    version = event.get("version")
    if type(version) is not int or version != paper["version"] or paper["state"] != "draft":
        raise ExamError(
            "La copie a changé dans un autre onglet. Conserve ton texte et recharge la version enregistrée."
        )
    if event.get("action") not in ("save", "submit"):
        raise ExamError("Action de copie inconnue.")
    answers, scratch = event.get("answers"), event.get("scratch")
    _validate_texts(answers, len(paper["questions"]))
    _validate_texts(scratch, len(paper["questions"]))
    submit = event["action"] == "submit"
    if submit:
        for i, limit in enumerate(paper["limits"], 1):
            if limit and len(answers.get(str(i), "").split()) > limit:
                raise ExamError(f"La réponse {i} dépasse la limite de {limit} mots.")
    with _db(True) as run:
        changed = run(
            """
            UPDATE written_copies SET answers=?,scratch=?,version=version+1,last_event=?,
                updated_at=CURRENT_TIMESTAMP,state=?,
                submitted_at=CASE WHEN ?=1 THEN CURRENT_TIMESTAMP ELSE submitted_at END
            WHERE id=? AND login=? AND token_hash=? AND version=? AND state='draft'""",
            (
                encode(answers),
                encode({} if submit else scratch),
                eid,
                "submitted" if submit else "draft",
                int(submit),
                paper["id"],
                login.strip().lower(),
                digest(token),
                version,
            ),
        ).rowcount
        if changed != 1:
            raise ExamError("La copie a changé. Recharge la version enregistrée avant de poursuivre.")


def _close_due(slug, staff_code):
    if timed(slug):
        from utils.written_timing import expire_due
        with _db(True) as run:
            if not run("SELECT 1 FROM written_exams WHERE slug=? AND staff_hash=?",
                       (slug, digest(staff_code))).fetchone():
                raise ExamError("Accès formateur requis pour cette épreuve.")
            expire_due(run, slug=slug)


def submissions(slug, staff_code):
    _close_due(slug, staff_code)
    with _db() as run:
        return [
            dict(r)
            for r in run(
                """
           SELECT c.id,c.login,c.state,c.submitted_at FROM written_copies c
           JOIN written_exams e ON e.slug=c.exam WHERE e.slug=? AND e.staff_hash=?
           AND c.state IN ('submitted','published') ORDER BY c.submitted_at DESC,c.id""",
                (slug, digest(staff_code)),
            ).fetchall()
        ]


def staff_copy(slug, staff_code, copy_id):
    _close_due(slug, staff_code)
    with _db() as run:
        paper = _unpack(
            run(
                """
           SELECT c.id,c.login,c.state,c.version,c.answers,c.limits,c.marks,c.submitted_at,c.published_at
           FROM written_copies c JOIN written_exams e ON e.slug=c.exam
           WHERE e.slug=? AND e.staff_hash=? AND c.id=? AND c.state IN ('submitted','published')""",
                (slug, digest(staff_code), copy_id),
            ).fetchone()
        )
        if timed(slug):
            state = run("SELECT started_at,deadline,submission_mode FROM written_timing WHERE copy_id=?",
                        (copy_id,)).fetchone()
            if not state:
                raise ExamError("Horloge introuvable pour la copie remise.")
            paper.update(dict(state))
            if paper["state"] == "published":
                paper["opinion"] = paper["marks"].pop("_opinion")
        return paper


def grade(slug, staff_code, copy_id, version, marks, publish=False):
    if timed(slug):
        raise ExamError("Utilise la revue par critère avant de publier cet écrit.")
    exam = staff_exam(slug, staff_code)
    if not isinstance(marks, dict) or set(marks) != {str(q["number"]) for q in exam["questions"]}:
        raise ExamError("Vérifie la grille de notation.")
    for q in exam["questions"]:
        mark = marks[str(q["number"])]
        score = mark.get("score")
        if score is None and publish:
            raise ExamError(f"Indique une note pour la question {q['number']} avant de publier.")
        if score is not None and (
            type(score) not in (float, int) or not math.isfinite(score) or not 0 <= score <= q["points"]
        ):
            raise ExamError(f"Vérifie le barème de la question {q['number']}.")
        if not isinstance(mark.get("comment"), str) or len(mark["comment"]) > 50000:
            raise ExamError("Le commentaire de correction est trop long.")
    with _db(True) as run:
        changed = run(
            """UPDATE written_copies SET marks=?,version=version+1,state=?,
            published_at=CASE WHEN ?=1 THEN CURRENT_TIMESTAMP ELSE published_at END
            WHERE id=? AND exam=? AND state='submitted' AND version=? AND EXISTS
            (SELECT 1 FROM written_exams WHERE slug=? AND staff_hash=?)""",
            (
                encode(marks),
                "published" if publish else "submitted",
                int(publish),
                copy_id,
                slug,
                version,
                slug,
                digest(staff_code),
            ),
        ).rowcount
        if changed != 1:
            raise ExamError(
                "Cette correction a déjà été modifiée. Rouvre la copie pour vérifier les notes."
            )
