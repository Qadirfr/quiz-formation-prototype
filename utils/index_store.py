"""Index commun par formation. Historique append-only. Aucune identité ni annotation en base."""
from __future__ import annotations

from contextlib import contextmanager, closing
from datetime import datetime
import json
from pathlib import Path
import re
import secrets
import sqlite3
from zoneinfo import ZoneInfo

import streamlit as st
from utils import db_runtime as db, training_memo, training_tools, index_html


def scopes():
    raw = db.get_setting("QA_TRAINING_SCOPES", "CDPO,ISO27001_LA" if db.get_database_mode() == "postgres" else "CDPO") or ""
    return list(dict.fromkeys(code for x in raw.split(",") if (code := training_tools.scope_code(x))))


def visible_scopes():
    """Keep the enrolment catalogue global, but bind index actions to the active course."""
    from utils import nav_scope
    courses = scopes()
    if not nav_scope.enabled() or st.session_state.get("_nav_legacy"):
        return courses
    active = st.session_state.get("_nav_scope")
    # Legacy callers, including the unscoped selector, have no course key.
    if active is None:
        return courses
    return [active] if active in courses else []


def course_label(scope):
    from utils import nav_scope
    return nav_scope.NAMES.get(scope, scope)


def _guard(scope, trainer):
    if (db.get_setting("QA_INDEX_V2416", "1") or "").strip() != "1" or scope not in visible_scopes():
        raise PermissionError("Cet index est indisponible.")
    s = st.session_state
    if trainer:
        ok = (db._record_schema.get() == "formation_bilans" and s.get("role") == "trainer" and s.get("trainer_proof"))
    else:
        ok = (db._record_schema.get() == "formation_stagiaires" and s.get("role") == "learner"
              and s.get("enrol_revision") and (s.get("learner") or {}).get("id"))
    if not ok:
        raise PermissionError("Accès à l’index refusé.")


def validate(topics):
    if not isinstance(topics, list) or not 1 <= len(topics) <= 400:
        raise ValueError("Il faut entre 1 et 400 thèmes.")
    output, ids, names = [], set(), set()
    for i, raw in enumerate(topics,1):
        try:
            t = dict(raw) if isinstance(raw,dict) else {}
            uid = t.pop('uid', None)
            training_memo._check_topic(t)
            if uid in (None, ""):
                uid = "u" + secrets.token_hex(10)
            if not isinstance(uid,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}",uid) or uid in ids:
                raise ValueError
            ids.add(uid)
            for k in training_memo._TEXT:
                if k in t:
                    t[k] = t[k].strip()
                    if len(t[k]) > (220 if k in ('title','domain') else 6000):
                        raise ValueError
            for key in ("links","exercises","articles"):
                if len(t.get(key,[]))>100:
                    raise ValueError
            for x in t.get("articles",[]) + t.get("exercises",[]):
                if not x.strip() or len(x)>1200:
                    raise ValueError
            for link in t.get("links",[]):
                if len(link["url"])>2500 or len(link["title"])>240:
                    raise ValueError
                index_html._safe_link(link)
            t['uid'] = uid
            text = json.dumps(t, ensure_ascii=False,allow_nan=False)
            if '\\u0000' in text or len(text.encode("utf-8"))>48000:
                raise ValueError
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
            raise ValueError(f"Vérifie le thème {i}, ses champs obligatoires, ses liens HTTPS et la longueur des textes.") from None
        name = tuple(" ".join(t[k].casefold().split()) for k in ('domain','title'))
        if name in names:
            raise ValueError(f"Le thème {i} existe déjà dans ce domaine.")
        names.add(name)
        output.append(t)
    if len(json.dumps(output,ensure_ascii=False).encode("utf-8"))>1600000:
        raise ValueError("L’index dépasse la taille maximale de 1,6 Mo.")
    return output


def matches(topic,query,scope=None):
    q = query.strip().casefold()
    if not q:
        return True
    if scope == "ISO27001_LA":
        return training_memo._iso_matches(topic, query)
    clause = re.fullmatch(r"(?:clause|mesure|art(?:icle)?\.?)?\s*((?:[a-z]\.)?\d+(?:\.\d+)+)",q)
    if clause:
        return clause[1] in [x.casefold() for x in topic.get('articles',[])]
    return training_memo._matches(topic,query)


def _initial(scope):
    try:
        topics,_ = training_memo._load(scope)
        if not topics:
            return dict(version=0, topics=[], created="", action="Création")
        return dict(version=1,topics=validate([dict(t,uid=f"t{n:02d}") for n,t in enumerate(topics,1)]),
                    created="",action="Index initial")
    except (OSError,ValueError,TypeError,RecursionError):
        raise RuntimeError("Index d’origine invalide. Vérifie les fichiers privés du cours avant de publier.") from None


