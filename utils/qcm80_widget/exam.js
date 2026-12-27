"use strict";

// No answer key, score, local draft, or client-defined exam duration.
const $ = id => document.getElementById(id);
const panel = $("panel");
const drawer = $("drawer");
const wide = window.matchMedia("(min-width: 851px)");
const ids = Array.from({length: 80}, (_, i) => i);
const marked = () => ids.filter(i => state.flags.has(i));
const blank = () => ids.filter(i => state.answers[i] == null);
const answered = () => ids.length - blank().length;
const clockText = ms => {
  const s = Math.max(0, Math.ceil(ms / 1000));
  return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60]
    .map(n => String(n).padStart(2, "0")).join(":");
};
const stamp = t => new Date(t * 1000).toLocaleTimeString("fr-FR");
let state, hostOrigin, saveTimer, statusTimer, messageTimer;

function post(type, data) {
  const target = !hostOrigin || hostOrigin === "null" ? "*" : hostOrigin;
  window.parent.postMessage({isStreamlitMessage: true, type, ...data}, target);
}

function say(text) {
  $("speak").textContent = text;
}

function toast(text) {
  clearTimeout(messageTimer);
  $("toast").textContent = text;
  $("toast").hidden = false;
  messageTimer = setTimeout(() => { $("toast").hidden = true; }, 2800);
}

// A resize re-renders Streamlit with previous args. A stale server timestamp
// must never add time, rewind the question or undo an edit awaiting confirmation.
const remaining = () => state.end - performance.now();
function clock() {
  if (!state) return;
  const left = remaining();
  const digits = clockText(left);
  if ($("digits").textContent !== digits) {
    $("digits").textContent = digits;
    if ($("modalClock")) $("modalClock").textContent = digits;
  }
  const label = left <= 0 ? "Temps écoulé" : left <= 60000 ? "Dernière minute"
    : left <= 300000 ? "Moins de 5 min" : left <= 900000 ? "Moins de 15 min" : "Temps restant";
  if ($("timeLabel").textContent !== label) {
    $("timer").classList.toggle("warn", left <= 900000);
    $("timer").classList.toggle("urgent", left <= 300000);
    $("timeLabel").textContent = label;
    say(label);
  }
  if (left <= 0 && !state.expired) {
    state.expired = true;
    hidePanels();
    // Only the server can finalize the last confirmed answers at timeout.
    if (!state.conflict && !state.flight?.terminal) {
      // Abandon an unacknowledged, already timed-out request. Otherwise the
      // queue could stay locked without offering a retry after the deadline.
      if (state.error) state.flight = null;
      state.error = "";
      state.restoreRejected = false;
      state.intent = "expire";
      flush();
    }
    receipt();
  }
}

function active() {
  clock();
  return state && !state.expired && !state.intent && !state.conflict;
}

function updateHistory(items = []) {
  // Only metadata is public. Revisions, answers and the deadline stay with
  // the running attempt until the server confirms the restore request.
  state.checkpoints = [...items].sort((a, b) => b.at - a.at).slice(0, 3);
  const [last] = state.checkpoints;
  $("recent").hidden = !last;
  $("recent").textContent = last ? "Dernier point : " + stamp(last.at) : "";
  $("history").title = last ? "Mes sauvegardes (" + state.checkpoints.length + ")"
    : "Historique des sauvegardes manuelles";
}

function historyReady() {
  return !state.intent && !state.expired && !state.conflict && !state.error &&
    !state.flight && !state.manual && state.version === state.savedVersion;
}

function receipt() {
  const busy = Boolean(state.intent || state.expired || state.conflict);
  const saving = state.flight || state.version !== state.savedVersion;
  $("main").inert = busy;
  $("how").disabled = busy;
  $("save").disabled = Boolean(state.manual || state.flight?.manual);
  $("history").disabled = $("recent").disabled = !historyReady();
  $("leave").disabled = busy;
  $("alertbox").hidden = !state.error;
  $("error").textContent = state.error;
  $("retry").hidden = state.conflict;
  $("retry").textContent = state.restoreRejected ? "Retour à ma copie" : "Réessayer";
  $("back").hidden = !state.conflict;
  $("receipt").classList.toggle("bad", !!state.error);
  $("receipt").querySelector("use").setAttribute("href",
    state.error ? "#i-info" : saving || busy ? "#i-clock" : "#i-good");
  const status = state.restoreRejected ? "Restauration refusée"
    : state.error ? "Enregistrement non confirmé"
    : state.expired ? "Temps écoulé · Remise en cours…"
    : state.intent === "restore" ? "Restauration en cours…"
    : state.intent === "submit" ? "Remise en cours…"
    : saving || state.intent ? "Enregistrement…"
    : state.preview ? "Aperçu sans enregistrement"
    : state.stamp ? "Enregistré à " + state.stamp : "Sauvegarde automatique";
  if ($("auto").textContent !== status) $("auto").textContent = status;
}

