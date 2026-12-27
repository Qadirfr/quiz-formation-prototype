"""Streamlit views for the private written-exam workflow."""

from contextlib import nullcontext
import json
from datetime import datetime, timezone
from math import fsum
from zoneinfo import ZoneInfo
from pathlib import Path
import sqlite3
import psycopg
import streamlit as st
import streamlit.components.v1 as components

from utils import enrolment, written_exam as db
from utils.written_labels import trainer_labels

EDITOR = components.declare_component(
    "written_exam_editor", path=str(Path(__file__).with_name("written_widget"))
)


TIMED_EDITOR = components.declare_component(
    "written_timed_editor", path=str(Path(__file__).with_name("written_timed_widget"))
)


def _date(value):
    dt = datetime.fromisoformat(str(value))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y à %H:%M")


def clear_private_state():
    for key in list(st.session_state):
        if str(key).startswith("written_"):
            del st.session_state[key]


def _criteria(key):
    st.text(key["model"])
    st.write("**Raisonnement et barème**")
    st.text(key["reasoning"])
    for criterion, points in key["rubric"]:
        st.write(f"{points} pt · {criterion}")
    st.caption(key["references"])


def _access(learner, nested=False):
    email = learner["email"].strip().lower()
    if st.session_state.get("written_owner") != email:
        clear_private_state()
        st.session_state.written_owner = email
    tokens = st.session_state.setdefault("written_tokens", {})
    with (
        nullcontext()
        if nested
        else st.expander("Ouvrir une copie avec son code personnel", expanded=not tokens)
    ):
        with st.form("written_unlock", clear_on_submit=True):
            token = st.text_input("Code personnel de copie", type="password")
            enter = st.form_submit_button("Ouvrir ma copie")
        if enter:
            try:
                paper = db.learner_copy(email, token)
            except db.ExamError as exc:
                st.error(str(exc))
            else:
                tokens[paper["id"]] = token.strip()
                st.session_state.written_tokens = tokens
                st.rerun()
    return [(db.learner_copy(email, code), code) for code in tokens.values()]


def _published_feedback(paper, *, trainer):
    from utils.written_receipt import OPINION

    st.markdown("### Bilan du formateur")
    for k, label in OPINION.items():
        st.markdown(f"**{label}**")
        st.text(paper["opinion"][k])
    st.markdown("### Correction détaillée")
    for q in paper["questions"]:
        n = str(q["number"])
        mark = paper["marks"][n]
        with st.expander(f"Q{n} · {q['title']} · {mark['score']:g} / {q['points']}"):
            st.text(q["task"])
            st.markdown("**Réponse remise**" if trainer else "**Ta réponse**")
            st.text(paper["answers"].get(n) or "Sans réponse")
            st.markdown("**Retour du formateur**")
            st.text(mark["comment"] or "—")
            for c in mark["criteria"]:
                st.text(f"{c['points']:g}/{c['max_points']} · {c['label']}")
                if c["justification"]:
                    st.text(c["justification"])


@st.fragment
def _timed_editor(account, token, paper):
    """A keystroke batch refreshes only this fragment, not the entire application."""
    from utils import written_timing
    copy_id = paper["id"]
    widget_key = "written_timed_editor_" + copy_id
    event = st.session_state.get(widget_key)
    login = account["login"]
    failure = None
    if isinstance(event, dict) and event.get("event"):
        if event.get("copy") != copy_id:
            st.error("Cette action ne correspond pas à la copie ouverte.")
            return
        try:
            fresh = enrolment.account(login, revision=account["revision"])
            if not fresh or "written:" + paper["slug"] not in fresh["activities"]:
                st.rerun()
            try:
                written_timing.save(login, token, event)
            except db.ExamError as exc:
                failure = {"id": event["event"], "message": str(exc)}
            paper = db.learner_copy(login, token)
            if paper["state"] != "draft":
                st.rerun()
        except (sqlite3.OperationalError, psycopg.OperationalError):
            failure = {"id": event["event"], "retry": True,
                       "message": "Sauvegarde non confirmée. Conserve cet onglet ouvert et télécharge ta sauvegarde privée."}
    public = {k: paper[k] for k in ("id", "questions", "limits", "answers", "scratch",
              "version", "last_event", "started_at", "server_now", "deadline", "flags", "filter", "position")}
    public.update(updated_at=str(paper["updated_at"]), subject_hash=paper["questions"][0]["subject_hash"],
                  exam_id=paper["questions"][0]["exam_id"])
    TIMED_EDITOR(paper=public, failure=failure, key=widget_key, default=None)


