"""Private, human-led review of a submitted written examination.

No Coach connection: the teacher explicitly prepares, downloads and imports files.
The service, not this UI or an imported total, authorizes each change and publication.
"""
import json
import re
from contextlib import nullcontext
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from zoneinfo import ZoneInfo

import streamlit as st

from utils import written_review as review
from utils.written_exam import ExamError


_PAGES = ("Correction", "Bilan et avis final", "Échanges avec le Coach", "Grille et historique")
_OPINION = {"summary": "Avis final motivé", "strengths": "Acquis démontrés",
            "gaps": "Écarts à traiter en priorité", "plan": "Plan de progression et vérification"}
_DECISIONS = {"accepted": "Acceptée en l’état", "amended": "Ajustée", "replaced": "Écartée et remplacée",
              "manual": "Validée manuellement", "validated": "Validée"}
_ACTIONS = {"prepare": "Demande préparée", "import": "Proposition reçue", "resume": "Grille reprise",
            "save": "Saisie enregistrée en attente", "defer": "Question à revoir",
            "replace": "Proposition écartée", "decide": "Décision enregistrée",
            "opinion": "Avis enregistré", "approve": "Correction validée", "publish": "Correction publiée",
            "revision": "Décision rouverte", "reopened": "Approbation rouverte"}


def _fmt(number):
    if number is None:
        return "—"
    return f"{number:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _score(grade):
    if not grade or any(c["points"] is None for c in grade["criteria"]):
        return None
    return sum(Decimal(str(c["points"])) for c in grade["criteria"])


def _status(decision):
    return _DECISIONS.get(decision["status"], "Validée") if decision else "En attente"


def _date(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y · %H:%M")
    except (ValueError, OverflowError):
        return "Date non précisée"


def _download(label, obj, filename, key):
    st.download_button(label, json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False),
                       file_name=filename + ".json", mime="application/json", key=key, on_click="ignore")


def _series(exam):
    """Filename hint only: never change the request, its IDs or its reference."""
    number = str(exam["correction"]["key"].get("subject_number", ""))
    if re.fullmatch(r"[0-9]{1,4}", number):
        return number.zfill(2)
    match = re.match(r"cdpo-red-([0-9]{1,4})(?:-|$)", exam["slug"])
    return match.group(1).zfill(2) if match else "ecrit"


def _error(exc):
    # The service may identify fields from untrusted JSON. Never interpret these as Markdown.
    st.error("La modification n’a pas été enregistrée.")
    st.text(str(exc))


def _flat(grade):
    data = {"comment": grade["comment"]}
    for c in grade["criteria"]:
        data[c["id"] + "_points"] = float(c["points"]) if c["points"] is not None else None
        for name in ("excerpt", "justification"):
            data[c["id"] + "_" + name] = c.get(name, "")
    return data


