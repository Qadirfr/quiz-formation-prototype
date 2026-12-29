"""One private in-memory document per selection. No access to enrolment details."""
from __future__ import annotations

from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from utils import booklet_pdf as style, orientation_pdf as layout


_COURSES = {"CDPO": "CDPO", "ISO27001_LA": "ISO 27001 Lead Auditor"}
_X, _END = style._X, style._END
_TYPES = {"individuel": "Orientation individuelle", "collectif": "Bilan collectif"}


class _Page(style._Document):
    def __init__(self, stream, scope, title, private, simulation):
        self.c = Canvas(stream, pagesize=A4, pageCompression=1, invariant=1)
        self.course = _COURSES[scope]
        self.title = title
        self.private = private
        self.simulation = simulation
        self.c.setTitle(self.course + " | " + title)
        self.c.setAuthor("QA Services")
        self.c.setCreator("QA Services")
        self.c.setSubject("Simulation · Données fictives" if simulation else self.course)

    def start(self, number, pages):
        self.logo(24)
        if self.simulation:
            self.box(_END - 174, 24, 174, 24, "#FCF2D9", 5)
            self.text(_END - 87, 39.5, "Simulation · Données fictives",
                      9.1, style._BOLD, "#78551C", "center")
        self.rule(_X, 63, _END)
        self.rule(_X, 63, _X+52, style._GOLD, 2.5)
        self.text(_X, 86, self.course.upper(), 10, style._BOLD, style._GREEN)
        if number == 1:
            self.text(_X, 115, self.title, 24, style._SERIF, style._NAVY)
        self.rule(_X, 792, _END)
        label = self.course + "   /   " + self.title + ("   ·   Confidentiel" if self.private else "")
        self.text(_X, 810, label, 8.6, style._REG, style._SOFT)
        self.text(_END, 810, f"{number} / {pages}", 9, style._BOLD, style._NAVY, "right")

    def book(self, report):
        if self.course == _COURSES["ISO27001_LA"]:
            return self.book_iso(report)
        self.start(1, 1)
        self.text(_X, 137, report["subtitle"], 10, style._REG, style._SOFT)
        stages, domains = report["stages"], report["domains"]
        self.box(_X, 157, style._SPAN, 63, style._DARK, 8)
        width = style._SPAN / 3
        for i, (caption, label) in enumerate((
                ("Positionnement", stages[0]["rate"]), (stages[-1]["name"], stages[-1]["rate"]),
                ("Écart à effectif constant" if not self.private else "Écart de score", report["gap"]))):
            x = _X + i * width
            if i:
                self.box(x, 167, .6, 42, "#478571")
            self.text(x+13, 177, caption, 8.7, style._BOLD, "#CFE9DB")
            size = 17.5
            while size > 10 and style.pdfmetrics.stringWidth(label, style._BOLD, size) > width-25:
                size -= .5
            self.text(x+13, 204, label, size, style._BOLD, style._WHITE)
        self.text(_X, 242, "Résultats par étape", 14.5, style._BOLD, style._DARK)
        self.table(254, "Activité", stages)
        self.text(_X, 467, "Domaines de l’examen blanc", 14.5, style._BOLD, style._DARK)
        self.table(479, "Domaine", domains)
        self.box(_X, 709, style._SPAN, 66, style._FAINT, 6)
        self.para(_X+11, 727, style._SPAN-22, report["note"], 8.9, style._REG, style._SOFT, 12.5)
        self.c.showPage()

    def book_iso(self, report):
        self.start(1, 2)
        self.text(_X, 137, report["subtitle"], 10, style._REG, style._SOFT)
        self.text(_X, 168, "Résultats par étape", 14.5, style._BOLD, style._DARK)
        self.table(184, "Activité", report["stages"])
        self.text(_X, 468, "Écarts à effectif constant", 14.5, style._BOLD, style._DARK)
        for j, (label, key) in enumerate((("Positionnement → A", "gap"), ("Positionnement → B", "gap_b"),
                                         ("Examen A → B", "gap_ab"))):
            y = 486 + j * 44
            self.box(_X, y, style._SPAN, 36, style._MINT, 5)
            self.text(_X+12, y+23, label, 11, style._BOLD, style._GREEN)
            self.text(_END-12, y+23, report[key], 12, style._BOLD, style._DARK, "right")
        self.box(_X, 642, style._SPAN, 100, style._FAINT, 6)
        self.para(_X+11, 660, style._SPAN-22, report["note"], 9.5, style._REG, style._SOFT, 13)
        self.c.showPage()
        self.start(2, 2)
        self.text(_X, 125, "Ventilation par domaine", 20, style._SERIF, style._NAVY)
        for title, top, rows in (("Examen blanc A", 160, report["domains"]),
                                 ("Examen blanc B", 435, report["domains_b"])):
            self.text(_X, top, title, 14.5, style._BOLD, style._DARK)
            self.table(top+13, "Domaine", rows)
        self.para(_X, 718, style._SPAN, "Consulte les corrections et les sous-domaines dans les résultats. "
                  "Le bilan décrit des résultats d’évaluation, sans garantie de certification.",
                  9.5, style._REG, style._SOFT, 13)
        self.c.showPage()

    def table(self, y, label, rows):
        self.box(_X, y, style._SPAN, 21, style._MINT, 4)
        for pos, heading in ((_X+8, label), (354, "Remises"), (451, "Points"), (_END-8, "Réussite")):
            if pos == 354 and self.private:
                continue
            self.text(pos, y+14, heading, 8.8, style._BOLD, style._GREEN,
                      "left" if pos < 300 else "right")
        y += 21
        for row in rows:
            # Programme labels are owned by the application, never free-form student text.
            for size in (9.0, 8.0, 7.5):
                lines = style._wrap(row["name"], 244, style._REG, size)
                if len(lines) <= 2:
                    break
            if len(lines) > 2:
                raise ValueError("Libellé de domaine trop long pour le livret.")
            for j, line in enumerate(lines):
                self.text(_X+8, y+(17 if len(lines) <= 1 else 11)+j*10, line, size)
            if not self.private:
                self.text(354, y+17, row["count"], 9, style._REG, style._SOFT, "right")
            self.text(451, y+17, row["points"], 9, style._REG, style._INK, "right")
            self.text(_END-8, y+17, row["rate"], 9.4, style._BOLD, style._GREEN, "right")
            y += 28
            self.rule(_X, y, _END)

    def message(self, body):
        # The two layout engines share text measurement, wrapping and pagination.
        pages = layout._pages(layout._layout(body, 11.4))
        for i, rows in enumerate(pages, 1):
            self.start(i, len(pages))
            # The legacy pagination reserves a smaller margin after page 1.
            top = 130 if i == 1 else 96
            for j, row in enumerate(rows):
                if j:
                    top += row.gap
                if row.role == "days":
                    for j, field in enumerate(layout._day_strip(row.text, row.size)):
                        x, w = layout._LEFT + j*(layout._WIDTH+4)/4, (layout._WIDTH-12)/4
                        self.box(x, top, w, row.height, style._MINT, 4)
                        self.text(x+w/2, top+row.height/2+row.size*.35, field,
                                  row.size, row.font, style._DARK, "center")
                else:
                    if row.bullet:
                        self.text(_X+7, top+row.size, row.bullet, row.size, style._BOLD, style._GREEN)
                    self.text(_X+7+(17 if row.role == "list" else 0), top+row.size, row.text,
                              row.size, row.font, style._GREEN if row.role == "head" else style._INK)
                top += row.height
            self.c.showPage()


