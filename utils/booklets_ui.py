"""Trainer-only reporting. No delivery to students and no global cache of private files."""
from collections import Counter
from datetime import datetime
import io
import logging
import re
import unicodedata
import zipfile
from zoneinfo import ZoneInfo

import streamlit as st

from utils import db_runtime, enrolment, progress_quiz, progress_written, progression_ui as dash
from utils import booklet_model as model, booklet_source as source

_ONE, _ZIP, _GROUP = "Livret individuel", "Livrets en lot (ZIP)", "Bilan collectif"
_BATCH = 20
_LOG = logging.getLogger(__name__)


def _guard():
    if (db_runtime._record_schema.get() != "formation_bilans" or not st.session_state.get("trainer_proof")
            or str(db_runtime.get_setting("QA_BOOKLETS_V243", "1")).strip().lower()
            not in {"1", "true", "yes", "on"}):
        raise PermissionError("Accès formateur requis.")


def _stamp(item):
    return datetime.fromisoformat(item["finished_at"]).astimezone(
        ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y à %H:%M")


def _attempt(item):
    return f"{_stamp(item)} · {item['score']:g} / 80"


def _filename(name, index):
    safe = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    safe = re.sub("[^A-Za-z0-9]+", "_", safe).strip("_")[:48]
    return f"{index:02d}_CDPO_{safe or 'Parcours'}.pdf"


def _series_key(item):
    # A renamed series must never be attached to a different quiz by title.
    return (item["quiz_id"], item["quiz_title"])


def _select(copies, names):
    series = {}
    for c in copies:
        series.setdefault(_series_key(c), []).append(c)
    keys = sorted(series, key=lambda x: (x[1], str(x[0])))
    chosen = st.selectbox("Examen blanc QCM", keys,
                          format_func=lambda k: k[1] + (f" · n° {k[0]}" if k[0] is not None else ""))
    members = {}
    for row in series[chosen]:
        members.setdefault(row["login"], []).append(row)
    ids = [login for login in names if login in members]
    who = [members[i][-1] for i in ids]
    kind = st.radio("Document à préparer", [_ONE, _ZIP, _GROUP], horizontal=True)
    if kind == _ONE:
        labels = [names[i] for i in ids]
        selected = st.selectbox("Stagiaire", list(range(len(ids))),
                                format_func=lambda i: f"{i+1} · {labels[i]}")
        attempts = list(reversed(members[ids[selected]]))
        attempt = st.selectbox("Copie remise", list(range(len(attempts))),
                               format_func=lambda i: f"{len(attempts)-i} · {_attempt(attempts[i])}")
        who = [attempts[attempt]]
    else:
        st.caption(f"{len(who)} stagiaire(s) sur {len(names)} avec une copie terminée. "
                   "Seule la dernière remise de la série est retenue pour chacun.")
        if kind == _GROUP:
            if len(who) < model.MIN_GROUP:
                st.info("Au moins trois stagiaires ayant terminé la même série sont nécessaires "
                        "pour produire un bilan collectif sans nom.")
                return kind, []
            st.caption("Le bilan ne contient ni noms, ni textes des copies. Les résultats concernant "
                       "moins de trois personnes sont masqués.")
        else:
            if len(who) > _BATCH:
                batches = list(range(0, len(who), _BATCH))
                first = st.selectbox("Lot à générer", batches, format_func=lambda pos:
                                     f"Stagiaires {pos+1} à {min(len(who), pos+_BATCH)}")
                who = who[first:first+_BATCH]
            with st.expander("Vérifier les livrets du lot"):
                st.table([{"Stagiaire": names[c["login"]], "Remise": _stamp(c),
                           "Score sur 80": c["score"]} for c in who])
    return kind, who


def _render(report):
    # The PDF dependency and its fonts are not loaded for exams or the dashboard.
    from utils.booklet_pdf import render_pdf
    return render_pdf(report)


def _deliver(kind, names, selection, cohort, codes, notes):
    _guard()
    ids = [c["login"] for c in selection]
    members = enrolment.accounts(cohort)
    group = next(g for g in enrolment.cohorts() if g["name"] == cohort)
    if not ids or not set(ids).issubset({m["login"] for m in members}):
        raise ValueError("La liste des stagiaires a changé. Actualise la page.")
    quizzes = progress_quiz.quiz_records(cohort, logins=ids)
    papers = progress_written.trainer_records(cohort, codes, logins=ids) if codes else []
    by_login = {i: ([], []) for i in ids}
    for target, rows in enumerate((quizzes, papers)):
        for r in rows:
            by_login[r["login"]][target].append(r)

    def report(rows, personal=False):
        owner = rows[0]["login"]
        q, w = by_login[owner] if personal else (quizzes, papers)
        return model.make_report(copies=rows, quizzes=q, papers=w, starts=group["starts"],
                                 ends=group["exams_until"], name=names[owner] if personal else None)

    def load(meta):
        snapshot = source.load_copy(cohort, meta["login"], meta["attempt_id"])
        if any(snapshot[k] != meta[k] for k in ("quiz_id", "quiz_title", "score", "finished_at")):
            raise ValueError("La version de la copie a changé. Actualise la page.")
        if notes is not None:
            from utils import booklet_notes
            snapshot = booklet_notes.enrich(snapshot, notes)
        return snapshot

    def download(label, data, filename, mime="application/pdf"):
        st.download_button(label, data, file_name=filename, mime=mime, on_click="ignore",
                           type="primary")

    if kind == _ONE:
        item = load(selection[0])
        result = report([item], True)
        _coverage(item)
        download("Télécharger le livret PDF", _render(result), _filename(result["name"], 1))
        return
    if kind == _GROUP:
        items = []
        for meta in selection:
            try:
                items.append(load(meta))
            except ValueError:
                # The aggregate may still be established from the official, completed totals.
                items.append(meta)
        result = report(items)
        if not result["questions"]:
            st.warning("Questions différentes ou archives incomplètes : le bilan conserve les notes "
                       "historiques, sans comparaison par numéro de question.")
        download("Télécharger le bilan collectif PDF", _render(result), "CDPO_Bilan_collectif.pdf")
        if result["questions"]:
            from utils import training_review
            training_review.render(items)
        return

    failed, incomplete, count = [], 0, 0
    progress = st.progress(0.0, text="Préparation des livrets…")
    with io.BytesIO() as data:
        with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_STORED) as archive:
            for n, meta in enumerate(selection, 1):
                try:
                    item = load(meta)
                    result = report([item], True)
                    pdf = _render(result)
                    archive.writestr(_filename(result["name"], n), pdf)
                    incomplete += int(any(not row["reference"] or not row["explanation"]
                                          for row in item["questions"]))
                    count += 1
                except ValueError:
                    failed.append(names[meta["login"]])
                progress.progress(n / len(selection), text=f"{n} / {len(selection)} copies vérifiées")
        progress.empty()
        if failed:
            st.warning("Livret non généré pour les profils ci-dessous. Sélectionne « Livret individuel » "
                       "pour vérifier la copie et le complément éventuel.")
            st.text(" · ".join(failed))
        if incomplete:
            st.warning(f"{incomplete} livret(s) avec des références ou explications manquantes.")
        if count:
            download(f"Télécharger les livrets ({count} sur {len(selection)})",
                     data.getvalue(), "CDPO_Livrets_confidentiels.zip", "application/zip")


