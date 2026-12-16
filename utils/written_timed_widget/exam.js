"use strict";

// No local/session storage on a shared workstation. Only a deliberate, private
// download contains the candidate's notes. The host owns identity and time.
const $ = id => document.getElementById(id);
const view = $("view");
const MAX_CHARS = 120000;
const FILTERS = {all: "Toutes les questions", flagged: "⚑ À revoir", empty: "Sans réponse",
  draft: "Brouillons seuls", answered: "Réponses rédigées"};
let origin, paper, numbers, position, flags, filter, answers, scratch;
let review = false, expanded = false, expired = false, endTime = 0;
let dirty = false, submitting = false, blocked = false, pending = null, failed = false;
let debounce, maxWait, ackTimer;

function el(parent, tag, text, css = "", id = "") {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (css) node.className = css;
  if (id) node.id = id;
  parent.append(node);
  return node;
}

function button(parent, text, action, css, id) {
  const node = el(parent, "button", text, css, id);
  node.type = "button";
  node.onclick = action;
  return node;
}

function ask(title, text, label, action) {
  const dialog = $("dialog");
  $("dialogTitle").textContent = title;
  $("dialogText").textContent = text;
  $("accept").textContent = label;
  $("accept").onclick = () => {
    dialog.close();
    if (live()) action();
  };
  $("cancel").onclick = () => dialog.close();
  dialog.showModal();
  dialog.scrollIntoView({block: "center"});
}

const pad = n => String(n).padStart(2, "0");
const words = text => (text || "").match(/\S+/gu)?.length || 0;
function wordCount(text) {
  const count = words(text);
  return count + (count === 1 ? " mot" : " mots");
}
const written = n => Boolean(answers[n]?.trim());
const notesOnly = n => !written(n) && Boolean(scratch[n]?.trim());
const tooLong = n => paper.limits[n - 1] > 0 && words(answers[n]) > paper.limits[n - 1];
const ready = () => numbers.every(n => written(n) && !tooLong(n));
const dateText = value => {
  const str = String(value);
  const ts = new Date(/[+Z]|-\d\d:\d\d$/.test(str.slice(10)) ? str : str.replace(" ", "T") + "Z");
  return Number.isNaN(ts.valueOf()) ? "" : ts.toLocaleTimeString("fr-FR");
};

// Never let a resize, replayed render or a change to the wall clock extend the
// session. An expiry signal includes NO edits; the server decides what is due.
function remaining() {
  return Math.max(0, endTime - performance.now());
}

function live() {
  if (!paper || expired) return false;
  if (remaining() > 0) return true;
  expired = true;
  $("dialog").close();
  $("fileAlert").textContent = "";
  $("mob").hidden = $("work").hidden = true;
  $("timeLabel").textContent = "Temps écoulé";
  $("clock").textContent = "00:00:00";
  view.replaceChildren();
  const box = el(view, "article", null, "wrap");
  el(box, "h2", "Temps écoulé");
  el(box, "p", "Clôture en cours. Seules les réponses enregistrées à temps sont retenues.");
  dirty = submitting = false;
  // A transport timeout may have exhausted its retries while offline.
  if (failed) pending = null;
  clearFailure();
  // Let an already dispatched save or submission reach the server first.
  if (!pending) send();
  return false;
}

function tick() {
  if (!live()) return;
  const seconds = Math.ceil(remaining() / 1000);
  const text = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map(pad).join(":");
  const label = seconds <= 540 ? "Temps de relecture conseillé" : seconds <= 900 ? "Dernières 15 minutes" : "Temps restant";
  if ($("timeLabel").textContent !== label) $("timeLabel").textContent = label;
  for (const node of document.querySelectorAll("#clock, .time")) {
    if (node.textContent !== text) node.textContent = text;
    node.classList.toggle("urgent", seconds <= 900);
  }
  if (seconds <= 3 && dirty) send();
}

function post(type, data) {
  window.parent.postMessage({isStreamlitMessage: true, type, ...data},
    !origin || origin === "null" ? "*" : origin);
}

function clearFailure() {
  failed = blocked = false;
  $("alert").textContent = "";
  $("recovery").replaceChildren();
}

