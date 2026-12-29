"""One read-only results timeline for both roles. Never duplicate a stored attempt."""
from datetime import datetime, timezone
from hashlib import sha256
from inspect import signature
import json
import logging
from zoneinfo import ZoneInfo

import streamlit as st
from utils import db_runtime, learner_db, progress_model, written_history, written_ui

PAGE = "Résultats"
NAV = "qa_trainer_space"
_LOG = logging.getLogger(__name__)


def _key(*parts):
    return sha256(json.dumps(parts, default=str).encode()).hexdigest()[:28]


def identity(row):
    # A paper and a quiz are never the same event, even with identical IDs/titles.
    if row.get("kind") == "written":
        return _key("written", row["slug"], str(row["id"]))
    return _key("quiz", str(row["id"]))


def _date(row):
    raw = row.get("published_at") or row.get("finished_at") or row.get("created_at")
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return datetime.min.replace(tzinfo=timezone.utc)


def _when(row):
    dt = _date(row)
    return dt.astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y · %H:%M") if dt.year > 1 else "—"


def merge(quizzes, papers):
    """Deduplicate by immutable source ID, not learner/date/title. Preserve real retakes."""
    rows = {}
    for item in quizzes:
        rows[identity(item)] = dict(item, kind="quiz", state="published")
    for item in papers:
        key = identity(item)
        if rows.get(key, {}).get("state") == "published":
            continue
        row = dict(item)
        if row.get("state") != "published":
            row.update(score=None, max_score=None, percentage=None)
        rows[key] = row
    # SQLite can timestamp two publications in the same second. Break ties in
    # the same way for both readers, even if the two queries differ in order.
    return sorted(rows.values(), key=lambda r: (_date(r), r.get("slug", ""), str(r["id"])), reverse=True)


def modality(row, fallback):
    if row.get("kind") == "written":
        return "Examen blanc écrit" if "blanc" in row.get("quiz_title","").casefold() else "Examen écrit"
    axis = progress_model._axis(row, False)
    if axis:
        stage, unit = axis
        if stage == 1 and unit.startswith("P20"):
            return "Atelier de décision P20"
        return ("Pré-assessment", "Ateliers", "Examen blanc QCM")[stage]
    return fallback(row.get("quiz_title", ""))


def _score(row):
    if row["state"] != "published" or not row.get("max_score") or row.get("score") is None:
        return "—"
    score = float(row["score"])
    maximum = float(row["max_score"])
    return f"{score:g} / {maximum:g} · {round(100 * score / maximum, 1):g} %".replace(".", ",")


def _state(row):
    if row["state"] != "published":
        return "En correction"
    if row["kind"] == "written":
        return "Publié"
    return "Partiel" if row.get("manual_count") else "Terminé"


def _label(row):
    return f"{_when(row)}  |  {row['quiz_title']}  |  {_score(row)}  ·  {_state(row)}"


def _indices(keys, positions):
    """The client only selects positions. A key must belong to this authorised table."""
    return list(dict.fromkeys(keys[i] for i in positions if type(i) is int and 0 <= i < len(keys)))


def _timeline(entries, *, trainer, area, target=None):
    display = []
    for row in entries:
        item = {"Date": _when(row)}
        if trainer:
            item["Stagiaire"] = row["learner_name"]
        item.update({"Évaluation": row["quiz_title"], "Score": _score(row), "Statut": _state(row)})
        display.append(item)
    keys = [identity(r) for r in entries]
    memory = "selected_rows_" + area
    revision = "selection_revision_" + area
    ss = st.session_state
    modern = "selection_default" in signature(st.dataframe).parameters

    def choose(values):
        ss[memory] = values
        # Remount only for an explicit button, publication shortcut or cell
        # click. Native multiselect keeps the current scroll and sort order.
        ss[revision] = ss.get(revision, 0) + 1

    if target in keys:
        choose([target])
    keep = set(ss.get(memory, []))
    ss[memory] = [k for k in keys if k in keep]
    selected = set(ss[memory])
    table_key = "timeline_" + _key(area, keys, display, ss.get(revision, 0))

    def jump():
        # Changing training clears the old table before Streamlit can deliver
        # its pending selection. Never restore the previous course's rows.
        table = st.session_state.get(table_key)
        if table is None or "selection" not in table:
            return
        event = table["selection"]
        cells = event.get("cells") or []
        if cells:
            choose(_indices(keys, [cells[0][0]]))
        else:
            ss[memory] = _indices(keys, event.get("rows") or [])

    if modern:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.button("Tout sélectionner", key="selection_all_" + area, on_click=choose, args=(keys,),
                      disabled=len(selected) == len(keys))
            st.button("Tout désélectionner", key="selection_none_" + area, on_click=choose, args=([],),
                      disabled=not selected)
            st.caption("Coche plusieurs lignes pour les regrouper. Clique sur un titre pour ouvrir le détail.")
    else:
        st.caption("Coche une ligne pour le détail ou plusieurs pour le bilan. La case d’en-tête sélectionne tout.")
    opts = {"selection_mode": "multi-row"}
    if modern:
        opts.update(selection_mode=["multi-row", "single-cell"], selection_default={
            "selection": {"rows": [i for i, key in enumerate(keys) if key in selected]}})
    st.dataframe(display, hide_index=True, width="stretch", on_select=jump,
                 height=min(370, 45 + 36 * len(display)),
                 column_config={"Date": st.column_config.TextColumn(width=154),
                                "Score": st.column_config.TextColumn(width=151),
                                "Statut": st.column_config.TextColumn(width=112)},
                 key=table_key, **opts)
    return [r for k, r in zip(keys, entries) if k in selected]


