"""Private pathway summaries and ISO messages for the navigation RC.

All selections are recomputed by the server, not from an uploaded chart or
learner-supplied identity. The CDPO trainer keeps the original V24.17 screens.
"""
from __future__ import annotations

import hashlib
import json
from math import fsum

import streamlit as st
from utils import db_runtime as db, nav_scores, orientation_exchange as exchange, orientation_store as store

_ISO = "ISO27001_LA"
_NAMES = {"CDPO": "CDPO", _ISO: "ISO 27001 Lead Auditor"}
_MARK = _NAMES[_ISO] + "\n\n"
_DENIED = "Accès indisponible pour cette formation ou cette session."
_NO_ROWS = "Aucun résultat disponible sur les six étapes. Les autres épreuves restent accessibles dans les résultats."
_NO_ROWS_ISO = "Aucun résultat disponible sur ce parcours. Les autres épreuves restent accessibles dans les résultats."


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:26]


def _setting(key):
    value = (db.get_setting(key, "1") or "").strip()
    if key == "QA_BOOKLETS_V243":
        return value.lower() in {"1", "true", "yes", "on"}
    return value == "1"


def _sim():
    return (db.get_database_mode() == "sqlite"
            and db.get_setting("QA_ORIENTATION_SIMULATION", "0") == "1")


def _guard(scope, cohort, account=None, *, messages=False):
    from utils import nav_scope
    state = st.session_state
    if (scope not in _NAMES or not cohort or not isinstance(cohort, str)
            or nav_scope.active() != scope or state.get("_nav_scope") != scope
            or not _setting("QA_NAV_V2418")
            or ((not messages or account is None) and not _setting("QA_BOOKLETS_V243"))
            or (messages and (scope != _ISO or not _setting("QA_ORIENTATION_V2417")))):
        raise PermissionError(_DENIED)
    if account is None:
        if (scope != _ISO or state.get("role") != "trainer" or not state.get("trainer_proof")
                or db._record_schema.get() != "formation_bilans"
                or cohort not in nav_scope.groups(scope)
                or messages and not _setting("QA_BILAN_V2416")):
            raise PermissionError(_DENIED)
    else:
        identity = state.get("learner") or {}
        if (state.get("role") != "learner" or db._record_schema.get() != "formation_stagiaires"
                or state.get("trainer_proof") or state.get("pilot_authenticated")
                or not account or account.get("continuation_only")
                or account.get("cohort") != cohort or identity.get("group_name") != cohort
                or identity.get("email") != account.get("login")
                or not state.get("enrol_revision") or state["enrol_revision"] != account.get("revision")):
            raise PermissionError(_DENIED)


def _fmt(number):
    return f"{number:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _metric(label, entries, minimum):
    valid = [v for v in entries if v is not None and v[1] > 0]
    if len(valid) < minimum:
        return dict(name=label, count="—", rate="—", points="—")
    got, possible = [fsum(v[i] for v in valid) for i in (0, 1)]
    return dict(name=label, count=str(len(valid)), points=f"{_fmt(got)} / {_fmt(possible)}",
                rate=_fmt(got * 100 / possible) + " %")