function status() {
  const saved = paper.last_event ? "Enregistré à " + dateText(paper.updated_at) : "Sauvegarde automatique";
  const progress = submitting ? "Remise en cours…" : "Enregistrement…";
  const text = failed ? (paper.last_event ? saved : "Sauvegarde non confirmée") :
    (pending || dirty || submitting) ? progress : saved;
  if ($("sync").textContent !== text) $("sync").textContent = text;
  $("save").disabled = !!pending || failed || submitting;
  $("resumeFile").disabled = blocked || submitting;
  $("backup").disabled = submitting && !failed;
  view.inert = submitting;
  if ($("send")) $("send").disabled = submitting || failed || !ready();
}

function fail(message, retry) {
  failed = true;
  submitting = false;
  $("alert").textContent = message;
  $("recovery").replaceChildren();
  button($("recovery"), retry ? "Réessayer l’enregistrement" : "Recharger la version enregistrée", () => {
    if (retry) {
      clearFailure();
      if (pending) deliver();
      else send();
    } else {
      ask("Recharger la version enregistrée ?",
        "La saisie de cet onglet sera remplacée. Télécharge d’abord une sauvegarde de travail si tu veux la conserver.",
        "Recharger", () => adopt(paper));
    }
  });
  status();
  $("alert").scrollIntoView({block: "nearest"});
}

function deliver() {
  const packet = pending;
  packet.delivery = (packet.delivery || 0) + 1;
  clearTimeout(ackTimer);
  ackTimer = setTimeout(() => {
    if (pending !== packet) return;
    if (expired && packet.action !== "expire") {
      pending = null;
      send();
    } else if (packet.delivery < 2) {
      deliver(); // same event: a lost receipt must never apply a change twice
    } else {
      fail("Accusé de réception manquant. Garde cet onglet ouvert et réessaie.", true);
      if (packet.action === "submit") {
        submitting = true;
        status();
      }
    }
  }, 10000);
  post("streamlit:setComponentValue", {value: packet, dataType: "json"});
  status();
}

function send() {
  if (failed || pending || !paper) return;
  if (!expired && !live()) return;
  if (!dirty && !submitting && !expired) return;
  clearTimeout(debounce);
  clearTimeout(maxWait);
  maxWait = null;
  // A voluntary submission drains the latest save before the terminal event.
  const action = expired ? "expire" : dirty ? "save" : "submit";
  pending = {
    copy: paper.id, event: crypto.randomUUID(), version: paper.version, action,
    answers: expired ? {} : {...answers}, scratch: action === "save" ? {...scratch} : {},
    position, flags: action === "save" ? [...flags] : [], filter,
  };
  dirty = false;
  deliver();
}

function changed(immediate = false) {
  if (blocked || submitting || !live()) return;
  dirty = true;
  status();
  if (immediate || remaining() <= 3000) return send();
  clearTimeout(debounce);
  debounce = setTimeout(send, 600);
  // A continuous typing session must not indefinitely postpone persistence.
  if (!maxWait) maxWait = setTimeout(send, 4000);
}

function adopt(p) {
  clearTimeout(ackTimer);
  clearTimeout(debounce);
  clearTimeout(maxWait);
  pending = maxWait = null;
  review = expanded = submitting = dirty = expired = false;
  paper = p;
  numbers = p.questions.map(q => q.number);
  answers = {...p.answers};
  scratch = {...p.scratch};
  position = p.position || 1;
  flags = new Set(p.flags);
  filter = p.filter || "all";
  clearFailure();
  $("work").hidden = false;
  if (live()) render();
}

function receive(p, failure) {
  const fresh = !paper || p.id !== paper.id;
  const estimate = performance.now() + 1000 * (p.deadline - p.server_now);
  endTime = fresh ? estimate : Math.min(endTime, estimate);
  if (fresh) return adopt(p);
  const rejected = pending && failure?.id === pending.event;
  // A failed host database read can carry the fragment's *initial* snapshot.
  // Show the error without rolling the latest confirmed revision back.
  if (p.version < paper.version) {
    if (!rejected) return;
    p = paper;
  }
  const ack = pending && p.last_event === pending.event;
  if (ack || rejected || p.version > paper.version) {
    const action = pending?.action;
    pending = null;
    clearTimeout(ackTimer);
    paper = p;
    clearFailure();
    if (expired || !live()) {
      if (action === "expire") fail("Clôture non confirmée. Réessaie pour obtenir le reçu.", true);
      else send();
      return;
    }
    if (!ack) {
      dirty = true;
      blocked = !rejected || !failure.retry;
      if (blocked) {
        $("dialog").close();
        render();
      }
      fail(rejected ? failure.message :
        "Cette copie a changé dans un autre onglet. Ta saisie reste ici et ne sera pas écrasée.", !blocked);
    } else {
      status();
      send();
    }
  } else tick();
}