def _projection(rows, details):
    """Use exactly the chosen published attempts, not the latest attempt by title.

    A quiz and a paper may have the same database id. Assign a unique in-memory
    identity throughout; never modify a source row or expose an unpublished grade.
    """
    from math import isclose, fsum
    attempts, items, seen = [], [], set()
    for r in rows:
        k = identity(r)
        if k in seen or r["state"] != "published":
            continue
        seen.add(k)
        counted = [d for d in details.get(k, []) if d.get("question_type") != "self_assessment"]
        graded = [d for d in counted if d.get("is_correct") is not None]
        valid = (isclose(fsum(float(d.get("score") or 0) for d in graded), float(r.get("score") or 0), abs_tol=1e-6)
                 and isclose(fsum(float(d.get("max_points", 1)) for d in graded),
                             float(r.get("max_score") or 0), abs_tol=1e-6))
        attempts.append(dict(r, id=k, missing_detail=not valid))
        if valid:
            items.extend(dict(d, attempt_id=k) for d in counted)
    return attempts, items


def _breakdowns(rows, email):
    lookup = {r["id"]: identity(r) for r in rows if r["kind"] == "quiz"}
    details = {identity(r): r.get("breakdown", []) for r in rows if r["kind"] == "written"}
    if lookup:
        if email and db_runtime._record_schema.get() is None:
            # Existing standalone pilot: never query private enrolment tables.
            answers = learner_db.get_progress_answers_for_learner_email(email, limit=5000)
        else:
            answers = learner_db.get_selected_progress_answers(lookup, learner_email=email)
        for row in answers:
            k = lookup.get(row["attempt_id"])
            if k:
                details.setdefault(k, []).append(row)
    return details


def _show(rows, render_quiz, render_global, *, area, email=None, codes=None,
          learner_papers=None, booklet=False, default_global=False):
    """One result expands its correction; several yield a score-weighted summary."""
    trainer = email is None
    ranked = [r for r in rows if r["state"] == "published"]
    waiting = len(rows) - len(ranked)
    if not ranked:
        if waiting:
            _pending(trainer)
        return
    if waiting and not default_global:
        st.caption(f"En correction : {waiting} · hors du score et du livret.")
    collective = trainer and len({(r.get("learner_email"), r.get("group_name")) for r in ranked}) > 1
    if not default_global and len(ranked) > 1:
        if collective:
            st.caption(f"Bilan collectif de {len(ranked)} tentatives. Choisis un seul stagiaire pour son parcours et son livret.")
        else:
            st.caption(f"{len(ranked)} tentatives retenues · Chaque ligne cochée compte une fois, y compris les reprises.")
    single = len(ranked) == 1 and not default_global
    if single:
        current = ranked[0]
        if trainer:
            st.text(f"{current['learner_name']} · {current['quiz_title']} · {_when(current)}")
        else:
            st.text(f"{current['quiz_title']} · {_when(current)}")
        if current["kind"] == "written":
            try:
                paper = (written_history.trainer_paper(codes, current["slug"], current["id"])
                         if trainer else learner_papers[identity(current)])
            except Exception as exc:
                _read_error("Correction publiée", exc)
                return
            details = {identity(current): written_ui._question_scores(paper)}
        else:
            details = {identity(current): learner_db.get_attempt_answers(current["id"])}
    else:
        try:
            details = _breakdowns(ranked, email)
        except Exception as exc:
            _read_error("Détail des résultats", exc)
            return
    if trainer and booklet and not collective and all(r.get("max_score") for r in ranked):
        try:
            from utils import results_pdf
            results_pdf.render_download(ranked, details, key=_key(area, [identity(r) for r in ranked]))
        except Exception as exc:
            _read_error("Livret", exc)
    if single:
        if current["kind"] == "written":
            written_ui.report(paper, trainer=trainer)
        else:
            render_quiz(current, details[identity(current)], show_learner=trainer)
    else:
        attempts, items = _projection(ranked, details)
        render_global(attempts, items, exact=not default_global, collective=collective)



