"""Private, read-only path reports. No raw answers until the explicit generation click."""
from collections import Counter, defaultdict
from datetime import datetime
import io
import zipfile
from zoneinfo import ZoneInfo
import streamlit as st

from utils import (booklet_model as model, booklet_source, enrolment, evaluation_scope as scope,
                   progress_model, progress_quiz, progress_written, progression_ui as dash)

_SECTIONS = {"synthese": "Synthèse", "parcours": "Parcours", "domaines": "Domaines",
             "themes": "Sous-domaines", "conseils": "Acquis et conseils"}


def _lookup(attempt, rows):
    """Match the exact saved grade. Never guess based on a title or a user's name."""
    written = attempt["stage"] == 3
    matches = {}
    for row in rows:
        date = row.get("published_at" if written else "finished_at")
        if (date and progress_model._stamp(date) == attempt["date"]
                and (not written or row["state"] == "published")
                and progress_model._axis(row, written) == (attempt["stage"], attempt["unit"])
                and progress_model._text(row["quiz_title"]) == attempt["title"]
                and row["score"] == attempt["score"] and row["max_score"] == attempt["max"]):
            matches[row["attempt_id"]] = row
    if len(matches) != 1:
        raise ValueError("La copie ne peut pas être identifiée sans ambiguïté.")
    return next(iter(matches.values()))


def _questions(cohort, login, row):
    snap = booklet_source.load_copy(cohort, login, row["attempt_id"])
    if (snap["login"] != login or snap["attempt_id"] != row["attempt_id"]
            or progress_model._stamp(snap["finished_at"]) != progress_model._stamp(row["finished_at"])
            or any(snap[k] != row[k] for k in ("score", "quiz_title", "quiz_id"))):
        raise ValueError("La copie n’est plus disponible dans cette sélection.")
    return snap


def _report(group, paths, records, name, codes, sections, extras):
    """Paths keyed by unique authorised account. One snapshot per person and unit."""
    private, warnings = name is not None, []
    supplements, annexes = [], []
    bundled = defaultdict(list)
    for login, path in paths.items():
        for attempt in path:
            if scope.activity(attempt) not in extras:
                continue
            if attempt["stage"] == 2:
                bundled[attempt["unit"]].append((login, attempt))
            elif private:
                from utils import path_appendix
                try:
                    row = _lookup(attempt, records[login][int(attempt["stage"] == 3)])
                    supplements.append(path_appendix.read(group["name"], login, row, codes))
                except ValueError:
                    warnings.append("Corrigé indisponible : " + attempt["title"])
    for entries in bundled.values():
        if not private and len(entries) < model.MIN_GROUP:
            warnings.append("Une série réunit moins de trois stagiaires. Son annexe est masquée.")
            continue
        try:
            copies, scores = [], []
            for login, a in entries:
                quizzes = records[login][0]
                row = _lookup(a, quizzes)
                copies.append(_questions(group["name"], login, row))
                scores.extend(r for r in quizzes if r["attempt_id"] == row["attempt_id"])
            annex = model.make_report(copies=copies, quizzes=scores, papers=[], starts=group["starts"],
                                      ends=group["exams_until"], name=name)
            if not annex["questions"]:
                raise ValueError("Comparaison impossible.")
            if private and any(not q["explanation"] or not q["reference"] for q in annex["questions"]):
                warnings.append("Certains corrigés ne comportent pas d’explication ou de référence enregistrée.")
            annexes.append(annex)
        except ValueError:
            warnings.append("Annexe QCM indisponible : les copies sont différentes ou les archives incomplètes.")
    return model.path_report(paths=list(paths.values()), starts=group["starts"], ends=group["exams_until"],
                             name=name, sections=sections, annexes=annexes, supplements=supplements), warnings


def _files(group, paths, records, names, codes, sections, extras, kind):
    from utils import booklets_ui as ui, booklet_pdf
    ui._guard()
    allowed = {m["login"] for m in enrolment.accounts(group["name"])}
    if not paths or not set(paths) <= allowed or any(
            row["login"] != login for login in paths for items in records[login] for row in items):
        raise ValueError("La version de la promotion a changé. Actualise la page.")
    private = kind != ui._GROUP
    if kind == ui._ONE and len(paths) != 1 or kind == ui._ZIP and len(paths) > ui._BATCH:
        raise ValueError("Sélectionne un profil ou un lot plus petit.")

    def render(part):
        name = names[next(iter(part))] if private else None
        report, notes = _report(group, part, records, name, codes, sections, extras)
        return booklet_pdf.render_path_pdf(report), notes

    if kind == ui._ZIP:
        meter = st.progress(0., text="Préparation des livrets individuels…")
        data = io.BytesIO()
        count = 0
        with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_STORED) as archive:
            for i, (login, path) in enumerate(paths.items(), 1):
                try:
                    pdf, notes = render({login: path})
                    archive.writestr(ui._filename(names[login], i), pdf)
                    count += 1
                    if notes:
                        st.warning(f"Livret {i} : " + " ".join(dict.fromkeys(notes)))
                except ValueError:
                    st.warning(f"Livret {i} non généré. Vérifie le profil individuellement.")
                meter.progress(i / len(paths), text=f"{i} / {len(paths)}")
        meter.empty()
        if count:
            st.download_button(f"Télécharger les livrets ({count} sur {len(paths)})", data.getvalue(),
                               file_name="CDPO_Parcours_confidentiels.zip", mime="application/zip",
                               on_click="ignore", type="primary")
        return
    pdf, warnings = render(paths)
    for note in dict.fromkeys(warnings):
        st.warning(note)
    label = "Télécharger le livret PDF" if private else "Télécharger le bilan collectif PDF"
    filename = ui._filename(names[next(iter(paths))], 1) if private else "CDPO_Bilan_collectif.pdf"
    st.download_button(label, pdf, file_name=filename, mime="application/pdf", on_click="ignore", type="primary")