window.addEventListener("message", e => {
  if (e.source !== window.parent || e.data?.type !== "streamlit:render" || (origin && origin !== e.origin)) return;
  const {paper: p, failure} = e.data.args || {};
  if (!p || !Array.isArray(p.questions) || !Number.isFinite(p.deadline) || !Number.isFinite(p.server_now)) return;
  origin = e.origin;
  receive(p, failure);
});

// Work files are private V2 backups, not submitted copies. Neither imported
// metadata nor a client-supplied timestamp can choose a paper or reset time.
const millis = seconds => Math.round(seconds * 1000);

function backup() {
  if (!live()) return;
  ask("Sauvegarde de travail privée",
    "Ce fichier non chiffré contient aussi tes brouillons. Garde-le pour toi. Il ne remplace ni l’enregistrement sur le serveur ni la remise. Le temps continue.",
    "Télécharger", () => {
      const state = {
        test: false, code: paper.id, session: paper.exam_id, id: paper.id,
        start: millis(paper.started_at), end: millis(paper.deadline), stop: 0, i: position - 1,
        a: numbers.map(n => answers[n] || ""), d: numbers.map(n => scratch[n] || ""),
        f: numbers.map(n => flags.has(n)),
      };
      const packet = {schema: "qa.cdpo.travail.v1", subject_hash: paper.subject_hash, state};
      const link = document.createElement("a");
      link.download = ("PRIVE_" + paper.exam_id + "_" + paper.id).replace(/[^a-zA-Z0-9_-]/g, "_") + ".json";
      link.href = URL.createObjectURL(new Blob([JSON.stringify(packet, null, 2)], {type: "application/json"}));
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    });
}

function validBackup(data) {
  const z = data?.state;
  const arrayOf = (arr, valid) => Array.isArray(arr) && arr.length === numbers.length && arr.every(valid);
  const text = v => typeof v === "string" && v.length <= MAX_CHARS && !/[\x00\ud800-\udfff]/u.test(v);
  return data?.schema === "qa.cdpo.travail.v1" && data.subject_hash === paper.subject_hash &&
    z && z.test === false && z.code === paper.id && z.id === paper.id && z.session === paper.exam_id &&
    z.start === millis(paper.started_at) && z.end === millis(paper.deadline) && z.stop === 0 &&
    Number.isInteger(z.i) && numbers.includes(z.i + 1) && arrayOf(z.a, text) && arrayOf(z.d, text) &&
    arrayOf(z.f, flag => typeof flag === "boolean");
}

async function restoreBackup() {
  $("fileAlert").textContent = "";
  const file = $("backupFile").files[0];
  $("backupFile").value = "";
  if (!file || !live() || blocked || submitting) return;
  try {
    // Includes JSON escaping (up to 6 bytes per allowed character).
    if (file.size > 18 * 1024 * 1024) throw new Error();
    const data = JSON.parse(await file.text());
    if (!live() || blocked || submitting) return;
    if (!validBackup(data)) throw new Error();
    const z = data.state;
    ask("Reprendre cette sauvegarde ?",
      "Même si le fichier est plus ancien, ses réponses, brouillons et repères remplaceront la saisie actuelle et seront enregistrés sur le serveur. L’échéance reste le " +
        new Date(z.end).toLocaleString("fr-FR") + ".",
      "Remplacer et reprendre", () => {
        if (blocked || submitting || !validBackup(data)) return;
        answers = {};
        scratch = {};
        flags.clear();
        numbers.forEach(n => {
          answers[n] = z.a[n - 1];
          scratch[n] = z.d[n - 1];
          if (z.f[n - 1]) flags.add(n);
        });
        if (!failed) $("alert").textContent = "";
        visit(z.i + 1, "all");
      });
  } catch {
    $("fileAlert").textContent = "Fichier incompatible. Sélectionne une sauvegarde de travail privée de cette tentative, avant son échéance.";
  }
}