def _summary(scope, people, collective):
    """Project anonymous, presentation-only values. Never return credentials or names."""
    minimum = 3 if collective else 1
    if (scope not in _NAMES or len(people) < minimum or not collective and len(people) != 1
            or collective and (len({p.get("uid") for p in people}) != len(people)
                               or any(not p.get("uid") for p in people))):
        raise ValueError("Vérifie le nombre de parcours sélectionnés.")
    if scope == _ISO:
        return _summary_iso(people, collective, minimum)
    label = "Examen blanc · Série " + ("1" if scope == "CDPO" else "A")
    stages = [_metric(name, [p["totals"][i] for p in people], minimum)
              for i, name in enumerate(("Positionnement", "Jour 1", "Jour 2", "Jour 3", "Jour 4", label))]
    detail = [p["stages"][5] for p in people if p["stages"][5]]
    # Avoid revealing the score of one or two learners by subtraction.
    if collective and 0 < sum(bool(p["totals"][5]) for p in people) - len(detail) < minimum:
        detail = []
    domains = [_metric(f"D{i+1} · {name}", [row[i] for row in detail], minimum)
               for i, name in enumerate(nav_scores.DOMAINS[scope])]
    before_after = [p for p in people if p["paired"] and p["totals"][0] and p["totals"][5]]
    gap = "—"
    if len(before_after) >= minimum:
        sizes = [sum(bool(p["totals"][i]) for p in people) for i in (0, 5)]
        if not any(0 < size-len(before_after) < minimum for size in sizes):
            def rate(i):
                return 100 * fsum(p["totals"][i][0] for p in before_after) / fsum(p["totals"][i][1] for p in before_after)
            delta = round(rate(5)-rate(0), 2)
            gap = ("+" if delta > 0 else "") + _fmt(delta) + " pts"
            if collective:
                gap += f" · {len(before_after)} pers."
    note = ("Premier positionnement et dernière remise par étape. Seuls les parcours présents aux deux étapes "
            "sont comparés. Un écart de score ne prouve pas une progression. ")
    note += ("Un tiret indique un résultat absent ou masqué pour préserver la confidentialité des petits groupes." if collective else
             "Un tiret indique un résultat absent ou une ventilation indisponible.")
    return dict(collective=collective, stages=stages, domains=domains, gap=gap, note=note,
                subtitle=(f"{len(people)} comptes sélectionnés" if collective else "Parcours personnel") +
                         "   ·   Quatre journées et première série d’examen blanc")



def _summary_iso(people, collective, minimum):
    """Les comparaisons A et B ont leurs propres effectifs appariés."""
    def value(p, key, i):
        values = p[key]
        return values[i] if i < len(values) else None

    labels = ("Positionnement", "Jour 1", "Jour 2", "Jour 3", "Jour 4",
              "Examen blanc A", "P20+", "Examen blanc B")
    stages = [_metric(labels[i], [value(p, "totals", i) for p in people], minimum)
              for i in nav_scores.ISO_ORDER]

    def by_domain(i):
        detail = [value(p, "stages", i) for p in people if value(p, "stages", i)]
        if collective and 0 < sum(bool(value(p, "totals", i)) for p in people) - len(detail) < minimum:
            detail = []
        # Si une seule personne contribue à un domaine, masquer toute la
        # ventilation de cette étape plutôt que permettre un calcul par différence.
        if collective and any(0 < sum(row[j][1] > 0 for row in detail) < minimum
                              for j in range(7)):
            detail = []
        return [_metric(f"D{j+1} · {name}", [row[j] for row in detail], minimum)
                for j, name in enumerate(nav_scores.DOMAINS[_ISO])]

    def gap_between(a, b, flag):
        paired = [p for p in people if p.get(flag) and value(p, "totals", a) and value(p, "totals", b)]
        if len(paired) < minimum:
            return "—"
        sizes = [sum(bool(value(p, "totals", i)) for p in people) for i in (a, b)]
        if any(0 < size-len(paired) < minimum for size in sizes):
            return "—"
        def rate(i):
            return 100 * fsum(p["totals"][i][0] for p in paired) / fsum(p["totals"][i][1] for p in paired)
        delta = round(rate(b)-rate(a), 2)
        return ("+" if delta > 0 else "") + _fmt(delta) + " pts" + (
            f" · {len(paired)} pers." if collective else "")

    return dict(collective=collective, stages=stages, domains=by_domain(5), domains_b=by_domain(7),
                gap=gap_between(0, 5, "paired"), gap_b=gap_between(0, 7, "paired_b"),
                gap_ab=gap_between(5, 7, "paired_ab"),
                subtitle=(f"{len(people)} comptes sélectionnés" if collective else "Parcours personnel") +
                         "   ·   Quatre journées et huit évaluations",
                note=("Premier positionnement, dernière remise de chaque autre activité. "
                      "Les écarts sont calculés sur les mêmes personnes dans l’ordre des remises. "
                      "Un écart de score ne prouve pas une progression. " +
                      ("Le tiret indique une absence ou un résultat masqué (confidentialité)." if collective else
                       "Le tiret indique une absence de résultat ou de détail.")))

