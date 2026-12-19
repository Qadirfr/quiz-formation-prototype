"""Lecture seule : ventilation des réponses déjà autorisées, sans requête supplémentaire."""

from html import escape
from itertools import groupby
from math import fsum
import re

from utils.progress_model import _domain, _topic, _number, _valid


def _text(value):
    return " ".join(str(value or "").split())


def display_rows(details, quiz_title=""):
    """Garder les libellés historiques ; appliquer le même rapprochement CDPO que le tableau de bord."""
    out = []
    for row in details:
        snapshot = row.get("question_snapshot_json")
        snapshot = snapshot if isinstance(snapshot, dict) else {}
        domain = (_text(row.get("domain")) or _text(snapshot.get("domain"))
                  or _text(snapshot.get("domaine")) or "Non classé")
        topic = (_text(row.get("subdomain")) or _text(snapshot.get("subdomain"))
                 or _text(snapshot.get("sous_domaine")))
        if re.search(r"\bCDPO\b", row.get("quiz_title") or quiz_title or "", re.I):
            idx = _domain(domain)
            if idx is not None:
                domain, topic = f"Domaine {idx + 1}", _topic(idx, topic)
        out.append(dict(row, domain=domain, subdomain=topic))
    return out


def _fmt(number):
    return f"{number:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def summarize(rows):
    """Les points, pas les pourcentages, s'additionnent. L'absence de note n'est pas un zéro."""
    groups = {}
    for row in rows:
        if row.get("question_type") == "self_assessment":
            continue
        domain = _text(row.get("domain")) or "Non classé"
        topic = _text(row.get("subdomain")) or "Sous-domaine non renseigné"
        key = (domain, topic.casefold())
        entry = groups.setdefault(key, dict(domain=domain, topic=topic, got=[], total=[], pending=0))
        got, total = _number(row.get("score")), _number(row.get("max_points", 1))
        if row.get("is_correct") is None or not _valid(got, total):
            entry["pending"] += 1
        else:
            entry["got"].append(got)
            entry["total"].append(total)
    results = []
    for entry in groups.values():
        got, total = fsum(entry["got"]), fsum(entry["total"])
        pct = round(100 * got / total, 1) if total else None
        results.append(dict(domain=entry["domain"], topic=entry["topic"], got=got,
                            total=total, pct=pct, count=len(entry["got"]), pending=entry["pending"]))
    return sorted(results, key=lambda x: (x["domain"].casefold(), x["domain"],
                                           x["pct"] if x["pct"] is not None else 101,
                                           x["topic"].casefold()))


def _score(row):
    return f'{_fmt(row["got"])} / {_fmt(row["total"])}' if row["total"] else "—"


def _rate(row):
    return f'{_fmt(row["pct"])} %' if row["pct"] is not None else "Non évalué"


_CSS = """
<style>
.qa-subresults{container-type:inline-size;color:#123445;line-height:1.35;
  font-variant-numeric:tabular-nums;font-size:.95rem;}
.qa-subresults section{background:white;border:1px solid #d6e5e0;border-radius:14px;
  margin-bottom:.75rem;overflow:hidden;}
.qa-subresults .qa-head{background:#edf7f3;color:#074535;font-weight:700;
  padding:.55rem .95rem;overflow-wrap:anywhere;break-after:avoid}
.qa-subresults .qa-row{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr) 7rem 10rem;
  align-items:center;padding:.5rem .95rem;gap:.8rem;border-top:1px solid #e8efee;break-inside:avoid}
.qa-subresults .qa-topic{font-weight:550;overflow-wrap:anywhere}
.qa-subresults .qa-track{display:block;background:#e6eeec;border-radius:8px;
  height:.72rem;overflow:hidden;print-color-adjust:exact;-webkit-print-color-adjust:exact}
.qa-subresults .qa-level{display:block;height:100%;border-radius:8px;background:#008373}
.qa-subresults .qa-rate{text-align:right;font-size:.94rem;color:#064535}
.qa-subresults .qa-points{font-size:.875rem;text-align:right;color:#385663;overflow-wrap:anywhere}
@container(max-width:730px){
 .qa-subresults .qa-row{grid-template-columns:minmax(0,1fr) auto;gap:.35rem .7rem;padding:.65rem .8rem}
 .qa-subresults .qa-track{grid-column:1;grid-row:2}
 .qa-subresults .qa-rate{grid-row:1;grid-column:2}
 .qa-subresults .qa-points{grid-row:2;grid-column:2}
}
@container(max-width:400px){
 .qa-subresults .qa-points{grid-column:1/-1;grid-row:3;text-align:left}
 .qa-subresults .qa-track{grid-column:1/-1}
}
</style>
"""


def chart_html(rows):
    """Les valeurs restent lisibles à l'impression et sans couleur. Aucun texte libre de copie."""
    parts = [_CSS, '<div class="qa-subresults">']
    for domain, group in groupby(rows, key=lambda x: x["domain"]):
        parts.append(f'<section><div class="qa-head" role="heading" aria-level="5">{escape(domain)}</div>')
        for row in group:
            count = row["count"]
            detail = f'{_score(row)} pt · {count} question{"s" if count != 1 else ""}' if count else ""
            if row["pending"]:
                detail += (" · " if detail else "") + f'{row["pending"]} en attente'
            # The track is decorative: the visible percentage and points are the accessible label.
            track = ('<span class="qa-track" aria-hidden="true">'
                     f'<span class="qa-level" style="width:{row["pct"]}%"></span></span>'
                     if row["pct"] is not None else '<span aria-hidden="true"></span>')
            parts.append('<div class="qa-row">'
                         f'<span class="qa-topic">{escape(row["topic"])}</span>{track}'
                         f'<strong class="qa-rate">{_rate(row)}</strong>'
                         f'<span class="qa-points">{detail}</span></div>')
        parts.append("</section>")
    return "".join(parts) + "</div>"


def render_subdomains(details, *, export_table=False):
    import streamlit as st

    st.markdown("#### Réussite par sous-domaine")
    rows = summarize(details)
    if not rows:
        st.info("Aucune donnée de sous-domaine à afficher pour cette sélection.")
        return
    st.html(chart_html(rows))
    if export_table:
        with st.expander("Tableau détaillé des sous-domaines"):
            st.dataframe([{"Domaine": r["domain"], "Sous-domaine": r["topic"],
                           "Réussite": _rate(r), "Points": _score(r),
                           "Questions notées": r["count"], "En attente": r["pending"]}
                          for r in rows], width="stretch", hide_index=True)