def _coverage(item):
    rows = item["questions"]
    notes = sum(bool(r["explanation"]) for r in rows)
    refs = sum(bool(r["reference"]) for r in rows)
    st.caption(f"{notes} / 80 explications · {refs} / 80 références ou sources renseignées.")
    if min(notes, refs) < 80:
        st.warning("Certaines explications ou sources n’ont pas été enregistrées. "
                   "Elles ne sont pas complétées automatiquement.")


def _panel():
    roster = dash._roster()
    if not roster:
        return
    cohort, people = roster
    names = {p["login"]: p["name"] for p in people}
    counts = Counter(names.values())
    for i, login in enumerate(names, 1):
        if counts[names[login]] > 1:
            names[login] += f" ({i})"
    copies = source.list_copies(cohort, list(names))
    if not copies:
        st.info("Aucune copie de QCM CDPO de 80 questions terminée pour cette sélection.")
        return
    kind, selection = _select(copies, names)
    if not selection:
        return
    codes, locked = {}, False
    if st.checkbox("Inclure la progression aux examens écrits publiés", value=False):
        codes, locked = dash._unlocks(cohort)
        if locked:
            st.info("Déverrouille les écrits dans la barre latérale. Seules les notes publiées "
                    "des épreuves déverrouillées seront prises en compte.")
        if not codes:
            st.caption("Aucun écrit déverrouillé : le document ne contiendra pas de note d’écrit.")
    notes = None
    if kind != _GROUP and re.search(r"\bv\s*3\b", selection[0]["quiz_title"], re.IGNORECASE):
        with st.expander("Complément de correction · série 1 V3 uniquement"):
            st.caption("Facultatif. Réservé au fichier privé de cette série. Un écart de sujet, "
                       "d’options ou de corrigé bloque son utilisation. La note ne change jamais.")
            note_file = st.file_uploader("Complément du formateur (JSON)", type=["json"],
                                         key="qa_cdpo_v3_notes")
            if note_file is not None:
                from utils import booklet_notes
                if note_file.size > booklet_notes.MAX_BYTES:
                    st.error("Le complément est trop volumineux. Utilise le fichier d’origine.")
                    return
                notes = booklet_notes.parse_notes(note_file.getvalue())
                st.info("Complément chargé. La correspondance des 80 questions sera vérifiée à la génération.")
    if kind != _GROUP:
        st.caption("Les livrets contiennent les réponses et le corrigé. Relis les sources avant de "
                   "transmettre chaque PDF à son seul destinataire. Aucun envoi automatique.")
    if st.button("Générer le document" if kind != _ZIP else "Générer les livrets", type="primary"):
        with st.spinner("Vérification des copies et mise en page…"):
            _deliver(kind, names, selection, cohort, codes, notes)


def trainer():
    _guard()
    dash._dashboard_shell()
    from utils import nav_scope
    st.header("Livrets pédagogiques" if nav_scope.active() else "Livrets CDPO")
    mode = st.radio("Format du livret", ["Parcours personnalisé", "Une série QCM · 80 questions"],
                    horizontal=True, key="cdpo_booklet_format")
    try:
        if mode == "Parcours personnalisé":
            from utils import path_ui
            path_ui.panel()
        else:
            _panel()
    except ValueError as exc:
        _LOG.info("Booklet input rejected (%s)", type(exc).__name__)
        # Only known, user-facing errors are suitable for display.
        reason = str(exc)
        if reason.startswith(("Question ", "La version ", "Le résultat ", "Le complément ", "Complément non reconnu",
                              "Le fichier ", "La copie ", "Les réponses ", "Sélectionne ")):
            st.warning(reason)
        else:
            st.warning("Impossible de vérifier le format ou la correspondance de la copie. "
                       "Vérifie la série, retire le complément éventuel et réessaie.")
    except Exception as exc:
        _LOG.warning("CDPO booklet unavailable (%s)", type(exc).__name__)
        st.error("Document indisponible. Aucune note n’a été modifiée. Vérifie les accès et le module PDF.")