// Serialize writes but never block navigation on a normal save. A new snapshot
// captures every later choice, flag and position once the prior revision is known.
function change() {
  state.version++;
  if (!state.flight && !state.error && !saveTimer) {
    saveTimer = setTimeout(flush, 280);
  }
  receipt();
}

function send(action) {
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)),
    b => b.toString(16).padStart(2, "0")).join("");
  const manual = action === "save" && state.manual;
  const terminal = action !== "save" && action !== "restore";
  state.flight = {id, action, version: state.version, manual, terminal};
  state.manual = false;
  clearTimeout(statusTimer);
  statusTimer = setTimeout(() => {
    if (state.flight?.id === id) {
      state.error = "Sans confirmation du serveur. Vérifie ta connexion et réessaie sans quitter.";
      hidePanels();
      receipt();
    }
  }, 16000);
  const value = {action, event_id: id, attempt: state.attempt, revision: state.revision};
  if (action === "restore") value.checkpoint_id = state.restoreId;
  else Object.assign(value, {answers: {...state.answers}, position: state.i, flags: marked(), manual});
  post("streamlit:setComponentValue", {dataType: "json", value});
}

function flush() {
  clearTimeout(saveTimer);
  saveTimer = null;
  if (!state.flight && !state.error && !state.conflict) {
    if (state.intent && !(state.intent === "quit" && state.manual)) send(state.intent);
    else if (state.manual || state.version !== state.savedVersion) send("save");
  }
  receipt();
}

function retry(manual = false) {
  if (state.conflict || !state.error) return;
  if (state.restoreRejected) {
    state.restoreRejected = false;
    state.error = "";
    state.intent = null;
    receipt();
    $("history").focus();
    return;
  }
  // An unacknowledged network write may already have succeeded. Keep the
  // expected revision; never blindly overwrite a more recent server version.
  state.manual = Boolean(manual || state.flight?.manual || state.retryManual || state.manual);
  state.flight = null;
  state.error = "";
  if (state.expired) state.intent = "expire";
  flush();
}

function acknowledge(args) {
  const write = state.flight;
  if (!write || args.ack !== write.id) return;
  clearTimeout(statusTimer);
  state.flight = null;
  if (args.error || args.conflict) {
    hidePanels();
    state.error = args.error || "La copie a changé dans un autre onglet.";
    state.conflict = !!args.conflict;
    state.restoreRejected = write.action === "restore" && !state.conflict && !state.expired;
    state.retryManual = write.manual || state.manual;
    // A failed save needs no second user confirmation to be retried. Never
    // submit instead of retrying a save after a rejected exit or hand-in.
    state.intent = state.expired ? "expire" : state.restoreRejected ? "restore" : null;
    state.manual = false;
    receipt();
    return;
  }
  state.error = "";
  state.retryManual = false;
  state.revision = args.revision;
  state.savedVersion = write.version;
  state.stamp = stamp(args.server_now);
  updateHistory(args.checkpoints);
  if (write.action === "restore") {
    state.answers = {...args.answers};
    state.flags = new Set(args.flags);
    state.i = args.position;
    state.filter = "all";
    state.restoreId = null;
    question();
    if (!state.expired) {
      state.intent = null;
      receipt();
      $("prompt").focus({preventScroll: true});
      $("mast").scrollIntoView({block: "nearest"});
      toast("Sauvegarde restaurée · Question " + (state.i + 1));
    }
  }
  if (write.terminal) {
    // Successful quit, expiry and submission replace the component on host.
    receipt();
    return;
  }
  if (write.manual && !state.intent) {
    toast(state.preview ? "Aperçu : aucune réponse enregistrée en base." : "Sauvegarde confirmée à " + state.stamp);
  }
  flush();
}

