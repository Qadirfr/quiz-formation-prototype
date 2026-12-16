"""Public-only exports and summaries. No access to teacher data or draft fields."""
from collections import defaultdict
from decimal import Decimal
from html import escape
from utils.written_exchange import make_copy


def final_copy(paper):
    qs = paper["questions"]
    subject = dict(exam_id=qs[0]["exam_id"], subject_hash=qs[0]["subject_hash"],
                   questions=[dict(case_id=q["question_id"], max_points=q["points"]) for q in qs])
    return make_copy(subject, paper)


def domains(paper):
    result = defaultdict(lambda: [Decimal(0), 0])
    for q in paper["questions"]:
        group = result[q["domain"]]
        group[0] += Decimal(str(paper["marks"][str(q["number"])]["score"]))
        group[1] += q["points"]
    return {d: (float(s), p) for d, (s, p) in result.items()}


OPINION = {"summary": "Avis du formateur", "strengths": "Acquis démontrés",
           "gaps": "Points à retravailler", "plan": "Plan de progression"}


def printable(paper, *, result=False):
    """Printable HTML contains no executable content, third-party URLs or active controls."""
    if paper["state"] not in ("published", "submitted") or (result and paper["state"] != "published"):
        raise ValueError("Copie indisponible.")
    title = escape(paper["title"])
    html = ['''<!doctype html><html lang="fr"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
    <title>''' + title + '''</title><style>
    body{font:16px/1.6 system-ui;color:#162f3d;max-width:52rem;margin:auto;padding:2rem}
    h2,small{color:#00675a}section{border-top:1px solid #bbcfc8;margin-top:1.75rem}
    p,li{white-space:pre-wrap;overflow-wrap:anywhere}blockquote{margin:0;padding:1rem;
    background:#edf7f6;border-left:3px solid #318872;white-space:pre-wrap}
    @media print{body{padding:0;font-size:11pt}h1,h2,h3{break-after:avoid}}
    </style><body><small>QA SERVICES · CDPO</small>''', f"<h1>{title}</h1>",
            f"<p>Copie {escape(paper['id'])} · {escape(str(paper['submitted_at']))}</p>"]
    if result:
        totals = domains(paper)
        html.append(f"<h2>Bilan · {sum(s for s, _ in totals.values()):g} / 75</h2>")
        for name, (score, maximum) in totals.items():
            html.append(f"<p>{escape(name)} : {score:g} / {maximum}</p>")
        for k, heading in OPINION.items():
            html.append(f"<h3>{heading}</h3><p>{escape(paper['opinion'][k])}</p>")
    for q in paper["questions"]:
        n = str(q["number"])
        html.append(f"<section><h2>Q{n} · {escape(q['title'])}</h2><p>{escape(q['context'])}</p>"
                    f"<p><strong>{escape(q['task'])}</strong></p><h3>Ta réponse</h3>"
                    f"<blockquote>{escape(paper['answers'].get(n) or 'Sans réponse')}</blockquote>")
        if result:
            mark = paper["marks"][n]
            html.append(f"<h3>Note · {mark['score']:g} / {q['points']}</h3><p>{escape(mark['comment'])}</p><ul>")
            for c in mark["criteria"]:
                html.append(f"<li>{escape(c['label'])} · {c['points']:g}/{c['max_points']} — "
                            f"{escape(c['justification'])}</li>")
            html.append("</ul>")
        html.append("</section>")
    return "".join(html) + "</body></html>"