def _table(rows, collective, label):
    def item(row):
        return {label: row["name"], **({"Remises": row["count"]} if collective else {}),
                "Points": row["points"], "Réussite": row["rate"]}
    st.dataframe([item(row) for row in rows], hide_index=True, width="stretch", height="content")


def _show(report, *, detail=False):
    if all(row["rate"] == "—" for row in report["stages"]):
        st.info("Aucune étape ne réunit trois remises dans cette sélection." if report["collective"] else (_NO_ROWS_ISO if "gap_b" in report else _NO_ROWS))
        return False
    _table(report["stages"], report["collective"], "Étape")
    if "gap_b" in report:
        cols = st.columns(3)
        for col, label, key in zip(cols, ("Initial → A", "Initial → B", "A → B"), ("gap", "gap_b", "gap_ab")):
            col.metric(label, report[key])
    if detail:
        st.subheader("Domaines de l’examen blanc" + (" A" if "domains_b" in report else ""))
        _table(report["domains"], report["collective"], "Domaine")
        if "domains_b" in report:
            st.subheader("Domaines de l’examen blanc B")
            _table(report["domains_b"], report["collective"], "Domaine")
    st.caption(report["note"])
    return True


def _names(people):
    names = {}
    for n, person in enumerate(people, 1):
        name = " ".join((person.get("name") or "").split())
        if not name or "@" in name or name.casefold() == (person.get("login") or "").casefold():
            name = "Stagiaire"
        names[person["uid"]] = f"{n:02d} · {name}"
    if len(names) != len(people):
        raise PermissionError(_DENIED)
    return names


def _select(people, collective, key):
    names = _names(people)
    if not people:
        st.info("Aucun compte actif dans cette session.")
        return []
    if collective:
        if len(people) < 3:
            st.info("Le bilan collectif nécessite au moins trois stagiaires actifs. Choisis le mode individuel.")
            return []
        chosen = st.multiselect("Stagiaires retenus", list(names), default=list(names),
                                format_func=names.get, key=key+"_group")
        if len(chosen) < 3:
            st.info("Conserve au moins trois stagiaires pour le collectif.")
            return []
    else:
        uid = st.selectbox("Stagiaire", list(names), format_func=names.get, key=key+"_one")
        chosen = [uid]
    return [p for p in people if p["uid"] in chosen]


def books(scope, cohort, account=None, learner=None):
    """Learners can request only their personal summary. No public collective PDF."""
    try:
        _guard(scope, cohort, account)
        if (account is None) != (learner is None):
            raise PermissionError(_DENIED)
        data = nav_scores.build(scope, [cohort], account=account, learner=learner)
        people = data["people"]
        collective = False
        key = "nvb_" + _key(scope, cohort, [p.get("uid") for p in people])
        if account is None:
            st.header("Livrets pédagogiques")
            options = ["Livret individuel", "Livret collectif"]
            collective = st.radio("Type de livret", options, horizontal=True, key=key+"_type") == options[1]
            people = _select(people, collective, key)
            if not people:
                return
        else:
            if len(people) != 1 or people[0].get("uid") or people[0].get("cohort"):
                raise PermissionError(_DENIED)
            st.header("Mes livrets")
        report = _summary(scope, people, collective)
        st.caption(_NAMES[scope]+" · "+report["subtitle"])
        if not _show(report, detail=True):
            return
        from utils import nav_report_pdf
        data = nav_report_pdf.book(scope, report, simulation=_sim())
        name = "collectif" if collective else "individuel"
        st.download_button("Télécharger le livret PDF", data, f"Livret_{scope}_{name}.pdf",
                           "application/pdf", on_click="ignore", type="primary", key=key+_key(people))
        st.caption("Le PDF ne contient aucun nom. Consulte les résultats pour le détail des autres activités.")
    except (ValueError, PermissionError, RuntimeError, OSError, ImportError):
        st.warning("Livret indisponible. Vérifie la sélection et la période de consultation.")


