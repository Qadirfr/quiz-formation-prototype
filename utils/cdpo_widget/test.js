"use strict";

const root = document.getElementById("assessment");
const labels = {single:"Choix unique", multiple:"Sélection multiple", image:"Image cliquable", match:"Appariement", sort:"Tri de cartes", order:"Remise en ordre", fill:"Texte à compléter"};
const guides = {single:"Choisis une réponse.", image:"Clique sur la ligne de l’image, ou sélectionne son intitulé sous l’image.", match:"Associe chaque situation à la bonne réponse.", sort:"Pour chaque carte, choisis la catégorie correspondante. Une catégorie peut servir plusieurs fois.", order:"Clique sur les étapes dans l’ordre choisi. Tu peux retirer une étape pour la replacer.", fill:"Choisis un terme dans chaque liste."};
function instruction(q) {
  if (q.mode === "multiple") {
    const count = q.needed === 1 ? "une proposition" : q.needed + " propositions";
    return "Sélectionne " + count + ". Pour changer un choix, décoche-le d’abord.";
  }
  if (q.mode === "image" && q.needed > 1) {
    return "Sélectionne " + q.needed + " zones sur l’image ou dans la liste. Clique de nouveau sur une zone pour la retirer.";
  }
  if (q.mode === "order" && q.needed < q.options.length) {
    const count = q.needed === 1 ? "une étape" : q.needed + " étapes";
    return "Choisis " + count + " dans l’ordre attendu. Tu peux retirer une étape pour la remplacer.";
  }
  return guides[q.mode];
}
let questions = [];
let attemptId;
let storageKey;
let state;
let parentOrigin;
let submission = 0;
let previewNumber = null;
let presentation = {};
const clean = () => ({screen:"intro", index:0, answers:questions.map(() => ({unknown:false, values:[]}))});
function resume() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey));
    if (saved && ["intro","test","review"].includes(saved.screen) && Number.isInteger(saved.index) &&
        saved.index >= 0 && saved.index < questions.length && saved.answers?.length === questions.length &&
        saved.answers.every((a,i) => a && typeof a.unknown==="boolean" && Array.isArray(a.values) && a.values.every(v=>v===null || (Number.isInteger(v) && v>=0 && v<questions[i].options.length)))) return saved;
  } catch {}
  return clean();
}

// Only the resumable learner widget uses this channel. Never restore a local
// draft over the server's copy (including when this is a shared computer).
let sync = null;
const requestId = () => crypto.randomUUID?.() || String(Date.now()) + "-" + Math.random();
function badge() {
  const box = root.querySelector(".draft-tools");
  if (!box || !sync) return;
  const message = sync.error || (sync.intent === "finish" ? "Remise en cours…" :
    sync.pending || sync.timer ? "Sauvegarde en cours…" :
    sync.revision ? "Progression enregistrée" : "Sauvegarde automatique");
  box.classList.toggle("failed", Boolean(sync.error));
  box.querySelector('[role="status"]').textContent = message;
  box.querySelector('[data-action="retry"]').hidden = !sync.error || sync.conflict;
  const quit = box.querySelector('[data-action="leave"]');
  quit.disabled = Boolean(sync.intent || (sync.error && !sync.conflict));
  quit.textContent = sync.conflict ? "Revenir au menu" : "Quitter et reprendre plus tard";
}

function transmit() {
  const job = sync.pending;
  clearTimeout(sync.watch);
  sync.watch = setTimeout(() => {
    sync.error = "Sauvegarde non confirmée. Ne ferme pas cet onglet.";
    badge();
  }, 15000);
  post("streamlit:setComponentValue", {value: job, dataType: "json"});
  badge();
}

function flush() {
  clearTimeout(sync.timer);
  sync.timer = null;
  if (sync.pending || sync.error) return;
  if (!sync.intent && !sync.dirty.size && state.index === sync.position) return badge();
  const changes = {};
  for (const i of sync.dirty) {
    const answer = state.answers[i];
    changes[i] = answer.unknown || answer.values.some(Number.isInteger)
      ? {unknown:answer.unknown, values:Array.from(answer.values, v => v ?? null)} : null;
  }
  sync.dirty.clear();
  sync.pending = {
    request:requestId(), revision:sync.revision, scope:sync.scope,
    action:sync.intent || "save", changes, position:state.index, attempt_id:attemptId
  };
  transmit();
}