def _individual(rows, names, key):
    ids = list(rows)
    index = st.selectbox("Stagiaire", list(range(len(ids))),
                         format_func=lambda i: names[ids[i]], key="path_who_" + key)
    owner = ids[index]
    items = rows[owner]
    choices = scope.by_unit(items)
    picks = {}
    if any(len(options) > 1 for options in choices.values()):
        with st.expander("Choisir une autre tentative"):
            for unit, options in choices.items():
                if len(options) < 2:
                    continue

                def label(i, values=options):
                    a = values[i]
                    date = datetime.fromisoformat(a["date"]).astimezone(ZoneInfo("Europe/Paris"))
                    return f"{i+1} · {date:%d/%m/%Y à %H:%M} · {a['score']:g} / {a['max']:g}"

                picks[unit] = st.selectbox(options[-1]["title"], list(range(len(options))),
                    index=0 if unit == "initial" else len(options)-1, format_func=label,
                    key="path_try_" + dash._key(key, owner, unit, [o["date"] for o in options]))
    path = scope.path(items, picks)
    with st.expander(f"Vérifier le parcours retenu · {len(path)} évaluation(s)"):
        st.table([{"Évaluation": a["title"], "Points": f"{a['score']:g} / {a['max']:g}",
                   "Résultat": f"{100 * a['score']/a['max']:.1f} %".replace(".", ",")} for a in path])
    return {owner: path}


def panel():
    from utils import booklets_ui as ui
    ui._guard()
    roster = dash._roster()
    if not roster:
        return
    cohort, people = roster
    group = next(g for g in enrolment.cohorts() if g["name"] == cohort)
    names = {p["login"]: p["name"] for p in people}
    counts = Counter(names.values())
    names = {k: v if counts[v] == 1 else f"{v} ({i})" for i, (k, v) in enumerate(names.items(), 1)}
    codes, locked = dash._unlocks(cohort)
    if locked:
        st.info("Certains écrits sont verrouillés. Pour inclure leurs résultats publiés, déverrouille-les "
                "dans « Écrits » dans la barre latérale.")
    logins = list(names)
    quizzes = progress_quiz.quiz_records(cohort, logins=logins)
    written = progress_written.trainer_records(cohort, codes, logins=logins) if codes else []
    payload = progress_model.build_payload(cohort, people, quizzes, written, trainer=True, locked=locked, counts=True)
    for p in payload["people"]:
        p["attempts"] = scope.published(p["attempts"])
    data = scope.select(payload, owner="trainer", page="path")
    if data is None:
        return
    rows = {login: p["attempts"] for login, p in zip(logins, data["people"], strict=True) if p["attempts"]}
    if not rows:
        st.info("Aucune évaluation terminée ou correction publiée dans cette sélection.")
        return
    records = {login: ([], []) for login in logins}
    for i, facts in enumerate((quizzes, written)):
        for row in facts:
            records[row["login"]][i].append(row)
    kind = st.radio("Document à préparer", [ui._ONE, ui._ZIP, ui._GROUP], horizontal=True, key="path_type")
    key = dash._key(cohort, list(rows))
    if kind == ui._ONE:
        paths = _individual(rows, names, key)
    else:
        paths = {login: scope.path(items) for login, items in rows.items()}
        st.caption(f"{len(paths)} stagiaire(s) avec un résultat sur {len(names)} dans le périmètre.")
        if kind == ui._GROUP:
            st.caption("Le bilan ne contient ni nom ni réponse individuelle. Chaque résultat exige trois "
                       "stagiaires distincts, y compris par sous-domaine.")
            if len(paths) < model.MIN_GROUP or not any(
                    sum(any(a["stage"] == s for a in p) for p in paths.values()) >= model.MIN_GROUP
                    for s in range(4)):
                st.info("Au moins trois stagiaires doivent avoir un résultat à la même étape.")
                return
        else:
            if len(paths) > ui._BATCH:
                first = st.selectbox("Lot", list(range(0, len(paths), ui._BATCH)),
                                     format_func=lambda n: f"{n+1} à {min(n+ui._BATCH, len(paths))}")
                paths = dict(list(paths.items())[first:first+ui._BATCH])
            with st.expander("Vérifier les livrets du lot"):
                st.table([{"Stagiaire": names[login], "Évaluations": len(p)} for login, p in paths.items()])
    sections = st.pills("Rubriques du livret", list(_SECTIONS), default=list(_SECTIONS),
                        format_func=_SECTIONS.__getitem__, selection_mode="multi", key="path_sections")
    available = scope.choices({"people": [{"attempts": [a for a in path if kind != ui._GROUP
                              or (a["stage"] == 2 and a["max"] == 80)]} for path in paths.values()]})
    extras = []
    if available:
        label = "Réussite par question · QCM 80" if kind == ui._GROUP else "Corrigés détaillés"
        extras = st.multiselect(label + " · facultatif", list(available), format_func=available.__getitem__,
                                placeholder="Choisir les annexes", key="path_extra_" + dash._key(
                                    key, kind, list(paths), list(available)))
    if kind != ui._GROUP:
        st.caption("Les annexes incluent les réponses remises. Vérifie le destinataire avant diffusion. "
                   "Aucun envoi automatique.")
    if not sections and not extras:
        st.info("Sélectionne une rubrique ou une annexe.")
        return
    if st.button("Générer les livrets" if kind == ui._ZIP else "Générer le document", type="primary"):
        with st.spinner("Vérification des résultats et composition du parcours…"):
            _files(group, paths, records, names, codes, sections, set(extras), kind)