function finish(action) {
  if (!active()) return;
  hidePanels();
  if (state.error) {
    $("retry").focus();
    return;
  }
  state.intent = action;
  flush();
}

function dismissSide() {
  if (drawer.open) drawer.close();
  if ($("side").parentNode !== $("sideSlot")) $("sideSlot").append($("side"));
}

function hidePanels() {
  dismissSide();
  if (panel.open) panel.close();
  $("toast").hidden = true;
}

function dialog(title, items) {
  hidePanels();
  $("panelTitle").textContent = title;
  $("details").replaceChildren();
  $("actions").replaceChildren();
  for (const [label, callback, style] of items) {
    const b = node("button", label, "btn " + (style || "secondary"));
    b.onclick = callback;
    $("actions").append(b);
  }
  const reminder = node("p", "Temps restant : ", "small");
  const time = node("strong", clockText(remaining()));
  time.id = "modalClock";
  reminder.append(time);
  $("details").append(reminder);
  panel.showModal();
  panel.scrollTop = 0;
  $("close").focus({preventScroll: true});
  return $("details");
}

function node(tag, label, cls) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (label) el.textContent = label;
  return el;
}

function tile(i, review = false) {
  const choice = state.questions[i].options.findIndex(o => o.key === state.answers[i]);
  const b = node("button", String(i + 1), "tile");
  b.dataset.jump = String(i);
  if (choice >= 0) b.classList.add("answered");
  if (state.flags.has(i)) b.classList.add("marked");
  if (state.i === i && !review) b.setAttribute("aria-current", "true");
  b.title = "Question " + (i + 1) + ", " + (choice >= 0 ? "réponse " + "ABCD"[choice] : "sans réponse")
    + (state.flags.has(i) ? ", à revoir" : "");
  b.setAttribute("aria-label", b.title);
  b.onclick = () => jump(i);
  return b;
}

// One Tab stop per grid, including the lists in the review dialog. Measure
// the actual row length on demand, since dialog tiles wrap at small widths.
function fillGrid(grid, items, review = false) {
  const cells = items.map(i => tile(i, review));
  const initial = Math.max(0, items.indexOf(state.i));
  cells.forEach((b, n) => { b.tabIndex = n === initial ? 0 : -1; });
  grid.replaceChildren(...cells);
  grid.setAttribute("aria-describedby", "gridHint");
  grid.onkeydown = e => {
    const n = cells.indexOf(e.target);
    if (n < 0 || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const width = () => {
      const firstNextRow = cells.findIndex(b => b.offsetTop > cells[0].offsetTop);
      return firstNextRow < 0 ? cells.length : firstNextRow;
    };
    let dest;
    switch (e.key) {
      case "ArrowLeft": dest = n - 1; break;
      case "ArrowRight": dest = n + 1; break;
      case "ArrowUp": dest = n - width(); break;
      case "ArrowDown": dest = n + width(); break;
      case "Home": dest = 0; break;
      case "End": dest = cells.length - 1; break;
      default: return;
    }
    e.preventDefault();
    if (!cells[dest]) return;
    cells[n].tabIndex = -1;
    cells[dest].tabIndex = 0;
    cells[dest].focus();
  };
}

function renderSide() {
  $("numAnswered").textContent = answered();
  $("progress").value = answered();
  $("todoCount").textContent = blank().length;
  $("flagCount").textContent = state.flags.size;
  $("mobileCounts").textContent = answered() + " / 80 · " + state.flags.size + " à revoir";
  for (const b of document.querySelectorAll("[data-tab]")) {
    b.setAttribute("aria-pressed", String(b.dataset.tab === state.filter));
  }
  const items = state.filter === "blank" ? blank() : state.filter === "flags" ? marked() : ids;
  fillGrid($("numbers"), items);
  if (!items.length) {
    const msg = state.filter === "flags" ? "Aucune question marquée." : "Tu as répondu aux 80 questions.";
    const empty = node("div", msg, "empty");
    const reset = node("button", "Afficher les 80 questions", "link");
    reset.onclick = () => $("filter-all").click();
    empty.append(reset);
    $("numbers").append(empty);
  }
}

function paintChoice() {
  const answer = state.answers[state.i];
  document.querySelectorAll("#options input").forEach((input, i) => {
    input.checked = state.questions[state.i].options[i].key === answer;
    input.closest("label").classList.toggle("chosen", input.checked);
  });
  $("clear").disabled = answer == null;
}

function paintFlag() {
  const on = state.flags.has(state.i);
  $("flag").setAttribute("aria-pressed", String(on));
  $("flagText").textContent = on ? "Retirer le repère" : "Marquer la question";
}

// The same limited emphasis syntax as the other readers. All content is text.
function formatted(target, value) {
  const tokens = /\*\*([^*\n]+)\*\*|:(small|yellow-background|blue-background|green-background|red-background|orange-background|violet-background)\[([^\]\n]+)\]/gu;
  let end = 0;
  target.replaceChildren();
  for (const part of value.matchAll(tokens)) {
    target.append(value.slice(end, part.index));
    if (part[1]) target.append(node("strong", part[1]));
    else if (part[2] === "small") target.append(node("small", part[3]));
    else target.append(node("mark", part[3], "mark-" + part[2].split("-")[0]));
    end = part.index + part[0].length;
  }
  target.append(value.slice(end));
}