function save(edited=false) {
  if (previewNumber !== null) return;
  if (!sync) {
    try { sessionStorage.setItem(storageKey, JSON.stringify(state)); } catch {}
    return;
  }
  if (edited) sync.dirty.add(state.index);
  clearTimeout(sync.timer);
  sync.timer = setTimeout(flush, 180);
}

function resumeServer(args) {
  const incoming = args.resume;
  if (!sync || incoming.scope !== sync.scope) {
    clearTimeout(sync?.timer);
    clearTimeout(sync?.watch);
    previewNumber = null;
    attemptId = args.attempt_id;
    questions = args.questions;
    state = clean();
    sync = {scope:incoming.scope, revision:incoming.revision, position:incoming.position,
            dirty:new Set(), error:incoming.error || "", conflict:incoming.conflict};
    for (let i=0; i<questions.length; i++) {
      const answer = incoming.entries[i];
      if (answer) state.answers[i] = answer;
    }
    if (sync.revision || Object.keys(incoming.entries).length) {
      state.index = incoming.position;
      state.screen = "test";
    }
    return render();
  }
  // An unrelated Streamlit rerun must not overwrite edits made while saving,
  // collapse an open question map, or move the learner's keyboard focus.
  if (!sync.pending || sync.pending.request !== incoming.request) return;
  clearTimeout(sync.watch);
  const sent = sync.pending;
  sync.pending = null;
  sync.error = incoming.error || "";
  sync.conflict = incoming.conflict;
  sync.revision = incoming.revision;
  sync.position = incoming.position;
  if (sync.error) {
    for (const i of Object.keys(sent.changes)) sync.dirty.add(Number(i));
    sync.intent = null;
    return badge();
  }
  flush();
}

