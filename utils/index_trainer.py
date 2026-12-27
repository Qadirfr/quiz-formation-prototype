"""Private, per-session trainer workspace. Only an explicit publication changes the index."""
from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import urlsplit

import streamlit as st
from utils import db_runtime, index_html, index_store as store

from utils.index_views import _FIELDS, _display, _browser


def _authorized():
    return (st.session_state.get("role") == "trainer" and bool(st.session_state.get("trainer_proof"))
            and db_runtime._record_schema.get() == "formation_bilans")


def _fields(topic):
    raw = {k: topic.get(k, "") for k in _FIELDS}
    raw["articles"] = ", ".join(topic.get("articles", []))
    raw["exercises"] = "\n".join(topic.get("exercises", []))
    raw["links"] = "\n".join(item["title"] + " | " + item["url"] for item in topic.get("links", []))
    return raw


def _topic(raw, previous):
    item = dict(previous)
    unchanged = _fields(previous)
    for k in _FIELDS:
        value = raw[k].strip()
        if raw[k] == unchanged[k] and (k in previous or not value):
            continue
        if k == "articles":
            item[k] = list(dict.fromkeys(v.strip() for v in re.split(r"[,;\n]", value) if v.strip()))
        elif k == "exercises":
            item[k] = [v.strip() for v in value.splitlines() if v.strip()]
        elif k == "links":
            links = []
            for line, content in enumerate(value.splitlines(), 1):
                if not content.strip():
                    continue
                title, _, url = content.rpartition("|")
                title, url = title.strip(), url.strip()
                try:
                    parts = urlsplit(url)
                    good = parts.scheme == "https" and parts.hostname and parts.username is None
                except ValueError:
                    good = False
                if not title or not good or any(c.isspace() for c in url):
                    raise ValueError(f"Ligne {line} des liens. Indique un libellé, puis | et une adresse HTTPS.")
                links.append({"title": title, "url": url})
            item[k] = links
        else:
            item[k] = value
    if not all(item.get(k) for k in ("domain", "title", "reflex")):
        raise ValueError("Renseigne le domaine, le titre et le réflexe à retenir.")
    return item


def _diff(original, revised):
    previous = {x["uid"]: x for x in original}
    result = []
    for item in revised:
        old = previous.get(item["uid"])
        if old is None:
            result.append(("Ajout", item["title"]))
        elif old != item:
            changed = ", ".join(_FIELDS[k] for k in _FIELDS if old.get(k) != item.get(k))
            result.append((changed, item["title"]))
    return result


