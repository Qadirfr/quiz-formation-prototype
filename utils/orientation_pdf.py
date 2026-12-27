"""Render only the approved recipient text. No DB, HTML, external links or disk output."""
from dataclasses import dataclass
from io import BytesIO
import re

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from utils import booklet_pdf as style


_TITLES = {"collectif": "Bilan collectif", "individuel": "Orientation individuelle"}
_LEFT, _RIGHT = 47, A4[0] - 47
_WIDTH = _RIGHT - _LEFT
_FIRST, _NEXT, _BOTTOM = 130, 84, 776
_HEADING = re.compile(
    r"^(?:\d+[.)]\s|[A-Z]\.\s|votre |vos |notre |nos |le parcours|les acquis|"
    r"point[s]? |acquis|bilan|priorité|à retenir|conseil|plan |étape|prochain|"
    r"dans \d|à (?:revoir|consolider|travailler)|pour (?:aller|la suite)|"
    r"ce que|comment (?:vérifier|progresser)|résultat|progression|objectif|"
    r"recommandation|exercice|suivi|travail|action|à vous de jouer)", re.I)
_BULLET = re.compile(r"^([•▪‣–−*-])\s+(.+)$")


@dataclass(frozen=True)
class _Row:
    text: str
    font: str
    size: float
    height: float
    gap: float
    # Prefer page breaks between paragraphs, avoid stranding headings or a single line.
    break_cost: float = 0
    role: str = "text"
    bullet: str = ""


def _fit(text, width, font, size):
    # Keep French punctuation and units next to the preceding word.
    words = re.sub(r" (?=[%?!:;»]|min\b)", "\u00a0", " ".join(text.split())).split(" ")
    lines, line = [], ""
    for word in words:
        trial = line + " " + word if line else word
        if stringWidth(trial, font, size) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        if stringWidth(word, font, size) > width:
            pieces = style._wrap(word, width, font, size)
            lines.extend(pieces[:-1])
            word = pieces[-1]
        line = word
    return lines + [line]


def _day_strip(text, size):
    fields = re.split(r"\s+/\s+", text)
    if len(fields) != 4:
        return None
    if not all(re.match(rf"^J{i}\s*·", label) for i, label in enumerate(fields, 1)):
        return None
    if all(stringWidth(s, style._BOLD, size) <= _WIDTH / 4 - 9 for s in fields):
        return fields
    return None


def _layout(body, size):
    result = []
    was_blank = False
    for value in body.splitlines():
        text = value.strip()
        if not text:
            was_blank = True
            continue
        gap = size * (.64 if was_blank else .18)
        was_blank = False
        small = min(size - 1, 9.35 if "pers." in text else 10.1)
        if _day_strip(text, small):
            result.append(_Row(text, style._BOLD, small, size * 2.45, gap, .8, "days"))
            continue

        if result and result[-1].role == "days":
            gap = max(gap, size * .5)
        bullet = _BULLET.match(text)
        heading = (len(text) < 84 and not bullet and not text.endswith((".", "!", ",", ";"))
                   and text.casefold() not in ("votre formateur", "votre formatrice")
                   and (_HEADING.match(text) or text.endswith(":") or text.isupper()))
        if bullet:
            text = bullet[2]
        role = "head" if heading else "list" if bullet else "text"
        weight, font = (size + .45, style._BOLD) if heading else (size, style._REG)
        if heading:
            gap = max(gap, size * .82)
        pieces = _fit(text, _WIDTH - (17 if bullet else 0), font, weight)
        for i, line in enumerate(pieces):
            if heading:
                cost = 8
            elif i < len(pieces) - 1:
                cost = 2 if i in (0, len(pieces) - 2) else .3
            elif text.endswith(","):
                cost = 1.5
            else:
                cost = 0
            result.append(_Row(line, font, weight, weight * 1.4, gap if i == 0 else 0,
                               cost, role, bullet[1] if bullet and i == 0 else ""))
    return result