def _timed_exam(account, token, paper):
    from utils import written_timing
    if paper["state"] != "draft":
        mode = "Temps écoulé · remise automatique" if paper["submission_mode"] == "timeout" else "Remise confirmée"
        count = sum(bool(a.strip()) for a in paper["answers"].values())
        st.success(f"{mode} le {_date(paper['submitted_at'])} · {count} réponses sur 12 · Copie verrouillée.")
        st.caption("Ta copie est enregistrée chez le formateur. Les brouillons et les repères en sont exclus.")
        if paper["state"] == "published":
            report(paper)
        else:
            st.info("En attente de correction.")
        return
    if paper["started_at"] is None:
        with st.container(border=True):
            st.markdown("**12 questions rédactionnelles · 75 points · 180 minutes**")
            st.write("Le temps démarre uniquement au clic. Prévois 9 minutes pour relire. "
                     "Le décompte continue en cas de déconnexion.")
            st.write("Ta progression est sauvegardée automatiquement. Tu peux aussi exporter et reprendre "
                     "une sauvegarde de travail privée sur cette même copie avant la fin des 3 heures.")
            st.write("Pour remettre ta copie, réponds aux 12 questions. À l’échéance, seules les réponses "
                     "enregistrées sont remises, même incomplètes. Les brouillons restent privés.")
            if any(paper["limits"]):
                st.caption("Limites de mots : " + " · ".join(f"Q{i} : {n}" for i, n in enumerate(paper["limits"], 1) if n))
            if st.button("Démarrer les 3 heures", type="primary", key="written_start_" + paper["id"]):
                try:
                    written_timing.start(account["login"], token)
                except db.ExamError as exc:
                    st.error(str(exc))
                else:
                    st.rerun()
        return
    _timed_editor(account, token, paper)


def report(paper, *, trainer=False):
    """Same published report in the results list, exam view and trainer archive."""
    if paper.get("state") != "published":
        st.info("En attente de correction.")
        return
    from utils.results_visuals import compute_domain_summary, render_result_visuals
    from utils.subdomain_chart import display_rows

    summary, details = progress(paper)
    rows = display_rows(details, paper.get("title", ""))
    st.markdown("### Synthèse visuelle")
    score, rate = st.columns(2)
    rate.metric("Score global", f"{summary['percentage']:g} %".replace(".", ","))
    score.metric("Note publiée", f"{summary['score']:g} / {summary['max_score']:g}".replace(".", ","))
    st.progress(min(max(summary["percentage"] / 100, 0), 1))
    render_result_visuals(compute_domain_summary(rows), None, rows)

    if paper.get("opinion"):
        return _published_feedback(paper, trainer=trainer)
    qs = paper["questions"]
    st.markdown("### Correction détaillée")
    for q, key in zip(qs, paper["correction"]):
        number = str(q["number"])
        mark = paper["marks"][number]
        with st.expander(f"Q{number} · {q['title']} · {mark['score']:g}/{q['points']}"):
            st.write("**Réponse remise**" if trainer else "**Ta réponse**")
            st.text(paper["answers"].get(number, "") or "Sans réponse")
            st.write("**Commentaire du formateur**")
            st.text(mark["comment"] or "Aucun commentaire ajouté.")
            st.write("**Corrigé modèle**")
            _criteria(key)


