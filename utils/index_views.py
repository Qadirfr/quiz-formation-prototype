"""Shared read-only controls for the training index."""
import re
import streamlit as st
from utils import index_store as store, nav_scope

_FIELDS = {
    "domain": "Domaine", "title": "Titre du thème", "reflex": "Réflexe à retenir",
    "reference": "Référence affichée", "articles": "Articles ou clauses",
    "keywords": "Mots-clés", "guide": "Guide et pages", "toolkit": "Modèle du Toolkit",
    "tip": "Mise en pratique", "links": "Liens utiles", "exercises": "Exercices associés",
}


def _display(item):
    with st.container(border=True):
        st.caption("Thème et domaine")
        st.text(item["title"] + "  ·  " + item["domain"])
        if item.get("reference"):
            st.text(item["reference"])
        if item.get("articles"):
            st.text("Articles ou clauses · " + ", ".join(item["articles"]))
        st.markdown("**Réflexe à retenir**")
        st.text(item["reflex"])
        for k in ("guide", "toolkit", "tip", "keywords"):
            if item.get(k):
                st.text(_FIELDS[k] + " · " + item[k])
        if item.get("exercises"):
            st.markdown("**Exercices associés**")
            for row in item["exercises"]:
                st.text("• " + row)
        for link in item.get("links", []):
            # Do not render external images or nested links through Markdown labels.
            label = re.sub(r"([\\`*_{}\[\]()<>!])", r"\\\1", link["title"])
            st.link_button(label, link["url"])


def _browser(topics, key, focus=None, *, scope=None, version=None):
    if not topics:
        st.info("Ajoute le premier thème de cette formation.")
        return None
    # Streamlit discards a widget key when its page disappears. Keep the last
    # selection per course and per edition, never across accounts or roles.
    state = st.session_state
    saved = {}
    if scope and scope == nav_scope.active():
        owner = (state.get("role"), (state.get("learner") or {}).get("id"), state.get("enrol_revision"))
        record = state.setdefault("_nav_filters_index", {}).setdefault((owner, scope), {})
        edition = key if version is None else version
        if record.get("edition") != edition:
            record.clear()
            record["edition"] = edition
        saved = record
    domains = [None] + list(dict.fromkeys(t["domain"] for t in topics))
    default = saved.get("domain")
    left, right = st.columns([1, 2])
    domain = left.selectbox("Domaine du guide", domains,
                            index=domains.index(default) if default in domains else 0,
                            format_func=lambda d: d or "Tous les domaines", key=key+"domain")
    example = "Ex. A.5.18, clause 10.2, Q15" if scope == "ISO27001_LA" else "Thème, article, exercice…"
    query = right.text_input("Rechercher dans l’index", placeholder=example, value=saved.get("query", ""),
                             max_chars=120, key=key+"query")
    saved.update(domain=domain, query=query)
    found = {t["uid"]: t for t in topics if (not domain or t["domain"] == domain)
             and (not query.strip() or store.matches(t, query, scope))}
    if not found:
        st.info("Aucun thème trouvé. Efface la recherche ou change de domaine.")
        return None
    ids = list(found)
    def label(uid):
        return found[uid]["domain"].split(" · ")[0] + " · " + found[uid]["title"]
    focus = saved.get("selected", focus)
    uid = st.selectbox(f"Thème ({len(found)} sur {len(topics)})", ids,
                       index=ids.index(focus) if focus in ids else 0, format_func=label, key=key+"selected")
    if uid not in found:
        return None
    saved["selected"] = uid
    return found[uid]