def _route(cohort, kind, uids):
    """Resolve server-only recipient tokens again immediately before publication."""
    _guard(_ISO, cohort, messages=True)
    members = nav_scores.roster(_ISO, cohort)
    recipients = {m["uid"]: m["login"] for m in members if m["active"]}
    if (len(recipients) != len(members) or not set(uids).issubset(recipients)
            or len(set(uids)) != len(uids)):
        raise PermissionError(_DENIED)
    return store._recipients(kind, [recipients[uid] for uid in uids])


def _draft(cohort, kind, uids):
    work = exchange.start()
    work["destination"] = _key(_ISO, cohort, kind, uids)
    return work


def _add(work, note, message, source="Formateur"):
    typed = exchange.clean(message, public=True)
    if len(_MARK + typed) > 9000:
        raise ValueError("Le message dépasse la longueur autorisée.")
    private = note.strip() or "Aucune note privée."
    if " ".join(private.casefold().split()) in " ".join(typed.casefold().split()):
        raise ValueError("Retire la note privée de la zone destinée aux stagiaires.")
    exchange.append(work, private, _MARK + typed, source)


def _publish(work, number, cohort, kind, uids):
    if work.get("destination") != _key(_ISO, cohort, kind, uids):
        raise PermissionError(_DENIED)
    to = _route(cohort, kind, uids)
    body = exchange.ready(work, number)
    if not body.startswith(_MARK):
        raise PermissionError(_DENIED)
    work["sent"] = store.publish(cohort, kind, to, body, work["ref"], number)


def _download(kind, body, key, revision):
    code = "Bilan" if kind == "collectif" else "Orientation"
    name = f"ISO27001_LA_{code}_R{revision:02d}"
    text = ("Simulation · Données fictives\n\n" if _sim() else "") + body
    with st.container(horizontal=True):
        try:
            from utils import nav_report_pdf
            data = nav_report_pdf.message(kind, body, simulation=_sim())
        except (ValueError, RuntimeError, OSError, ImportError):
            st.caption("PDF indisponible. Tu peux conserver le texte.")
        else:
            st.download_button("Télécharger le PDF", data, name+".pdf", "application/pdf",
                               key=key+"_pdf", on_click="ignore")
        st.download_button("Télécharger le texte", text.encode("utf-8-sig"), name+".txt",
                           "text/plain", key=key+"_txt", on_click="ignore")


def _agent_panel(work, stats, kind):
    """Same revision and human approval as the existing manual editor."""
    if not stats or not stats["activites"]:
        st.info("L’échange avec l’agent nécessite des résultats publiés. La rédaction manuelle reste disponible.")
        return
    from utils import iso_orientation
    n, ref = len(work["versions"])+1, work["ref"]
    key = f"nvo_agent_{ref}_{n}_"
    data = iso_orientation.package(stats, ref, n, _sim())
    with st.expander("Échange avec l’agent ISO 27001 Lead Auditor", expanded=not work["versions"]):
        st.caption("Une sélection par conversation. Aucun envoi automatique. Les résultats individuels restent confidentiels même sans nom.")
        with st.expander("Vérifier le JSON avant de le partager"):
            st.json(data, expanded=False)
        suffix = f"{kind}_{ref}_R{n:02d}"
        cols = st.columns(2)
        cols[0].download_button("1 · Parcours JSON", exchange.encode(data), f"ISO_LA_Parcours_{suffix}.json",
                              "application/json", key=key+"json", on_click="ignore")
        cols[1].download_button("2 · Consigne TXT", iso_orientation.instructions(data).encode("utf-8"),
                              f"ISO_LA_Consigne_{suffix}.txt", "text/plain", key=key+"txt", on_click="ignore")
        st.caption("Première ligne attendue. Joins les deux exports à l’agent spécialisé ISO.")
        st.code(exchange.header(ref, n), language=None)
        with st.form(key+"import"):
            raw = st.text_area(f"Retour complet de l’agent · R{n:02d}", height=185, max_chars=19000,
                               placeholder=f"{exchange.header(ref, n)}\n[FORMATEUR]\n…\n[MESSAGE {kind.upper()}]\n…\n[FIN]")
            if st.form_submit_button("Enregistrer le retour de l’agent"):
                try:
                    note, body = exchange.parse(raw, ref, n, kind)
                    _add(work, note, body, "Agent ISO")
                except ValueError as exc:
                    st.warning(str(exc))
                else:
                    work["edit"] = False
                    st.rerun()