function matches(n) {
  switch (filter) {
    case "flagged": return flags.has(n);
    case "empty": return !written(n);
    case "draft": return notesOnly(n);
    case "answered": return written(n);
    default: return true;
  }
}

function focusPage() {
  view.querySelector("h1, h2")?.focus({preventScroll: true});
  document.querySelector("header").scrollIntoView({block: "start"});
}

function visit(n, mode = filter) {
  if (!live() || submitting) return;
  position = n;
  filter = mode;
  review = false;
  render();
  changed(true);
  focusPage();
}

function showReview() {
  if (!live()) return;
  review = true;
  render();
  send();
  focusPage();
}

function pickFilter(mode) {
  if (!live()) return;
  filter = mode;
  const first = numbers.find(matches);
  if (review) return visit(first, mode);
  const wasOpen = $("side").classList.contains("show");
  if (first && !matches(position)) {
    position = first;
    render();
  } else map();
  if (wasOpen) {
    $("side").classList.add("show");
    $("mob").setAttribute("aria-expanded", "true");
  }
  changed(true);
  $("filter").focus();
}

function map() {
  const side = $("side");
  side.replaceChildren();
  const total = numbers.length;
  const count = numbers.filter(written).length;
  el(side, "b", "Parcours　" + count + " / " + total);
  const progress = el(side, "progress");
  progress.max = total;
  progress.value = count;
  progress.setAttribute("aria-label", "Réponses rédigées");
  el(side, "small", (total - count) + " sans réponse · " + flags.size + " à revoir");
  const select = el(side, "select", null, "", "filter");
  select.setAttribute("aria-label", "Filtrer le parcours");
  for (const [value, label] of Object.entries(FILTERS)) el(select, "option", label).value = value;
  select.value = filter;
  select.onchange = () => pickFilter(select.value);
  const grid = el(side, "div", null, "grid");
  const pool = numbers.filter(matches);
  for (const n of pool) {
    const writtenHere = written(n), notes = notesOnly(n);
    const item = button(grid, pad(n), () => visit(n), writtenHere ? "ok" : notes ? "draft" : "");
    item.dataset.question = n;
    item.setAttribute("aria-label", "Question " + n + (flags.has(n) ? ", à revoir" : "") +
      (writtenHere ? ", réponse rédigée" : notes ? ", brouillon seul" : ", sans réponse"));
    if (position === n) item.setAttribute("aria-current", "step");
    item.classList.toggle("marked", flags.has(n));
    el(item, "b", (flags.has(n) ? "⚑ " : "") + (writtenHere ? "✓" : notes ? "B" : "—"));
  }
  if (!pool.length) el(side, "p", "Aucune question dans ce filtre.", "muted");
  el(side, "div", "✓　Réponse saisie\nB　Brouillon seul\n—　Sans réponse\n⚑　À revoir", "legend");
  if (filter !== "all") button(side, "Tout afficher", () => pickFilter("all"));
  button(side, "Relecture et remise", showReview, "primary");
  const nav = $("nav");
  nav.replaceChildren();
  const prev = pool.filter(n => n < position).pop(), next = pool.find(n => n > position);
  button(nav, "← Précédente", () => visit(prev)).disabled = !prev;
  el(nav, "small", "", "time push").setAttribute("aria-label", "Temps restant");
  button(nav, next ? "Suivante →" : "Relecture", next ? () => visit(next) : showReview, "primary");
  tick();
}

function transfer() {
  if (blocked || !live() || !scratch[position]?.trim()) return;
  const append = () => {
    const answer = $("answer");
    const text = (answer.value ? answer.value + "\n\n" : "") + scratch[position];
    if (text.length > MAX_CHARS) {
      $("alert").textContent = "Le texte est trop long. Raccourcis-le avant d’ajouter le brouillon.";
      return;
    }
    answer.value = text;
    answer.dispatchEvent(new Event("input"));
    answer.focus();
  };
  if (written(position)) {
    ask("Ajouter le brouillon ?", "Le texte sera ajouté à la fin de la réponse sans effacer le contenu actuel.", "Ajouter", append);
  } else append();
}