def learner_exam(learner, account=None):
    st.subheader("Examen écrit")
    if account:
        exams = {r["slug"]: r for r in db.catalog(include_disabled=True) if "written:" + r["slug"] in account["activities"]}
        if not exams:
            st.info("Aucune épreuve écrite ouverte pour ta promotion.")
            return
        slug = st.selectbox("Mon épreuve", list(exams), format_func=lambda k: exams[k]["title"])
        try:
            paper, token = enrolment.open_paper(account, slug)
        except ValueError as exc:
            st.warning(str(exc))
            return
        copy_id = paper["id"]
    else:
        for exam in db.catalog():
            if db.timed(exam["slug"]):
                continue
            st.caption(f"{exam['title']} · {exam['minutes']//60} h indicatives")
        unlocked = _access(learner)
        if not unlocked:
            st.info("Utilise le code de copie remis par ton formateur avec ton identifiant apprenant.")
            return
        by_id = {p["id"]: (p, k) for p, k in unlocked}
        copy_id = st.selectbox(
            "Ma copie", list(by_id), format_func=lambda i: by_id[i][0]["title"] + " · " + i[:6]
        )
        paper, token = by_id[copy_id]
    st.markdown(f"### {paper['title']}")
    if db.timed(paper["slug"]):
        if not account:
            st.warning("Cette épreuve nécessite une invitation individuelle.")
            return
        return _timed_exam(account, token, paper)
    qs = paper["questions"]
    st.caption(
        f"{len(qs)} questions · {sum(q['points'] for q in qs)} points · durée indicative de {paper['minutes']} minutes"
    )
    if paper["state"] != "draft":
        st.success(f"Copie remise le {_date(paper['submitted_at'])}.")
        if paper["state"] == "published":
            report(paper)
        else:
            st.info("En attente de correction.")
        return
    public = {
        k: paper[k]
        for k in (
            "id",
            "questions",
            "limits",
            "answers",
            "scratch",
            "version",
            "last_event",
            "updated_at",
        )
    }
    public["updated_at"] = str(public["updated_at"])
    last_key = "written_handled_" + copy_id
    fail_key = "written_failure_" + copy_id
    event = EDITOR(
        paper=public,
        failure=st.session_state.get(fail_key),
        key="written_editor_" + copy_id,
        default=None,
    )
    if (
        isinstance(event, dict)
        and event.get("event")
        and event["event"] != st.session_state.get(last_key)
    ):
        try:
            db.save_copy(learner["email"], token, event)
            st.session_state.pop(fail_key, None)
        except db.ExamError as exc:
            st.session_state[fail_key] = {"id": event["event"], "message": str(exc)}
        except (sqlite3.OperationalError, psycopg.OperationalError):
            st.session_state[fail_key] = {
                "id": event["event"],
                "retry": True,
                "message": "L’enregistrement a été interrompu. Ta saisie reste dans cet onglet.",
            }
        st.session_state[last_key] = event["event"]
        st.rerun()


def results_access(learner, account=None):
    # For registered learners, a single timeline replaces the separate paper list.
    unlocked = enrolment.returned_papers(account) if account else _access(learner)
    return [p for p, _ in unlocked if p["state"] in {"published", "submitted"}]


def _question_scores(paper):
    details = []
    for q in paper["questions"]:
        mark = paper["marks"][str(q["number"])]
        details.append(
            dict(
                attempt_id=paper["id"],
                domain=q.get("domain") or "Non classé",
                subdomain=q.get("subdomain") or q.get("title") or "",
                cognitive_level="Rédaction argumentée",
                question_type="written",
                question_text=q.get("task", ""),
                is_correct=mark["score"] == q["points"],
                score=mark["score"],
                max_points=q["points"],
            )
        )
    return details


def progress(paper):
    details = _question_scores(paper)
    total = fsum(d["score"] for d in details)
    maximum = fsum(d["max_points"] for d in details)
    summary = dict(
        id=paper["id"],
        quiz_title=paper.get("title", ""),
        created_at=str(paper.get("published_at") or paper.get("submitted_at") or ""),
        score=total,
        max_score=maximum,
        percentage=round(100 * total / maximum, 1),
    )
    return summary, details


def _trainer_answers(questions, paper):
    """A read-only view of the submitted texts, never scratch or redacted Coach texts."""
    answered = sum(bool(paper["answers"].get(str(q["number"]), "").strip()) for q in questions)
    with st.expander(f"Consulter les réponses remises · {answered} / {len(questions)}",
                     expanded=paper["state"] == "published"):
        with st.container(height=320, border=False):
            for i, q in enumerate(questions):
                if i:
                    st.divider()
                n = q["number"]
                st.markdown(f"**Q{n:02} · {q['title']}**")
                st.text(q["task"])
                st.caption("Réponse remise")
                answer = paper["answers"].get(str(n), "")
                st.text(answer if answer.strip() else "Sans réponse")