def _editor(cohort, kind, selected, signature, names, stats=None):
    uids = [p["uid"] for p in selected]
    drafts = st.session_state.setdefault("_nav_iso_drafts", {})
    if signature not in drafts:
        drafts[signature] = _draft(cohort, kind, uids)
    work = drafts[signature]
    n = len(work["versions"])
    key = f"nvo_{signature}_{n}_"
    record = work["versions"][-1] if n else {}
    destination = ", ".join(names[uid] for uid in uids)
    st.text("Destinataires · "+destination)
    _agent_panel(work, stats, kind)
    if not n or work.get("edit"):
        st.markdown("**Rédaction manuelle**")
        with st.form(key+"edit"):
            st.caption("Les brouillons et les notes privées restent dans cet espace de travail. Enregistre avant de changer de sélection.")
            note = st.text_area("Note privée du formateur", value=record.get("note", ""),
                                max_chars=9000, key=key+"note")
            text = st.text_area("Message destiné aux stagiaires", value=record.get("body", "").removeprefix(_MARK),
                                height=225, max_chars=8900, key=key+"body",
                                placeholder="Rappelle les acquis observés et propose un exercice nouveau avec une durée et un critère de réussite.")
            if st.form_submit_button("Prévisualiser le message", type="primary"):
                try:
                    _add(work, note, text)
                except ValueError as exc:
                    st.warning(str(exc))
                else:
                    work["edit"] = False
                    st.rerun()
            if n and st.form_submit_button("Annuler la modification"):
                work["edit"] = False
                st.rerun()
        return
    st.subheader(f"Version R{n:02d}")
    st.caption(record["source"] + " · Référence " + work["ref"])
    with st.expander("Note privée du formateur · jamais publiée"):
        st.text(record["note"])
    if n > 1:
        with st.expander("Consulter les révisions précédentes"):
            for i, item in enumerate(work["versions"][:-1], 1):
                st.markdown(f"**R{i:02d}**")
                st.text(item["body"])
    with st.container(border=True):
        st.markdown("**Aperçu côté stagiaire**")
        st.text(record["body"])
    if st.button("Modifier le message", key=key+"edit_button"):
        work["edit"] = True
        st.rerun()
    if work["approved"] != n:
        ok = st.checkbox("J’ai relu le message et vérifié les destinataires", key=key+"ok")
        if st.button("Valider le message", type="primary", key=key+"approve", disabled=not ok) and ok:
            exchange.approve(work, n, record["body"])
            st.rerun()
        return
    _download(kind, record["body"], key, n)
    if work["sent"]:
        row = next((h for h in store.history(cohort) if h["id"] == work["sent"]), None)
        if row and row["active"]:
            st.success("Version publiée dans « Mes conseils ». Retrait possible dans « Messages publiés ».")
        else:
            st.info("Cette version a été retirée ou remplacée.")
        return
    st.caption("Cette version est validée. La publication remplace le conseil du même type pour les seuls destinataires retenus.")
    agreed = st.checkbox("Je confirme la publication dans les espaces sélectionnés", key=key+"yes")
    if st.button("Publier dans Mes conseils", type="primary", key=key+"send", disabled=not agreed) and agreed:
        _publish(work, n, cohort, kind, uids)
        st.rerun()