class _Desk:
    def __init__(self, exam, code, paper, grid):
        self.exam, self.code, self.paper, self.grid = exam, code, paper, grid
        self.key = exam["correction"]["key"]
        self.questions = self.key["questions"]
        self.review = grid["review"]
        self.proposal = self.review["proposal"]
        self.decisions = self.review["decisions"]
        self.count = sum(bool(d) for d in self.decisions)
        self.total = len(self.questions)
        self.base = f"written_{paper['id']}_"
        self.prefix = self.base + str(grid["version"]) + "_"
        self.state_key = self.prefix + "workspace"

    def open(self):
        # A successful write rotates the server revision and every widget key.
        # Carry only navigation and the acknowledgement into the new revision.
        state = st.session_state.setdefault(self.state_key, {"page": 0, "index": self.next_pending() or 0,
                                                             "edits": {}, "generation": 0})
        for key in list(st.session_state):
            if str(key).rsplit("_", 2)[0] + "_" == self.base and str(key).endswith("_receipt"):
                state.update(st.session_state.pop(key))
        self.state = state
        self.i = state["index"]
        self.scope = self.prefix + f"{state['page']}_{self.i}_{state['generation']}_"
        self.edits = state["edits"]

    def next_pending(self, after=-1):
        for offset in range(1, self.total + 1):
            i = (after + offset) % self.total
            if not self.decisions[i] and i != after:
                return i
        return None

    def go(self, page, index=None):
        if self.edits:
            return
        self.state.update(page=page, index=self.i if index is None else index)
        self.state.pop("message", None)

    def discard(self):
        self.edits.clear()
        self.state["generation"] += 1

    def record(self, name, original):
        value = st.session_state[self.scope + name]
        if name.startswith("answer"):
            st.session_state[self.scope + "reviewed"] = False
        if value == original:
            self.edits.pop(name, None)
        else:
            self.edits[name] = value

    def field(self, label, name, original, *, maximum=None, height=88, help=None):
        # Mirror uncommitted inputs in non-widget state for this copy/revision.
        # Returning from another copy doesn't silently lose edits.
        options = dict(key=self.scope + name, value=self.edits.get(name, original),
                       on_change=self.record, args=(name, original), help=help)
        if maximum is not None:
            return st.number_input(label, min_value=0., max_value=float(maximum), step=0.25,
                                   format="%.2f", placeholder="Non noté", **options)
        return st.text_area(label, height=height, **options)

    def apply(self, target, original):
        for name, value in target.items():
            if value == original[name]:
                self.edits.pop(name, None)
            else:
                self.edits[name] = value
        self.state["generation"] += 1

    def take(self, label, name, target, original, *, direct=False):
        changed = any(self.edits.get(k, original[k]) not in (None, "", v) for k, v in target.items())
        opts = {} if direct else dict(on_click=self.apply, args=(target, original))
        if changed:
            with st.popover(label):
                st.warning("Cette action remplacera tes saisies pour les champs concernés.")
                return st.button("Confirmer le remplacement", key=self.scope + name, **opts)
        return st.button(label, key=self.scope + name, **opts)

    def write(self, action, *, page=None, focus=None, **kw):
        try:
            review.write(self.exam["slug"], self.code, self.paper["id"], self.grid["version"], action, **kw)
        except ExamError as exc:
            _error(exc)
            if "autre onglet" in str(exc):
                self.state["conflict"] = True
            return
        st.session_state.pop(self.state_key, None)
        if action == "publish":
            st.session_state["written_published_now"] = (self.exam["slug"], self.paper["id"])
        else:
            message = _ACTIONS[action] + (" · Aucune publication." if action == "approve" else ".")
            if action == "import" and self.proposal:
                message = "Proposition identique. Les décisions et les notes sont inchangées."
            st.session_state[self.prefix + "receipt"] = {
                "page": self.state["page"] if page is None else page, "index": self.i if focus is None else focus,
                "message": message}
        st.rerun()

    def header(self):
        st.subheader("Revue de la copie")
        st.progress(self.count / self.total, text=f"{self.count} / {self.total} questions validées · "
                    + ("Correction validée, non publiée" if self.review["approval"] else
                       "Proposition reçue" if self.proposal else
                       "Demande préparée" if self.grid["request"] else "Correction manuelle"))
        values = [("Note de travail", "working_total"), ("Note validée", "final_total")]
        if self.proposal:
            values.insert(0, ("Proposition IA", "proposed_total"))
        for col, (title, key) in zip(st.columns(len(values)), values):
            col.metric(title, f"{_fmt(self.grid[key])} / {self.key['max_points']}")
        with st.container(horizontal=True):
            for j, title in enumerate(_PAGES):
                st.button(title, key=self.prefix + f"nav_{j}", on_click=self.go, args=(j,),
                          type="primary" if j == self.state["page"] else "secondary", disabled=bool(self.edits))
        if self.edits:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.caption("Modifications non enregistrées. Enregistre avant de changer de vue ou de quitter.")
                with st.popover("Annuler mes modifications"):
                    st.write("Revenir à la dernière version enregistrée ?")
                    st.button("Abandonner mes saisies", on_click=self.discard, key=self.scope + "discard")
        elif "message" in self.state:
            st.success(self.state["message"])
        elif self.state["page"] == 0 and not self.proposal and not self.count:
            st.info("Pour une correction assistée, ouvre « Échanges avec le Coach » avant de valider "
                    "la première note. Pour corriger manuellement, utilise le barème ci-dessous.")
        else:
            st.caption("Enregistre tes modifications avant de changer de copie ou de quitter.")
        for key in list(st.session_state):
            if (str(key).rsplit("_", 2)[0] + "_" == self.base
                    and str(key).endswith("_workspace") and key != self.state_key):
                other = st.session_state[key]
                if other.get("edits"):
                    with st.expander("Une autre version de cette copie contient des saisies non enregistrées."):
                        st.warning("La copie a changé. Vérifie ces anciennes saisies avant de les reporter manuellement.")
                        st.text(f"{_PAGES[other['page']]} · Question {other['index'] + 1}")
                        st.code(json.dumps(other["edits"], ensure_ascii=False, indent=2), language=None, wrap_lines=True)

    def decision(self, action, grade, note):
        page, n = 0, self.i
        if action in ("decide", "replace"):
            n = self.next_pending(self.i)
            if n is None:
                page, n = 1, self.i
        self.write(action, page=page, focus=n, index=self.i, grade=grade, note=note)

    def question(self):
        i = self.i
        q = self.questions[i]
        picker = self.prefix + "picker"
        def select():
            self.go(0, st.session_state[picker])
        def option(j):
            return f"Q{j+1:02} · {self.questions[j]['subdomain']} · {_status(self.decisions[j])}"
        st.selectbox("Question à corriger", range(self.total), index=i, format_func=option, key=picker,
                     on_change=select, disabled=bool(self.edits))
        st.write(f"**{q['domain']} · Question {i+1}** · {q['max_points']} points")
        left, right = st.columns(2)
        with left:
            st.markdown("#### Exposé et consigne")
            st.text(q["case_text"])
            st.text(q["prompt"])
        answer = self.paper["answers"].get(str(i + 1), "")
        packet = self.grid.get("request")
        prepared = packet["questions"][i]["answer"] if packet else answer
        with right:
            st.markdown("#### Réponse remise")
            st.text(answer or "Sans réponse")
            if prepared != answer:
                st.caption("Version expurgée · Utilise ce texte pour les extraits.")
                st.text(prepared or "Sans réponse")
        with st.expander("Corrigé détaillé et repères du formateur"):
            for name, title in (("model_answer", "Réponse modèle"), ("reasoning", "Raisonnement attendu"),
                                ("applied_analysis", "Analyse appliquée"), ("evidence", "Éléments de preuve"),
                                ("caution", "Points de vigilance"), ("oral_follow_up", "Relance orale"),
                                ("source_excerpt", "Repères réglementaires")):
                if q.get(name):
                    st.write(f"**{title}**")
                    st.text(q[name])
        current = self.grid["grades"][i]
        initial = _flat(current)
        proposed = self.proposal["grades"][i] if self.proposal else None
        if self.decisions[i] or self.review["approval"]:
            st.warning("Modifier cette question rouvre sa décision et annule l’éventuelle validation finale.")
        if proposed:
            with st.container(border=True):
                st.markdown(f"#### :blue[Proposition IA · {_fmt(_score(proposed))} / {q['max_points']}]")
                st.text(proposed["comment"])
                self.take("Reprendre les notes et les modifier", "take_all", _flat(proposed), initial)
        st.markdown("#### Barème par critère")
        st.caption("Un zéro est une note. Une case vide reste à compléter. "
                   "Chaque extrait doit être une citation exacte et continue de la réponse.")
        grade = {"question_id": q["case_id"], "criteria": []}
        for pos, criterion in enumerate(q["rubric"]):
            cid, limit = criterion["id"], criterion["max_points"]
            with st.container(border=True):
                st.write(f"**{cid} · {_fmt(limit)} pt**")
                st.text(criterion["criterion"])
                if proposed:
                    ai = proposed["criteria"][pos]
                    col, edit = st.columns([1, 1])
                    with col:
                        st.markdown(f"**:blue[Proposition IA · {_fmt(ai['points'])} / {_fmt(limit)}]**")
                        st.text(ai["excerpt"] or "Aucun extrait proposé")
                        st.text(ai["justification"])
                        target = {k: v for k, v in _flat(proposed).items() if k.startswith(cid + "_")}
                        self.take("Reprendre ce critère", "take_" + cid, target, initial)
                else:
                    edit = st.container()
                entry = {"id": cid}
                with edit:
                    cols = (nullcontext(), nullcontext(), nullcontext()) if proposed else st.columns([1, 2, 2])
                    with cols[0]:
                        entry["points"] = self.field("Note " + cid, cid + "_points", initial[cid + "_points"],
                                                     maximum=limit, help="Deux décimales au maximum.")
                    for col, name, label in ((cols[1], "excerpt", "Extrait"), (cols[2], "justification", "Justification")):
                        k = cid + "_" + name
                        with col:
                            entry[name] = self.field(label + " · " + cid, k, initial[k])
                    if entry["excerpt"] and entry["excerpt"] not in prepared:
                        st.warning("Cet extrait ne figure pas à l’identique dans la réponse de référence.")
                grade["criteria"].append(entry)
        grade["comment"] = self.field("Commentaire pour le stagiaire", "comment", current["comment"], height=104)
        note = self.field("Motif interne", "note", self.review["notes"][i],
                          help="Non communiqué au stagiaire. Obligatoire pour écarter une proposition.")
        st.markdown(f"#### Ta décision · {_fmt(_score(grade))} / {q['max_points']}")
        if proposed:
            st.caption("Renseigne chaque note, sa justification et le commentaire. Valider en l’état reprend la "
                       "proposition complète. Écarter la proposition conserve ta propre notation et exige un motif.")
        with st.container(horizontal=True):
            validate = st.button("Valider mes notes", key=self.scope + "decide", type="primary")
            unchanged = proposed and self.take("Valider la proposition en l’état", "accept", _flat(proposed),
                                               initial, direct=True)
            save = st.button("Enregistrer en attente", key=self.scope + "save")
            defer = st.button("À revoir", key=self.scope + "defer")
            replace = proposed and st.button("Écarter la proposition", key=self.scope + "reject")
        if unchanged:
            self.decision("decide", proposed, note)
        elif validate or save or defer or replace:
            self.decision("decide" if validate else "save" if save else "defer" if defer else "replace", grade, note)

    def summary(self):
        st.markdown("#### Résultats par domaine")
        rows = []
        for domain in dict.fromkeys(q["domain"] for q in self.questions):
            positions = [j for j, q in enumerate(self.questions) if q["domain"] == domain]
            row = {"Domaine": domain, "Décisions": f"{sum(bool(self.decisions[j]) for j in positions)} / {len(positions)}"}
            for field, obj in (("Proposition IA", self.proposal), ("Travail", self.grid)):
                if obj:
                    scores = [_score(obj["grades"][j]) for j in positions]
                    row[field] = "—" if None in scores else _fmt(sum(scores))
            row["Maximum"] = sum(self.questions[j]["max_points"] for j in positions)
            rows.append(row)
        st.dataframe(rows, hide_index=True, key=self.scope + "domains")
        with st.expander("Détail des décisions et des notes"):
            for j, q in enumerate(self.questions):
                points = _fmt(_score(self.grid["grades"][j]))
                st.text(f"Q{j+1:02} · {q['subdomain']} · {points} / {q['max_points']} · {_status(self.decisions[j])}")
        if self.count < self.total:
            pending = ", ".join(f"Q{j+1:02}" for j, d in enumerate(self.decisions) if not d)
            st.info("À valider avant l’approbation : " + pending + ".")
            st.button("Poursuivre la revue", key=self.scope + "continue", disabled=bool(self.edits),
                      on_click=self.go, args=(0, self.next_pending()))
        original = self.grid["opinion"]
        if self.proposal:
            with st.container(border=True):
                st.markdown("#### :blue[Avis proposé par le Coach]")
                with st.expander("Lire les quatre appréciations proposées"):
                    for k, label in _OPINION.items():
                        st.write(f"**{label}**")
                        st.text(self.proposal["opinion"][k])
                self.take("Reprendre l’avis proposé", "take_opinion", self.proposal["opinion"], original)
        st.markdown("#### Ton avis pour le stagiaire")
        approved = bool(self.review["approval"])
        st.caption("Tout changement enregistré rouvre la validation. Le stagiaire ne voit rien avant publication.")
        opinion = {k: self.field(label, k, original[k], height=112) for k, label in _OPINION.items()}
        ready = self.count == self.total and all(v.strip() for v in opinion.values())
        with st.container(horizontal=True):
            save = st.button("Enregistrer mon avis", key=self.scope + "opinion", disabled=approved and not self.edits)
            approve = st.button("Valider la correction finale", key=self.scope + "approve", type="primary",
                                disabled=not ready or (approved and not self.edits))
        if save or approve:
            self.write("approve" if approve else "opinion", opinion=opinion)
        if not ready:
            st.caption("La validation exige toutes les décisions et les quatre champs d’avis.")
        if approved and not self.edits:
            with st.container(border=True):
                st.markdown(f"#### Publier le bilan · {_fmt(self.grid['final_total'])} / {self.key['max_points']}")
                st.text("Destinataire : " + str(self.paper["login"]))
                st.write("Le stagiaire verra ses résultats, les commentaires, les justifications retenues et ton avis. "
                         "Les motifs internes, le corrigé modèle et la proposition initiale restent privés.")
                confirm = st.checkbox("J’ai vérifié le destinataire et le bilan définitif.", key=self.scope + "confirm")
                if st.button("Publier la correction", key=self.scope + "publish", type="primary", disabled=not confirm):
                    self.write("publish")

    def exchange(self):
        packet = self.grid.get("request")
        st.markdown("#### DPO Training Coach")
        st.caption("Aucun envoi automatique. Seuls le fichier DEMANDE et sa consigne sont destinés au Coach.")
        if self.exam["correction"]["consigne"].strip() == "Recette fictive hors ligne.":
            st.error("Cette ancienne démonstration ne contient pas la consigne du Coach. "
                     "Utilise la nouvelle copie de recette ou corrige manuellement.")
            return
        if packet:
            reference = packet["modele_retour"]["reference"]
            st.write(f"**Demande préparée** · Référence {reference[:12]}")
            with st.expander("Vérifier la demande et sa référence complète"):
                st.code(reference, language=None, wrap_lines=True)
                for n, data in enumerate(packet["questions"], 1):
                    st.write(f"**Question {n}**")
                    st.text(data["answer"] or "Sans réponse")
            filename = f"DEMANDE_{_series(self.exam)}_{reference[:12]}"
            with st.container(horizontal=True):
                _download("Télécharger la demande JSON", packet, filename, self.scope + "download")
                st.download_button("Télécharger la consigne", packet["consigne"],
                                   file_name="Consigne_DPO_Training_Coach.txt", mime="text/plain",
                                   key=self.scope + "instruction", on_click="ignore")
            st.write("Joins le fichier DEMANDE au Coach et copie cette consigne dans ton message :")
            st.code(packet["consigne"], language=None, wrap_lines=True)
        if not self.proposal and not self.count:
            with st.expander("Relire les réponses et préparer la demande" if not packet else "Modifier la demande",
                             expanded=not packet):
                st.warning("Supprime les noms et renseignements confidentiels des textes libres. "
                           "Ces modifications ne changent pas la copie remise. Si nécessaire, corrige sans IA.")
                if packet:
                    st.caption("Une modification crée une autre référence. Utilise ensuite le nouveau fichier.")
                answers = []
                for i, q in enumerate(self.questions):
                    answer = packet["questions"][i]["answer"] if packet else self.paper["answers"].get(str(i+1), "")
                    answers.append(self.field(f"Q{i+1:02} · {q['subdomain']}", f"answer{i}", answer, height=152))
                checked = st.checkbox("J’ai relu les 12 réponses et retiré les informations confidentielles.",
                                      key=self.scope + "reviewed")
                if st.button("Préparer la demande", key=self.scope + "prepare", type="primary", disabled=not checked):
                    self.write("prepare", answers=answers)
        if self.proposal:
            st.success("Proposition reçue · Les données d’origine restent accessibles pendant la revue.")
            st.text("Référence : " + self.proposal["reference"])
            done = self.count == self.total
            st.button("Voir le bilan" if done else "Poursuivre la revue", on_click=self.go,
                      args=(1 if done else 0, self.next_pending()),
                      key=self.scope + "continue")
            with st.expander("Vérifier un nouvel import"):
                st.caption("Un fichier identique n’ajoute pas de doublon. Une proposition différente sera refusée.")
                self.receive(False)
        elif self.count:
            st.info("Tu as déjà validé des notes. Termine cette correction manuellement.")
        elif not packet:
            st.caption("Après la préparation, tu pourras télécharger la demande et la consigne, "
                       "puis importer la proposition du Coach.")
        else:
            st.markdown("#### Importer la proposition de mon agent")
            st.caption("Choisis le JSON final renvoyé par le Coach (qa.cdpo.proposition.v1), ou colle son contenu. "
                       "La référence et les critères sont contrôlés, pas l’identité de l’auteur. "
                       "Après cet import, une proposition différente ne pourra plus remplacer la première.")
            self.receive(False)

    def receive(self, resume):
        name = "resume" if resume else "import"
        upload = st.file_uploader("Grille JSON" if resume else "Proposition JSON", type=["json"],
                                  key=self.scope + name + "_file")
        pasted = st.text_area("Coller le JSON", height=110, key=self.scope + name + "_paste")
        confirmed = not resume or st.checkbox("Je confirme le remplacement du travail enregistré par cette grille.",
                                              key=self.scope + "replace_grid")
        label = "Reprendre une correction" if resume else "Importer la proposition de mon agent"
        if st.button(label, key=self.scope + name, type="primary", disabled=not confirmed or bool(self.edits)):
            if (upload is not None) == bool(pasted.strip()):
                st.warning("Sélectionne un seul fichier ou colle le JSON, pas les deux.")
            elif upload is not None and upload.size > 20 * 1024 * 1024:
                st.warning("Le fichier dépasse la limite de 20 Mo.")
            else:
                self.write(name, page=0, focus=0, text=upload.getvalue() if upload is not None else pasted)

    def history(self):
        st.markdown("#### Grille de travail confidentielle")
        st.write("Cette grille conserve les réponses, tes notes, les décisions et les éventuels motifs internes. "
                 "Ne la transmets ni au stagiaire ni au Coach.")
        reference = (self.proposal["reference"] if self.proposal else
                     sha256(str(self.paper["id"]).encode()).hexdigest())
        filename = f"REVUE_{_series(self.exam)}_{reference[:12]}_v{self.grid['version']}"
        _download("Exporter la grille JSON", review.export_grid(self.exam, self.grid), filename, self.scope + "grid")
        with st.expander("Reprendre une correction"):
            st.warning("Exporte d’abord ta grille. Reprendre une correction remplace la revue de cette copie, "
                       "sans publier son résultat.")
            self.receive(True)
        _history_log(self.review)