function syncQuestion(refreshMap) {
  const n = position;
  const marked = flags.has(n);
  $("flag").textContent = marked ? "⚑ Retirer le repère" : "⚐ À revoir";
  $("flag").classList.toggle("marked", marked);
  $("flag").setAttribute("aria-pressed", String(marked));
  $("dw").textContent = wordCount(scratch[n]);
  $("transfer").disabled = blocked || !scratch[n]?.trim();
  $("reminder").hidden = !notesOnly(n);
  const limit = paper.limits[n - 1];
  $("aw").textContent = (limit ? words(answers[n]) + " / " + limit + " mots" : wordCount(answers[n]) + " · sans limite") +
    (tooLong(n) ? " · Limite dépassée" : "");
  $("aw").classList.toggle("warning", tooLong(n));
  if (refreshMap) map();
}

function field(parent, id, values, rows) {
  const text = el(parent, "textarea", null, "", id);
  text.autocomplete = "off";
  text.maxLength = MAX_CHARS;
  text.rows = rows;
  text.readOnly = blocked;
  text.value = values[position] || "";
  text.oninput = () => {
    if (blocked || !live()) return;
    const prev = written(position), notes = notesOnly(position);
    values[position] = text.value;
    changed();
    syncQuestion(prev !== written(position) || notes !== notesOnly(position));
  };
  return text;
}

function questionScreen() {
  const n = position;
  const q = paper.questions[n - 1];
  const columns = el(view, "div", null, "columns");
  el(columns, "aside", null, "", "side").setAttribute("aria-label", "Parcours");
  const card = el(columns, "article");
  const heading = el(card, "div", null, "row");
  el(heading, "span", q.domain + "　/　Question " + pad(n) + " sur " + numbers.length, "tag");
  button(heading, "", () => {
    if (blocked || !live()) return;
    if (flags.has(n)) flags.delete(n);
    else flags.add(n);
    syncQuestion(true);
    changed(true);
  }, "push", "flag").disabled = blocked;
  el(card, "h2", q.title).tabIndex = -1;
  const row = el(card, "div", null, "row");
  el(row, "span", q.points + " points", "badge ok");
  el(row, "small", "Repère · " + q.suggested_minutes + " min");
  const focus = button(row, "", () => {
    expanded = !expanded;
    layout();
    $("answer").focus();
  }, "mini push", "focus");
  function layout() {
    $("desk").classList.toggle("focus", expanded);
    $("answer").rows = expanded ? 21 : 13;
    focus.textContent = expanded ? "Vue standard" : "Agrandir la rédaction";
    focus.setAttribute("aria-pressed", String(expanded));
  }
  const desk = el(card, "div", null, "desk", "desk");
  const left = el(desk, "div", null, "left");
  const situation = el(left, "details", null, "statement");
  situation.open = true;
  el(situation, "summary", "Exposé de la situation");
  el(situation, "p", q.context);
  el(left, "div", "Travail demandé", "tag");
  el(left, "p", q.task, "ask");
  const compose = el(desk, "div", null, "", "compose");
  const notes = el(compose, "details", null, "scratch pad");
  notes.open = !written(n);
  el(el(notes, "summary", "Brouillon privé · "), "span", "", "", "dw");
  el(notes, "p", "Ces notes ne figurent pas dans la copie remise.", "muted");
  const draft = field(notes, "draft", scratch, 3);
  draft.setAttribute("aria-label", "Brouillon privé");
  draft.placeholder = "Notes, plan, points à vérifier…";
  button(notes, "Ajouter à ma réponse", transfer, "mini", "transfer");
  el(compose, "label", "Réponse à remettre").htmlFor = "answer";
  const answer = field(compose, "answer", answers, 13);
  answer.setAttribute("aria-describedby", "aw reminder");
  answer.placeholder = "Rédige ici ta réponse définitive…";
  el(compose, "small", "", "", "aw");
  el(compose, "div", "Tu as seulement écrit dans le brouillon. Aucune réponse ne sera remise pour cette question tant que la zone de réponse reste vide.", "warn", "reminder");
  el(card, "nav", null, "actions", "nav").setAttribute("aria-label", "Navigation par question");
  button(el(card, "div", null, "row pad"), "Relecture et remise", showReview, "mini", "review");
  layout();
  syncQuestion(true);
}