def _send_to_results(slug, ident):
    # A jump is only a selection hint. Access is checked again on the destination page.
    st.session_state[NAV] = PAGE
    st.session_state["open_result"] = identity({"kind": "written", "slug": slug, "id": ident})


def published_shortcut(slug, ident):
    if st.session_state.get("trainer_proof"):
        st.button("Voir dans les résultats", on_click=_send_to_results, args=(slug, ident),
                  key="open_result_" + _key(slug, ident))


def _read_error(source, exc):
    _LOG.warning("Historique %s indisponible (%s)", source, type(exc).__name__)
    st.warning(f"{source} : résultats momentanément indisponibles. Actualise la page.")


def _pending(trainer):
    st.info("En correction · La note sera disponible après publication." +
            (" Pour la finaliser, ouvre « Copies à corriger »." if trainer else ""))


def _title(text, area):
    left, right = st.columns([4, 1])
    left.subheader(text)
    right.button("Actualiser", key="reload_results_" + area, width="stretch")


def _training_context(area="trainer"):
    """Only the trainer's course pages have a filter. An empty selection stays empty."""
    if area != "trainer":
        return None
    from utils import nav_scope
    scope = nav_scope.active()
    return (scope, tuple(nav_scope.selection())) if scope else None


def _completed(context, limit):
    if context is None:
        return learner_db.get_attempts_summary(limit=limit, completed_only=True)
    scope, groups = context
    if not groups:
        return []
    # Apply both filters before LIMIT, even when other groups have hundreds of
    # newer attempts. Only CDPO's original pre-assessment has no catalogue ID.
    learner_db.init_learner_db()
    pg = learner_db._pg()
    mark = "%s" if pg else "?"
    enrol = "formation_ecrite." if pg else ""
    catalogue = "public." if pg else ""
    slots = ",".join(mark for _ in groups)
    initial = "qa.quiz_id IS NULL OR " if scope == "CDPO" else ""
    return learner_db._attempts(f"""
        WHERE qa.finished_at IS NOT NULL AND l.group_name IN ({slots})
          AND EXISTS (SELECT 1 FROM {enrol}enrol_accounts a
                      WHERE a.login=l.email AND a.cohort=l.group_name)
          AND ({initial}EXISTS (SELECT 1 FROM {catalogue}saved_quizzes s
                                WHERE s.id=qa.quiz_id AND upper(trim(s.module))={mark}))
    """, (*groups, scope), limit)


def _subjects(context, codes):
    """Assigned and historical exams for the selected groups, one grant per exam."""
    from utils import nav_scope, progress_written
    scope, groups = context
    subjects = {}
    for group in groups:
        for item in progress_written.trainer_choices(group, codes):
            slug = item["slug"]
            if nav_scope.classify(["written:" + slug], {}) == scope:
                subjects[slug] = item
    return list(subjects.values())


def _papers(context, codes):
    if not codes:
        return []
    if context is None:
        return written_history.trainer_attempts(codes)
    from utils import nav_scope
    scope, groups = context
    allowed = {slug: value for slug, value in codes.items()
               if nav_scope.classify(["written:" + slug], {}) == scope}
    if not allowed or not groups:
        return []
    # Only written_history attaches a group after checking the invitation token.
    return [row for row in written_history.trainer_attempts(allowed)
            if row["slug"] in allowed and row["group_name"] in groups]