def _trainer_exports(exam, paper):
    """Only for a staff-authorized copy. Both HTML files include the full exam."""
    from utils import written_exchange
    from utils.written_receipt import printable

    ident = paper["id"]
    view = dict(paper, questions=exam["questions"], title=exam["title"])
    with st.container(horizontal=True):
        st.download_button("Copie lisible et imprimable", printable(view),
            file_name=f"LECTURE_{ident}.html", mime="text/html", on_click="ignore")
        if paper["state"] == "published":
            st.download_button("Télécharger le bilan imprimable", printable(view, result=True),
                file_name=f"bilan-{ident}.html", mime="text/html", on_click="ignore")
        with st.popover("Archive de la copie"):
            st.write("Le fichier COPIE contient les réponses originales, sans barème. "
                     "Ce n’est pas le fichier à transmettre au Coach.")
            st.download_button("Exporter la copie remise (JSON)",
                json.dumps(written_exchange.make_copy(exam["correction"]["subject"], paper), ensure_ascii=False, indent=2),
                file_name=f"COPIE_{ident}.json", mime="application/json", on_click="ignore")


def _iso_case_preview(qs, correction):
    """Only shown after the trainer unlocks an ISO paper. No draft is created."""
    dossier = qs[0]["dossier"]
    with st.expander("Consulter la mission et ses quatre pièces"):
        st.markdown("#### " + dossier["title"])
        st.info(dossier["mandat"])
        for name in ("contexte", "processus"):
            st.write(dossier[name])
        for i in ("1", "2", "3", "4"):
            st.markdown("**P" + i + " · " + dossier["p" + i] + "**")
            if i in ("2", "3"):
                import pandas as pd
                rows = dossier["t" + i]
                st.dataframe(pd.DataFrame(rows[1:], columns=rows[0]), hide_index=True, width="stretch")
                st.caption(dossier["leg" + i])
            else:
                st.write(dossier["regle" if i == "1" else "piece"])
        st.write(dossier["methode"])
        st.write(dossier["tip"])
    with st.expander("Préparer la correction · barème sur 20"):
        for q, key in zip(qs, correction):
            st.markdown(f"**{q['number']} · {q['title']} · {q['points']} points**")
            st.write(q["task"])
            _criteria(key)
    st.caption("Le stagiaire ISO accède à cette épreuve avec son invitation. La note et le corrigé deviennent visibles après publication.")


def _assigned_login(groups, slug, login):
    """Preparing a new copy requires a current assignment, not just an old mark."""
    for row in enrolment.cohorts():
        if row["name"] in groups and "written:" + slug in json.loads(row["activities"]):
            if any(a["login"] == login.strip().lower() and a["active"]
                   for a in enrolment.accounts(row["name"])):
                return True
    return False


_ISO_INITIAL = frozenset(f"iso27001-la-cas-{num}-v1" for num in ("01", "24", "30"))


def _initial_iso_code(slug, value=None):
    """Allow the authenticated trainer to initialise only a new, unclaimed ISO case."""
    from utils import db_runtime as runtime
    if (slug not in _ISO_INITIAL or runtime.get_database_mode() != "postgres"
            or runtime._record_schema.get() != "formation_bilans"
            or st.session_state.get("role") != "trainer" or not st.session_state.get("trainer_proof")):
        return False
    marker = "initial-iso-2418"
    if value is None:
        with db._db() as run:
            return bool(run("SELECT 1 FROM written_exams WHERE slug=? AND staff_hash=?",
                            (slug, marker)).fetchone())
    if not isinstance(value, str) or not 16 <= len(value.strip()) <= 256:
        return False
    with db._db(write=True) as run:
        return bool(run("UPDATE written_exams SET staff_hash=? WHERE slug=? AND staff_hash=? RETURNING slug",
                        (db.digest(value), slug, marker)).fetchone())


