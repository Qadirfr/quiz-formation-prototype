"""Private learner invitations and cohort access policy, evaluated on every request."""

from datetime import datetime
import hashlib
import hmac
import json
import secrets
from zoneinfo import ZoneInfo
from utils.written_exam import _db, digest

PILOT = "test-ecrit-02"


def today():
    return datetime.now(ZoneInfo("Europe/Paris")).date()


def cohort_settings(name, starts, ends, results, activities, revision=None):
    name = name.strip()
    if not name or len(name) > 120 or not starts <= ends <= results:
        raise ValueError("Vérifie le nom et l’ordre des trois dates.")
    values = (
        starts.isoformat(),
        ends.isoformat(),
        results.isoformat(),
        json.dumps(sorted(set(activities))),
    )
    with _db(True) as run:
        if revision is None:
            row = run(
                "INSERT INTO enrol_cohorts (name,starts,exams_until,results_until,activities) "
                "VALUES (?,?,?,?,?) ON CONFLICT(name) DO NOTHING RETURNING name",
                (name, *values),
            )
        else:
            row = run(
                "UPDATE enrol_cohorts SET starts=?,exams_until=?,results_until=?,activities=?,revision=revision+1 "
                "WHERE name=? AND revision=? RETURNING name",
                (*values, name, revision),
            )
        if not row.fetchone():
            raise ValueError("Cette promotion existe déjà ou vient d’être modifiée. Actualise la page.")


def cohorts():
    with _db() as run:
        return [dict(r) for r in run("SELECT * FROM enrol_cohorts ORDER BY starts DESC,name").fetchall()]


def accounts(cohort):
    with _db() as run:
        return [
            dict(r)
            for r in run(
                "SELECT name,login,active,revision FROM enrol_accounts WHERE cohort=? "
                "ORDER BY name,login",
                (cohort,),
            ).fetchall()
        ]


def invite(name, login, cohort):
    name, login = name.strip(), login.strip().lower()
    if (
        not name
        or len(name) > 160
        or not login
        or len(login) > 320
        or any(c.isspace() for c in login)
        or login == PILOT
    ):
        raise ValueError(
            "Indique un nom et un identifiant individuel sans espace. L’identifiant pilote est réservé."
        )
    code = secrets.token_urlsafe(24)
    with _db(True) as run:
        row = run(
            "INSERT INTO enrol_accounts(login,name,cohort,code_hash,paper_key) VALUES (?,?,?,?,?) "
            "ON CONFLICT(login) DO NOTHING RETURNING login",
            (login, name, cohort, digest(code), secrets.token_hex(32)),
        ).fetchone()
        if not row:
            raise ValueError("Cet identifiant a déjà une invitation. Son accès peut être renouvelé.")
    return code


def change_access(login, revision, action):
    if action not in ("disable", "renew"):
        raise ValueError("Action inconnue.")
    code = secrets.token_urlsafe(24)
    with _db(True) as run:
        row = run(
            "UPDATE enrol_accounts SET active=?,code_hash=?,revision=revision+1 "
            "WHERE login=? AND revision=? RETURNING login",
            (int(action == "renew"), digest(code), login, revision),
        ).fetchone()
        if not row:
            raise ValueError("Cet accès a changé. Actualise la liste.")
    return code if action == "renew" else None


def account(login, *, code=None, revision=None, day=None):
    with _db() as run:
        row = run(
            "SELECT a.login,a.name,a.cohort,a.code_hash,a.paper_key,a.revision,c.starts,c.exams_until,"
            "c.results_until,c.activities FROM enrol_accounts a JOIN enrol_cohorts c ON c.name=a.cohort "
            "WHERE a.login=? AND a.active=1",
            (login.strip().lower(),),
        ).fetchone()
    if not row:
        return None
    data = dict(row)
    expected = data.pop("code_hash")
    if code is not None:
        if not hmac.compare_digest(expected, digest(code)):
            return None
    elif revision != data["revision"]:
        return None
    now = (day or today()).isoformat()
    from utils import written_exam
    assigned = set(json.loads(data["activities"]))
    # An index is a reference resource, never an exam or an extra quiz entitlement.
    data["index_scopes"] = sorted(k[6:] for k in assigned if k.startswith("index:")) if data["starts"] <= now <= data["results_until"] else []
    assigned = {k for k in assigned if not k.startswith("index:")}
    activities = assigned if data["starts"] <= now <= data["exams_until"] else set()
    special = {key for key in assigned if key.startswith("written:cdpo-red-")}
    unavailable = {
        key for key in special
        if key not in activities or not written_exam.is_enabled(key.split(":", 1)[1])
    }
    # The deadline for starting an exam must not shorten a running paper.
    if unavailable and now >= data["starts"]:
        from utils.written_timing import active_slugs, expire_due
        with _db(True) as run:
            expire_due(run, login=data["login"])
            active = {"written:" + slug for slug in active_slugs(run, data["login"])}
        activities = (activities - unavailable) | (unavailable & active)
    else:
        activities = activities - unavailable
    if now > data["results_until"] and not activities:
        return None
    if now > data["results_until"]:
        data["continuation_only"] = True
    data["activities"] = activities
    return data


def owner_hash():
    with _db() as run:
        row = run("SELECT code_hash FROM enrol_owner WHERE id=1").fetchone()
        return row["code_hash"] if row else ""


def written_token(account, slug):
    return hmac.new(bytes.fromhex(account["paper_key"]), slug.encode(), hashlib.sha256).hexdigest()


def _refresh_account(current):
    return account(current["login"], revision=current["revision"])


def open_paper(account, slug):
    from utils import written_exam

    if "written:" + slug not in account["activities"]:
        raise ValueError("Épreuve fermée.")
    if written_exam.timed(slug):
        fresh = _refresh_account(account)
        if not fresh or "written:" + slug not in fresh["activities"]:
            raise ValueError("Épreuve fermée ou invitation inactive.")
        account = fresh
    code = written_token(account, slug)
    try:
        return written_exam.learner_copy(account["login"], code), code
    except written_exam.ExamError:
        pass
    with _db(True) as run:
        row = run("SELECT questions FROM written_exams WHERE slug=?", (slug,)).fetchone()
        if not row:
            raise ValueError("Épreuve indisponible.")
        limits = json.dumps([0] * len(json.loads(row["questions"])))
        run(
            "INSERT INTO written_copies(id,exam,login,token_hash,limits) VALUES(?,?,?,?,?) "
            "ON CONFLICT(token_hash) DO NOTHING",
            (secrets.token_hex(12), slug, account["login"], digest(code), limits),
        )
    return written_exam.learner_copy(account["login"], code), code


def returned_papers(account):
    from utils import written_exam

    current = _refresh_account(account)
    if not current or today().isoformat() > current["results_until"]:
        return []
    account = current
    if any(item.startswith("written:cdpo-red-") for item in account["activities"]):
        from utils.written_timing import expire_due
        with _db(True) as run:
            expire_due(run, login=account["login"])
    with _db() as run:
        rows = run(
            "SELECT exam,token_hash FROM written_copies WHERE login=? AND state IN ('submitted','published')",
            (account["login"],),
        ).fetchall()
    result = []
    for row in rows:
        code = written_token(account, row["exam"])
        if hmac.compare_digest(row["token_hash"], digest(code)):
            result.append((written_exam.learner_copy(account["login"], code), code))
    return result
