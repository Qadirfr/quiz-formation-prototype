"""Optional trainer-only cohort review. No copy of accounts or exam content."""
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
import hmac
import json
import time
import unicodedata

import streamlit as st

from utils import db_runtime, enrolment, written_exam

_PREFIX = "assign_v244_"
_TYPES = {"quiz": "Quiz", "written": "Écrits", "session": "Sessions dirigées", "index": "Index"}


def enabled():
    return (db_runtime.get_setting("QA_COHORT_V244", "1") or "").strip() == "1"


def _guard():
    if (not enabled() or db_runtime._record_schema.get() != "formation_bilans"
            or not st.session_state.get("trainer_proof")):
        raise PermissionError("Accès formateur requis.")


def _key(*parts):
    return _PREFIX + sha256(json.dumps(parts, default=str).encode()).hexdigest()[:20]


def _activities(group):
    return frozenset(json.loads(group["activities"])) if group else frozenset()


def _calendar(group):
    return tuple(date.fromisoformat(group[k]) for k in ("starts", "exams_until", "results_until"))


def _access(days, count, today):
    start, end, until = days
    if today > until:
        return "Accès terminé"
    if today < start:
        return "Ouverture à venir"
    if today > end or not count:
        return "Résultats uniquement"
    return "Épreuves ouvertes"


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(c))


def _filter(labels, kind, query):
    words = _fold(query).split()
    return [k for k, label in labels.items()
            if (kind == "Toutes" or _TYPES.get(k.partition(":")[0], "Autres") == kind)
            and all(word in _fold(label) for word in words)]


def _template(source, labels):
    # A directed session belongs to its original group; never copy it implicitly.
    return frozenset(k for k in _activities(source) if k in labels and not k.startswith("session:")
                     and not labels[k].startswith("Écrit · Archive · "))


@dataclass(frozen=True)
class Review:
    name: str
    revision: int | None
    dates: tuple
    selected: frozenset
    added: frozenset
    removed: frozenset
    labels: tuple
    today: date
    reduced: bool


def review(group, name, dates, selection, labels):
    name = name.strip()
    if (not name or len(name) > 120 or len(dates) != 3 or not all(isinstance(d, date) for d in dates)
            or not dates[0] <= dates[1] <= dates[2]):
        raise ValueError("Vérifie le nom, puis les dates d’ouverture, de fin et de consultation.")
    if group and group["name"] != name:
        raise ValueError("La promotion a changé. Vérifie la sélection.")
    prior, current = _activities(group), frozenset(selection)
    if current - prior - labels.keys():
        raise ValueError("Une nouvelle activité est indisponible. Revois la sélection.")
    if group and current == prior and dates == _calendar(group):
        raise ValueError("Aucun changement à enregistrer.")
    reduced = False
    if group:
        start, end, results = _calendar(group)
        reduced = dates[0] > start or dates[1] < end or dates[2] < results
    # Freeze the visible titles as well as IDs. A changed label or date invalidates approval.
    titles = tuple(sorted((k, labels.get(k)) for k in prior | current))
    return Review(name, group["revision"] if group else None, tuple(dates), current,
                  current - prior, prior - current, titles, enrolment.today(), reduced)


@dataclass(frozen=True)
class Impact:
    active: int = 0
    drafts: int = 0
    timed: int = 0