def trainer(render_quiz, render_global, *, area, booklet=False):
    if db_runtime._record_schema.get() != "formation_bilans" or not st.session_state.get("trainer_proof"):
        raise PermissionError("Accès formateur requis.")
    from utils import progression_ui as dash
    if area == "trainer":
        dash._dashboard_shell()
    context = _training_context(area)
    target = st.session_state.pop("open_result", None) if area == "trainer" else None
    if context is not None:
        area += "_" + _key(context)
    _title("Résultats des apprenants", area)
    focus = "selected_rows_" + area
    learner_key = "results_person_" + area
    try:
        if context is None:
            codes, _ = dash._unlocks(None)
        else:
            codes, _ = dash._unlocks(None, access=lambda values: _subjects(context, values))
        papers = _papers(context, codes)
    except Exception as exc:
        _read_error("Épreuves protégées", exc)
        codes, papers = {}, []
    limit_key = "results_size_" + area
    limit = st.session_state.get(limit_key, 200)
    quizzes = _completed(context, limit+1)
    rows = merge(quizzes[:limit], papers)
    if not rows:
        st.info("Aucune évaluation disponible avec les accès actuels.")
        return
    by_id = {identity(r): r for r in rows}
    def who(r):
        return _key(r.get("learner_email"), r.get("group_name"))
    people = {who(r): r for r in rows}
    if target:
        st.session_state.pop(focus, None)
        if target in by_id:
            st.session_state[learner_key] = who(by_id[target])
        else:
            st.warning("Cette évaluation n’est pas accessible. Vérifie le code de l’épreuve.")
    if st.session_state.get(learner_key) not in people:
        st.session_state.pop(learner_key, None)
    def label(k):
        r = people[k]
        return " · ".join(dict.fromkeys(str(s) for s in (
            r.get("learner_name"),r.get("group_name"),r.get("learner_email")) if s))
    selected = st.selectbox("Stagiaire", sorted(people, key=lambda i: label(i).casefold()),
                            index=None, placeholder="Tous les stagiaires", format_func=label,
                            key=learner_key, on_change=lambda: st.session_state.pop(focus, None))
    entries = [r for r in rows if not selected or who(r) == selected]
    picked = _timeline(entries, trainer=True, area=area, target=target)
    if len(quizzes) > limit:
        def more():
            st.session_state[limit_key] = limit + 200
        st.button("Charger les tentatives plus anciennes", on_click=more, key="more_" + area)
    if picked:
        _show(picked, render_quiz, render_global, area=area, codes=codes, booklet=booklet)


def learner(learner, account, render_quiz, render_global, recommend):
    from utils import progression_ui as dash
    dash._dashboard_shell()
    _title("Mes résultats et restitutions", "learner")
    email = learner["email"]
    st.text(" · ".join(str(item) for item in (learner.get("name") or email, learner.get("group_name")) if item))
    quizzes = learner_db.get_attempts_for_learner_email(email, limit=100, completed_only=True)
    try:
        returned = written_ui.results_access(learner, account)
    except Exception as exc:
        _read_error("Épreuves protégées", exc)
        returned = []
    papers, written = {}, []
    for paper in returned:
        row = dict(kind="written", slug=paper["slug"], id=paper["id"], quiz_title=paper["title"],
                   state=paper["state"], created_at=paper["submitted_at"])
        key = identity(row)
        if paper["state"] == "published":
            summary, items = written_ui.progress(paper)
            # Namespaced synthetic keys exist only for this in-memory projection.
            row.update(summary, published_at=paper.get("published_at"),
                       recommended_level=recommend(summary["percentage"]))
            row["breakdown"] = items
            papers[key] = paper
        written.append(row)
    rows = merge(quizzes, written)
    if not rows:
        st.warning("Aucun résultat enregistré pour le moment. Les essais non remis ne sont pas notés.")
        return
    choices = {identity(r): r for r in rows}
    view = st.radio("Affichage", ["Vue globale", "Vue par tentative"], horizontal=True,
                    key="learner_results_view_v24")
    if view == "Vue globale":
        chosen = _timeline(rows, trainer=False, area="learner")
        if len(chosen) == 1:
            st.session_state["last_learner_result"] = identity(chosen[0])
        _show(chosen or rows, render_quiz, render_global, area="learner",
              email=email, learner_papers=papers, default_global=not chosen)
        return
    name = "learner_detail_v2414"
    previous = st.session_state.pop("last_learner_result", None)
    if previous in choices:
        st.session_state[name] = previous
    elif st.session_state.get(name) not in choices:
        st.session_state.pop(name, None)
    key = st.selectbox("Choisir une tentative à afficher", list(choices),
                       format_func=lambda k: _label(choices[k]), key=name)
    row = choices[key]
    if row["state"] != "published":
        return _pending(False)
    if row["kind"] == "written":
        return written_ui.report(papers[key])
    render_quiz(row, learner_db.get_attempt_answers(row["id"]), show_learner=False)