const esc = value => String(value).replace(/[&<>"']/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
// Only our own <mark> tags become markup, including for phrases containing HTML.
function makeHighlighter(phrases) {
  if (!Array.isArray(phrases)) return esc;
  const terms = phrases.filter(term => typeof term === "string" && term.trim().length)
    .sort((a, b) => b.length - a.length);
  if (!terms.length) return esc;
  const alternatives = terms.map(term => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const matches = new RegExp(alternatives.join("|"), "giu");
  return value => {
    const text = String(value);
    let html = "", end = 0;
    for (const match of text.matchAll(matches)) {
      html += esc(text.slice(end, match.index)) + "<mark>" + esc(match[0]) + "</mark>";
      end = match.index + match[0].length;
    }
    return html + esc(text.slice(end));
  };
}
function complete(q,a) {
  if (a.unknown) return true;
  return a.values.length === q.needed && Array.from(a.values).every(Number.isInteger);
}
const tally = () => questions.filter((q,i)=>complete(q,state.answers[i])).length;
const button = (action, text, cls="button", extra="") => '<button type="button" class="'+cls+'" data-action="'+action+'" '+extra+'>'+esc(text)+'</button>';
function navigate(screen,index=state.index) {
  state.screen=screen;state.index=index;save();render();
  window.scrollTo(0,0);
  root.querySelector("[data-heading]")?.focus({preventScroll:true});
}
function intro() {
  return '<section class="hero"><p class="eyebrow">Formation DPO · Évaluation de départ</p><h1 data-heading tabindex="-1">CDPO Pre-assessment</h1><p>Où en es-tu avant de démarrer la formation ? Repère ce que tu maîtrises déjà et les sujets à travailler pendant la semaine.</p></section>'+
    '<div class="summary-grid"><div class="domain"><strong>'+questions.length+'</strong><span>questions</span></div><div class="domain"><strong>7</strong><span>formats interactifs</span></div><div class="domain"><strong>30 min</strong><span>durée indicative</span></div></div>'+
    '<section class="card"><h2>Passer le test</h2><p class="subhead">Les questions alternent entre les principes et les droits, les responsabilités des acteurs et les mesures de protection.</p><p>Tu peux modifier tes choix avant de terminer ou sélectionner « Je ne sais pas encore ». Tu retrouveras tes réponses et les explications dans le bilan.</p><div class="actions">'+button("start","Commencer le pré-assessment")+'</div><p class="soft subhead">Après validation, retrouve ta correction dans « Mes résultats et restitutions ».</p></section>';
}
function optionButtons(q,a,multi=false) {
  return '<div class="list qa19-options '+(multi?'multi':'')+'">'+q.options.map((o,i)=>{
    const selected=a.values.includes(i);
    const disabled=multi && !selected && a.values.length===q.needed;
    const mark=selected?'✓':'';
    const letter=multi?'':'<b class="answer-letter" aria-hidden="true">'+String.fromCharCode(65+i)+'. </b>';
    return '<button type="button" class="pick qa19-option" data-choice="'+i+'" '+(disabled?"disabled":"")+' aria-pressed="'+selected+'"><span class="marker" aria-hidden="true">'+mark+'</span><span>'+letter+esc(o)+'</span></button>';
  }).join('')+'</div>';
}
function sortFields(q,a,highlight) {
  return '<div class="list">'+q.rows.map((r,j)=>'<fieldset class="sortcard"><legend>'+highlight(r)+'</legend><div class="sort-options">'+q.options.map((o,k)=>button("sort-"+j+"-"+k,o,"quiet",'aria-pressed="'+(a.values[j]===k)+'"')).join('')+'</div></fieldset>').join('')+'</div>';
}
function rowFields(q,a,highlight) {
  return '<div class="list">'+q.rows.map((r,j)=>'<div class="row"><label for="field-'+j+'">'+highlight(r)+'</label><select id="field-'+j+'" data-field="'+j+'"><option value="">Choisir…</option>'+q.options.map((o,i)=>'<option value="'+i+'" '+(a.values[j]===i?'selected':'')+'>'+esc(o)+'</option>').join('')+'</select></div>').join('')+'</div>';
}
function imageFields(q,a) {
  function attributes(index) {
    const selected = a.values.includes(index);
    const disabled = q.needed > 1 && !selected && a.values.length >= q.needed;
    return 'aria-pressed="' + selected + '"' + (disabled ? " disabled" : "");
  }
  const regions = q.zones.map((y,i) => '<button type="button" class="region" style="top:'+Number(y)+'%" data-region="'+i+'" aria-label="Zone '+(i+1)+' · '+esc(q.options[i])+'" '+attributes(i)+'></button>');
  const list = q.options.map((o,i) => button("zone-"+i,(i+1)+" · "+o,"pick qa19-option",attributes(i)));
  return '<figure class="imageboard"><img src="'+esc(q.image)+'" alt="'+esc(q.alt)+'" width="880" height="548">'+regions.join('')+'</figure><div class="list qa19-options">'+list.join('')+'</div>';
}
function orderFields(q,a) {
  const available=q.options.map((o,i)=>a.values.includes(i)?"":button("add-"+i,o,"pick qa19-option",a.values.length>=q.needed?"disabled":"")).join("");
  const order=a.values.map((v,j)=>'<div class="orderline"><b>'+(j+1)+'</b><span>'+esc(q.options[v])+'</span>'+button('remove-'+v,'Retirer','move','aria-label="'+esc("Retirer : "+q.options[v])+'"')+'</div>').join('');
  return (available?'<h3 class="subhead">Étapes à placer</h3><div class="list qa19-options">'+available+'</div>':'')+'<h3 class="subhead">Ton ordre</h3><div class="list">'+(order||'<p class="soft">Aucune étape placée.</p>')+'</div>';
}
function questionFields(q,a,highlight) {
  if(q.mode==="sort") return sortFields(q,a,highlight);
  if(q.rows) return rowFields(q,a,highlight);
  if(q.mode==="image") return imageFields(q,a);
  if(q.mode==="order") return orderFields(q,a);
  return optionButtons(q,a,q.mode==="multiple");
}
function mapTiles() {
  return '<div class="matrix">'+questions.map((q,i)=>{
    const a=state.answers[i];
    const status=a.unknown?"Je ne sais pas encore":complete(q,a)?"Répondu":a.values.some(Number.isInteger)?"À compléter":"À répondre";
    const current=state.screen==="test" && i===state.index?' aria-current="step"':'';
    return '<button type="button" class="tile" data-jump="'+i+'"'+current+' aria-label="'+esc("Question "+(i+1)+", "+labels[q.mode]+", "+status)+'"><b>'+(i+1)+' · '+esc(labels[q.mode])+'</b><small>'+status+'</small></button>';
  }).join('')+'</div>';
}
function illustration(q) {
  const img = q.presentation_image;
  if (!img || typeof img.data_url !== "string" ||
      !/^data:image\/(?:png|jpeg|webp);base64,/.test(img.data_url)) return "";
  return '<figure class="illustration"><img src="'+esc(img.data_url)+'" alt="'+esc(img.alt || "")+'">'+
    (img.caption ? '<figcaption>'+esc(img.caption)+'</figcaption>' : '')+'</figure>';
}
function test() {
  const i=state.index,q=questions[i],a=state.answers[i];
  const preview=previewNumber !== null;
  const number=preview ? previewNumber : i+1;
  const counter="Question "+number+" sur "+questions.length;
  const tools=preview?'':'<div class="qa19-tools"><details class="quick-map"><summary class="qa19-count" aria-label="'+
    esc(counter+' · Aller à une question')+'">'+esc(counter)+'</summary>'+mapTiles()+'</details></div>';
  const heading='<header>'+tools+'</header>';
  const display = q.display || {};
  const size = ["compact","standard","large"].includes(display.size) ? display.size : "auto";
  const color = ["blue","green"].includes(display.highlight_color) ? display.highlight_color : "yellow";
  const highlight = makeHighlighter(display.highlights);
  const prompt = String(q.prompt ?? "");
  const longPrompt = prompt.length > 190 || prompt.split("\n").length > 2;
  const contextOpen = root.querySelector(".question-context[open]")?.dataset.question === String(number);
  const context = typeof display.context === "string" && display.context.trim()
    ? '<details class="question-context qa19-context" data-question="'+esc(number)+'"'+(contextOpen ? ' open' : '')+'>'+
      '<summary>Lire le contexte</summary><p>'+highlight(display.context)+'</p></details>' : "";
  const body='<section class="card qa19-sheet question-card size-'+size+' highlight-'+color+'"><p class="qa19-kicker">Question '+esc(number)+' · '+esc(labels[q.mode])+'</p>'+
    context+'<h1 class="question qa19-prompt'+(longPrompt ? ' long-prompt' : '')+'" data-heading tabindex="-1">'+highlight(prompt)+'</h1>'+
    illustration(q)+'<p class="instruction">'+esc(instruction(q))+'</p>'+questionFields(q,a,highlight)+
    '<div class="unknown">'+button("unknown","Je ne sais pas encore","quiet qa19-option qa19-unknown",'aria-pressed="'+a.unknown+'"')+'</div></section>';
  if (preview) return heading+body;
  return heading+body+'<nav class="controls navrow qa19-controls" aria-label="Navigation entre les questions">'+
    button("previous","Précédente","quiet qa19-prev",i===0?"disabled":"")+
    button("next",i===questions.length-1?"Revoir mes réponses":"Suivante","button qa19-next",complete(q,a)?"":"disabled")+'</nav>'+
    (tally()===questions.length && i<questions.length-1?'<div class="actions">'+button('review','Revenir à la relecture','quiet')+'</div>':'');
}
function review() {
  const n=tally(), left=questions.length-n;
  return '<section class="hero"><p class="eyebrow">CDPO Pre-assessment</p><h1 data-heading tabindex="-1">Relire mes réponses</h1><p>'+ (left?'Il reste '+left+' question'+(left>1?'s':'')+' à compléter.':'Tes '+questions.length+' réponses sont prêtes. Tu peux encore les modifier avant de voir la correction.')+'</p></section><section class="card"><h2>Mes questions</h2><p class="soft">Sélectionne une question pour retrouver ton choix.</p>'+mapTiles()+'<div class="actions">'+(left?button("unfinished","Reprendre les questions à compléter"):button("submit","Terminer et voir mon bilan"))+'</div></section>';
}
function render() {
  root.className = state.screen === "test" ? "question-page" : "";
  root.innerHTML=({intro,test,review})[state.screen]();
  if (state.screen === "test") {
    window.QA19.banner(root.querySelector("header"), {
      course: presentation.course || "CDPO",
      title: presentation.title || "Pré-assessment",
      position: previewNumber ?? state.index+1,
      total: presentation.total || questions.length,
      preview: previewNumber !== null,
    });
  }
  if (sync) {
    root.insertAdjacentHTML("beforeend", '<div class="draft-tools"><span role="status"></span>' +
      button("retry","Réessayer","quiet","hidden") +
      button("leave","Quitter et reprendre plus tard","quiet") + '</div>');
    badge();
  }
}
function updateAnswer(control) {
  save(true);render();
  if(control) root.querySelector(control)?.focus({preventScroll:true});
}
root.addEventListener("change",e=>{
  if(state.screen!=="test" || !e.target.matches("[data-field]")) return;
  if (sync?.intent || sync?.conflict) return render();
  const j=Number(e.target.dataset.field),a=state.answers[state.index];
  a.unknown=false;a.values[j]=e.target.value===""?null:Number(e.target.value);
  updateAnswer("[data-field='"+j+"']");
});
root.addEventListener("click",e=>{
  const b=e.target.closest("button");if(!b || b.disabled)return;
  const act=b.dataset.action, i=state.index, q=questions[i], a=state.answers[i];
  if (sync && act === "retry") {
    sync.error = "";
    if (!sync.pending) return flush();
    // Lost acknowledgement: replay the same logical request, never a new write.
    sync.pending.retry = (sync.pending.retry || 0) + 1;
    return transmit();
  }
  if (sync?.conflict && act === "leave") {
    return post("streamlit:setComponentValue", {value:{action:"reopen", request:requestId(),
      scope:sync.scope, attempt_id:attemptId}, dataType:"json"});
  }
  if (sync?.intent || sync?.conflict) return;
  if (sync && (act === "leave" || (act === "submit" && tally() === questions.length))) {
    if (sync.error) return;
    sync.intent = act === "leave" ? "leave" : "finish";
    badge();
    return flush();
  }
  if(b.hasAttribute("data-jump"))return navigate("test",Number(b.dataset.jump));
  if(act==="start")return navigate("test",0);
  if(act==="review" && tally()===questions.length)return navigate("review");
  if(previewNumber === null && act==="submit" && tally()===questions.length){
    b.disabled = true;
    b.textContent = "Enregistrement…";
    submission += 1;
    post("streamlit:setComponentValue", {value: {attempt_id: attemptId, answers: state.answers, submission}, dataType: "json"});
    return;
  }
  if(act==="unfinished")return navigate("test",questions.findIndex((v,j)=>!complete(v,state.answers[j])));
  if(act==="previous" && i>0)return navigate("test",i-1);
  if(act==="next" && complete(q,a))return i===questions.length-1?navigate("review"):navigate("test",i+1);
  if(state.screen!=="test")return;
  let focus;
  if(act==="unknown"){a.unknown=!a.unknown;a.values=[];focus='[data-action="unknown"]';}
  else if(act?.startsWith("sort-")){
    const [,j,k]=act.split("-").map(Number);
    a.unknown=false;a.values[j]=k;focus="[data-action='"+act+"']";
  } else if(b.hasAttribute("data-choice") || b.hasAttribute("data-region") || act?.startsWith("zone-")){
    const isImage = q.mode === "image";
    const idx = Number(b.dataset.choice ?? b.dataset.region ?? act.slice(5));
    a.unknown=false;
    if(q.mode==="multiple" || (isImage && q.needed > 1)) {
      if(a.values.includes(idx))a.values=a.values.filter(v=>v!==idx);
      else if(a.values.length<q.needed)a.values.push(idx);
      else return;
    } else a.values=[idx];
    if (b.hasAttribute("data-choice")) focus="[data-choice='"+idx+"']";
    else if (b.hasAttribute("data-region")) focus="[data-region='"+idx+"']";
    else focus="[data-action='zone-"+idx+"']";
  } else if(act?.startsWith("add-")||act?.startsWith("remove-")){
    const [op,n]=act.split("-"),idx=Number(n);a.unknown=false;
    if(op==="add" && !a.values.includes(idx) && a.values.length<q.needed)a.values.push(idx);
    if(op==="remove")a.values=a.values.filter(v=>v!==idx);
    focus=op==="add"?(a.values.length===q.needed?'[data-action="next"]':'[data-action^="add-"]'):"[data-action='add-"+idx+"']";
  } else return;
  updateAnswer(focus);
});

function post(type, data) {
  window.parent.postMessage({isStreamlitMessage: true, type, ...data}, parentOrigin || "*");
}
window.addEventListener("message", event => {
  if (event.source !== window.parent || event.data?.type !== "streamlit:render") return;
  const args = event.data.args;
  parentOrigin = event.origin;
  presentation = args.qa19 || {};
  if (args.resume && !args.preview) return resumeServer(args);
  if (args.preview === true) {
    previewNumber = args.number;
    questions = args.questions;
    state = clean();
    state.screen = "test";
  } else if (attemptId !== args.attempt_id) {
    previewNumber = null;
    attemptId = args.attempt_id;
    questions = args.questions;
    storageKey = "cdpo-draft-" + attemptId;
    state = resume();
  }
  render();
});
new ResizeObserver(() => {
  post("streamlit:setFrameHeight", {height: Math.ceil(document.body.getBoundingClientRect().height) + 2});
}).observe(document.body);
post("streamlit:componentReady", {apiVersion: 1});