function confirmSubmission() {
  if (!live() || failed || submitting || !ready()) return;
  ask("Remettre la copie ?",
    "Les " + numbers.length + " réponses seront verrouillées. Il reste " + flags.size +
    " question(s) à revoir. Les brouillons et les repères seront effacés de la copie en ligne.",
    "Confirmer la remise", () => {
      if (failed || submitting || !ready()) return;
      submitting = true;
      status();
      send();
    });
}

function reviewScreen() {
  const count = numbers.filter(written).length;
  const notes = numbers.filter(notesOnly).length;
  const card = el(view, "article", null, "wrap");
  const heading = el(card, "div", null, "row");
  el(heading, "span", "Relecture · Temps toujours décompté", "tag");
  el(heading, "span", "", "time push").setAttribute("aria-label", "Temps restant");
  el(card, "h1", count + " réponses sur " + numbers.length).tabIndex = -1;
  el(card, "p", flags.size + " question(s) à revoir. Choisis une ligne pour reprendre ta rédaction.");
  if (notes) el(card, "div", notes + " question(s) avec un brouillon seul. Ces notes seront exclues de la copie.", "warn");
  for (const n of numbers) {
    const q = paper.questions[n - 1];
    const row = button(card, "", () => visit(n, "all"), flags.has(n) ? "review marked" : "review");
    el(row, "span", pad(n));
    el(row, "span", (flags.has(n) ? "⚑ À revoir · " : "") + q.title);
    const state = tooLong(n) ? "Limite dépassée" : written(n) ? wordCount(answers[n]) :
      notesOnly(n) ? "Brouillon seul" : "Sans réponse";
    el(row, "small", state + "　·　" + q.points + " pts", tooLong(n) ? "warning" : "");
  }
  const texts = el(card, "details", null, "note");
  el(texts, "summary", "Relire les textes qui seront remis");
  for (const n of numbers) {
    el(texts, "h3", pad(n) + " · " + paper.questions[n - 1].title);
    el(texts, "div", written(n) ? answers[n] : "Sans réponse", "copy");
  }
  if (count < numbers.length) el(card, "div",
    "La remise volontaire nécessite " + numbers.length +
    " réponses. À l’échéance, les réponses enregistrées seront figées, même si la copie est incomplète.", "warn");
  if (numbers.some(tooLong)) el(card, "div", "Raccourcis les réponses qui dépassent la limite de mots.", "warn");
  const actions = el(card, "div", null, "actions");
  button(actions, "Retour", () => visit(position, "all"));
  if (count < numbers.length) button(actions, "Compléter", () => pickFilter("empty"));
  button(actions, "Remettre ma copie", confirmSubmission, "primary push", "send");
}

function render() {
  view.replaceChildren();
  $("mob").hidden = review;
  $("mob").setAttribute("aria-expanded", "false");
  if (review) reviewScreen();
  else questionScreen();
  status();
  tick();
}

$("save").onclick = () => changed(true);
$("backup").onclick = backup;
$("resumeFile").onclick = () => $("backupFile").click();
$("backupFile").onchange = restoreBackup;
$("mob").onclick = () => {
  const show = $("side").classList.toggle("show");
  $("mob").setAttribute("aria-expanded", String(show));
  if (show) $("filter").focus();
};
document.addEventListener("visibilitychange", () => {
  tick();
  if (document.hidden && dirty) send();
});
window.addEventListener("focus", tick);
window.addEventListener("beforeunload", e => {
  if (!expired && (dirty || pending)) {
    e.preventDefault();
    e.returnValue = "";
  }
});
setInterval(tick, 250);
new ResizeObserver(() => {
  post("streamlit:setFrameHeight", {height: Math.ceil(document.body.getBoundingClientRect().height) + 2});
}).observe(document.body);
post("streamlit:componentReady", {apiVersion: 1});