function question() {
  const q = state.questions[state.i];
  // The gold bar tracks position only. The sidebar counts answers independently.
  window.QA19.banner($("mast"), {
    course: state.qa19?.course || "Quiz Formation",
    title: state.qa19?.title || document.title,
    position: state.i + 1,
    total: state.qa19?.total || state.questions.length,
    preview: state.preview,
  });
  $("number").textContent = state.i + 1;
  // Separate an introductory case from the last question when unambiguous.
  const parts = q.text.trim().match(/^([\s\S]{20,}?[.!])\s+([^.!?\n]+\?)$/u);
  $("context").hidden = !parts;
  formatted($("context"), parts ? parts[1] : "");
  formatted($("prompt"), parts ? parts[2] : q.text);
  // Keep the original three rows and reuse their markup for a real fourth choice.
  // The letter follows the visible position, the submitted key the saved option.
  const rows = $("options");
  if (q.options.length === 4 && rows.childElementCount === 3) {
    const extra = rows.firstElementChild.cloneNode(true);
    extra.querySelector(".letter").textContent = "D";
    extra.querySelector("input").value = "3";
    rows.append(extra);
  } else if (q.options.length === 3 && rows.childElementCount === 4) {
    rows.lastElementChild.remove();
  }
  rows.querySelectorAll(".copy").forEach((el, i) => formatted(el, q.options[i].text));
  paintChoice();
  paintFlag();
  $("prev").disabled = state.i === 0;
  $("next").textContent = state.i === 79 ? "Relire ma copie" : "Suivante";
  renderSide();
}

function jump(i) {
  if (!active() || !ids.includes(i)) return;
  hidePanels();
  if (state.i !== i) {
    state.i = i;
    change();
  }
  question();
  $("prompt").focus({preventScroll: true});
  $("mast").scrollIntoView({block: "nearest"});
  say("Question " + (i + 1) + " sur 80." + (state.flags.has(i) ? " À revoir." : ""));
}

function saveNow() {
  if (!active()) return;
  hidePanels();
  if (state.error) return retry(true);
  state.manual = true;
  flush();
}

function historyDialog() {
  if (!active() || !historyReady()) return;
  const details = dialog("Mes sauvegardes", [
    ["Retour", hidePanels], ["Sauvegarder maintenant", saveNow, "primary"],
  ]);
  details.append(node("p", "Les trois derniers points créés avec « Sauvegarder » sont conservés séparément de la sauvegarde automatique."));
  if (state.preview) details.append(node("p", "Ces points sont limités à cet aperçu.", "small"));
  if (!state.checkpoints.length) {
    details.append(node("p", "Aucun point de reprise manuel pour le moment.", "notice"));
  }
  state.checkpoints.forEach((point, index) => {
    const row = node("div", "", "record");
    const summary = node("div");
    const title = stamp(point.at) + " · Question " + (point.position + 1);
    summary.append(node("b", title), node("small", point.count + " / 80 réponses · " + point.flags_count + " à revoir"));
    const restore = node("button", "Restaurer", "btn secondary");
    restore.dataset.load = String(index);
    restore.setAttribute("aria-label", "Restaurer le point de " + title);
    restore.onclick = () => confirmRestore(point);
    row.append(summary, restore);
    details.append(row);
  });
}

