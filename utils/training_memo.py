"""Repères d'entraînement privés. Le contrôleur vérifie l'inscription, l'accès
à la formation et l'absence d'épreuve ouverte avant d'appeler render(scope).

QA_RESOURCES_DIR (environnement ou st.secrets) désigne un dossier privé hors
de la racine web. Pour ajouter une formation, créer <CODE>/memo.json en UTF-8 :
{"version": 1, "scope": "CODE", "topics": [
    {"domain": "D1", "title": "Mon thème", "reflex": "Conseil pratique",
     "articles": ["3"], "reference": "Art. 3", "keywords": "alias",
     "links": [{"title": "Source", "url": "https://example.org/article3"}],
     "guide": "Guide, p. 2", "toolkit": "Modèle", "tip": "Mise en pratique",
     "exercises": ["Atelier 1"]}]}
Seuls domain, title, reflex sont obligatoires pour un thème. Pour offrir en
plus un index autonome validé, placer index.html dans ce même dossier et
ajouter sa somme SHA-256 hexadécimale dans html_sha256 à la racine du JSON.
Aucune recherche dans les questionnaires, les corrigés ou les autres fichiers.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

import streamlit as st

from utils.db_runtime import get_setting


_TEXT = ("domain", "title", "reflex", "reference", "keywords", "guide", "toolkit", "tip")


def _training(state):
    return bool(
        state.get("role") == "learner" and state.get("enrol_revision")
        and (state.get("learner") or {}).get("id")
        and state.get("learner_page_v21_4") == "Passer un quiz / s’entraîner"
        and state.get("learner_training_mode_v23_perf") in ("Banque de questions", "Quiz préparé")
        and not any(state.get(key) for key in
                    ("_learner_progress", "active_attempt_id", "cdpo_pilot_attempt"))
    )


def _check_topic(item):
    if not isinstance(item, dict) or set(item) - set(_TEXT) - {"articles", "links", "exercises"}:
        raise ValueError
    if not all(isinstance(item.get(k, ""), str) for k in _TEXT):
        raise ValueError
    if not all(item.get(k, "").strip() for k in ("domain", "title", "reflex")):
        raise ValueError
    for key in ("articles", "exercises", "links"):
        if not isinstance(item.get(key, []), list):
            raise ValueError
    if not all(isinstance(s, str) for s in item.get("articles", []) + item.get("exercises", [])):
        raise ValueError
    for link in item.get("links", []):
        if (not isinstance(link, dict) or set(link) != {"title", "url"}
                or not all(isinstance(s, str) and s.strip() for s in link.values())):
            raise ValueError
        url = urlsplit(link["url"])
        if url.scheme != "https" or not url.hostname or url.username is not None:
            raise ValueError


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4_000_000:
        raise ValueError
    return path.read_bytes()


def _load(scope):
    root = get_setting("QA_RESOURCES_DIR", "")
    if not root or not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,63}", scope):
        return [], None
    folder = Path(root).expanduser() / scope
    if not folder.is_absolute() or folder.is_symlink() or not (folder / "memo.json").is_file():
        return [], None
    memo = json.loads(_read(folder / "memo.json"))
    if (not isinstance(memo, dict) or memo.get("scope") != scope or memo.get("version") != 1
            or not isinstance(memo.get("topics"), list)):
        raise ValueError
    for item in memo["topics"]:
        _check_topic(item)
    html = None
    if memo.get("html_sha256"):
        content = _read(folder / "index.html")
        if hashlib.sha256(content).hexdigest() != memo["html_sha256"]:
            raise ValueError
        html = content
    return memo["topics"], html


def _normalize(value):
    text = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in text if not unicodedata.combining(c))))


def _matches(item, query):
    words = _normalize(query)
    question = re.fullmatch(r"q ?0*(\d+)", words)
    if question:
        # Le numéro d'un exercice est indépendant du numéro d'article du RGPD.
        exercises = _normalize(" ".join(item.get("exercises", [])))
        return "q" + question[1] in exercises.split()
    article = re.match(r"^(?:(?:articles?|art) )?(\d+)(?: |$)", words)
    if article:
        if article[1] not in item.get("articles", []):
            return False
        words = words[article.end():]
    fields = [item.get(key, "") for key in _TEXT]
    fields.extend(item.get("exercises", []))
    fields.extend(link["title"] for link in item.get("links", []))
    corpus = _normalize(" ".join(fields))
    return all(word in corpus for word in words.split())


def _iso_matches(item, query):
    words = _normalize(query)
    q = re.fullmatch(r"(?:q|quiz) ?0*(\d+)", words)
    if q:
        reference = _normalize(" ".join([item.get("keywords", ""), *item.get("exercises", [])]))
        return q[1] in re.findall(r"\b(?:q|quiz) ?0*(\d+)\b", reference)
    content = " ".join([*(item.get(k, "") for k in _TEXT),
                        *item.get("exercises", []), *item.get("articles", [])])
    # Les numéros 5.18 et A.5.18 désignent le même thème. Une clause 5.1
    # ne doit pas être trouvée par correspondance partielle dans 5.18.
    clause = re.compile(r"(?<!\w)(?:A\.\s*)?(\d+(?:\.\d+)+)(?!\d|\.\d)", re.I)
    numbers = set(clause.findall(query))
    if numbers:
        if not numbers <= set(clause.findall(content)):
            return False
        words = _normalize(re.sub(r"\b(?:clauses?|mesures?)\b", " ", clause.sub(" ",query),flags=re.I))
    normalized = _normalize(content)
    return all(w in normalized for w in words.split())


def render(scope):
    """Dans le menu d'entraînement autorisé, hors formulaire et hors lecteur."""
    if not _training(st.session_state) or not isinstance(scope, str):
        return
    scope = scope.strip().upper()
    try:
        from utils import db_runtime, index_store, nav_scope
        # Older standalone SQLite courses can still have local study aids without
        # a managed index. Never fall back for an enrolled course or PostgreSQL.
        standalone = (db_runtime.get_database_mode() == "sqlite" and not nav_scope.enabled()
                      and get_setting("QA_INDEX_V2416") is None and scope not in index_store.scopes())
        if not standalone and (get_setting("QA_INDEX_V2416", "1") or "").strip() == "1":
            from utils import enrolment, index_html, index_learner
            login = st.session_state.learner.get("email")
            if not login:
                return
            account = enrolment.account(login, revision=st.session_state.enrol_revision)
            record = index_store.for_learner(scope, account, practice=True)
            topics = record["topics"]
            html = index_html.build(scope, topics, record["version"], index_learner.notes_for(scope)) if topics else None
        else:
            topics, html = _load(scope)
    except PermissionError:
        return
    except (OSError, ValueError, RuntimeError, RecursionError):
        st.caption("Les repères de cette formation sont temporairement indisponibles.")
        return
    if not topics:
        return
    key = "training_memo_" + scope + "_"
    with st.expander("Mes repères"):
        selected = st.selectbox("Domaine du guide", ["Tous les domaines"] +
                                list(dict.fromkeys(t["domain"] for t in topics)), key=key+"domain")
        iso = scope == "ISO27001_LA"
        query = st.text_input("Rechercher un thème, une clause ou un exercice" if iso else
                              "Rechercher un thème, un article, un guide, un modèle ou un exercice",
                              key=key+"search", max_chars=120)
        found = [t for t in topics if (selected == "Tous les domaines" or selected == t["domain"])
                 and (_iso_matches(t, query) if iso else _matches(t, query))]
        if not found:
            st.info("Aucun thème trouvé. Essaie un autre terme ou élargis le domaine.")
        else:
            labels = [t["domain"].split(" · ")[0] + " · " + t["title"] for t in found]
            choice = st.selectbox(f"Thème ({len(found)} sur {len(topics)})", labels, key=key+"topic")
            topic = found[labels.index(choice)]
            if topic.get("reference"):
                st.text(topic["reference"])
            st.text(topic["reflex"])
            if topic.get("links"):
                with st.container(horizontal=True):
                    for link in topic["links"]:
                        st.link_button(re.escape(link["title"]).replace(r"\ ", " "), link["url"])
            for name, label in (("guide", "Guide QA"), ("toolkit", "Modèle du Toolkit"),
                                ("tip", "Mise en pratique")):
                if topic.get(name):
                    st.text(label + " · " + topic[name])
            if topic.get("exercises"):
                st.markdown("**Exercices associés**")
                for exercise in topic["exercises"]:
                    st.text(exercise)
        if html:
            st.download_button("Télécharger mon index complet (HTML)", data=lambda: html,
                               file_name=f"Index_{scope}.html", mime="text/html",
                               key=key+"download", on_click="ignore")
            st.caption("Ouvre le fichier dans une autre fenêtre de ton navigateur. Ajoute les pages "
                       "de ton support et exporte ta copie personnalisée pour conserver tes repères.")