_SCHEMA = """CREATE TABLE IF NOT EXISTS qa_index_publications(
 scope TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0), created TEXT NOT NULL,
 action TEXT NOT NULL, topics TEXT NOT NULL, PRIMARY KEY(scope,version))"""


@contextmanager
def _connection(write=False):
    pg = db.get_database_mode() == "postgres"
    try:
        if pg:
            ctx = db.get_postgres_connection(catalog=True)
        else:
            path = Path(db.get_setting("QA_INDEX_SQLITE_PATH") or db.get_sqlite_path()).expanduser()
            path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            ctx = closing(sqlite3.connect(path,timeout=5))
        with ctx as c:
            if not pg:
                c.row_factory = sqlite3.Row
                c.execute(_SCHEMA)
                if write:
                    c.execute("BEGIN IMMEDIATE")
            def run(sql,args=()):
                if pg:
                    sql=sql.replace("qa_index_publications","formation_index.publications").replace("?","%s")
                return c.execute(sql,args)
            yield run,pg
            if write and not pg:
                c.commit()
    except (ValueError,PermissionError,RuntimeError):
        raise
    except Exception:
        raise RuntimeError("Stockage de l’index indisponible. Vérifie son installation et les droits du serveur.") from None


def _read(run,scope,all_versions=False):
    rows = run("SELECT version,created,action,topics FROM qa_index_publications WHERE scope=? ORDER BY version DESC"
               + ("" if all_versions else " LIMIT 1"),(scope,)).fetchall()
    if not rows:
        return [_initial(scope)]
    result=[]
    for row in rows:
        data = dict(row)
        data["topics"]=validate(json.loads(data["topics"]))
        result.append(data)
    return result


def current(scope):
    _guard(scope,True)
    with _connection() as (run,_):
        return _read(run,scope)[0]


def history(scope):
    _guard(scope,True)
    with _connection() as (run,_):
        return _read(run,scope,True)


def for_learner(scope,account,*,practice=False):
    """Only invoked after the UI checked the current user's scope and open attempts."""
    _guard(scope,False)
    from utils import index_learner
    index_learner.permitted(account,scope,practice=practice)
    with _connection() as (run,_):
        return _read(run,scope)[0]


def _insert(run,scope,row):
    run("INSERT INTO qa_index_publications(scope,version,created,action,topics) VALUES(?,?,?,?,?)",
        (scope,row["version"],row["created"],row["action"],
         json.dumps(row["topics"],ensure_ascii=False,allow_nan=False)))


def _save(scope,topics,expected_version,copy_from=None):
    _guard(scope,True)
    with _connection(write=True) as (run,pg):
        if pg:
            # One transaction-wide lock per course, including the first publication.
            run("SELECT pg_advisory_xact_lock(2416,hashtext(?))", (scope,))
        latest = _read(run,scope)[0]
        if type(expected_version) is not int or expected_version != latest["version"]:
            raise RuntimeError("Une autre version a été publiée. Recharge l’index et compare les modifications.")
        action = "Publication"
        if copy_from is not None:
            if type(copy_from) is not int or not 1 <= copy_from < expected_version:
                raise ValueError("Cette version ne peut pas être restaurée.")
            old=run("SELECT topics FROM qa_index_publications WHERE scope=? AND version=?",(scope,copy_from)).fetchone()
            if old is None:
                raise ValueError("Cette version est introuvable.")
            topics=json.loads(old["topics"])
            action=f"Restauration de la version {copy_from}"
        checked=validate(topics)
        if copy_from is None:
            ids=[t["uid"] for t in latest["topics"]]
            if [t["uid"] for t in checked[:len(ids)]] != ids:
                raise ValueError("L’ordre ou l’identité d’un thème existant a changé. Recharge le brouillon.")
            if checked == latest["topics"]:
                raise ValueError("Aucune modification à publier.")
        if expected_version==1 and not run("SELECT 1 FROM qa_index_publications WHERE scope=?",(scope,)).fetchone():
            _insert(run,scope,latest)
        new=dict(version=expected_version+1,topics=checked,action=action,
                 created=datetime.now(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y à %H h %M"))
        index_html.build(scope,checked,new["version"])
        _insert(run,scope,new)
        return new


def publish(scope,topics,expected_version):
    return _save(scope,topics,expected_version)


def restore(scope,version,expected_version):
    return _save(scope,None,expected_version,version)