def book(scope, report, *, simulation=False):
    if (scope not in _COURSES or len(report["stages"]) != (8 if scope == "ISO27001_LA" else 6)
            or len(report["domains"]) != (7 if scope == "ISO27001_LA" else 3)
            or scope == "ISO27001_LA" and len(report.get("domains_b", [])) != 7):
        raise ValueError("Livret incomplet.")
    with style._PDF_LOCK, BytesIO() as data:
        style._fonts()
        title = "Livret collectif" if report["collective"] else "Livret individuel"
        pdf = _Page(data, scope, title, not report["collective"], simulation)
        pdf.book(report)
        pdf.c.save()
        return data.getvalue()


def message(kind, body, *, simulation=False):
    from utils import orientation_exchange
    text = style._clean(orientation_exchange.clean(body, public=True))
    # The course marker already appears in the document header and footer.
    text = text.removeprefix(_COURSES["ISO27001_LA"] + "\n\n")
    if kind not in _TYPES or not text:
        raise ValueError("Message incomplet.")
    with style._PDF_LOCK, BytesIO() as data:
        style._fonts()
        pdf = _Page(data, "ISO27001_LA", _TYPES[kind], kind == "individuel", simulation)
        pdf.message(text)
        pdf.c.save()
        return data.getvalue()