function confirmRestore(point) {
  if (!active() || !historyReady()) return;
  const details = dialog("Restaurer cette sauvegarde ?", [
    ["Annuler", historyDialog], ["Restaurer", () => {
      if (!active() || !historyReady()) return;
      hidePanels();
      state.restoreId = point.id;
      state.intent = "restore";
      flush();
    }, "primary"],
  ]);
  details.append(
    node("p", "Tu retrouveras la question " + (point.position + 1) + " avec les réponses et les repères de " + stamp(point.at) + "."),
    node("p", "Ta progression actuelle sera remplacée. Les changements qui ne figurent dans aucune sauvegarde manuelle seront perdus, même s’ils ont été enregistrés automatiquement.", "notice"),
    node("strong", "Le chronomètre continue sans revenir en arrière.")
  );
}

function review() {
  if (!active()) return;
  const details = dialog("Relire ma copie", [
    ["Continuer", hidePanels], ["Remettre ma copie", confirmEnd, "primary"],
  ]);
  const stats = node("div", "", "stats");
  for (const [amount, title] of [[answered() + " / 80", "Réponses"], [blank().length, "Sans réponse"], [state.flags.size, "À revoir"]]) {
    const entry = node("div", "", title === "À revoir" ? "warm" : "");
    entry.append(node("b", String(amount)), title);
    stats.append(entry);
  }
  details.append(stats, node("p", "Sélectionne un numéro pour revenir à la question."));
  for (const [items, label] of [[marked(), "Questions marquées à revoir"], [blank(), "Questions sans réponse"]]) {
    if (!items.length) continue;
    const numbers = node("div", "", "reviewnums");
    fillGrid(numbers, items, true);
    details.append(node("h3", label), numbers);
  }
  const all = node("details");
  const numbers = node("div", "", "reviewnums");
  fillGrid(numbers, ids, true);
  all.append(node("summary", "Voir les 80 questions"), numbers);
  details.append(all);
}

function confirmEnd() {
  if (!active()) return;
  const details = dialog("Confirmer la remise ?", [
    ["Retour à la relecture", review], ["Confirmer la remise", () => finish("submit"), "primary"],
  ]);
  details.append(node("p", answered() + " réponses sur 80 · " + state.flags.size + " à revoir."));
  const missing = blank().length;
  if (missing) details.append(node("div", missing === 1 ? "Une question restera sans réponse."
    : missing + " questions resteront sans réponse.", "notice"));
  details.append(node("p", state.preview ? "Aperçu : aucune copie ne sera remise."
    : "La copie sera verrouillée. Les réponses marquées seront conservées."));
}

function quit() {
  if (!active()) return;
  const details = dialog("Quitter et reprendre plus tard ?", [
    ["Rester", hidePanels], ["Sauvegarder et quitter", () => finish("quit"), "primary"],
  ]);
  details.append(node("p", state.preview ? "Tu vas quitter l’aperçu. Aucun résultat ne sera enregistré."
    : "Tes choix, tes repères et ta position seront sauvegardés. Le chronomètre continue même si tu quittes. À l’échéance, seules tes réponses enregistrées seront prises en compte."));
}

function help() {
  if (!active()) return;
  const details = dialog("Mode d’emploi", [["Fermer", hidePanels, "primary"]]);
  for (const [title, body] of [
    ["Parcourir les 80 questions", "Sélectionne un numéro pour te déplacer. « Suivante » permet de passer une question sans répondre. Les filtres modifient seulement la grille."],
    ["Marquer sans effacer", "Active le drapeau pour revenir sur une question. Le repère orange ne change pas ton choix. Le vert indique une réponse saisie, pas sa justesse."],
    ["Enregistrer et reprendre", state.preview ? "Les actions sont simulées, sans copie ni résultat enregistré." : "Le serveur enregistre automatiquement tes choix, tes repères et ta position. Pour une sauvegarde immédiate, clique sur « Sauvegarder » et attends la confirmation."],
    ["Retrouver une version", "L’icône d’historique à côté de « Sauvegarder » ouvre les trois derniers points de reprise manuels. Les restaurer ne redonne pas de temps."],
    ["Respecter le temps imparti", "Le temps continue pendant la relecture et après une sortie. À la fin du temps, seules les réponses enregistrées seront prises en compte."],
  ]) details.append(node("h3", title), node("p", body));
}