def _pages(rows):
    # The cost of the best suffix is known at each possible page boundary.
    n = len(rows)
    score, end = [0.] * (n + 1), [n] * n
    for start in range(n - 1, -1, -1):
        cap = _BOTTOM - (_FIRST if not start else _NEXT)
        used, score[start] = 0., float("inf")
        for i in range(start, n):
            row = rows[i]
            used += row.height + (row.gap if i > start else 0)
            if used > cap:
                break
            cost = 20 + (1 - used / cap)**2 + score[i + 1]
            if i + 1 < n:
                cost += row.break_cost
            if cost < score[start]:
                score[start] = cost
                end[start] = i + 1
    pages, i = [], 0
    while i < n:
        pages.append(rows[i:end[i]])
        i = end[i]
    return pages


class _Letter(style._Document):
    """Reuse the booklet's in-memory drawing primitives and visual identity."""

    def __init__(self, stream, kind, simulation):
        self.c = Canvas(stream, pagesize=A4, pageCompression=1, invariant=1)
        self.title, self.simulation = _TITLES[kind], simulation
        self.private = kind == "individuel"
        self.c.setTitle("CDPO | " + self.title)
        self.c.setAuthor("QA Services")
        self.c.setCreator("QA Services")
        self.c.setSubject("Simulation · Données fictives" if simulation else "Formation CDPO")

    def draw(self, rows, page, total):
        self.logo(24)
        if self.simulation:
            self.box(_RIGHT - 177, 24, 177, 24, "#FCF2D9", 5)
            self.text(_RIGHT - 88.5, 39.5, "Simulation · Données fictives",
                      9.2, style._BOLD, "#78551C", "center")
        else:
            self.text(_RIGHT, 41, "FORMATION    /    CDPO", 9.5, style._BOLD, style._GREEN, "right")
        self.rule(style._X, 63, _RIGHT)
        self.rule(style._X, 63, style._X + 52, style._GOLD, 2.5)
        if page == 1:
            self.text(_LEFT, 106, self.title, 24, style._SERIF, style._NAVY)
        self.rule(_LEFT, 791, _RIGHT)
        label = "CDPO   /   " + self.title + ("   ·   Confidentiel" if self.private else "")
        self.text(_LEFT, 810, label, 8.6, style._REG, style._SOFT)
        self.text(_RIGHT, 810, f"{page} / {total}", 9, style._BOLD, style._NAVY, "right")
        top = _FIRST if page == 1 else _NEXT
        for i, row in enumerate(rows):
            top += row.gap if i else 0
            if row.role == "days":
                for j, field in enumerate(_day_strip(row.text, row.size)):
                    x = _LEFT + j * (_WIDTH + 4) / 4
                    w = (_WIDTH - 12) / 4
                    self.box(x, top, w, row.height, style._MINT, 4)
                    self.text(x + w/2, top + row.height/2 + row.size*.35, field,
                              row.size, row.font, style._DARK, "center")
            else:
                if row.bullet:
                    self.text(_LEFT + 3, top + row.size, row.bullet, row.size, style._BOLD, style._GREEN)
                x = _LEFT + (17 if row.role == "list" else 0)
                color = style._GREEN if row.role == "head" else style._INK
                self.text(x, top + row.size, row.text, row.size, row.font, color)
            top += row.height
        self.c.showPage()


def render(kind: str, body: str, *, simulation=False) -> bytes:
    """Return one A4 document for a single collective or individual text."""
    if not isinstance(kind, str) or kind not in _TITLES:
        raise ValueError("Type de message inconnu.")
    if not isinstance(body, str) or len(body) > 9000 or not style._clean(body):
        raise ValueError("Le texte du message doit contenir entre 1 et 9 000 caractères.")
    text = style._clean(body.replace("\r\n", "\n").replace("\r", "\n"))
    with style._PDF_LOCK, BytesIO() as data:
        style._fonts()
        # Prefer generous type. Only shrink when it avoids an additional page.
        pages = _pages(_layout(text, 11.4))
        for size in (10.7, 10.0):
            if len(pages) == 1:
                break
            candidate = _pages(_layout(text, size))
            if len(candidate) < len(pages):
                pages = candidate
        doc = _Letter(data, kind, simulation)
        for i, rows in enumerate(pages, 1):
            doc.draw(rows, i, len(pages))
        doc.c.save()
        return data.getvalue()