def _history_log(record):
    st.markdown("#### Historique privé")
    st.caption("Heure de Paris · Les commentaires internes ne sont pas transmis au stagiaire.")
    events = record.get("history", [])
    if not events:
        st.caption("Aucune modification enregistrée.")
    for event in reversed(events):
        action = event.get("action", "")
        title = _ACTIONS.get(action, _DECISIONS.get(action, "Mise à jour"))
        question = event.get("question") or event.get("question_id")
        prior = event.get("previous") or {}
        st.text(f"{_date(event.get('at'))} · {title}" + (f" · Question {question}" if question else ""))
        if isinstance(prior, dict) and prior.get("status"):
            st.text(f"Décision précédente : {_status(prior)} · {_fmt(prior.get('score'))} points")
            if prior.get("reason"):
                st.text(prior["reason"])


def published_history(exam, code, paper):
    """Private, read-only view. No import, resume, editing or publication controls."""
    ident = paper["id"]
    try:
        grid = review.read(exam["slug"], code, ident)
    except ExamError as exc:
        st.warning("Historique indisponible. Le bilan publié reste consultable.")
        st.text(str(exc))
        return
    with st.expander("Grille et historique du formateur · lecture seule"):
        st.caption("Archive interne : ne la transmets ni au stagiaire ni au Coach.")
        _download("Exporter la grille interne", review.export_grid(exam, grid),
                  f"VALIDEE_{ident}", f"written_validated_{ident}")
        record = grid["review"]
        for i, decision in enumerate(record["decisions"]):
            st.text(f"Q{i+1:02} · {_status(decision)} · {_fmt(_score(grid['grades'][i]))} pts")
            if record["notes"][i]:
                st.text("Motif interne : " + record["notes"][i])
        _history_log(record)


@st.fragment
def _workspace(desk):
    # Local edits, navigation and comparisons never re-query other trainer screens.
    desk.open()
    desk.header()
    (desk.question, desk.summary, desk.exchange, desk.history)[desk.state["page"]]()
    if desk.state.get("conflict") and st.button("Afficher la dernière version", key=desk.scope + "refresh"):
        st.rerun()


def render(exam, code, paper):
    """Called only for the trainer's selected, submitted and unpublished copy."""
    try:
        grid = review.read(exam["slug"], code, paper["id"])
    except ExamError as exc:
        st.error("Impossible d’ouvrir cette revue.")
        st.text(str(exc))
        return
    _workspace(_Desk(exam, code, paper, grid))
