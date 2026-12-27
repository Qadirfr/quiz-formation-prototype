"""Portable, private training index. No DB reads or external scripts."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
import re
from urllib.parse import urlsplit


def _text(value):
    return escape(str(value or ""), quote=True)


def _safe_link(link):
    url = link["url"]
    if not isinstance(url, str):
        raise ValueError("Adresse de référence invalide.")
    try:
        parts = urlsplit(url)
        valid = (
            url.lower().startswith("https://") and parts.scheme == "https"
            and bool(parts.hostname) and parts.username is None
            and parts.port != 0 and not re.search(r'[\s\x00-\x1f\x7f\\<>"]', url)
        )
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise ValueError("Le lien de référence doit être une adresse HTTPS valide.")
    return (f'<a target="_blank" rel="noopener noreferrer" href="{_text(url)}">'
            f'{_text(link["title"])}</a>')


def _row(topic, uid, note, number, domain_id, provider):
    title = _text(topic["title"])
    articles = topic.get("articles", [])
    reference = _text(topic.get("reference") or ", ".join(articles))
    links = "".join(_safe_link(link) for link in topic.get("links", []))
    exercises = "".join(f'<li>{_text(item)}</li>' for item in topic.get("exercises", []))
    exercise_list = f'<h3>Exercices associés</h3><ul>{exercises}</ul>' if exercises else ""
    tools = "".join(
        f'<h3>{label}</h3><p>{_text(topic[key])}</p>'
        for key, label in (("guide", "Guide QA"), ("toolkit", "Modèle du Toolkit"),
                           ("tip", "Mise en pratique")) if topic.get(key)
    )
    day, pages, body = (_text(note.get(key, "")) for key in ("day", "pages", "note"))
    return f"""
<article data-domain="{domain_id}" data-keywords="{_text(topic.get('keywords'))}"
 data-art="{_text(','.join(articles))}" data-uid="{_text(uid)}" aria-labelledby="topic{number}">
 <div class="topic"><strong class="domain">{_text(topic['domain'])}</strong>
 <h2 id="topic{number}">{title}</h2><strong class="ref">{reference}</strong>
 <p>{_text(topic["reflex"])}</p><div class="links">{links}</div></div>
 <div class="resources">{tools}</div>
 <div class="activities">{exercise_list}
 <div class="pins">
 <label>Jour{provider}<input aria-label="Jour{provider} pour {title}" maxlength="32" data-field="{uid}j" value="{day}"></label>
 <label>Page(s){provider}<input aria-label="Pages{provider} pour {title}" maxlength="100" data-field="{uid}p" value="{pages}"></label>
 <label class="note">Note personnelle<textarea aria-label="Note personnelle pour {title}" maxlength="2000" rows="4" data-field="{uid}n">
{body}</textarea></label>
 </div>
 <div class="mem"></div>
 </div>