$("flag").onclick = () => {
  if (!active()) return;
  const i = state.i;
  if (!state.flags.delete(i)) state.flags.add(i);
  change();
  paintFlag();
  renderSide();
  toast("Question " + (i + 1) + (state.flags.has(i) ? " marquée à revoir." : " : repère retiré."));
};
$("options").onchange = e => {
  if (e.target.type !== "radio") return;
  if (!active()) return paintChoice();
  state.answers[state.i] = state.questions[state.i].options[Number(e.target.value)].key;
  change();
  paintChoice();
  renderSide();
};
$("clear").onclick = () => {
  if (!active()) return;
  delete state.answers[state.i];
  change();
  paintChoice();
  renderSide();
  say("Choix effacé.");
};
$("save").onclick = saveNow;
$("recent").onclick = historyDialog;
$("history").onclick = historyDialog;
$("retry").onclick = () => retry();
$("back").onclick = () => {
  if (state.conflict) send("back");
};
$("review").onclick = review;
$("how").onclick = help;
$("leave").onclick = quit;
$("prev").onclick = () => jump(state.i - 1);
$("next").onclick = () => state.i === 79 ? review() : jump(state.i + 1);
$("close").onclick = hidePanels;
$("showSide").onclick = () => {
  if (!active() || wide.matches) return;
  drawer.append($("side"));
  drawer.showModal();
  $("hideSide").focus({preventScroll: true});
  drawer.scrollTop = 0;
};
$("hideSide").onclick = dismissSide;
drawer.addEventListener("cancel", e => { e.preventDefault(); dismissSide(); });
wide.addEventListener("change", () => { if (wide.matches) dismissSide(); });
for (const b of document.querySelectorAll("[data-tab]")) {
  b.onclick = () => {
    if (!active()) return;
    state.filter = b.dataset.tab;
    renderSide();
  };
}

function receive(args) {
  if (!Array.isArray(args?.questions) || args.questions.length !== 80 ||
      !Number.isFinite(args.server_now) || !Number.isFinite(args.deadline)) return;
  const end = performance.now() + 1000 * (args.deadline - args.server_now);
  if (state && state.attempt === args.attempt && state.preview === args.preview) {
    state.end = Math.min(end, state.end);
    if (!state.flight && args.revision === state.revision && args.checkpoints) updateHistory(args.checkpoints);
    clock();
    acknowledge(args);
    return;
  }
  clearTimeout(saveTimer);
  clearTimeout(statusTimer);
  saveTimer = null;
  hidePanels();
  state = {
    attempt: args.attempt, preview: args.preview, questions: args.questions, qa19: args.qa19, end,
    i: args.position, answers: {...args.answers}, flags: new Set(args.flags), filter: "all",
    revision: args.revision, version: 0, savedVersion: 0, flight: null, manual: false,
    error: args.error || "", conflict: !!args.conflict,
  };
  document.title = args.title || "Examen blanc QCM";
  $("footnote").textContent = args.preview ? "Aperçu formateur · Aucun résultat enregistré." : "Le temps continue après une sortie.";
  document.body.hidden = false;
  updateHistory(args.checkpoints);
  question();
  receipt();
  clock();
}

window.addEventListener("message", event => {
  if (event.source !== window.parent || event.data?.type !== "streamlit:render") return;
  if (hostOrigin && hostOrigin !== event.origin) return;
  hostOrigin = event.origin;
  receive(event.data.args);
});
new ResizeObserver(() => {
  if (document.body.hidden) return;
  post("streamlit:setFrameHeight", {height: Math.ceil(document.body.getBoundingClientRect().height) + 2});
}).observe(document.body);
post("streamlit:componentReady", {apiVersion: 1});
setInterval(clock, 400);
document.addEventListener("visibilitychange", () => {
  clock();
  if (state && document.hidden && !state.expired) flush();
});
window.addEventListener("pageshow", clock);
