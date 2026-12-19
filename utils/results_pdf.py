"""A short, trainer-only PDF for the exact selection in Results.

Never reselect the latest session. A second attempt is a distinct event.
Only display labels, dates, scores and topic totals reach the PDF renderer.
"""
from io import BytesIO
from itertools import groupby
import logging
from math import fsum, isclose

import streamlit as st

from utils import booklet_pdf as pdf
from utils.progress_model import _number, _valid
from utils.subdomain_chart import display_rows, summarize

_LOG = logging.getLogger(__name__)


def _score(got, total):
    return dict(got=got, total=total, pct=round(100 * got / total, 1) if total else None)


def _sum(rows):
    return _score(fsum(x["got"] for x in rows), fsum(x["total"] for x in rows))


def _report(entries, details):
    from utils.results_hub import identity, _when, _date

    people = {(r.get("learner_email"), r.get("group_name")) for r in entries}
    if len(people) != 1 or not entries[0].get("learner_email"):
        raise ValueError("Choisis un seul stagiaire.")
    known, history, answers = set(), [], []
    missing = 0
    for entry in sorted(entries, key=lambda r: (_date(r), r.get("slug", ""), str(r["id"]))):
        token = identity(entry)
        got, total = _number(entry.get("score")), _number(entry.get("max_score"))
        if entry.get("state") != "published" or not _valid(got, total):
            raise ValueError("Une note de la sélection n’est pas publiée.")
        if token in known:
            continue
        known.add(token)
        title = entry["quiz_title"]
        history.append(dict(title=title, date=_when(entry), partial=bool(entry.get("manual_count")),
                            **_score(got, total)))
        # Restrict the projection to selected identities, even if details is larger.
        rows = display_rows(details.get(token, []), title)
        check = _sum(summarize(rows))
        if (isclose(check["got"], got, abs_tol=1e-7)
                and isclose(check["total"], total, abs_tol=1e-7)):
            answers.extend(rows)
        else:
            missing += 1
    return dict(name=entries[0].get("learner_name") or "Stagiaire",
                history=history, score=_sum(history), topics=summarize(answers), missing=missing)