</article>"""


_STYLE = """
:root{--ink:#112f40;--green:#00634e;--light:#eff7f3;--line:#c8dad4;--gold:#e4bd70}
*{box-sizing:border-box}body{margin:0;color:var(--ink);font:16px/1.49 "Segoe UI",Arial,sans-serif;overflow-wrap:anywhere}
.wrap{width:min(94%,1260px);margin:auto}header,.row,.tools,.links,.meta{display:flex;flex-wrap:wrap;align-items:center;gap:12px}
header,.meta{justify-content:space-between}header{padding:16px 0;color:var(--green)}.brand{font-weight:bold;font-size:19px}
.draft{margin:0;text-align:center;padding:11px 16px;color:#693407;background:#fff0d0;border-block:1px solid #d6aa54}
.intro{background:var(--ink);color:#fff;padding:22px 0;border-bottom:4px solid var(--gold)}
h1,h2{font-family:Georgia,serif;font-weight:500;line-height:1.13;margin:0}h1{font-size:clamp(2rem,4vw,2.9rem)}
.intro p{color:#e1f3ea;max-width:880px;margin:9px 0 0}.tools{margin:22px 0 10px;align-items:end}
.search{flex:1 1 270px}.select{flex:0 1 340px}.meta{margin:14px 0;color:var(--green)}
label,button,summary,h3{font-weight:600}label{min-width:0;font-size:.92rem}
button,input,textarea,select{background:#fff;font:inherit;color:var(--ink);min-height:44px;min-width:0;max-width:100%;
 padding:9px 11px;border:1px solid #728d8a;border-radius:6px}
input,textarea,select{font-weight:400;font-size:1rem;width:100%;margin-top:4px;display:block}
textarea{resize:vertical}button{font-weight:600;font-size:.92rem}
button,select,summary{cursor:pointer}button:disabled{opacity:.55;cursor:default}
.primary{color:white;background:var(--green);border-color:var(--green)}button:not(:disabled):hover{background:#133d45;color:white}
:focus-visible{outline:3px solid #934c00;outline-offset:3px}
summary,a,.domain,.ref,.mem,#ed,h3{color:var(--green)}
details{margin:12px 0;padding:13px 15px;border:1px solid var(--line);border-radius:8px;background:var(--light)}
details p,footer,.meta{font-size:.92rem}details .row{align-items:flex-end}details label{flex:1 1 280px;max-width:440px}
article,.headings{display:grid;grid-template-columns:1.22fr 1fr 1.06fr;gap:clamp(18px,2.2vw,32px);padding:21px 18px}
.headings{padding-block:11px;background:var(--green);color:white;font-weight:600;font-size:.9rem;border-radius:6px 6px 0 0}
article{border-bottom:1px solid var(--line);font-size:.95rem;break-inside:avoid}
article:nth-child(even){background:#f5f8f7}article>div{min-width:0}article p{margin:6px 0 0;white-space:pre-line}
.domain{font-size:.83rem}h2{font-size:1.5rem;margin:6px 0 8px}h3{margin:12px 0 0;font-size:.88rem}h3:first-child{margin-top:0}
.links{gap:7px;margin-top:12px}.links a{background:#e2f1e9;color:#055944;display:inline-block;padding:6px 10px;border-radius:5px;
 font-size:.87rem;font-weight:600;text-underline-offset:3px}.links a:hover{color:#fff;background:var(--green)}
ul{padding-left:17px;margin:6px 0}li+li{margin-top:5px}li::marker{color:var(--green)}
.pins,[hidden],.mem:empty,#ed:empty,.links:empty,.resources:empty{display:none}
body.edit .pins{display:grid;grid-template-columns:1fr 1.4fr;gap:8px;margin-top:12px}
.note{grid-column:1/-1}.mem,#ed{white-space:pre-wrap;padding:9px 11px;background:#fff9e9;border-left:3px solid var(--gold);
 margin-top:12px;color:#66451b;font-size:.92rem}body.edit .mem{display:none}#counter{font-variant-numeric:tabular-nums}
footer{padding-block:22px 30px}.bottom{margin-top:15px}#empty{text-align:center;padding:20px}#msg:empty{display:none}
@media(max-width:850px){.headings{display:none}article{grid-template-columns:1fr;gap:13px;padding:17px 12px;border-top:1px solid var(--line)}
 .select,.search{flex:1 1 100%}header{padding:12px 0}.intro{padding-block:18px}}
@page{size:A4;margin:13mm}
@media print{body{font-size:10pt}.wrap{width:100%}.tools,details,button,.headings,.bottom,#msg,.pins,body.edit .pins,footer,.intro p{display:none}
 body.edit .mem:not(:empty){display:block}header,.intro{background:white;color:var(--ink);padding:5px 0}h1{font-size:20pt}
 h2{font-size:14pt}article{grid-template-columns:1.22fr 1fr 1.06fr;font-size:9pt;gap:12px;padding:10px 0}
 h3,.mem,.domain,.links a{font-size:8.5pt}.links a{padding:1px 3px}.mem{padding:5px}article:nth-child(even){background:white}}
"""

_SCRIPT = r"""
(() => {
  'use strict';
  const id = s => document.getElementById(s);
  const rows = [...document.querySelectorAll('article')];
  const fields = [...document.querySelectorAll('[data-field]')];
  const norm = s => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,' ').trim();
  const search = id('search'), filter = id('filter'), cfg = id('configure');
  const iso = document.body.dataset.scope==='ISO27001_LA';
  // Keep the full reference. "5.1" must not also match "5.18" or "6.5.1".
  const referencePattern = /(?:^|[^\w.])(?:a\.\s*)?(\d+(?:\.\d+)+)(?!\d|\.\d)/gi;
  const references = s => [...s.matchAll(referencePattern)].map(m => m[1]);
  const catalogue = rows.map(row => {
    const read = sel => [...row.querySelectorAll(sel)].map(el=>el.textContent).join(' ');
    // Include the ISO provisions and exercises, excluding headings added by the template.
    const body = iso ? read('.domain, h2, .ref, .topic p, .resources p') : read('.topic')+' '+read('.resources');
    const raw = [row.dataset.keywords,row.dataset.art,body,read('li')].join(' ');
    const quiz = norm(row.dataset.keywords+' '+read('li'));
    return {row, articles:row.dataset.art.split(',').map(norm),
      clauses:iso ? references(raw) : [],
      quizzes:iso ? [...quiz.matchAll(/\b(?:q|quiz) ?0*(\d+)\b/g)].map(m=>m[1]) : [],
      exercises:norm(read('li')).replace(/\bq ?0*(\d+)\b/g,'q$1').split(' '),
      text:norm(raw)};
  });
  function count(n) { return n + (n===1?' thème affiché':' thèmes affichés') + ' sur ' + rows.length; }
  function apply() {
    const numbers = iso ? references(search.value) : [];
    const term = numbers.length ? norm(search.value.replace(referencePattern,' ').replace(/\b(?:clauses?|mesures?)\b/gi,' ')) : norm(search.value);
    const question = term.match(iso ? /^(?:q|quiz) ?0*(\d+)$/ : /^q ?0*(\d+)$/);
    const numberOnly = document.body.dataset.search==='articles';
    const art = numberOnly ? term.match(/^(?:(?:articles?|art) )?0*(\d+)(?: |$)/) : null;
    const parts = (art ? term.slice(art[0].length) : term).split(' ').filter(Boolean);
    const clause = !iso && !numberOnly && /^(?:(?:clauses?|articles?|art) )?(?:[a-z] )?\d+(?: \d+)*$/.test(term)
      ? term.replace(/^(?:clauses?|articles?|art) /,'') : '';
    let n=0;
    for (const {row,articles,exercises,text,clauses,quizzes} of catalogue) {
      const match = (!filter.value || filter.value===row.dataset.domain)
        && numbers.every(num => clauses.includes(num))
        && (!art || articles.some(a => a && a.replace(/^0+(?=\d)/,'')===art[1]))
        && (question ? (iso ? quizzes.includes(question[1]) : exercises.includes('q'+question[1]))
          : clause ? articles.includes(clause) || (' '+text+' ').includes(' '+clause+' ')
          : parts.every(word => text.includes(word)));
      row.hidden=!match;
      if (match) n++;
    }
    id('counter').textContent=count(n);
    id('empty').hidden=n!==0;
    id('print').disabled=n===0;
  }
  function memory() {
    for(const row of rows) {
      const [d,p,n]=[...row.querySelectorAll('[data-field]')].map(e=>e.value.trim());
      const ref=[d,p && (/^p/i.test(p)?p:'p. '+p)].filter(Boolean).join(' · ');
      row.querySelector('.mem').textContent=[ref,n].filter(Boolean).join('\n');
    }
    id('ed').textContent=id('edition').value.trim();
  }
  function download() {
    memory();
    const copy=document.documentElement.cloneNode(true);
    copy.querySelector('body').classList.remove('edit');
    copy.querySelector('#configure').removeAttribute('open');
    copy.querySelectorAll('[data-field]').forEach((el,i) => {
      if(el.tagName==='TEXTAREA') el.textContent='\n'+fields[i].value;
      else el.setAttribute('value',fields[i].value);
    });
    copy.querySelectorAll('article').forEach(el=>el.removeAttribute('hidden'));
    copy.querySelector('#counter').textContent=count(rows.length);
    copy.querySelector('#msg').textContent='';
    copy.querySelector('#search').removeAttribute('value');
    copy.querySelector('#empty').hidden=true;
    copy.querySelector('#print').disabled=false;
    const blob=new Blob(['<!doctype html>\n'+copy.outerHTML],{type:'text/html;charset=utf-8'});
    const url=URL.createObjectURL(blob);
    const link=document.createElement('a');
    link.download='QA_Services_'+document.body.dataset.scope+document.body.dataset.suffix+'_Mon_Index.html';
    link.href=url;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),3000);
    id('msg').textContent='Export demandé. Retrouvez la copie complète dans vos téléchargements.';
  }
  fields.forEach(x=>x.oninput=()=>{
    memory();
    id('msg').textContent='Modifications en cours. Exportez votre copie avant de fermer cette page.';
  });
  cfg.ontoggle=()=>{document.body.classList.toggle('edit',cfg.open);memory();};
  id('done').onclick=()=>{cfg.open=false;cfg.querySelector('summary').focus();};
  id('save').onclick=id('saveEnd').onclick=download;
  id('print').onclick=()=>window.print();
  id('clear').onclick=id('reset').onclick=()=>{filter.value='';search.value='';apply();search.focus();};
  search.addEventListener('input',apply);
  filter.onchange=apply;
  memory();apply();
})();
"""


def build(scope: str, topics: list, version: int, notes: dict | None = None,
          *, draft: bool = False) -> bytes:
    """Export all provided topics and only the personal notes supplied by the caller."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", scope):
        raise ValueError("Code de formation invalide.")
    if not isinstance(version, int) or version < 0:
        raise ValueError("Version invalide.")
    notes = notes or {}
    domains = list(dict.fromkeys(t["domain"] for t in topics))
    opts = "".join(f'<option value="{i}">{_text(d)}</option>' for i,d in enumerate(domains,1))
    provider = " PECB" if scope == "CDPO" else ""
    rows = []
    used = set()
    for i, t in enumerate(topics,1):
        uid = t.get("uid", f"t{i:02}")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", uid) or uid in used:
            raise ValueError("Identifiant de thème invalide ou dupliqué.")
        used.add(uid)
        rows.append(_row(t, uid, notes.get(uid, {}), i, domains.index(t["domain"])+1, provider))
    checksum = b64encode(sha256(_SCRIPT.encode()).digest()).decode()
    example = "Ex. Q06, article 22, conservation" if scope == "CDPO" else "Ex. un thème, une référence ou Q06"
    if scope == "ISO27001_LA":
        example = "Ex. A.5.18, clause 10.2, Q15"
    search_mode = "articles" if scope == "CDPO" else "references"
    tag = "Brouillon · " if draft else ""
    suffix = "_Brouillon" if draft else ""
    banner = ('<p class="draft"><strong>Brouillon formateur</strong> · Aperçu avant publication. '
              'Réservé à la relecture.</p>') if draft else ""
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{checksum}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{tag}Index pédagogique · {scope} · QA Services</title>
<style>{_STYLE}</style></head>
<body data-suffix="{suffix}" data-scope="{scope}" data-search="{search_mode}"><header class="wrap"><span class="brand">QA Services</span><strong>{tag}{scope} · Version {version}</strong></header>
<main>{banner}<div class="intro"><div class="wrap"><h1>Index pédagogique</h1>
<p>Retrouvez un thème, ses références et les exercices associés. Pour conserver vos notes, exportez votre copie personnelle.</p></div></div>
<div class="wrap">
<noscript>Activez JavaScript dans votre navigateur pour rechercher des thèmes, ajouter des notes et exporter votre copie.</noscript>
<div class="tools">
<label class="search">Rechercher dans l’index<input type="search" id="search" placeholder="{example}" maxlength="140" autocomplete="off"></label>
<label class="select">Domaine<select id="filter"><option value="">Tous les domaines</option>{opts}</select></label>
<button id="clear">Réinitialiser la recherche</button><button id="print">Imprimer la sélection</button>
</div>
<details id="configure"><summary>Ajouter mes repères dans le support{provider}</summary>
<p>Renseignez l’édition du support puis le jour, les pages et vos notes dans chaque fiche. Les ajouts restent dans cette page jusqu’à l’export. Le fichier exporté contient tous les thèmes et vos notes personnelles.</p>
<p>Sur un poste partagé, conservez la copie dans votre espace privé. Évitez les noms et les données confidentielles.</p>
<div class="row"><label>Édition de mon support{provider}<input id="edition" data-field="edition" maxlength="100"></label>
<button id="done">Terminer la saisie</button></div>
</details><div id="ed"></div>
<div class="meta"><strong id="counter" role="status">{len(rows)} thèmes</strong><button class="primary" id="save">Exporter mon index HTML</button></div>
<p id="msg" role="status"></p>
<div class="headings" aria-hidden="true"><div>Thème et références</div><div>Ressources et pratique</div><div>Exercices et notes</div></div>
<section aria-label="Thèmes">{''.join(rows)}</section>
<div id="empty" hidden><p>Aucun thème ne correspond à la recherche.</p><button id="reset">Afficher tout l’index</button></div>
<div class="bottom"><button id="saveEnd">Exporter la copie complète avec mes notes</button></div>
</div></main><footer class="wrap">QA Services · {scope} · Les liens vers des sources externes nécessitent un accès à Internet.</footer>
<script>{_SCRIPT}</script></body></html>""".encode("utf-8")