def _digest(topics):
    return hashlib.sha256(json.dumps(topics, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _backup(scope, draft):
    return json.dumps(dict(format="index-brouillon-v1", scope=scope, version=draft["version"],
                           origine=_digest(draft["base"]), topics=draft["topics"]),
                      ensure_ascii=False, indent=2).encode("utf-8")


def _import(data, scope, current):
    if len(data) > 4_000_000:
        raise ValueError("Ce fichier dépasse 4 Mo.")
    try:
        doc = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ValueError("Choisis un brouillon JSON téléchargé depuis l’index pédagogique.") from None
    if (not isinstance(doc, dict) or doc.get("format") != "index-brouillon-v1"
            or doc.get("scope") != scope or doc.get("version") != current["version"]
            or doc.get("origine") != _digest(current["topics"]) or not isinstance(doc.get("topics"), list)):
        raise ValueError("Ce brouillon ne correspond pas à la formation et à la version publiées.")
    if any(not isinstance(item, dict) or not item.get("uid") for item in doc["topics"]):
        raise ValueError("Le fichier ne contient pas les identifiants attendus pour chaque thème.")
    topics = store.validate(doc["topics"])
    uids = [x["uid"] for x in current["topics"]]
    if [x["uid"] for x in topics[:len(uids)]] != uids or not _diff(current["topics"], topics):
        raise ValueError("Le fichier doit conserver tous les thèmes d’origine dans l’ordre et comporter une modification.")
    original = {t["uid"]: t for t in current["topics"]}
    focus = next(t["uid"] for t in topics if original.get(t["uid"]) != t)
    return {"base": current["topics"], "version": current["version"], "topics": topics, "focus": focus}


def _goto(work, page, notice=None):
    work["page"] = page
    work["epoch"] += 1
    if notice:
        work["notice"] = notice
    st.rerun()


def _start(work, published, item):
    if "draft" not in work:
        work["draft"] = {"base": published["topics"], "version": published["version"],
                         "topics": list(published["topics"])}
    work["edit"] = {"previous": item or {}, "values": _fields(item or {})}
    _goto(work, "edit")


def _change(raw, field, key):
    # Streamlit discards inactive widget keys. Retain the text in the trainer's
    # own workspace even when the sidebar leads to another page.
    raw[field] = st.session_state[key]


def _editor(work, key, scope=None):
    iso = scope == "ISO27001_LA"
    edit, draft = work["edit"], work["draft"]
    previous, raw = edit["previous"], edit["values"]
    st.subheader("Modifier un thème" if previous else "Ajouter un thème")
    st.caption("Le domaine, le titre et le réflexe sont obligatoires. La saisie reste privée dans cette session.")
    st.caption("Évite les noms, coordonnées et corrigés dans les contenus destinés aux stagiaires.")
    def field(container, k, height=None, help=None, placeholder=None):
        fn = container.text_area if height else container.text_input
        options = {"height": height} if height else {}
        raw[k] = fn(_FIELDS[k], value=raw[k], key=key+k, on_change=_change,
                    args=(raw, k, key+k), help=help, placeholder=placeholder, **options)
    with st.container(border=True):
        l, r = st.columns([1, 2])
        field(l, "domain", placeholder="Ex. D1 · Fondamentaux du SMSI" if iso else "Ex. D1 · Principes et droits")
        field(r, "title")
        field(st, "reflex", 110)
        l, r = st.columns(2)
        field(l, "reference", placeholder="Ex. ISO/IEC 27001 · § 9.2.2" if iso else "Ex. Art. 3 § 1 et 2")
        field(r, "articles", help="Sépare les références par des virgules.", placeholder="Ex. 9.2.2, A.5.18" if iso else "Ex. 5, 6, 13")
        field(st, "keywords")
        l, r = st.columns(2)
        field(l, "guide")
        field(r, "toolkit")
        field(st, "tip", 85)
        field(st, "exercises", 100, placeholder="Un exercice par ligne")
        st.caption("Pour chaque lien, indique un libellé puis le signe | et l’adresse HTTPS. Un lien par ligne.")
        field(st, "links", 110, placeholder="Ressource | https://exemple.fr/guide")
    left, right = st.columns(2)
    if left.button("Prévisualiser le brouillon", type="primary", key=key+"preview"):
        try:
            item = _topic(raw, previous)
            items = list(draft["topics"])
            index = items.index(previous) if previous else len(items)
            items[index:index+1] = [item]
            checked = store.validate(items)
            if not _diff(draft["base"], checked):
                raise ValueError("Modifie au moins un champ avant de prévisualiser le brouillon.")
        except (ValueError, RuntimeError) as exc:
            st.error(str(exc))
        else:
            draft["topics"] = checked
            draft["focus"] = checked[index]["uid"]
            del work["edit"]
            _goto(work, "preview")
    if right.button("Annuler la saisie", key=key+"cancel"):
        del work["edit"]
        if draft["topics"] == draft["base"]:
            del work["draft"]
            _goto(work, "browse")
        else:
            _goto(work, "preview")


def _download(scope, version, topics, key, draft=False):
    if topics:
        prefix = "Brouillon" if draft else "Index"
        label = "Télécharger l’aperçu HTML" if draft else "Télécharger l’index HTML"
        st.download_button(label, data=index_html.build(scope, topics, version, draft=draft),
                           file_name=f"{prefix}_{scope}_V{version}.html", mime="text/html",
                           key=key+"html", on_click="ignore")


def _preview(work, scope, current, key):
    draft = work["draft"]
    topics, base = draft["topics"], draft["version"]
    stale = base != current["version"] or draft["base"] != current["topics"]
    st.subheader(f"Brouillon privé · {len(topics)} thème{'s' if len(topics) > 1 else ''}")
    if stale:
        st.warning("L’index publié a changé. Sauvegarde le brouillon puis reporte tes modifications sur la dernière version.")
    st.caption("Le brouillon reste disponible jusqu’à la déconnexion. Télécharge le JSON pour le reprendre sur la même version.")
    with st.container(border=True):
        st.markdown("**Modifications à publier**")
        for change, title in _diff(draft["base"], topics):
            st.text(f"{title} · {change}")
        st.download_button("Sauvegarder le brouillon JSON", _backup(scope, draft),
                           f"Brouillon_{scope}_V{base}.json", "application/json",
                           key=key+"json", on_click="ignore")
    item = _browser(topics, key, draft.get("focus"), scope=scope)
    if item:
        _display(item)
    _actions(work, current, item, key)
    _download(scope, base + 1, topics, key, True)
    st.divider()
    if base:
        st.caption(f"La publication remplace la version {base} pour tous les stagiaires autorisés de {store.course_label(scope)}. "
                   "L’historique reste disponible.")
    else:
        st.caption(f"La première publication rend l’index accessible aux stagiaires autorisés de {store.course_label(scope)}.")
    if st.button(f"Publier la version {base+1}", type="primary", disabled=stale, key=key+"publish"):
        if not stale and _authorized():
            result = store.publish(scope, topics, base)
            work["focus"] = draft.get("focus")
            work.pop("draft")
            _goto(work, "browse", f"Version {result['version']} publiée.")
    with st.expander("Abandonner le brouillon"):
        sure = st.checkbox("Je confirme l’abandon du brouillon", key=key+"confirm")
        if st.button("Abandonner", disabled=not sure, key=key+"discard") and sure:
            work.pop("draft")
            _goto(work, "browse")


def _actions(work, current, item, key):
    left, right = st.columns(2)
    if item and left.button("Modifier ce thème", key=key+"edit"):
        _start(work, current, item)
    if right.button("Ajouter un thème", key=key+"new"):
        _start(work, current, None)


def _history(work, scope, current, key):
    st.subheader("Historique des versions")
    if st.button("Retour à la version publiée", key=key+"back"):
        _goto(work, "browse")
    versions = {v["version"]: v for v in store.history(scope) if v["version"] < current["version"]}
    if not versions:
        st.info("La première publication est la seule version disponible.")
        return
    version = st.selectbox("Version à consulter", list(versions), key=key+"history",
                           format_func=lambda v: f"Version {v} · {versions[v].get('created') or 'origine'}")
    previous = versions[version]
    detail = key + str(version) + "_" + str(current["version"]) + "_"
    item = _browser(previous["topics"], detail, scope=scope)
    if item:
        _display(item)
    _download(scope, version, previous["topics"], detail)
    st.info("La restauration republie tous les thèmes de l’ancienne version. Les éditions précédentes restent disponibles.")
    confirmed = st.checkbox(f"Je confirme la restauration de la version {version}", key=detail+"confirm")
    if st.button("Restaurer cette version", disabled=not confirmed, key=detail+"restore"):
        if confirmed and _authorized():
            result = store.restore(scope, version, current["version"])
            _goto(work, "browse", f"Version {version} restaurée et publiée en version {result['version']}.")


def _browse(work, scope, current, key):
    topics = current["topics"]
    item = _browser(topics, key, work.get("focus"), scope=scope)
    _actions(work, current, item, key)
    if item:
        _display(item)
    _download(scope, current["version"], topics, key)
    if current["version"] and st.button("Historique", key=key+"history"):
        _goto(work, "history")
    with st.expander("Reprendre un brouillon JSON"):
        source = st.file_uploader("Brouillon de cette version", type=["json"], key=key+"file")
        if source and st.button("Prévisualiser le fichier", key=key+"import"):
            work["draft"] = _import(source.getvalue(), scope, current)
            _goto(work, "preview")


def trainer():
    if not _authorized():
        return
    st.header("Index pédagogique")
    try:
        scopes = store.visible_scopes()
        if not scopes:
            st.info("Aucun index n’est configuré pour cette formation.")
            return
        scope = st.selectbox("Formation de l’index", scopes, key="qa_idx_scope", format_func=store.course_label) if len(scopes)>1 else scopes[0]
        current = store.current(scope)
        work = st.session_state.setdefault("qa_idx_work_"+scope, {"page": "browse", "epoch": 0})
        if notice := work.pop("notice", None):
            st.success(notice)
        total = len(current["topics"])
        if current["version"]:
            st.caption(f"{store.course_label(scope)} · Version publiée {current['version']} · {total} thème{'s' if total > 1 else ''}")
        else:
            st.caption(f"{store.course_label(scope)} · Aucune version publiée")
        if work["page"] == "browse":
            st.caption("Pour ouvrir l’index aux stagiaires, sélectionne l’index de cette formation "
                       "dans les activités de leur promotion, sous « Mes stagiaires ».")
        key = f"qa_idx_{scope}_{work['epoch']}_"
        if work["page"] == "edit":
            _editor(work, key, scope)
        elif work["page"] == "preview":
            _preview(work, scope, current, key)
        elif work["page"] == "history":
            _history(work, scope, current, key)
        else:
            _browse(work, scope, current, key+str(current["version"])+"_")
    except PermissionError:
        st.error("Accès à l’index indisponible.")
    except (ValueError, RuntimeError) as exc:
        st.error(str(exc))
