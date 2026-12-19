"""QA Services CDPO: self-contained, in-memory QCM PDFs for authorised trainers.

No HTML/XML, external resources, client-supplied links or arbitrary file names.
The collective renderer consumes only aggregate fields from the report.
"""
from io import BytesIO
from pathlib import Path
from threading import RLock
import unicodedata

import matplotlib
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


_W, _H = A4
_X, _END = 40, _W - 40
_SPAN = _END - _X
_BOTTOM = 781
_INK, _NAVY, _SOFT = "#1D3541", "#102D40", "#455F68"
_GREEN, _DARK, _GOLD = "#086C57", "#06472F", "#D8B15F"
_MINT, _FAINT, _RULE = "#E6F4ED", "#F3F7F6", "#CCDDDA"
_RUST, _PEACH = "#963625", "#FDECE6"
_WHITE = "#FFFFFF"
_REG, _BOLD, _SERIF = "QA244Regular", "QA244Bold", "QA244Serif"
_PDF_LOCK = RLock()  # ReportLab's dynamic font registry is process-wide.


def _fonts():
    base = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    for name, file in ((_REG, "DejaVuSans"), (_BOLD, "DejaVuSans-Bold"), (_SERIF, "DejaVuSerif-Bold")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(base / (file + ".ttf"))))


def _clean(value):
    text = unicodedata.normalize("NFC", str(value if value is not None else ""))
    return "".join(ch if ch in "\n\t" or not unicodedata.category(ch).startswith("C")
                   else " " for ch in text).strip()


def _wrap(value, width, font, size):
    """Preserve hard breaks and all text, including long uninterrupted tokens."""
    lines = []
    space = pdfmetrics.stringWidth(" ", font, size)
    for paragraph in _clean(value).splitlines():
        current, used = [], 0
        for word in paragraph.split():
            length = pdfmetrics.stringWidth(word, font, size)
            if current and used + space + length > width:
                lines.append(" ".join(current))
                current, used = [], 0
            if length > width:
                segment, length = [], 0
                for ch in word:
                    size_ch = pdfmetrics.stringWidth(ch, font, size)
                    if segment and length + size_ch > width:
                        lines.append("".join(segment))
                        segment, length = [], 0
                    segment.append(ch)
                    length += size_ch
                word = "".join(segment)
            used += length + (space if current else 0)
            current.append(word)
        if current:
            lines.append(" ".join(current))
    return lines


def _num(value, decimals=2):
    text = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") if text != "-0" else "0"


def _pct(score):
    return "—" if score["pct"] is None else _num(score["pct"]) + " %"


def _points(score):
    return "—" if score["pct"] is None else _num(score["got"]) + " / " + _num(score["total"])


def _delta(value):
    if value is None:
        return "—"
    digits = _num(value, 1)
    return ("+" if value > 0 and digits != "0" else "") + digits + (" pt" if abs(value) <= 1 else " pts")


def _answer(question):
    value = question["answer"]
    if value in ("A", "B", "C", "D"):
        return value
    return "NSP" if value == "Je ne sais pas encore" else "—"


def _question_key(n):
    return f"question-{int(n)}"