class _Selection(pdf._PathDocument):
    """Reuse the path booklets' fonts, vector logo, score bars and colour palette."""

    def start(self, first=False):
        if first:
            self.mark("cover", "Résultats")
        else:
            self.c.showPage()
        self.logo(19)
        self.text(pdf._END, 36, "LIVRET INDIVIDUEL", 9, pdf._BOLD, pdf._GREEN, "right")
        self.rule(pdf._X, 56, pdf._END)
        self.rule(pdf._X, 56, pdf._X + 52, pdf._GOLD, 2)
        self.rule(pdf._X, 793, pdf._END)
        self.text(pdf._X, 813, "QA Services   /   Résultats confidentiels", 8.5, pdf._REG, pdf._SOFT)
        self.text(pdf._END, 813, str(self.c.getPageNumber()), 10, pdf._BOLD, pdf._NAVY, "right")
        self.y = 79

    def heading(self, label):
        self.text(pdf._X, self.y + 19, label, 15, pdf._SERIF, pdf._NAVY)
        self.y += 33

    def summary(self):
        self.text(pdf._X, self.y + 15, "Résultats et progression", 23, pdf._SERIF, pdf._NAVY)
        self.y = self.para(pdf._X, self.y + 41, pdf._SPAN, self.r["name"], 12, pdf._BOLD, pdf._GREEN, 15)
        if self.y > 193:
            raise ValueError("Nom trop long pour le livret.")
        history, score = self.r["history"], self.r["score"]
        stats = [("Points obtenus", pdf._points(score)), ("Réussite", pdf._pct(score))]
        if len(history) > 1:
            stats.append(("Écart du premier au dernier", pdf._delta(history[-1]["pct"] - history[0]["pct"])))
        self.box(pdf._X, self.y, pdf._SPAN, 61, pdf._NAVY, 6)
        width = pdf._SPAN / len(stats)
        for i, (label, value) in enumerate(stats):
            x = pdf._X + 12 + i * width
            self.text(x, self.y + 20, label, 8.6, pdf._BOLD, "#BDEBDA")
            self.fit(x, self.y + 45, width - 18, value, 16, pdf._SERIF, pdf._WHITE)
        self.y += 80
        if len(history) > 1:
            note = ("Les points de chaque tentative retenue sont additionnés une seule fois. "
                    "L’écart entre les taux dépend aussi de la difficulté des épreuves.")
            self.y = self.para(pdf._X, self.y, pdf._SPAN, note, 9.2, pdf._REG, pdf._SOFT, 13)

    def lines(self, title, *, dated=False):
        result = pdf._wrap(title, 256 if dated else 269, pdf._REG, 9.3) or ["—"]
        if len(result) > 24:
            raise ValueError("Libellé trop long pour le livret.")
        return result

    @staticmethod
    def height(lines, dated=False):
        return 12 * len(lines) + (26 if dated else 10)

    def row(self, lines, score, *, date="", domain=False):
        height = self.height(lines, bool(date))
        if domain:
            self.box(pdf._X, self.y, pdf._SPAN, height, pdf._MINT, 3)
        x = pdf._X + (9 if domain or date else 18)
        y = self.y + 15
        if date:
            self.text(x, y, date, 8.3, pdf._BOLD, pdf._GREEN)
            y += 13
        for line in lines:
            self.text(x, y, line, 9.3, pdf._REG, pdf._DARK if domain else pdf._INK)
            y += 12
        center = self.y + height / 2
        self.fit(400, center + 3, 83, pdf._points(score), 9, pdf._REG, pdf._INK, "right")
        self._bar(414, center - 3, 72, score, pdf._GREEN)
        self.fit(pdf._END - 8, center + 3, 54, pdf._pct(score), 9.4, pdf._BOLD, pdf._GREEN, "right")
        self.y += height
        self.rule(pdf._X, self.y, pdf._END)

    def publish(self):
        self.c.setTitle("Résultats et progression")
        self.c.setSubject("Évaluations sélectionnées")
        self.start(first=True)
        self.summary()
        label = "Évaluations sélectionnées" if len(self.r["history"]) > 1 else "Évaluation sélectionnée"
        self.heading(label)
        for item in self.r["history"]:
            lines = self.lines(item["title"], dated=True)
            if self.y + self.height(lines, dated=True) > pdf._BOTTOM:
                self.start()
                self.heading(label + " · suite")
            self.row(lines, item, date=item["date"] + (" · Note partielle" if item["partial"] else ""))
        label = "Domaines et sous-domaines"
        if self.y + 145 > pdf._BOTTOM:
            self.start()
        self.y += 10
        self.heading(label)
        if self.r["missing"]:
            note = ("Ventilation indisponible pour cette sélection." if not self.r["topics"] else
                    "Ventilation partielle : seules les évaluations dont le détail correspond à la note publiée figurent ci-dessous.")
            self.y = self.para(pdf._X, self.y + 7, pdf._SPAN, note, 9.2, pdf._REG, pdf._SOFT, 13)
        for name, items in groupby(self.r["topics"], key=lambda r: r["domain"]):
            items = list(items)
            domain = self.lines(name)
            for i, topic in enumerate(items):
                lines = self.lines(topic["topic"])
                h = self.height(lines) + (self.height(domain) if not i else 0)
                if self.y + h > pdf._BOTTOM:
                    self.start()
                    self.heading(label + " · suite")
                    self.row(domain, _sum(items), domain=True)
                elif not i:
                    self.row(domain, _sum(items), domain=True)
                self.row(lines, topic)
        self.c.save()


def render_pdf(entries, details):
    report = _report(entries, details)
    with pdf._PDF_LOCK, BytesIO() as stream:
        pdf._fonts()
        _Selection(stream, dict(report, kind="individual", questions=[])).publish()
        return stream.getvalue()


def render_download(entries, details, *, key):
    """Prepare on demand; the browser receives no PDF before a trainer requests it."""
    from utils import booklets_ui, progression_ui, written_history
    from utils.results_hub import identity

    booklets_ui._guard()
    if not st.button("Préparer le livret de la sélection", key="prepare_selection_" + key):
        return
    try:
        papers = [row for row in entries if row.get("kind") == "written"]
        if papers:
            allowed = written_history.trainer_attempts(progression_ui._staff_codes())
            def check(r):
                return (identity(r), r["learner_email"], r["score"], r["max_score"], r["published_at"])
            valid = {check(row) for row in allowed if row["state"] == "published"}
            if any(check(row) not in valid for row in papers):
                raise PermissionError("Accès à vérifier.")
        data = render_pdf(entries, details)
    except Exception as exc:
        _LOG.warning("Livret de sélection indisponible (%s)", type(exc).__name__)
        st.warning("Livret non généré. Vérifie les accès et les notes puis actualise les résultats.")
        return
    st.download_button("Télécharger le livret de la sélection (PDF)", data,
                       file_name="Livret_selection.pdf", mime="application/pdf",
                       key="pdf_selection_" + key, on_click="ignore")