def impact(plan):
    """Return counts only; no draft bodies, side effects or identifiers in the UI."""
    _guard()
    if plan.revision is None:
        return Impact()
    pg = db_runtime.get_database_mode() == "postgres"
    private = "formation_stagiaires." if pg else ""
    rows = []
    with written_exam._db() as run:
        active = run("SELECT count(*) AS n FROM enrol_accounts WHERE cohort=? AND active=1",
                     (plan.name,)).fetchone()["n"]
        if not active or not (plan.removed or plan.reduced):
            return Impact(active)
        # Written papers with no clock and no recorded edit have not been started.
        # A manual copy with a matching login is not necessarily a cohort copy.
        # Check the server-side binding, and retain only the activity and deadline.
        copies = run("""
            SELECT c.exam, t.deadline, a.paper_key, c.token_hash
              FROM written_copies c JOIN enrol_accounts a ON c.login=a.login
              LEFT JOIN written_timing t ON t.copy_id=c.id
             WHERE a.cohort=? AND a.active=1 AND c.state='draft'
               AND (t.started_at IS NOT NULL OR c.version>0)
            """, (plan.name,)).fetchall()
        for row in copies:
            proof = written_exam.digest(enrolment.written_token(row, row["exam"]))
            if hmac.compare_digest(proof, row["token_hash"]):
                rows.append({"activity": "written:" + row["exam"], "deadline": row["deadline"]})
        exists = ("SELECT to_regclass('formation_stagiaires.quiz_progress') AS ok" if pg else
                  "SELECT count(*) AS ok FROM sqlite_master WHERE type='table' AND name='quiz_progress'")
        if run(exists).fetchone()["ok"]:
            deadline = ("p.entries->'_qcm80'->>'deadline'" if pg else
                        "json_extract(p.entries,'$._qcm80.deadline')")
            rows.extend(run(f"""
                SELECT p.activity, {deadline} AS deadline
                  FROM {private}quiz_progress p
                  JOIN {private}quiz_attempts q ON q.id=p.attempt_id AND q.learner_id=p.learner_id
                  JOIN {private}learners l ON l.id=p.learner_id
                  JOIN enrol_accounts a ON l.email=a.login AND l.group_name=a.cohort
                 WHERE a.cohort=? AND a.active=1 AND q.finished_at IS NULL
                """, (plan.name,)).fetchall())
    start, end, _ = plan.dates
    closed = not start <= plan.today <= end
    affected = [row for row in rows if row["activity"] in plan.removed or
                (closed and row["activity"] in plan.selected - plan.added)]
    now = time.time()
    timed = sum(row["deadline"] is not None and float(row["deadline"]) > now for row in affected)
    return Impact(active, len(affected), timed)


def save(plan, previous, labels, confirmed, accepted):
    _guard()
    if not confirmed:
        raise ValueError("Coche la confirmation après avoir relu les changements.")
    latest = next((row for row in enrolment.cohorts() if row["name"] == plan.name), None)
    if ((latest and latest["revision"] != plan.revision) or (not latest and plan.revision is not None)
            or review(latest, plan.name, plan.dates, plan.selected, labels) != plan):
        raise ValueError("La promotion ou les activités ont changé. Vérifie à nouveau les affectations.")
    if impact(plan) != previous:
        raise ValueError("Les accès ou les tentatives ont changé. Relance la vérification.")
    if previous.timed:
        raise ValueError("Une épreuve chronométrée est en cours. Attends sa remise avant de fermer l’accès.")
    if (plan.removed or plan.reduced) and not accepted:
        raise ValueError("Confirme aussi la restriction d’accès avant d’enregistrer.")
    # Existing optimistic concurrency check is the final authority on the revision.
    enrolment.cohort_settings(plan.name, *plan.dates, sorted(plan.selected), plan.revision)


def _show_list(keys, labels):
    for k in sorted(keys, key=lambda x: labels.get(x, x).casefold()):
        st.text("• " + labels.get(k, f"Hors catalogue · {k}"))


def _calendar_text(days):
    return (f"Épreuves du {days[0]:%d/%m/%Y} au {days[1]:%d/%m/%Y} · "
            f"Résultats jusqu’au {days[2]:%d/%m/%Y}")


