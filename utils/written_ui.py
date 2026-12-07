"""Streamlit views for the private written-exam workflow."""

from contextlib import nullcontext
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import sqlite3
import psycopg
import streamlit as st
import streamlit.components.v1 as components

from utils import enrolment, written_exam as db

EDITOR = components.declare_component(
    "written_exam_editor", path=str(Path(__file__).with_name("written_widget"))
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


def report(paper):
    qs = paper["questions"]
    total = sum(paper["marks"][str(q["number"])]["score"] for q in qs)
    maximum = sum(q["points"] for q in qs)
    st.metric("Note publiée", f"{total:g} / {maximum}")
    for q, key in zip(qs, paper["correction"]):
        number = str(q["number"])
        mark = paper["marks"][number]
        with st.expander(f"Q{number} · {q['title']} · {mark['score']:g}/{q['points']}"):
            st.write("**Ta réponse**")
            st.text(paper["answers"].get(number, "") or "Sans réponse")
            st.write("**Commentaire du formateur**")
            st.text(mark["comment"] or "Aucun commentaire ajouté.")
            st.write("**Corrigé modèle**")
            _criteria(key)


def learner_exam(learner, account=None):
    st.subheader("Examen écrit")
    if account:
        exams = {r["slug"]: r for r in db.catalog() if "written:" + r["slug"] in account["activities"]}
        if not exams:
            st.info("Aucune épreuve écrite ouverte pour ta promotion.")
            return
        slug = st.selectbox("Mon épreuve", list(exams), format_func=lambda k: exams[k]["title"])
        paper, token = enrolment.open_paper(account, slug)
        copy_id = paper["id"]
    else:
        for exam in db.catalog():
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
    with st.expander("Copies d’examen écrit"):
        unlocked = enrolment.returned_papers(account) if account else _access(learner, nested=True)
        for paper, _ in unlocked:
            if paper["state"] == "submitted":
                st.info(f"{paper['title']} · En attente de correction.")
            elif paper["state"] == "published":
                st.success(f"{paper['title']} · Correction publiée.")
    return [p for p, _ in unlocked if p["state"] == "published"]


def progress(paper):
    details = []
    for q in paper["questions"]:
        mark = paper["marks"][str(q["number"])]
        details.append(
            dict(
                attempt_id=paper["id"],
                domain=q["domain"],
                subdomain=q["title"],
                cognitive_level="Rédaction argumentée",
                question_type="written",
                question_text=q["task"],
                is_correct=mark["score"] == q["points"],
                score=mark["score"],
                max_points=q["points"],
            )
        )
    total = sum(d["score"] for d in details)
    maximum = sum(d["max_points"] for d in details)
    summary = dict(
        id=paper["id"],
        quiz_title=paper["title"],
        created_at=str(paper["published_at"]),
        score=total,
        max_score=maximum,
        percentage=round(100 * total / maximum, 1),
    )
    return summary, details


def trainer():
    st.subheader("Copies à corriger")
    exams = {r["slug"]: r for r in db.catalog()}
    if not exams:
        st.info("Aucune épreuve écrite préparée.")
        return
    slug = st.selectbox("Épreuve écrite", list(exams), format_func=lambda k: exams[k]["title"])
    passkey = "written_staff_" + slug
    if not st.session_state.get(passkey):
        with st.form("written_staff_unlock", clear_on_submit=True):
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
    exam = db.staff_exam(slug, code)
    qs = exam["questions"]
    with st.expander("Préparer une copie pour un stagiaire"):
        with st.form("written_invite_" + slug):
            login = st.text_input("Identifiant de connexion du stagiaire")
            st.caption("Limites de rédaction par question. Zéro autorise une réponse de longueur libre.")
            cols = st.columns(3)
            limits = [
                cols[i % 3].number_input(
                    f"Q{q['number']} · mots maximum", 0, 10000, 0, key=f"written_limit_{slug}_{i}"
                )
                for i, q in enumerate(qs)
            ]
            create = st.form_submit_button("Créer le code personnel")
        if create:
            try:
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
    if not rows:
        st.info("Aucune copie remise pour cette épreuve.")
        return
    roster = {r["id"]: r for r in rows}
    statuses = {"submitted": "À corriger", "published": "Publiée"}
    ident = st.selectbox(
        "Copie remise",
        list(roster),
        format_func=lambda i: f"{roster[i]['login']} · {_date(roster[i]['submitted_at'])} · {statuses[roster[i]['state']]}",
    )
    paper = db.staff_copy(slug, code, ident)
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
        report(dict(paper, questions=qs, correction=exam["correction"]))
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
        except db.ExamError as exc:
            st.error(str(exc))
        else:
            st.rerun()