def _history(cohort):
    members = nav_scores.roster(_ISO, cohort)
    by_uid = _names(members)
    labels = {m["login"]: by_uid[m["uid"]] for m in members}
    records = [r for r in store.history(cohort) if r["body"].startswith(_MARK)]
    if not records:
        st.info("Aucun conseil ISO publié pour cette session.")
        return
    for row in records:
        typ = "Bilan du groupe" if row["kind"] == "collectif" else "Orientation individuelle"
        flag = "Retiré" if row["withdrawn"] else ("Remplacé" if not row["active"]
                else f"Visible · {row['active_count']}/{row['recipient_count']}")
        prefix = "nvo_hist_" + row["id"]
        with st.expander(f"{typ} · R{row['revision']:02d} · {row['created']} · {flag}"):
            st.text("Destinataires · " + (", ".join(labels.get(r, "Ancienne inscription")
                                                 for r in row["recipients"]) or "Anciennes inscriptions"))
            st.text(row["body"])
            _download(row["kind"], row["body"], prefix, row["revision"])
            if row["active"]:
                agreed = st.checkbox("Je confirme le retrait de cette publication", key=prefix+"_yes")
                if st.button("Retirer des espaces stagiaires", key=prefix+"_remove", disabled=not agreed) and agreed:
                    _guard(_ISO, cohort, messages=True)
                    store.withdraw(cohort, row["id"])
                    st.session_state["_nav_iso_withdrawn"] = cohort
                    st.rerun()


def bilan(scope, cohort):
    try:
        _guard(scope, cohort, messages=True)
        st.header("Bilan pédagogique")
        st.caption("ISO 27001 Lead Auditor · Agent spécialisé ou rédaction manuelle. Aucun envoi par courriel.")
        if st.session_state.pop("_nav_iso_withdrawn", None) == cohort:
            st.success("Publication retirée. Les copies déjà téléchargées sont conservées.")
        options = ["Bilan collectif · 4 jours", "Orientation individuelle", "Messages publiés"]
        mode = st.radio("Type de bilan", options, horizontal=True, key="nvo_mode_"+_key(cohort))
        if mode == options[2]:
            _history(cohort)
            return
        collective = mode == options[0]
        kind = "collectif" if collective else "individuel"
        people = nav_scores.build(scope, [cohort])["people"]
        key = _key(scope, cohort, [p["uid"] for p in people])
        selected = _select(people, collective, "nvo_"+key)
        if not selected:
            return
        report = _summary(scope, selected, collective)
        if not _show(report):
            st.caption("En l’absence de données suffisantes, limite le message à des consignes de travail, sans conclusion sur les acquis.")
        from utils import iso_orientation
        stats = iso_orientation.build(cohort, [p["uid"] for p in selected], collective=collective)
        signature = _key(scope, cohort, kind, selected, stats)
        _editor(cohort, kind, selected, signature, _names(people), stats)
    except (ValueError, PermissionError, RuntimeError, OSError):
        st.warning("Bilan indisponible. Vérifie la sélection, les accès et les résultats enregistrés.")


def inbox(scope, account):
    try:
        _guard(scope, account.get("cohort") if account else None, account, messages=True)
        st.header("Mes conseils")
        st.caption("ISO 27001 Lead Auditor · Conseils publiés pour ton compte dans cette session.")
        st.button("Actualiser mes conseils", key="nvo_reload")
        rows = [r for r in store.inbox(account) if r["body"].startswith(_MARK)]
        if not rows:
            st.info("Aucun message publié pour ton compte pour le moment.")
        for row in rows:
            with st.container(border=True):
                st.subheader("Bilan du groupe" if row["kind"] == "collectif" else "Mon orientation")
                st.caption(f"Publié le {row['created']} · Version R{row['revision']:02d}")
                st.text(row["body"])
                _download(row["kind"], row["body"], "nvo_in_"+row["kind"], row["revision"])
    except (ValueError, PermissionError, RuntimeError, OSError):
        st.warning("Accès aux messages indisponible. Vérifie ton invitation et la période de consultation.")