def trainer():
    from utils import results_hub as hub
    st.subheader("Copies à corriger")
    context = hub._training_context()
    if context is None:
        exams = trainer_labels(db.catalog(include_disabled=True))
        suffix = ""
    else:
        exams = {row["slug"]: row["title"] for row in hub._subjects(context, {})}
        suffix = "_" + hub._key(context)
    if not exams:
        if context is None:
            st.info("Aucune épreuve écrite préparée.")
        else:
            st.info("Aucun écrit pour cette sélection. Vérifie les promotions choisies ou les "
                    "activités affectées dans « Mes stagiaires ».")
        return
    options = {"key": "written_exam" + suffix} if suffix else {}
    if suffix and st.session_state.get(options["key"]) not in exams:
        st.session_state.pop(options["key"], None)
    slug = st.selectbox("Épreuve écrite", list(exams), format_func=exams.__getitem__, **options)
    if slug not in exams:
        return
    passkey = "written_staff_" + slug
    if not st.session_state.get(passkey):
        if _initial_iso_code(slug):
            st.info("Première ouverture de ce cas ISO. Choisis un code formateur propre à cette épreuve et conserve-le dans ton gestionnaire de mots de passe.")
            with st.form("written_setup_" + slug, clear_on_submit=True):
                first = st.text_input("Nouveau code formateur de l’épreuve", type="password", max_chars=256)
                second = st.text_input("Confirmer le code", type="password", max_chars=256)
                create = st.form_submit_button("Définir le code et ouvrir les copies")
            if create:
                if first != second or len(first.strip()) < 16:
                    st.error("Saisis deux fois le même code de 16 caractères minimum.")
                elif _initial_iso_code(slug, first):
                    st.session_state[passkey] = first.strip()
                    st.rerun()
                else:
                    st.warning("Ce code a déjà été défini. Actualise la page.")
            return
        with st.form("written_staff_unlock" + (suffix + slug if suffix else ""), clear_on_submit=True):
            entered = st.text_input("Code formateur de l’épreuve", type="password")
            unlock = st.form_submit_button("Accéder aux copies")
        if unlock:
            try:
                db.staff_exam(slug, entered)
            except db.ExamError as exc:
                st.error(str(exc))
            else:
                st.session_state[passkey] = entered
                st.rerun()
        return
    code = st.session_state[passkey]
    try:
        exam = db.staff_exam(slug, code)
    except db.ExamError:
        if context is None:
            raise
        # A previous grant can become invalid if the subject's code was renewed.
        st.session_state.pop(passkey, None)
        st.rerun()
    qs = exam["questions"]
    if db.timed(slug):
        st.caption("Écrit chronométré · 3 h dès le démarrage · 75 points. Affecte l’épreuve dans Mes stagiaires → Calendrier et activités ouvertes.")
        if not db.is_enabled(slug):
            st.warning("Nouveaux départs désactivés. Les copies déjà démarrées conservent leur échéance.")
    if slug.startswith("iso27001-la-cas-") and qs and qs[0].get("dossier"):
        _iso_case_preview(qs, exam["correction"])
    else:
        with st.expander("Préparer une copie pour un stagiaire"):
            with st.form("written_invite_" + slug + suffix):
                login = st.text_input("Identifiant de connexion du stagiaire")
                st.caption("Limites de rédaction par question. Zéro autorise une réponse de longueur libre.")
                cols = st.columns(3)
                limits = [
                    cols[i % 3].number_input(
                        f"Q{q['number']} · mots maximum", 0, 10000, 0, key=f"written_limit_{slug}_{i}{suffix}"
                    )
                    for i, q in enumerate(qs)
                ]
                create = st.form_submit_button("Enregistrer les limites" if db.timed(slug) else "Créer le code personnel")
            if create:
                try:
                    if context is not None and not _assigned_login(context[1], slug, login):
                        raise db.ExamError("Vérifie la promotion sélectionnée, l’invitation et l’affectation de l’écrit.")
                    token = db.issue(slug, code, login, limits)
                except db.ExamError as exc:
                    st.error(str(exc))
                else:
                    if token:
                        st.success("Code personnel à transmettre au stagiaire")
                        st.code(token, language=None)
                    else:
                        st.success(
                            "Copie préparée. Le stagiaire y accède avec son invitation lorsque l’épreuve est ouverte."
                        )
    rows = db.submissions(slug, code)
    if rows and context is not None:
        allowed = {(r["id"], r["learner_email"]) for r in hub._papers(context, {slug: code})}
        rows = [r for r in rows if (r["id"], r["login"]) in allowed]
    if not rows:
        st.info("Aucune copie remise pour cette épreuve." if context is None else
                "Aucune copie remise pour cette épreuve dans les promotions sélectionnées.")
        return
    # Stable within each status; retain explicit choices after publication.
    roster = {r["id"]: r for r in sorted(rows, key=lambda x: x["state"] != "submitted")}
    statuses = {"submitted": "À corriger", "published": "Publiée"}
    published = st.session_state.pop("written_published_now", None)
    selection = "written_selected_" + slug + suffix
    if suffix and st.session_state.get(selection) not in roster:
        st.session_state.pop(selection, None)
    if published and published[0] == slug and published[1] in roster:
        # Sorting by state changes positions on publication: keep the exact copy open.
        st.session_state[selection] = published[1]
    ident = st.selectbox(
        "Copie remise",
        list(roster),
        key=selection,
        format_func=lambda i: f"{roster[i]['login']} · {_date(roster[i]['submitted_at'])} · {statuses[roster[i]['state']]}",
    )
    if ident not in roster:
        return
    paper = db.staff_copy(slug, code, ident)
    if paper["state"] == "published":
        from utils.results_hub import published_shortcut
        published_shortcut(slug, ident)
    if db.timed(slug):
        from utils import written_review_ui
        if paper["state"] == "published":
            st.success("Correction publiée · lecture seule. Pour corriger avec le Coach, "
                       "choisis une copie « À corriger ».")
        _trainer_answers(qs, paper)
        _trainer_exports(exam, paper)
        exceeded = [str(n) for n, cap in enumerate(paper["limits"], 1)
                    if cap and len(paper["answers"].get(str(n), "").split()) > cap]
        if exceeded:
            st.warning("Remise à échéance : texte intégral conservé au-delà de la limite pour Q" + ", Q".join(exceeded))
        if paper["state"] == "published":
            written_review_ui.published_history(exam, code, paper)
            report(dict(paper, questions=qs, title=exam["title"]), trainer=True)
        else:
            written_review_ui.render(exam, code, paper)
        return
    export = {
        "examen": exam["title"],
        "copie": ident,
        "remise": str(paper["submitted_at"]),
        "questions": [dict(q, reponse=paper["answers"].get(str(q["number"]), "")) for q in qs],
    }
    st.download_button(
        "Exporter les réponses (JSON)",
        json.dumps(export, ensure_ascii=False, indent=2),
        file_name=f"copie-{ident}.json",
        mime="application/json",
    )
    if paper["state"] == "published":
        st.success("Correction publiée.")
        report(dict(paper, questions=qs, title=exam["title"], correction=exam["correction"]), trainer=True)
        return
    if st.session_state.pop("written_saved_" + ident, False):
        st.success("Correction en cours enregistrée.")
    revision = paper["version"]
    marks = {}
    with st.form(f"written_grade_{ident}_{revision}"):
        for q, key in zip(qs, exam["correction"]):
            n = str(q["number"])
            mark = paper["marks"].get(n, {})
            with st.expander(f"Q{n} · {q['title']} · {q['points']} points", expanded=n == "1"):
                st.write(q["task"])
                st.write("**Réponse remise**")
                st.text(paper["answers"].get(n, "") or "Sans réponse")
                st.write("**Corrigé modèle**")
                # Keep the rubric visible when marking, including partial-credit criteria.
                st.text(key["model"])
                st.text(key["reasoning"])
                for criterion, pts in key["rubric"]:
                    st.write(f"{pts} pt · {criterion}")
                score = st.number_input(
                    f"Note Q{n}",
                    0.0,
                    float(q["points"]),
                    value=mark.get("score"),
                    step=0.5,
                    key=f"written_score_{ident}_{revision}_{n}",
                )
                comment = st.text_area(
                    f"Commentaire Q{n}",
                    value=mark.get("comment", ""),
                    key=f"written_comment_{ident}_{revision}_{n}",
                )
                marks[n] = {"score": score, "comment": comment}
        save = st.form_submit_button("Enregistrer la correction en cours")
        publish = st.form_submit_button("Publier la correction", type="primary")
    if save or publish:
        try:
            db.grade(slug, code, ident, revision, marks, publish)
            st.session_state["written_saved_" + ident] = not publish
            if publish:
                st.session_state["written_published_now"] = (slug, ident)
        except db.ExamError as exc:
            st.error(str(exc))
        else:
            st.rerun()