def _approval(plan, previous, labels, group, reload_labels, key):
    st.subheader("Vérification avant enregistrement")
    st.text(plan.name)
    if group:
        st.caption("Actuellement · " + _calendar_text(_calendar(group)))
    st.write("**Après confirmation** · " + _calendar_text(plan.dates))
    st.write(_access(plan.dates, len(plan.selected), plan.today)
             + f" · {previous.active} compte(s) actif(s) · {len(plan.selected)} activité(s)")
    for title, items in (("Ajouts", plan.added), ("Retraits", plan.removed)):
        if items:
            st.markdown(f"**{title} ({len(items)})**")
            _show_list(items, labels)
    if plan.selected - plan.added:
        with st.expander(f"Activités conservées ({len(plan.selected - plan.added)})"):
            _show_list(plan.selected - plan.added, labels)
    if not group:
        st.caption("La promotion sera créée sans stagiaire. Tu pourras ensuite créer les invitations.")
    if plan.removed or plan.reduced:
        st.warning("Cette modification peut interrompre des accès. Elle ne supprime ni les copies, "
                   "ni les sauvegardes, ni les notes déjà enregistrées.")
    if previous.drafts:
        st.warning(f"{previous.drafts} tentative(s) non remise(s) concernée(s). "
                   "Sans accès à l’activité, la reprise sera indisponible.")
    if previous.timed:
        st.error(f"Fermeture bloquée : {previous.timed} épreuve(s) chronométrée(s) en cours. "
                 "Attends la remise puis relance la vérification.")
        return
    with st.form(key + "_review", clear_on_submit=True):
        confirmed = st.checkbox("J’ai vérifié la promotion, les dates et les activités.")
        accepted = st.checkbox("Je confirme la restriction d’accès.") if plan.removed or plan.reduced else False
        clicked = st.form_submit_button("Confirmer et enregistrer", type="primary")
    if clicked:
        try:
            save(plan, previous, reload_labels(), confirmed, accepted)
        except ValueError as exc:
            st.error(str(exc))
        except Exception:
            st.error("Enregistrement non confirmé. Actualise la page et vérifie la promotion.")
        else:
            st.session_state["roster_notice"] = "Promotion enregistrée. Les copies et résultats sont conservés."
            st.session_state[_PREFIX + "next"] = plan.name
            st.session_state.pop(_PREFIX + "plan", None)
            st.session_state.pop(_PREFIX + "draft", None)
            st.rerun()



def _activities_editor(group, groups, labels, key):
    state = st.session_state
    cached = state.get(_PREFIX + "draft")
    if not cached or cached["scope"] != key:
        cached = {"scope": key, "current": _activities(group), "step": 0}
        state[_PREFIX + "draft"] = cached
    current = cached["current"]
    sources = [k for k in groups if not group or k != group["name"]]
    if sources:
        with st.expander("Reprendre les activités d’une autre promotion"):
            source = st.selectbox("Promotion source", sources, index=None, key=key + "_source",
                                  placeholder="Choisir une promotion")
            st.caption("Ajout à la sélection actuelle, sans modifier la source ni copier ses dates, "
                       "ses stagiaires ou ses résultats. Sessions dirigées, écrits archivés et "
                       "activités hors catalogue exclus de cette reprise.")
            if source:
                template = _template(groups[source], labels)
                extra = template - current
                if extra:
                    _show_list(extra, labels)
                if st.button(f"Ajouter les activités ({len(extra)})", key=key + "_copy", disabled=not extra):
                    current |= extra
                    cached["step"] += 1
    # Delisted assignments are not removed implicitly by a catalogue filter.
    available = dict(labels)
    for k in sorted(_activities(group)):
        available.setdefault(k, f"Hors catalogue · {k}")
    if current - available.keys():
        st.warning("Le catalogue a changé. Vérifie la sélection avant d’enregistrer.")
        current &= available.keys()
    kind = st.radio("Type d’activité", ["Toutes", *_TYPES.values(), "Autres"],
                    horizontal=True, key=key + "_kind")
    query = st.text_input("Rechercher une activité", key=key + "_search",
                          placeholder="Par exemple : domaine 1, QCM, rédactionnel…")
    matches = _filter(available, kind, query)
    hidden = current - set(matches)
    if matches:
        chosen = st.multiselect("Activités ouvertes à la promotion", matches,
                                default=[k for k in matches if k in current],
                                format_func=available.get,
                                key=_key(key, "choices", matches, cached["step"]))
        current = hidden | frozenset(chosen)
    else:
        st.caption("Aucune activité dans ce filtre.")
    cached["current"] = current
    st.caption(f"{len(current)} activité(s) retenue(s), dont {len(hidden)} hors filtre. "
               "Un filtre ne désaffecte aucune activité.")
    if hidden:
        with st.expander("Sélection hors filtre"):
            _show_list(hidden, available)
    if not current:
        st.info("Aucune épreuve ne sera ouverte. Les résultats restent consultables pendant la période prévue.")
    if any(available[k].startswith("Écrit · Archive · ") for k in current):
        st.warning("Cette sélection contient un écrit archivé. Vérifie que c’est bien la version voulue.")
    if any(k.startswith("session:") for k in current):
        st.caption("Une session dirigée demande une animation du formateur. Pour le travail autonome, choisis un quiz.")
    if any(k.startswith("written:cdpo-red-") for k in current):
        st.caption("Un écrit chronométré peut être commencé jusqu’au dernier jour. "
                   "Son délai est maintenu après minuit si l’affectation et le compte restent actifs.")
    return frozenset(current)