class _Document:
    def __init__(self, stream, report):
        self.c = Canvas(stream, pagesize=A4, pageCompression=1, invariant=1)
        self.r = report
        self.group = report["kind"] == "group"
        self.c.setTitle("CDPO | " + ("Bilan collectif" if self.group else "Livret individuel"))
        self.c.setAuthor("QA Services")
        self.c.setCreator("QA Services")
        self.c.setSubject("Formation CDPO | Examen blanc QCM")
        self.grid = bool(report["questions"])

    def box(self, x, y, w, h, color, radius=0):
        self.c.setFillColor(HexColor(color))
        self.c.roundRect(x, _H - y - h, w, h, radius, stroke=0, fill=1)

    def rule(self, x, y, end, color=_RULE, weight=.65):
        self.c.setLineWidth(weight)
        self.c.setStrokeColor(HexColor(color))
        self.c.line(x, _H - y, end, _H - y)

    def text(self, x, y, label, size=10, font=_REG, color=_INK, align="left"):
        self.c.setFillColor(HexColor(color))
        self.c.setFont(font, size)
        method = {"left": self.c.drawString, "center": self.c.drawCentredString,
                  "right": self.c.drawRightString}[align]
        method(x, _H - y, str(label))

    def para(self, x, y, width, label, size=10, font=_REG, color=_INK, leading=14):
        for line in _wrap(label, width, font, size):
            self.text(x, y, line, size, font, color)
            y += leading
        return y

    def destination(self, key):
        return key

    def link(self, key, x, top, w, h):
        self.c.linkRect("", self.destination(key), (x, _H - top - h, x + w, _H - top), relative=0, thickness=0)

    def mark(self, key, label):
        self.c.bookmarkPage(self.destination(key))
        self.c.addOutlineEntry(label, self.destination(key), level=0)

    def logo(self, y, large=False):
        side = 43 if large else 26
        self.box(_X, y, side, side, _DARK, side / 4)
        self.text(_X + side / 2, y + side * .62, "QA", side * .4, _BOLD, _WHITE, "center")
        self.box(_X + side * .75, y + side * .75, side * .34, side * .34, _GOLD, side * .17)
        self.text(_X + side * .92, y + side * 1.01, "✓", side * .27, _BOLD, _DARK, "center")
        self.text(_X + side + 10, y + (18 if large else 17), "QA Services", 14 if large else 12, _BOLD, _DARK)
        if large:
            self.text(_X + side + 10, y + 34, "Clarté  •  Pratique  •  Excellence", 8.6, _REG, _SOFT)

    def page(self, tag, title=None, key=None, *, corrections=False):
        self.c.showPage()
        if key:
            self.mark(key, title)
        self.logo(19)
        self.text(_END, 36, "CDPO    /    " + tag, 9.1, _BOLD, _GREEN, "right")
        self.rule(_X, 56, _END)
        self.rule(_X, 56, _X + 52, _GOLD, 2)
        if title:
            self.text(_X, 95, title, 23, _SERIF, _NAVY)
        self.rule(_X, 793, _END)
        conf = "Bilan collectif" if self.group else "Livret individuel · Confidentiel"
        self.text(_X, 813, "QA Services   /   " + conf, 8.3, _REG, _SOFT)
        if corrections:
            self.text(361, 813, "Retour à la grille", 8.5, _BOLD, _GREEN)
            self.link("grid", 358, 798, 95, 22)
        else:
            self.text(377, 813, "Sommaire", 8.5, _BOLD, _GREEN)
            self.link("cover", 374, 798, 70, 22)
        self.text(_END, 813, f"{self.c.getPageNumber():02d}", 10, _BOLD, _NAVY, "right")

    def cover(self):
        self.mark("cover", "Sommaire")
        self.logo(34, True)
        self.text(_END, 57, "EXAMEN BLANC    /    CDPO", 9.8, _BOLD, _GREEN, "right")
        self.rule(_X, 95, _END)
        self.text(_X, 135, "FORMATION CDPO    /    QCM", 10.1, _BOLD, _GREEN)
        labels = ("Bilan", "collectif") if self.group else ("Livret", "individuel")
        for y, line in zip((192, 239), labels):
            self.text(_X, y, line, 42, _SERIF, _NAVY)
        self.rule(_X, 261, _X + 68, _GOLD, 3)
        label = f"{self.r['count']} stagiaires" if self.group else self.r["name"]
        size = 15
        while size > 9 and len(_wrap(label, 293, _BOLD, size)) > 3:
            size -= .5
        after_name = self.para(_X, 290, 293, label, size, _BOLD, _GREEN, size * 1.27)
        if after_name > 353:
            raise ValueError("Le nom est trop long pour la couverture du livret.")
        self.para(_X, 359, _SPAN, self.r["period"], 10.5, _REG, _SOFT)
        self._cover_art()
        qcm = self.r["stages"][2]
        metrics = [("Résultat au QCM", _pct(qcm)), ("Points obtenus", _points(qcm)),
                   ("Écart initial / QCM", _delta(self.r["delta"]))]
        self.box(_X, 382, _SPAN, 78, _NAVY, 8)
        col = _SPAN / 3
        for k, (label, value) in enumerate(metrics):
            x = _X + col * k
            if k:
                self.box(x, 399, .6, 44, "#446172")
            self.text(x + 13, 408, label, 9.1, _BOLD, "#BDEBDA")
            size = 20
            while size > 11 and pdfmetrics.stringWidth(value, _SERIF, size) > col - 24:
                size -= .5
            self.text(x + 13, 439, value, size, _SERIF, _WHITE)
        title = _clean(self.r["title"])
        size = 11
        while size > 8 and len(_wrap(title, _SPAN, _BOLD, size)) > 3:
            size -= .5
        if len(_wrap(title, _SPAN, _BOLD, size)) > 4:
            raise ValueError("Titre du QCM trop long pour le livret.")
        self.para(_X, 489, _SPAN, title, size, _BOLD, _INK, 13)
        self.text(_X, 565, "Sommaire", 18, _SERIF, _NAVY)
        items = [("progress", "Progression du groupe" if self.group else "Votre progression"),
                 ("trends", "Tendances du groupe" if self.group else "Votre bilan"),
                 ("topics", "Résultats par sous-domaine")]
        if self.grid:
            items.append(("grid", "Réussite par question" if self.group else "Vos réponses et le corrigé"))
        if not self.group:
            items.append((_question_key(1), "Corrigé détaillé des 80 questions"))
        for k, (key, label) in enumerate(items):
            y = 597 + k * 31
            self.text(_X + 2, y, f"{k+1:02d}", 10, _BOLD, _GREEN)
            self.text(_X + 37, y, label, 11, _BOLD, _NAVY)
            self.text(_END - 4, y, "→", 13, _BOLD, _GREEN, "right")
            self.rule(_X, y + 10, _END)
            self.link(key, _X, y - 18, _SPAN, 29)
        self.text(_X, 778, "Le savoir en partage", 13, _SERIF, _DARK)
        self.text(_END, 778, "QA Services  •  Bilan de formation", 8.6, _REG, _SOFT, "right")
        self.text(_X, 805, "Examen blanc pédagogique. Ces résultats ne constituent pas une certification.", 8.6, _REG, _SOFT)

    def _cover_art(self):
        self.c.saveState()
        self.c.translate(362, _H - 297)
        self.c.rotate(12)
        self.box(0, _H - 149, 139, 175, "#DEEBE8", 10)
        self.c.restoreState()
        self.c.saveState()
        self.c.translate(378, _H - 316)
        self.c.rotate(-6)
        self.box(0, _H - 192, 151, 185, _DARK, 9)
        self.box(6, _H - 186, 139, 173, _WHITE, 5)
        self.box(40, _H - 201, 72, 26, _GOLD, 7)
        self.box(23, _H - 155, 73, 8, _NAVY, 3)
        for k, width in enumerate((80, 57, 91)):
            y = _H - 131 + 28 * k
            self.box(22, y, 15, 15, _MINT, 4)
            self.text(29.5, y + 12, "✓", 12, _BOLD, _GREEN, "center")
            self.box(45, y + 4, 86, 7, "#DDEAE6", 3)
            self.box(45, y + 4, min(width, 86), 7, _GREEN, 3)
        self.box(22, _H - 43, 107, 3, _GOLD, 1)
        self.c.restoreState()

    def progression(self):
        heading = "Progression du groupe" if self.group else "Votre progression"
        self.page("PROGRESSION", heading, "progress")
        intro = ("Un tiret indique un résultat indisponible ou masqué (moins de trois stagiaires)."
                 if self.group else "Les quatre étapes sont évaluées séparément. Un tiret indique une note indisponible.")
        self.text(_X, 121, intro, 9.8, _REG, _SOFT)
        col = _SPAN / 4
        labels = ("Initial", "Ateliers", "QCM blanc", "Écrit blanc")
        stages = self.r["stages"]
        for k, (label, score) in enumerate(zip(labels, stages)):
            x = _X + k * col
            fill = _DARK if k == 2 else _FAINT
            self.box(x, 140, col - 3, 108, fill, 5)
            self.text(x + 10, 161, label, 10.1, _BOLD, _WHITE if k == 2 else _SOFT)
            self.text(x + 10, 192, _pct(score), 17, _SERIF, _WHITE if k == 2 else _NAVY)
            bar = _GOLD if k == 2 else _GREEN
            self._bar(x + 10, 203, col - 23, score, bar)
            detail = (f"{score['n']} / {self.r['count']} évalués" if self.group else _points(score) + " points")
            if score["pct"] is None:
                detail = "Non diffusé" if self.group else "Non évalué"
            self.text(x + 10, 231, detail, 8.6, _REG, _WHITE if k == 2 else _SOFT)
        self.text(_X, 291, "Par domaine", 17, _SERIF, _NAVY)
        self.box(_X, 307, _SPAN, 25, _NAVY, 2)
        columns = [244, 303, 362, 421, 480, _END]
        self.text(_X + 8, 323, "Compétences", 8.5, _BOLD, _WHITE)
        for k, label in enumerate(("Initial", "Ateliers", "QCM", "Écrit", "Écart¹")):
            self.text((columns[k] + columns[k + 1])/2, 323, label, 8.5, _BOLD, _WHITE, "center")
        for d, domain in enumerate(self.r["domains"]):
            y = 332 + 56 * d
            if not d % 2:
                self.box(_X, y, _SPAN, 56, _FAINT)
            self.text(_X + 8, y + 15, f"DOMAINE {d+1}", 8, _BOLD, _GREEN)
            self.para(_X + 8, y + 30, 188, domain["name"], 9.2, _BOLD, _NAVY, 11)
            for k, score in enumerate(domain["stages"]):
                center = (columns[k] + columns[k + 1])/2
                self.text(center, y + 24, _pct(score), 9, _BOLD, _GREEN if k == 2 else _INK, "center")
                if score["pct"] is not None:
                    label = f"n = {score['n']}" if self.group else _points(score)
                    self.text(center, y + 39, label, 8, _REG, _SOFT, "center")
            self.text(517, y + 24, _delta(domain["delta"]), 9.1, _BOLD,
                      _RUST if (domain["delta"] or 0) < 0 else _GREEN, "center")
            if self.group and domain["paired"]:
                self.text(517, y + 39, f"n = {domain['paired']}", 8, _REG, _SOFT, "center")
            self.rule(_X, y + 56, _END)
        self.para(_X, 521, _SPAN, "¹ Écart entre l’évaluation initiale et le QCM, en points de pourcentage, à périmètre comparable. "
                  + ("« n » indique l’effectif noté dans chaque colonne." if self.group else "Les ateliers peuvent couvrir des thèmes différents."),
                  9.1, _REG, _SOFT, 13)
        self.text(_X, 587, "Comment lire ces résultats ?", 16, _SERIF, _NAVY)
        note = ("Le taux de chaque étape rapporte les points obtenus aux points possibles. "
                "Les ateliers non terminés et les écrits non publiés ne sont pas assimilés à des zéros.")
        self.para(_X, 613, _SPAN, note, 10.1, _REG, _INK, 15)
        self.box(_X, 668, _SPAN, 96, _MINT, 6)
        self.text(_X + 14, 691, "Du positionnement initial au QCM", 11.1, _BOLD, _DARK)
        count = self.r["paired"]
        if self.r["delta"] is None:
            takeaway = ("La comparaison nécessite au moins trois stagiaires évalués aux deux étapes."
                        if self.group else "La comparaison n’est pas disponible : il manque une note à l’une des deux étapes.")
        else:
            sample = (f" pour {count} stagiaire" + ("s" if count > 1 else "") + " évalué" + ("s" if count > 1 else "")
                      + " aux deux étapes") if self.group else ""
            takeaway = f"Écart observé : {_delta(self.r['delta'])}{sample}."
        self.para(_X + 14, 714, _SPAN - 28, takeaway + " Les sujets et leur niveau de difficulté peuvent varier. L’écart ne mesure pas à lui seul un gain de compétence.", 9.6, _REG, _INK, 14)

    def _bar(self, x, y, width, score, color):
        self.box(x, y, width, 6, "#D6E4E0", 3)
        if score["pct"]:
            w = width * min(100, max(0, score["pct"])) / 100
            self.box(x, y, w, 6, color, min(3, w/2))

    def trends(self):
        heading = "Tendances du groupe" if self.group else "Votre bilan"
        self.page("EXAMEN BLANC QCM", heading, "trends")
        qcm = self.r["stages"][2]
        self.text(_X, 122, "Résultat au QCM : " + _points(qcm) + " points, soit " + _pct(qcm) + " de réussite.", 11, _REG, _SOFT)
        self.text(_X, 163, "Réussite par domaine", 16, _SERIF, _NAVY)
        for d, domain in enumerate(self.r["domains"]):
            score = domain["stages"][2]
            y = 190 + 55 * d
            self.text(_X, y, f"D{d + 1}", 10.3, _BOLD, _GREEN)
            self.text(_X + 28, y, domain["name"], 10.4, _BOLD, _NAVY)
            self._bar(_X + 28, y + 13, 332, score, _GREEN)
            self.text(_END - 88, y + 14, _points(score), 9.5, _REG, _SOFT, "right")
            self.text(_END, y + 14, _pct(score), 11.5, _BOLD, _GREEN, "right")
        self.box(_X, 349, _SPAN, 73, _FAINT, 6)
        if self.group:
            label = "Périmètre du bilan"
            body = (f"{self.r['count']} stagiaires sont pris en compte. Les résultats présentent les tendances de l’ensemble du groupe, sans classement individuel.")
            if not self.grid:
                body += " Les questions des sujets ne sont pas comparables une à une."
        else:
            label = "Relecture de votre copie"
            missing = sum(1 for q in self.r["questions"] if _answer(q) == "—")
            unsure = sum(1 for q in self.r["questions"] if _answer(q) == "NSP")
            review = sum(1 for q in self.r["questions"] if q["points"] < 1)
            body = (f"À revoir : {review} sur 80. Réponses « Je ne sais pas encore » : {unsure}. Sans réponse : {missing}. "
                    "La grille permet d’accéder directement à chaque explication.")
        self.text(_X + 14, 371, label, 10.3, _BOLD, _GREEN)
        self.para(_X + 14, 390, _SPAN - 28, body, 9.6, _REG, _INK, 13)
        self.text(_X, 460, "Repères pour la révision", 16, _SERIF, _NAVY)
        # Compare themes only when there is more than an isolated item.
        topics = [t for t in self.r["topics"] if t["score"]["pct"] is not None
                  and t["score"]["total"] >= 2 * t["score"]["n"] and t["score"]["n"]]
        topics.sort(key=lambda t: (t["score"]["pct"], -t["score"]["total"], t["name"]))
        if len(topics) < 2 or topics[0]["score"]["pct"] == topics[-1]["score"]["pct"]:
            self.para(_X, 495, _SPAN, "Les résultats ne permettent pas de distinguer de priorité entre les sous-domaines. "
                      "Reprendre les situations qui ont demandé le plus de réflexion, puis vérifier le raisonnement suivi.", 10.5, leading=16)
        else:
            for i, t in enumerate((topics[-1], topics[0])):
                y = 482 + i * 87
                fg, bg = (_GREEN, _MINT) if not i else (_RUST, _PEACH)
                self.box(_X, y, _SPAN, 75, bg, 6)
                label = "Taux le plus élevé" if not i else "Taux le moins élevé"
                self.text(_X + 14, y + 20, f"{label}  /  D{t['domain']}", 9.1, _BOLD, fg)
                name_lines = _wrap(t["name"], 365, _BOLD, 10.4)
                if len(name_lines) > 3:
                    name_lines = [f"Domaine {t['domain']} · voir le tableau des sous-domaines"]
                for j, line in enumerate(name_lines):
                    self.text(_X + 14, y + 37 + 13 * j, line, 10.4, _BOLD, _NAVY)
                self.text(_END - 14, y + 35, _pct(t["score"]), 14.2, _BOLD, fg, "right")
                self.text(_END - 14, y + 55, _points(t["score"]), 9.5, _REG, _SOFT, "right")
        self.para(_X, 683, _SPAN, "Ces repères portent sur les thèmes évalués sur au moins deux points par personne en moyenne. "
                  "Un écart observé sur quelques questions doit être confirmé par d’autres exercices.", 9.8, _REG, _SOFT, 14)
        tip = ("Pour préparer une séance de reprise, choisir un cas du thème le moins réussi et demander au groupe de justifier chaque option."
               if self.group else "Pour réviser, reprenez chaque erreur sans lire le corrigé, justifiez votre choix, puis confrontez votre raisonnement à l’explication.")
        self.para(_X, 735, _SPAN, tip, 10.2, _BOLD, _DARK, 15)


    def topics(self):
        def new_page(first=False):
            self.page("SOUS-DOMAINES", "Résultats par sous-domaine", "topics" if first else None)
            if self.group:
                info = "Les résultats n’apparaissent qu’à partir de trois stagiaires évalués pour le même thème."
            else:
                info = "Sélectionnez un numéro pour consulter la question. Les lignes en rouge indiquent les écarts."
            self.text(_X, 118, info, 9.3, _REG, _SOFT)
            self.box(_X, 134, _SPAN, 24, _NAVY)
            for x, label in ((47, "Thème du QCM"), (253, "Points"), (327, "Réussite"),
                             (403, "Questions" if self.grid else "Effectif")):
                self.text(x, 150, label, 8.7, _BOLD, _WHITE)
            return 158

        y = new_page(True)
        active = None
        if not self.r["topics"]:
            self.para(_X, 190, _SPAN, "Aucune ventilation détaillée exploitable pour cette sélection. "
                      "La note globale reste celle enregistrée lors de la remise.")
        for item in self.r["topics"]:
            d = item["domain"]
            names = _wrap(item["name"], 193, _REG, 8.9)
            numbers = item["numbers"] if self.grid else []
            height = 7 + max(1, len(names), (len(numbers) + 7) // 8) * 11
            if height > _BOTTOM - 181:
                raise ValueError("Le libellé d’un sous-domaine est trop long.")
            if y + height + (22 if d != active else 0) > _BOTTOM:
                y, active = new_page(), None
            if d != active:
                active = d
                self.box(_X, y, _SPAN, 22, "#E4F0EC")
                self.text(_X + 7, y + 15, f"D{d}    /    " + self.r["domains"][d-1]["name"], 9, _BOLD, _DARK)
                y += 22
            score = item["score"]
            missed = not self.group and score["pct"] is not None and score["pct"] < 100
            if missed:
                self.box(_X, y, _SPAN, height, _PEACH)
            for idx, label in enumerate(names):
                self.text(_X + 7, y + 12 + idx * 11, label, 8.9, _REG, _INK)
            self.text(253, y + 12, _points(score), 8.5, _REG, _INK)
            self.text(327, y + 12, _pct(score), 8.7, _BOLD, _RUST if missed else _GREEN)
            if numbers:
                for idx, n in enumerate(numbers):
                    x, cy = 404 + (idx % 8) * 18, y + 12 + idx // 8 * 11
                    wrong = not self.group and self.r["questions"][n-1]["points"] < 1
                    self.text(x, cy, f"{n:02d}", 8.5, _BOLD if not self.group else _REG, _RUST if wrong else _GREEN)
                    if not self.group:
                        self.link(_question_key(n), x - 1, cy - 9, 15, 11)
            else:
                self.text(404, y + 12, str(score["n"]) if not self.grid else "—", 8.6, _REG, _SOFT)
            y += height
            self.rule(_X, y, _END)

    def index(self):
        if not self.grid:
            return
        heading = "Les 80 questions du QCM" if self.group else "Vos réponses et le corrigé"
        self.page("RÉVISION" if self.group else "VOS RÉPONSES", heading, "grid")
        label = ("Chaque taux représente la part des points obtenus par le groupe pour une question."
                 if self.group else "Sélectionnez une ligne pour retrouver l’énoncé, les propositions et l’explication.")
        self.text(_X, 121, label, 9.8, _REG, _SOFT)
        width = (_SPAN - 3 * 9) / 4
        for col in range(4):
            x = _X + col * (width + 9)
            self.box(x, 144, width, 25, _NAVY, 2)
            labels = ((7, "N°"), (41, "Réussite")) if self.group else ((7, "N°"), (34, "Vous"), (75, "Corrigé"))
            for offset, label in labels:
                self.text(x + offset, 160, label, 8.5, _BOLD, _WHITE)
        for i, question in enumerate(self.r["questions"]):
            n = question["number"]
            col, row = divmod(i, 20)
            x, y = _X + col * (width + 9), 169 + row * 24
            if self.group:
                score = question["score"]
                self.box(x, y, width, 23, _FAINT if not row % 2 else _WHITE)
                self.text(x + 7, y + 15, f"{n:02d}", 9.6, _REG, _NAVY)
                self._bar(x + 28, y + 10, 31, score, _GREEN)
                self.text(x + width - 6, y + 15, _pct(score), 9, _BOLD, _DARK, "right")
            else:
                wrong = question["points"] < 1
                self.box(x, y, width, 23, _PEACH if wrong else (_FAINT if not row % 2 else _WHITE))
                self.text(x + 7, y + 15, f"{n:02d}", 9.6, _REG, _NAVY)
                self.text(x + 46, y + 15, _answer(question), 10, _BOLD, _RUST if wrong else _INK, "center")
                self.text(x + 94, y + 15, question["correct"], 10, _BOLD, _GREEN, "center")
                self.link(_question_key(n), x, y, width, 23)
        self.box(_X, 678, _SPAN, 84, _MINT, 6)
        if self.group:
            scores = [q for q in self.r["questions"] if q["score"]["pct"] is not None]
            lowest = min((q["score"]["pct"] for q in scores), default=None)
            review = [q["number"] for q in scores if q["score"]["pct"] == lowest and lowest < 100]
            self.text(_X + 13, 701, "Questions à reprendre en groupe", 11.2, _BOLD, _DARK)
            if review and len(review) < len(scores):
                tip = "Taux le plus bas : " + _num(lowest) + " %. Questions concernées : "
                tip += ", ".join(str(n) for n in review[:15]) + (", entre autres." if len(review) > 15 else ".")
            else:
                tip = "Aucun écart entre les questions évaluées. Pour préparer la suite, privilégier les cas qui ont suscité le plus de discussions."
        else:
            self.text(_X + 13, 701, "Lecture de la grille", 11.2, _BOLD, _DARK)
            tip = ("NSP : « Je ne sais pas encore ». Un tiret indique une absence de réponse. "
                   "Les lignes sur fond rouge signalent les questions dont tous les points n’ont pas été obtenus.")
        self.para(_X + 13, 723, _SPAN - 26, tip, 9.6, _REG, _INK)


    def _lines(self, question):
        """Line-level layout lets unusually long cases continue on another page."""
        rows = []

        def block(value, width, font, size, fg, *, line, bg=None, bullet="", pad=4, inset=0):
            lines = _wrap(value, width, font, size)
            for i, text in enumerate(lines):
                top = pad if i == 0 else 0
                height = line + top + (pad if i == len(lines) - 1 else 0)
                rows.append((height, top + size, text, inset, font, size, fg, bg, bullet if i == 0 else ""))

        meta = "    /    ".join(filter(None, (question["domain"], question["subdomain"])))
        block(meta, _SPAN, _BOLD, 9.2, _GREEN, line=12, pad=3)
        if question.get("context"):
            block(question["context"], _SPAN, _REG, 10.1, _SOFT, line=13.7)
        block(question["question"], _SPAN, _BOLD, 11, _NAVY, line=14.6, pad=6)
        for key, option in zip("ABCD", question["options"]):
            correct = key == question["correct"]
            missed = key == question["answer"] and not correct
            bg = _MINT if correct else _PEACH if missed else None
            fg = _DARK if correct else _RUST if missed else _INK
            block(option, _SPAN - 44, _REG, 10.1, fg, line=13.6, bg=bg, bullet=key, inset=32, pad=5)
        answers = "Votre réponse : " + question["answer"] + "      /      Bonne réponse : " + question["correct"]
        block(answers, _SPAN, _BOLD, 10, _GREEN if question["points"] == 1 else _RUST, line=14, pad=7)
        block("Explication", _SPAN - 26, _BOLD, 10.2, _DARK, line=11, bg=_FAINT, inset=13, pad=6)
        block(question["explanation"] or "Explication non renseignée dans la copie.", _SPAN - 26,
              _REG, 10.1, _INK, line=13.8, bg=_FAINT, inset=13, pad=4)
        reference = question["reference"] or "Non renseignée dans la copie."
        block("Référence : " + reference, _SPAN, _REG, 9.3, _SOFT, line=12.7, pad=7)
        return rows

    def _question_header(self, question, y, follow):
        n = question["number"]
        if not follow:
            self.c.bookmarkPage(self.destination(_question_key(n)), fit="XYZ", left=0, top=_H - y + 6, zoom=0)
        self.text(_X, y + 21, f"{n:02d}", 21, _SERIF, _NAVY)
        if follow:
            self.text(_X + 43, y + 20, "Suite", 10.8, _BOLD, _SOFT)
        full = question["points"] == 1
        status = ("Réussi" if full else "À revoir") + "    " + _num(question["points"]) + " / 1"
        self.box(_END - 114, y + 2, 114, 22, _MINT if full else _PEACH, 5)
        self.text(_END - 57, y + 16.5, status, 9.3, _BOLD, _GREEN if full else _RUST, "center")
        return y + 28

    def corrections(self):
        if self.group:
            return

        def next_page():
            self.page("CORRIGÉ INDIVIDUEL", corrections=True)
            return 70

        y = _BOTTOM
        available = _BOTTOM - 70 - 28
        for question in self.r["questions"]:
            rows = self._lines(question)
            body = sum(line[0] for line in rows)
            # Tighten spacing slightly rather than moving a few lines onto a new sheet.
            if available < body < available * 1.07:
                ratio = (available - 1) / body
                rows = [(h * ratio, baseline * ratio, text, inset, font, size * ratio, fg, bg, key)
                        for h, baseline, text, inset, font, size, fg, bg, key in rows]
            height = 28 + sum(line[0] for line in rows)
            if y + height + 16 > _BOTTOM:
                y = next_page()
            else:
                y = max(y + 16, min(430, _BOTTOM - height))
                self.rule(_X, y - 8, _END)
            if question["number"] == 1:
                self.mark("answers", "Corrigé détaillé")
            y = self._question_header(question, y, False)
            for i, (h, baseline, value, inset, font, size, fg, bg, key) in enumerate(rows):
                # Keep the explanation with the reference when both fit on a page.
                required = h
                if bg == _FAINT and font == _BOLD:
                    tail = sum(row[0] for row in rows[i:])
                    required = tail if tail <= available else sum(row[0] for row in rows[i:i+3])
                elif len(rows) - i == 5:
                    required = sum(row[0] for row in rows[i:])
                if y + required > _BOTTOM + .01:
                    y = self._question_header(question, next_page(), True)
                if bg:
                    self.box(_X, y, _SPAN, h + .15, bg)
                if bg == _FAINT:
                    self.box(_X, y, 2.4, h + .15, _GOLD)
                if key:
                    self.text(_X + 10, y + baseline, key, size, _BOLD, fg)
                self.text(_X + inset, y + baseline, value, size, font, fg)
                y += h


def render_pdf(report):
    """Render the already scoped model. Documents never share a stream or cache."""
    if report["kind"] not in ("individual", "group"):
        raise ValueError("Type de bilan inconnu.")
    collective = report["kind"] == "group"
    questions = report["questions"]
    if not collective or questions:
        if [q["number"] for q in questions] != list(range(1, 81)):
            raise ValueError("Les 80 questions du QCM sont requises dans l’ordre.")
    if collective:
        from utils.booklet_model import MIN_GROUP

        scores = [*report["stages"], *(s for d in report["domains"] for s in d["stages"]),
                  *(t["score"] for t in report["topics"]), *(q["score"] for q in questions)]
        if (report["count"] < MIN_GROUP or any(s["pct"] is not None and s["n"] < MIN_GROUP for s in scores)
                or any(d["delta"] is not None and d["paired"] < MIN_GROUP for d in [report, *report["domains"]])):
            raise ValueError("Effectif insuffisant pour un résultat collectif.")
    with _PDF_LOCK, BytesIO() as stream:
        _fonts()
        doc = _Document(stream, report)
        doc.cover()
        doc.progression()
        doc.trends()
        doc.topics()
        doc.index()
        doc.corrections()
        doc.c.save()
        return stream.getvalue()


# Path view: the same brand, fonts, in-memory canvas and corrections as the
# one-exam document. Each QCM has its own bookmark namespace.
_STEPS = ("Initial", "Ateliers", "QCM blanc", "Écrit blanc")
_PALETTE = ("#4B6071", "#30669B", _GREEN, "#8D5610")
_SECTIONS = {"parcours": "Évaluations du parcours", "domaines": "Résultats par domaine",
             "themes": "Résultats par sous-domaine", "conseils": "Conseils pour la suite"}


def _day(value):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if not value:
        return "—"
    return datetime.fromisoformat(value).astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m/%y")


class _PathDocument(_Document):
    appendix = 0
    supplement = False

    def destination(self, key):
        return f"annexe-{self.appendix}-{key}" if self.appendix and key != "cover" else key

    def mark(self, key, label):
        if self.appendix and not self.supplement:
            label = f"{self.appendix:02d} · {self.r['title']} · {label}"
        super().mark(key, label)

    def page(self, tag, title=None, key=None, *, corrections=False):
        if self.supplement:
            tag = f"ANNEXE {self.appendix:02d}   /   " + tag
        elif self.appendix:
            tag = f"ANNEXE {self.appendix:02d}   /   " + self.r["title"].replace("Examen blanc ", "")
        super().page(tag, title, key, corrections=corrections)

    def fit(self, x, y, width, value, size=9, font=_REG, color=_INK, align="left"):
        while size > 7 and pdfmetrics.stringWidth(value, font, size) > width:
            size -= .25
        if pdfmetrics.stringWidth(value, font, size) > width:
            raise ValueError("Un libellé de la sélection est trop long pour le livret.")
        self.text(x, y, value, size, font, color, align)

    def cover(self):
        sections = self.r["sections"]
        self.c.setSubject("Formation CDPO | Parcours et résultats")
        self.mark("cover", "Synthèse" if "synthese" in sections else "Sommaire")
        self.logo(34, True)
        self.text(_END, 57, "FORMATION    /    CDPO", 9.8, _BOLD, _GREEN, "right")
        self.rule(_X, 95, _END)
        self.text(_X, 135, "BILAN COLLECTIF" if self.group else "LIVRET INDIVIDUEL", 10.1, _BOLD, _GREEN)
        for y, line in ((192, "Parcours"), (234, "et résultats")):
            self.text(_X, y, line, 36, _SERIF, _NAVY)
        self.rule(_X, 256, _X + 68, _GOLD, 3)
        label = f"{self.r['count']} stagiaires" if self.group else self.r["name"]
        size = 15
        while size > 9 and len(_wrap(label, 293, _BOLD, size)) > 3:
            size -= .5
        if self.para(_X, 285, 293, label, size, _BOLD, _GREEN, size * 1.27) > 350:
            raise ValueError("Le nom est trop long pour la couverture du livret.")
        self.text(_X, 354, self.r["period"], 10.5, _REG, _SOFT)
        self._cover_art()
        y = 400
        if "synthese" in sections:
            self.box(_X, 372, _SPAN, 94, _NAVY, 8)
            col = _SPAN / len(self.active)
            for position, i in enumerate(self.active):
                score = self.r["stages"][i]
                x = _X + col * position
                if position:
                    self.box(x, 386, .6, 66, "#446172")
                label = self.r["units"][0]["title"] if len(self.active) == 1 and len(self.r["units"]) == 1 else _STEPS[i]
                self.text(x+12, 396, label, 9.6, _BOLD, "#BDEBDA")
                self.fit(x+12, 426, col-22, _pct(score), 17.5, _SERIF, _WHITE)
                note = _points(score) + " pts"
                if self.group:
                    note += f" · n = {score['n']}"
                self.fit(x+12, 449, col-22, note, 8.7, _REG, _WHITE)
                if col > 240:
                    self._bar(x+col*.54, 422, col*.39, score, _GOLD)
            y = 490
            if self.r["delta"] is not None:
                paired = f" · {self.r['paired']} stagiaires aux deux étapes" if self.group else ""
                self.text(_X, y, "Écart initial / QCM : " + _delta(self.r["delta"]) + paired,
                          10.5, _BOLD, _DARK)
                y += 21
            if len(self.active) == 1:
                rules = ("Chaque taux rapporte les points obtenus aux points possibles. "
                         "Seules les évaluations terminées et publiées de la sélection sont retenues.")
            else:
                rules = ("Par personne : premier positionnement, dernière note de chaque atelier, "
                         "dernier QCM et dernier écrit publié dans la sélection. Une absence ne compte pas pour zéro.")
            if self.group:
                rules += " Moins de trois stagiaires : résultat masqué."
            y = self.para(_X, y, _SPAN, rules, 9.6, _REG, _SOFT, 13.5) + 27
        items = [(k, _SECTIONS[k]) for k in sections if k in _SECTIONS]
        n = len(self.appendices)
        if n:
            key = "appendices" if n > 1 else self.appendices[0][0]
            label = "Réussite par question" if self.group else "Réponses et corrections"
            items.append((key, label + (" · 1 annexe" if n == 1 else f" · {n} annexes")))
        if items:
            self.text(_X, y, "Sommaire", 17, _SERIF, _NAVY)
            for key, title in items:
                y += 32
                self.text(_X+1, y, title, 10.4, _BOLD, _INK)
                self.text(_END-6, y, "→", 13, _BOLD, _GREEN, "right")
                self.rule(_X, y+10, _END)
                self.link(key, _X, y-18, _SPAN, 29)
        self.text(_X, 778, "Le savoir en partage", 13, _SERIF, _DARK)
        self.text(_END, 778, "QA Services  •  Bilan de formation", 8.6, _REG, _SOFT, "right")
        self.text(_X, 805, "Ces résultats pédagogiques ne constituent pas une certification.", 8.6, _REG, _SOFT)

    def trajectory(self):
        def new(first=False):
            self.page("PARCOURS", _SECTIONS["parcours"], "parcours" if first else None)
            legend = ("Chaque ligne porte sur au moins trois stagiaires ayant réalisé la même activité."
                      if self.group else "Une ligne par activité. La date de l’écrit correspond à la publication de la note.")
            self.text(_X, 120, legend, 9.5, _REG, _SOFT)
            self.box(_X, 140, _SPAN, 25, _NAVY, 3)
            for x, label in ((49, "Effectif" if self.group else "Date"), (105, "Évaluation"),
                             (330, "Points"), (425, "Réussite")):
                self.text(x, 156, label, 8.8, _BOLD, _WHITE)
            return 165

        y = new(True)
        for i, row in enumerate(self.r["units"]):
            title = _wrap(row["title"], 213, _BOLD, 9.2)
            height = 30 + 12 * len(title)
            if y + height > _BOTTOM:
                y = new()
            middle = y + height / 2
            score, color = row["score"], _PALETTE[row["stage"]]
            if not i % 2:
                self.box(_X, y, _SPAN, height, _FAINT)
            self.box(_X, y+7, 3, height-14, color, 1)
            self.text(50, middle+3, f"n = {score['n']}" if self.group else _day(row["date"]), 8.5, _REG, _SOFT)
            for j, line in enumerate(title):
                self.text(105, middle+3+12*(j-(len(title)-1)/2), line, 9.2, _BOLD, _NAVY)
            self.fit(330, middle+3, 83, _points(score), 9, _REG)
            self._bar(425, middle-3, 63, score, color)
            self.fit(_END-7, middle+3, 52, _pct(score), 9.2, _BOLD, color, "right")
            y += height
            self.rule(_X, y, _END)
        if not self.r["units"]:
            self.para(_X, y+24, _SPAN, "Aucune activité ne réunit suffisamment de résultats pour ce tableau.")
            return
        if y+108 <= _BOTTOM:
            self.box(_X, y+19, _SPAN, 85, _MINT, 6)
            self.text(_X+14, y+41, "Comparer les étapes", 10.8, _BOLD, _DARK)
            tip = ("Chaque taux rapporte les points obtenus aux points possibles. Les épreuves peuvent différer "
                   "par leur difficulté et leur barème. Un écart de score ne mesure donc pas à lui seul un gain de compétence.")
            self.para(_X+14, y+60, _SPAN-28, tip, 9.7, _REG, _INK, 14)

    def _matrix_header(self, y):
        self.box(_X, y, _SPAN, 24, _NAVY, 3)
        self.text(_X+8, y+16, "Compétence", 8.7, _BOLD, _WHITE)
        for i, cx in self.centres.items():
            self.text(cx, y+16, _STEPS[i], 8.7, _BOLD, _WHITE, "center")
        return y + 24

    def _matrix_row(self, y, row, labels, height, shaded):
        if shaded:
            self.box(_X, y, _SPAN, height, _FAINT)
        mid = y + height / 2
        for j, label in enumerate(labels):
            self.text(_X+8, mid+3+11*(j-(len(labels)-1)/2), label, 9.1, _REG, _INK)
        for i, cx in self.centres.items():
            score = row["stages"][i]
            if score["pct"] is None:
                self.text(cx, mid+2, "—", 9.5, _REG, _SOFT, "center")
                continue
            self.text(cx, mid-8, _pct(score), 9.1, _BOLD, _PALETTE[i], "center")
            self._bar(cx-self.bar_width/2, mid-3, self.bar_width, score, _PALETTE[i])
            pts = _points(score)
            if self.group:
                pts += f" · {score['n']} pers."
            elif score.get("questions"):
                pts += f" · {score['questions']} q."
            if pdfmetrics.stringWidth(pts, _REG, 7.3) > 73:
                pts = f"n = {score['n']}" if self.group else _points(score)
            self.fit(cx, mid+14, 73, pts, 7.9, _REG, _SOFT, "center")
        self.rule(_X, y+height, _END)
        return y+height

    def breakdown(self):
        def start(key, first=True):
            self.page("COMPÉTENCES", _SECTIONS[key], key if first else None)
            note = ("Un tiret indique une évaluation absente ou un effectif inférieur à trois personnes."
                    if self.group else "Les barres indiquent la part des points obtenus. Un tiret signifie « non évalué ».")
            self.text(_X, 119, note, 9.2, _REG, _SOFT)
            return self._matrix_header(135)
        y = None
        if "domaines" in self.r["sections"]:
            y = start("domaines")
            for i, domain in enumerate(self.r["domains"]):
                labels = _wrap(f"D{i+1} · {domain['name']}", 176, _REG, 9.1)
                y = self._matrix_row(y, domain, labels, 51, not i % 2)
        if "themes" not in self.r["sections"]:
            return
        if y is None:
            y = start("themes")
        else:
            self.c.bookmarkPage("themes", fit="XYZ", left=0, top=_H-y, zoom=0)
            self.c.addOutlineEntry(_SECTIONS["themes"], "themes", level=0)
            self.text(_X, y+35, _SECTIONS["themes"], 16, _SERIF, _NAVY)
            y = self._matrix_header(y+49)
        active = None
        if not self.r["topics"]:
            self.para(_X, y+24, _SPAN, "La ventilation par thème n’est pas disponible pour cette sélection.")
        for i, item in enumerate(self.r["topics"]):
            d = item["domain"]
            names = _wrap(item["name"], 176, _REG, 9.1)
            height = max(43, 14+11*len(names))
            if height > _BOTTOM-185:
                raise ValueError("Un libellé de sous-domaine est trop long pour le livret.")
            if y + height + (22 if d != active else 0) > _BOTTOM:
                y, active = start("themes", False), None
            if d != active:
                active = d
                self.box(_X, y, _SPAN, 22, _MINT)
                self.text(_X+8, y+15, f"D{d}    /    " + self.r["domains"][d-1]["name"], 9, _BOLD, _DARK)
                y += 22
            y = self._matrix_row(y, item, names, height, not i % 2)

    def advice(self):
        self.page("SUITE DU PARCOURS", _SECTIONS["conseils"], "conseils")
        rows = [r for r in self.r["topics"] if r["name"] != "Non renseigné"]
        if not rows:
            rows = [dict(d, domain=i+1) for i, d in enumerate(self.r["domains"])]
        # Never rank a result from one assessment against a different stage.
        for stage in (2, 3, 1, 0):
            items = [r for r in rows if r["stages"][stage]["n"]]
            if items:
                break
        if not items:
            self.para(_X, 136, _SPAN, "La ventilation disponible ne permet pas de cibler une compétence. "
                      "Reprendre deux situations du parcours et comparer la démarche suivie avec la correction.")
            return
        # A single isolated right/wrong answer is a weak basis for a learning plan.
        eligible = [r for r in items if r["stages"][stage]["total"] >= 2*r["stages"][stage]["n"]]
        if len(eligible) >= 2:
            items = eligible
        self.text(_X, 125, "Étape analysée : " + _STEPS[stage], 11, _BOLD, _GREEN)
        self.para(_X, 148, _SPAN, "Les repères portent sur une même étape de la sélection. "
                  "Ils servent à choisir le prochain exercice, pas à conclure à une maîtrise définitive.",
                  10, _REG, _SOFT, 15)
        rank = lambda row: row["stages"][stage]["pct"]
        lowest, highest = min(items, key=rank), max(items, key=rank)
        if rank(lowest) == rank(highest):
            picks = [("Résultat à confirmer", lowest, _GREEN, _MINT)]
        else:
            picks = [("Meilleur taux observé", highest, _GREEN, _MINT),
                     ("Priorité de révision", lowest, _RUST, _PEACH)]
        y = 196
        for label, item, color, background in picks:
            score = item["stages"][stage]
            self.box(_X, y, _SPAN, 95, background, 6)
            self.text(_X+15, y+21, label + f"   /   Domaine {item['domain']}", 9.5, _BOLD, color)
            lines = _wrap(item["name"], 356, _BOLD, 11)
            if len(lines) > 3:
                lines = _wrap(self.r["domains"][item["domain"]-1]["name"], 356, _BOLD, 11)
            for i, line in enumerate(lines):
                self.text(_X+15, y+44+i*14, line, 11, _BOLD, _NAVY)
            self.text(_END-15, y+36, _pct(score), 14, _BOLD, color, "right")
            self.fit(_END-15, y+55, 102, _points(score), 9.8, _REG, _SOFT, "right")
            if self.group:
                self.text(_END-15, y+72, f"n = {score['n']}", 9.1, _REG, _SOFT, "right")
            y += 109
        self.text(_X, y+25, "Exercice proposé", 16, _SERIF, _NAVY)
        cases = (
            "Décrire une nouvelle collecte de données. Pour chaque donnée, préciser son utilité "
            "et la décision à prendre si cette utilité ne peut pas être justifiée.",
            "Reprendre un cas avec plusieurs intervenants. Distinguer celui qui décide, celui qui exécute "
            "et celui qui conseille. Indiquer quelle pièce permet de vérifier chaque rôle.",
            "Choisir un incident plausible. Décrire le risque pour les personnes, une mesure de protection "
            "et le test qui permettrait de vérifier son efficacité.",
        )
        self.para(_X, y+53, _SPAN, cases[lowest["domain"]-1], 10.6, _REG, _INK, 16)
        self.text(_X, y+142, "Comment vérifier les acquis ?", 16, _SERIF, _NAVY)
        tip = ("Faire préparer deux réponses en sous-groupes, confronter les décisions et identifier les "
               "éléments de preuve manquants. Vérifier ensuite individuellement le raisonnement sur un cas inédit."
               if self.group else "Répondez sans consulter la correction. Relevez les points que vous pouvez justifier "
               "par un fait du cas, vérifiez-les avec le corrigé, puis appliquez le même raisonnement à un cas inédit.")
        self.para(_X, y+170, _SPAN, tip, 10.6, _REG, _INK, 16)
        self.rule(_X, 711, _END)
        self.para(_X, 733, _SPAN, "Un résultat fondé sur peu de questions reste indicatif. "
                  "Le niveau de difficulté et les thèmes abordés peuvent varier entre les épreuves.",
                  9.6, _REG, _SOFT, 14)

    def appendix_list(self):
        y = _BOTTOM
        for i, (key, item) in enumerate(self.appendices, 1):
            names = _wrap(item["title"], _SPAN-145, _BOLD, 10.4)
            height = 28+14*len(names)
            if height > _BOTTOM-150:
                raise ValueError("Le titre d’une annexe est trop long.")
            if y+height > _BOTTOM:
                self.page("ANNEXES", "Détail des évaluations", "appendices" if i == 1 else None)
                self.text(_X, 122, "Sélectionnez une épreuve pour ouvrir le détail des résultats.", 10, _REG, _SOFT)
                y = 150
            self.text(_X+3, y+20, f"{i:02d}", 10, _BOLD, _GREEN)
            for j, line in enumerate(names):
                self.text(_X+34, y+20+14*j, line, 10.4, _BOLD, _NAVY)
            self.text(_END-25, y+20, f"{len(item['questions'])} questions", 9.5, _REG, _SOFT, "right")
            self.text(_END-3, y+20, "→", 13, _BOLD, _GREEN, "right")
            self.rule(_X, y+height-5, _END)
            self.link(key, _X, y, _SPAN, height-5)
            y += height

    def supplement_pages(self, item):
        """Paginate the visible answer, correction and rubric without truncating."""
        self.page("RÉPONSES")
        self.mark("detail", f"{self.appendix:02d} · " + _clean(item["title"]))
        title_lines = _wrap(item["title"], _SPAN, _SERIF, 17)
        if len(title_lines) > 10:
            raise ValueError("Le titre de l’épreuve est trop long pour le livret.")
        y = self.para(_X, 89, _SPAN, item["title"], 17, _SERIF, _NAVY, 22) + 2
        for index, question in enumerate(item["questions"], 1):
            header = _wrap(question["title"], _SPAN-22, _BOLD, 10.5)
            if len(header) > 16:
                raise ValueError("Le titre d’une question est trop long pour le livret.")
            blocks = []
            for label, value in question["lines"]:
                labels = _wrap(label, _SPAN-20, _BOLD, 9.2)
                lines = _wrap(value, _SPAN-20, _REG, 10.1) or ["—"]
                if len(labels) > 18:
                    raise ValueError("Un libellé de corrigé est trop long pour le livret.")
                color = _GREEN if label.startswith("Réponse remise") else _SOFT
                blocks.append((labels, lines, color))
            heading = 11 + 14 * len(header)
            height = heading + sum(12*len(k)+14*len(v)+12 for k,v,_ in blocks)
            # Keep short questions together; otherwise start with the question
            # and at least two lines of its first field on the same sheet.
            required = height if height <= 660 else heading + 12*len(blocks[0][0]) + 43
            if y+required > _BOTTOM:
                self.page("RÉPONSES")
                y = 70
            self.box(_X, y, _SPAN, heading, _NAVY, 4)
            for i, line in enumerate(header):
                self.text(_X+10, y+16+14*i, line, 10.5, _BOLD, _WHITE)
            y += heading
            for labels, lines, color in blocks:
                pos = 0
                while pos < len(lines):
                    if y + 12*len(labels) + min(2, len(lines)-pos)*14 + 12 > _BOTTOM:
                        self.page(f"QUESTION {index:02d} · SUITE")
                        y = 70
                    for line in labels:
                        self.text(_X+10, y+16, line, 9.2, _BOLD, color)
                        y += 12
                    y += 9
                    through = min(len(lines), pos + int((_BOTTOM-y-3)//14))
                    if color == _GREEN:
                        self.box(_X, y-2, _SPAN, (through-pos)*14+4, _MINT, 3)
                    for line in lines[pos:through]:
                        self.text(_X+10, y+10.5, line, 10.1, _REG, _INK)
                        y += 14
                    pos = through
                    y += 3
            y += 14

    def publish(self):
        self.active = [i for i, s in enumerate(self.r["stages"]) if s["n"]]
        self.centres = {i: 231+316*(pos+.5)/len(self.active) for pos, i in enumerate(self.active)}
        self.bar_width = 232/len(self.active)
        annexes, supplements = self.r["annexes"], self.r["supplements"]
        self.appendices = [(f"annexe-{i}-grid", a) for i, a in enumerate(annexes, 1)]
        self.appendices += [(f"annexe-{i}-detail", a) for i, a in enumerate(supplements, len(annexes)+1)]
        self.cover()
        if "parcours" in self.r["sections"]:
            self.trajectory()
        self.breakdown()
        if "conseils" in self.r["sections"]:
            self.advice()
        if len(self.appendices) > 1:
            self.appendix_list()
        for i, annex in enumerate(annexes, 1):
            self.r, self.appendix, self.grid = annex, i, True
            self.index()
            self.corrections()
        self.supplement = True
        for i, item in enumerate(supplements, len(annexes)+1):
            self.appendix = i
            self.supplement_pages(item)
        self.c.save()


def render_path_pdf(report):
    """Build the selected path and optional QCM annexes in one private PDF."""
    from utils.booklet_model import MIN_GROUP

    if report["kind"] not in {"individual", "group"}:
        raise ValueError("Type de bilan inconnu.")
    if report["kind"] == "group":
        if report["supplements"]:
            raise ValueError("Un bilan collectif ne peut pas contenir de réponses individuelles.")
        scores = [*report["stages"], *(u["score"] for u in report["units"]),
                  *(s for row in report["domains"] + report["topics"] for s in row["stages"]),
                  *(q["score"] for a in report["annexes"] for q in a["questions"])]
        if (report["count"] < MIN_GROUP or any(s["pct"] is not None and s["n"] < MIN_GROUP for s in scores)
                or report["delta"] is not None and report["paired"] < MIN_GROUP):
            raise ValueError("Effectif insuffisant pour un résultat collectif.")
    with _PDF_LOCK, BytesIO() as stream:
        _fonts()
        _PathDocument(stream, report).publish()
        return stream.getvalue()