def editor(groups, activity_labels):
    """Return a saved group for the existing invitation screen; no edits on navigation."""
    _guard()
    state = st.session_state
    focus = state.pop(_PREFIX + "next", None)
    from utils import nav_scope
    if nav_scope.active():
        if focus in nav_scope.groups(nav_scope.active()) and focus not in groups:
            nav_scope.choose(nav_scope.active(), [focus])
            state["_nav_select_focus"] = (nav_scope.active(), focus)
            st.rerun()
        if state.get(_PREFIX+"target") not in [*groups,""]:
            state.pop(_PREFIX+"target",None)
    if focus in groups:
        state[_PREFIX + "target"] = focus
    target = st.selectbox("Promotion", [*groups, ""], format_func=lambda k: k or "Créer une promotion",
                          key=_PREFIX + "target")
    group = groups.get(target)
    today = enrolment.today()
    key = _key(target, group["revision"] if group else None)
    if group:
        dates = _calendar(group)
        st.write("**" + _access(dates, len(_activities(group)), today) +
                 f"** · {len(_activities(group))} activité(s)")
        st.caption(_calendar_text(dates))
        editing = nav_scope.active() and state.get("_nav_page_trainer")=="plan"
        if not st.toggle("Modifier le calendrier et les activités", value=bool(editing),
                         key=key + ("_plan_edit" if editing else "_edit")):
            state.pop(_PREFIX + "plan", None)
            state.pop(_PREFIX + "draft", None)
            return group
    else:
        dates = today, today + timedelta(days=4), today + timedelta(days=34)
        target = st.text_input("Nom de la promotion", max_chars=120, key=key + "_name")

    cols = st.columns(3)
    dates = tuple(col.date_input(label, value, key=key + "_" + str(i)) for i, (col, label, value)
                  in enumerate(zip(cols, ["Ouverture des épreuves", "Dernier jour des épreuves",
                                          "Dernier jour de consultation des résultats"], dates)))
    labels = activity_labels()
    selected = _activities_editor(group, groups, labels, key)
    verify = st.button("Vérifier avant enregistrement", key=key + "_verify")
    try:
        plan = review(group, target, dates, selected, labels)
        if not group and plan.name in groups:
            raise ValueError("Cette promotion existe déjà. Choisis un autre nom.")
    except ValueError as exc:
        state.pop(_PREFIX + "plan", None)
        if verify:
            st.warning(str(exc))
        return None
    if verify:
        state.pop(_PREFIX + "plan", None)
        try:
            state[_PREFIX + "plan"] = plan, impact(plan)
            state[_PREFIX + "round"] = state.get(_PREFIX + "round", 0) + 1
        except Exception:
            st.error("Impossible de vérifier les accès. Aucune modification enregistrée.")
    pending = state.get(_PREFIX + "plan")
    if pending and pending[0] == plan:
        _approval(plan, pending[1], labels, group, activity_labels, _key(key, state[_PREFIX + "round"]))
    elif pending:
        state.pop(_PREFIX + "plan", None)
        st.caption("La sélection a changé. Relance la vérification pour confirmer.")
    return None
