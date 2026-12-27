"use strict";

const root = document.getElementById("player");
const labels = {
  single: "Choix unique", true_false: "Vrai ou faux", match: "Association",
  multiple: "Sélection multiple", sort: "Tri de cartes",
  order: "Remise en ordre", fill: "Texte à compléter", image: "Image cliquable",
  scenario: "Scénario à décisions",
};

let args;
let questions = [];
let state;
let draftKey;
let parentOrigin;
let activeSlot = null;
let pending = false;
let submissionSequence = 0;
let contextOpen = null;
let sync = null;

function element(tag, css = "", text) {
  const node = document.createElement(tag);
  if (css) node.className = css;
  if (text !== undefined) node.textContent = text;
  return node;
}

// Support the trainer's inline formatting. The source is always added as text.
function formatted(node, value) {
  const text = String(value ?? "");
  const tokens = /\*\*([^*\n]+)\*\*|:(small|yellow-background|blue-background|green-background|red-background|orange-background|violet-background)\[([^\]\n]+)\]/gu;
  let end = 0;
  for (const token of text.matchAll(tokens)) {
    node.append(text.slice(end, token.index));
    if (token[1]) node.append(element("strong", "", token[1]));
    else if (token[2] === "small") node.append(element("small", "", token[3]));
    else node.append(element("mark", "mark-" + token[2].split("-")[0], token[3]));
    end = token.index + token[0].length;
  }
  node.append(text.slice(end));
  return node;
}

function control(label, onClick, data, css = "") {
  const button = element("button", "control " + css, label);
  button.type = "button";
  Object.assign(button.dataset, data);
  button.addEventListener("click", onClick);
  return button;
}

function option(label, selected, mark, onClick, data) {
  const button = control("", onClick, data, "choice qa19-option");
  button.setAttribute("aria-pressed", String(selected));
  const symbol = element("span", "marker", selected ? "✓" : mark);
  symbol.setAttribute("aria-hidden", "true");
  button.append(symbol, formatted(element("span", "answer-text"), label));
  return button;
}

function newState() {
  return {screen: "question", index: 0, answers: questions.map(() => ({unknown: false, values: []}))};
}

function restore() {
  const initial = newState();
  if (args.preview) return initial;
  // A restored server attempt always takes priority over tab-local state.
  if (args.resume) {
    initial.index = args.resume.position;
    initial.answers = initial.answers.map((empty, i) => args.resume.entries[i] ?? empty);
    return initial;
  }
  try {
    const saved = JSON.parse(sessionStorage.getItem(draftKey));
    if (saved && ["question", "review"].includes(saved.screen) && Number.isInteger(saved.index)
        && saved.index >= 0 && saved.index < questions.length && saved.answers?.length === questions.length
        && saved.answers.every(a => a && typeof a.unknown === "boolean" && Array.isArray(a.values))) {
      return saved;
    }
  } catch { /* Draft storage may be unavailable in an embedded browser. */ }
  return initial;
}

// Single-flight queue: the learner can navigate and edit during a save. Only
// changed answers are sent; a later selection wins within a coalesced batch.
function saveStatus() {
  const bar = root.querySelector(".save-bar");
  if (!sync || !bar) return;
  const label = bar.querySelector(".save-status");
  label.classList.toggle("alert", Boolean(sync.error));
  label.textContent = sync.error || (sync.intent || sync.flight || Object.keys(sync.dirty).length
    ? "Enregistrement…" : sync.revision ? "Progression enregistrée" : "Sauvegarde automatique");
  bar.querySelector("[data-retry]").hidden = !sync.error || sync.conflict;
  const leave = bar.querySelector("[data-leave]");
  leave.textContent = sync.conflict ? "Revenir au menu" : "Quitter et reprendre plus tard";
  leave.disabled = !sync.conflict && Boolean(sync.intent || sync.error || pending);
  for (const child of root.children) {
    if (child !== bar) child.inert = Boolean(sync.intent || sync.conflict || pending);
  }
}

function pauseSave(message) {
  // A delayed leave might already have succeeded. Do not allow fresh answers
  // until the host confirms a failure or takes the learner back to the menu.
  if (sync.flight?.action !== "leave") sync.intent = null;
  sync.error = message;
  saveStatus();
}

function sendFlight() {
  // A lost transport acknowledgement can be replayed with the original
  // request ID but a distinct Streamlit component value. Never infer success.
  const packet = sync.flight;
  packet.delivery++;
  sync.error = "";
  clearTimeout(sync.timeout);
  sync.timeout = setTimeout(() => {
    if (packet.delivery < 2) sendFlight();
    else pauseSave("Sauvegarde non confirmée. Garde cet onglet ouvert.");
  }, 12000);
  post("streamlit:setComponentValue", {dataType: "json", value: packet});
  saveStatus();
}

function flush() {
  if (!sync || sync.flight || sync.error || pending) return;
  const changed = Object.keys(sync.dirty);
  if (!changed.length && !sync.retryPosition && sync.intent !== "leave") {
    if (sync.intent === "submit") {
      sync.intent = null;
      submitAnswers(root.querySelector('[data-action="submit"]'));
    }
    return;
  }
  let position = state.index;
  const leaving = sync.intent === "leave";
  if (!leaving && changed.includes(String(position)) && isComplete(questions[position], state.answers[position])) {
    const next = state.answers.findIndex((a, i) => !isComplete(questions[i], a));
    if (next !== -1) position = next;
  }
  sync.flight = {
    action: leaving ? "leave" : "save", request: crypto.getRandomValues(new Uint32Array(4)).join("-"), delivery: 0,
    attempt_id: args.attempt_id, version: args.version, revision: sync.revision,
    position, changes: sync.dirty,
  };
  sync.dirty = {};
  sync.retryPosition = false;
  sendFlight();
}

function acknowledge(receipt) {
  if (!sync?.flight || receipt?.request !== sync.flight.request) return;
  clearTimeout(sync.timeout);
  const sent = sync.flight;
  sync.flight = null;
  if (receipt.error) {
    sync.dirty = {...sent.changes, ...sync.dirty};
    sync.retryPosition = true;
    sync.conflict = Boolean(receipt.conflict);
    pauseSave(receipt.error);
    if (!sync.conflict && !sync.retried) {
      sync.retried = true;
      sync.timer = setTimeout(retrySave, 1800);
    }
    return;
  }
  sync.retried = false;
  sync.error = "";
  sync.revision = receipt.revision;
  flush();
  saveStatus();
}

function retrySave() {
  clearTimeout(sync.timer);
  sync.error = "";
  if (sync.flight) sendFlight();
  else flush();
  saveStatus();
}

function drainThen(action) {
  if (sync.intent || sync.conflict || pending) return;
  sync.intent = action;
  if (sync.error) return retrySave();
  clearTimeout(sync.timer);
  flush();
  saveStatus();
}

function saveBar() {
  const bar = element("div", "save-bar");
  const status = element("span", "save-status");
  status.setAttribute("role", "status");
  bar.append(status, control("Réessayer", retrySave, {retry: ""}),
    control("Quitter et reprendre plus tard", () => {
      if (!sync.conflict) return drainThen("leave");
      post("streamlit:setComponentValue", {dataType: "json", value: {
        action: "reopen", attempt_id: args.attempt_id, version: args.version,
        request: crypto.getRandomValues(new Uint32Array(4)).join("-"),
      }});
    }, {leave: ""}));
  return bar;
}

function persist(changed = false) {
  if (sync) {
    if (changed) sync.dirty[state.index] = state.answers[state.index];
    if (!sync.error) {
      clearTimeout(sync.timer);
      if (changed) sync.timer = setTimeout(flush, 230);
      else flush();
    }
  } else if (!args.preview) {
    try { sessionStorage.setItem(draftKey, JSON.stringify(state)); } catch {}
  }
}

function scenarioPath(q, values) {
  let current = q.start;
  const steps = [];
  for (const id of values) {
    const node = q.nodes.find(item => item.id === current);
    const choice = node?.choices.find(item => item.id === id);
    if (!choice) break;
    steps.push({node, choice});
    current = choice.next;
  }
  return {steps, current};
}

function isComplete(q, answer) {
  if (answer.unknown) return true;
  const v = answer.values;
  if (q.mode === "scenario") {
    const path = scenarioPath(q, v);
    return path.current === "END" && path.steps.length === v.length;
  }
  if (q.mode === "image") {
    return v.length === q.needed && v.every(p => p && Number.isFinite(p.x) && Number.isFinite(p.y)
      && p.x >= 0 && p.x <= 100 && p.y >= 0 && p.y <= 100);
  }
  const size = {multiple: q.needed, sort: q.rows?.length, match: q.rows?.length,
    order: q.options?.length, fill: q.slots}[q.mode] ?? 1;
  return v.length === size && (q.mode === "sort" || new Set(v).size === size)
    && Array.from(v).every(i => Number.isInteger(i) && i >= 0 && i < q.options.length);
}

function answeredCount() {
  return state.answers.filter((answer, i) => isComplete(questions[i], answer)).length;
}

function focusOn(selector, scroll = false) {
  const target = root.querySelector(selector);
  target?.focus({preventScroll: true});
  if (target && scroll) target.scrollIntoView({block: "start", behavior: "instant"});
}

function navigate(screen, index = state.index) {
  state.screen = screen;
  state.index = index;
  activeSlot = null;
  contextOpen = null;
  pending = false;
  persist();
  render();
  focusOn("[data-heading]", true);
}

function setValues(values, focus) {
  state.answers[state.index] = {unknown: false, values};
  persist(true);
  render();
  if (focus) focusOn(focus);
}

function listOfChoices(q, answer) {
  const multi = q.mode === "multiple";
  const list = element("div", multi ? "list qa19-options multi" : "list qa19-options");
  if (multi) {
    list.append(element("p", "instruction",
      "Sélectionne " + q.needed + " propositions. Pour changer un choix, décoche-le d’abord."));
  }
  q.options.forEach((text, i) => {
    const selected = answer.values.includes(i);
    const pick = option(text, selected, "", () => {
      const values = !multi ? [i] : selected ? answer.values.filter(v => v !== i) : [...answer.values, i];
      setValues(values, '[data-choice="' + i + '"]');
    }, {choice: i});
    pick.disabled = multi && !selected && answer.values.length >= q.needed;
    list.append(pick);
  });
  return list;
}

function sortFields(q, answer) {
  const list = element("div", "list");
  list.append(element("p", "instruction", "Choisis une catégorie par carte. Une catégorie peut servir plusieurs fois."));
  q.rows.forEach((label, row) => {
    const card = element("fieldset", "sortcard");
    const buttons = element("div", "sort-options");
    q.options.forEach((text, i) => {
      const action = "sort-" + row + "-" + i;
      const button = control("", () => {
        // Categories may repeat. Keep unanswered rows explicit, even when
        // the learner starts at the last card.
        const values = q.rows.map((_, n) => n === row ? i : answer.values[n] ?? null);
        setValues(values, '[data-action="' + action + '"]');
      }, {action});
      button.setAttribute("aria-pressed", String(answer.values[row] === i));
      buttons.append(formatted(button, text));
    });
    card.append(formatted(element("legend"), label), buttons);
    list.append(card);
  });
  return list;
}

function slots(q, answer) {
  const container = element("div");
  const count = q.mode === "match" ? q.rows.length : q.slots;
  const names = q.mode === "match" ? q.rows : Array.from({length: count}, (_, i) => "Champ " + (i + 1));
  container.append(element("p", "instruction", q.mode === "match"
    ? "Chaque réponse s’utilise une seule fois. Clique sur une ligne pour modifier ton choix."
    : "Choisis le terme de chaque champ."));
  const list = element("div", "list");
  const firstEmpty = names.findIndex((_, i) => !Number.isInteger(answer.values[i]));
  const opened = activeSlot ?? firstEmpty;
  names.forEach((label, slot) => {
    const panel = element("div", "slot");
    const chosen = answer.values[slot];
    const head = control("", () => {
      activeSlot = slot;
      render();
      focusOn('[data-slot="' + slot + '"]');
    }, {slot}, "slot-button");
    head.setAttribute("aria-expanded", String(opened === slot));
    head.append(formatted(element("strong"), label),
      formatted(element("span", "slot-value"), Number.isInteger(chosen) ? q.options[chosen] : "À compléter"));
    panel.append(head);
    if (opened === slot) {
      const group = element("div", "tokens");
      q.options.forEach((text, i) => {
        const usedBy = answer.values.indexOf(i);
        const token = control("", () => {
          const values = Array.from({length: count}, (_, n) => answer.values[n] ?? null);
          if (usedBy !== -1 && usedBy !== slot) values[usedBy] = values[slot];
          values[slot] = i;
          const empty = values.findIndex(v => v === null);
          activeSlot = empty < 0 ? -1 : empty;
          setValues(values, '[data-slot="' + (empty < 0 ? slot : empty) + '"]');
        }, {value: i}, chosen === i ? "selected" : "");
        token.setAttribute("aria-pressed", String(chosen === i));
        formatted(token, text);
        if (usedBy >= 0 && usedBy !== slot) {
          token.append(element("small", "status", " · associé à " + (usedBy + 1)));
          token.title = "Échanger les deux affectations";
        }
        group.append(token);
      });
      panel.append(group);
    }
    list.append(panel);
  });
  container.append(list);
  return container;
}

function ordering(q, answer) {
  const container = element("div");
  container.append(element("p", "instruction", "Sélectionne les étapes dans l’ordre choisi. Tu peux ensuite les déplacer ou les retirer."));
  const available = element("div", "list qa19-options");
  q.options.forEach((value, i) => {
    if (answer.values.includes(i)) return;
    const add = control("", () => {
      const values = [...answer.values, i];
      setValues(values, values.length < q.options.length ? "[data-add]" : '[data-remove="' + i + '"]');
    }, {add: i}, "choice qa19-option");
    add.append(formatted(element("span", "answer-text"), value));
    available.append(add);
  });
  if (available.childElementCount) container.append(available);
  if (!answer.values.length) return container;
  container.append(element("h3", "", "Ton ordre"));
  const list = element("ol", "order-list");
  answer.values.forEach((value, rank) => {
    const row = element("li", "order-line");
    row.append(element("span", "ordered-number", rank + 1), formatted(element("span", "order-text"), q.options[value]));
    const actions = element("div", "inline-controls");
    for (const [label, delta] of [["Monter", -1], ["Descendre", 1]]) {
      const other = rank + delta;
      if (other < 0 || other >= answer.values.length) continue;
      const move = control(label, () => {
        const reordered = answer.values.slice();
        [reordered[rank], reordered[other]] = [reordered[other], reordered[rank]];
        setValues(reordered, '[data-remove="' + value + '"]');
      }, {move: delta, index: value});
      move.setAttribute("aria-label", label + " : " + q.options[value]);
      actions.append(move);
    }
    const remove = control("Retirer", () => setValues(answer.values.filter(i => i !== value),
      '[data-add="' + value + '"]'), {remove: value});
    remove.setAttribute("aria-label", "Retirer : " + q.options[value]);
    actions.append(remove);
    row.append(actions);
    list.append(row);
  });
  container.append(list);
  return container;
}

function safeImage(url) {
  return typeof url === "string" && /^data:image\/(?:png|webp|jpeg);base64,/.test(url);
}

function imageFields(q, answer) {
  const container = element("div");
  const total = q.needed;
  const placed = answer.values.length;
  // The workshop supplies a transcription for each image region, including
  // details that would otherwise be hard to read on a phone.
  const described = q.zones?.length && q.zones.every(zone => zone.description);
  if (!described || total !== 1) {
    container.append(element("p", "instruction", total === 1 ? "Place un repère sur l’image."
      : "Place " + total + " repères sur l’image."));
  }
  if (!safeImage(q.image)) {
    container.append(element("p", "alert", "L’illustration est indisponible."));
    return container;
  }
  const figure = element("figure");
  const board = element("div", "image-board");
  const img = element("img");
  img.alt = q.alt || "Illustration de l’exercice";
  img.src = q.image;
  const addPoint = (x, y, focus) => {
    if (placed >= total) return;
    setValues([...answer.values, {x, y}], placed + 1 === total ? "[data-point-undo]" : focus);
  };
  const hit = control("", event => {
    if (event.detail === 0) {
      // The named regions below are an exact keyboard alternative to pointing.
      root.querySelector("[data-regions]").open = true;
      return focusOn("[data-zone]");
    }
    const box = img.getBoundingClientRect();
    const percentage = (offset, full) => Math.min(100, Math.max(0, 100 * offset / full));
    addPoint(percentage(event.clientX - box.left, box.width), percentage(event.clientY - box.top, box.height),
      "[data-image-point]");
  }, {imagePoint: ""}, "image-hit");
  hit.className = "image-hit";
  hit.setAttribute("aria-label", "Placer un repère sur l’image ou choisir une zone au clavier");
  hit.disabled = placed >= total;
  board.append(img, hit);
  answer.values.forEach((point, i) => {
    const marker = element("span", "point", i + 1);
    marker.style.left = point.x + "%";
    marker.style.top = point.y + "%";
    marker.setAttribute("aria-hidden", "true");
    board.append(marker);
  });
  figure.append(board);
  if (q.caption) figure.append(formatted(element("figcaption"), q.caption));
  const regions = element("details", "quick-map");
  regions.dataset.regions = "";
  regions.open = Boolean(described);
  regions.append(element("summary", "", described ? "Ou choisis dans la liste" : "Choisir une zone par son intitulé"));
  const group = element("div", "list qa19-options");
  (q.zones || []).forEach((zone, i) => {
    const selected = answer.values.some(p => p.x === zone.x && p.y === zone.y);
    const pick = option(zone.label, selected, String.fromCharCode(65 + i), () => {
      addPoint(zone.x, zone.y, "[data-regions] summary");
    }, {zone: i});
    if (described) pick.querySelector(".answer-text").append(element("span", "zone-description", zone.description));
    pick.disabled = placed >= total || selected;
    group.append(pick);
  });
  regions.append(group);
  if (described) {
    const layout = element("div", "image-layout");
    layout.append(figure, regions);
    container.append(layout);
  } else {
    container.append(figure, regions);
  }
  if (placed) {
    const footer = element("div", "inline-controls");
    footer.append(element("p", "muted", placed + " / " + total + (total === 1 ? " repère placé" : " repères placés")),
      control("Retirer le dernier repère", () => setValues(answer.values.slice(0, -1), "[data-image-point]"),
        {pointUndo: ""}));
    container.append(footer);
  }
  return container;
}

function scenario(q, answer) {
  const container = element("div");
  const {steps, current} = scenarioPath(q, answer.values);
  if (steps.length) {
    const latest = steps[steps.length - 1];
    const result = element("div", "scenario-step qa19-context");
    result.append(element("strong", "", "Décision " + steps.length),
      formatted(element("p"), latest.choice.label));
    if (latest.choice.consequence) result.append(formatted(element("p", "muted"), latest.choice.consequence));
    container.append(result);
  }
  if (current === "END") {
    container.append(element("p", "instruction", "Le scénario est terminé."));
  } else {
    const node = q.nodes.find(item => item.id === current);
    if (node) {
      container.append(formatted(element("p", "scenario-text"), node.prompt));
      const group = element("div", "list qa19-options");
      node.choices.forEach((choice, i) => {
        group.append(option(choice.label, false, String.fromCharCode(65 + i), () =>
          setValues([...answer.values, choice.id], "[data-scenario-undo]"), {scenarioChoice: i}));
      });
      container.append(group);
    }
  }
  if (steps.length) {
    container.append(control("Revenir sur ma dernière décision", () =>
      setValues(answer.values.slice(0, -1), "[data-scenario-choice]"), {scenarioUndo: ""}));
  }
  return container;
}

function answerMap() {
  const box = element("div", "map-grid");
  questions.forEach((question, i) => {
    const answer = state.answers[i];
    let status = "À répondre";
    if (answer.unknown) status = "Je ne sais pas encore";
    else if (isComplete(question, answer)) status = "Répondu";
    else if (answer.values.length) status = "À compléter";
    const tile = control("", () => navigate("question", i), {jump: i}, "tile");
    if (state.screen === "question" && i === state.index) tile.setAttribute("aria-current", "step");
    tile.append(element("strong", "", (i + 1) + " · " + labels[question.mode]), element("span", "status", status));
    tile.setAttribute("aria-label", "Question " + (i + 1) + ", " + labels[question.mode] + ", " + status);
    box.append(tile);
  });
  return box;
}

function appendContext(card, q) {
  if (!q.context) return;
  const text = typeof q.context === "string" ? q.context : q.context.text;
  if (!text) return;
  const details = element("details", "context qa19-context");
  details.open = contextOpen ?? !q.context.collapsed;
  details.append(element("summary", "", q.context.title || "Contexte du cas"), formatted(element("p"), text));
  details.addEventListener("toggle", () => { if (details.isConnected) contextOpen = details.open; });
  card.append(details);
}

function appendIllustration(card, q) {
  const item = q.illustration;
  if (!item || !safeImage(item.url)) return;
  const figure = element("figure", "illustration");
  const img = element("img");
  img.alt = item.alt || "";
  img.src = item.url;
  figure.append(img);
  if (item.caption) figure.append(formatted(element("figcaption"), item.caption));
  card.append(figure);
}

function singlePreview() {
  return args.preview === true && !args.full_preview;
}

function questionScreen() {
  const i = state.index;
  const q = questions[i];
  const answer = state.answers[i];
  const number = singlePreview() ? args.number || i + 1 : i + 1;
  const header = element("header");
  if (!singlePreview()) {
    const tools = element("div", "qa19-tools");
    const map = element("details", "quick-map");
    const counter = element("summary", "qa19-count", "Question " + number + " sur " + questions.length);
    counter.setAttribute("aria-label", counter.textContent + " · Aller à une question");
    map.append(counter, answerMap());
    tools.append(map);
    header.append(tools);
  }
  window.QA19.banner(header, {
    course: args.qa19?.course || "Quiz Formation",
    title: args.qa19?.title || args.title || "Questionnaire",
    position: number,
    total: args.qa19?.total || questions.length,
    preview: args.preview,
  });
  header.tabIndex = -1;
  header.dataset.heading = "";
  root.append(header);
  const card = element("section", "card question-card qa19-sheet");
  card.append(element("p", "qa19-kicker", "Question " + number + " · " + labels[q.mode]));
  appendContext(card, q);
  const heading = formatted(element("h1", "prompt qa19-prompt" + (q.prompt.length > 150 ? " long" : "")), q.prompt);
  card.append(heading);
  appendIllustration(card, q);
  const fields = {single: listOfChoices, true_false: listOfChoices, multiple: listOfChoices,
    sort: sortFields, match: slots, fill: slots,
    order: ordering, image: imageFields, scenario};
  card.append(fields[q.mode](q, answer));
  const unknown = element("div", "unknown");
  const skip = control("Je ne sais pas encore", () => {
    state.answers[i] = {unknown: !answer.unknown, values: []};
    activeSlot = null;
    persist(true);
    render();
    focusOn('[data-action="unknown"]');
  }, {action: "unknown"}, answer.unknown ? "selected" : "");
  skip.classList.add("qa19-option", "qa19-unknown");
  skip.setAttribute("aria-pressed", String(answer.unknown));
  unknown.append(skip);
  card.append(unknown);
  root.append(card);
  if (!singlePreview()) {
    const nav = element("nav", "navigation qa19-controls");
    nav.setAttribute("aria-label", "Navigation entre les questions");
    const previous = control("Précédente", () => navigate("question", i - 1), {action: "previous"}, "qa19-prev");
    previous.disabled = i === 0;
    const last = i === questions.length - 1;
    const next = control(last ? "Revoir mes réponses" : "Suivante", () => {
      if (last) navigate("review");
      else navigate("question", i + 1);
    }, {action: "next"}, "primary qa19-next");
    next.disabled = !isComplete(q, answer);
    nav.append(previous, next);
    root.append(nav);
    if (answeredCount() === questions.length && i < questions.length - 1) {
      root.append(control("Revoir mes réponses", () => navigate("review"), {action: "review"}));
    }
  }
}

function submitAnswers(submit) {
  if (pending) return;
  pending = true;
  submit.disabled = true;
  submit.textContent = "Enregistrement…";
  post("streamlit:setComponentValue", {dataType: "json", value: {
    attempt_id: args.attempt_id, version: args.version, submission: 1, answers: state.answers,
    request: ++submissionSequence, ...(sync ? {revision: sync.revision} : {}),
  }});
  // Success removes this component. Allow another delivery if the host lost
  // the request or the database was temporarily unavailable.
  window.setTimeout(() => {
    if (!submit.isConnected || !pending) return;
    pending = false;
    submit.disabled = false;
    submit.textContent = "Renvoyer mes réponses";
    saveStatus();
  }, 20000);
}

function reviewScreen() {
  const card = element("section", "card qa19-sheet");
  card.append(element("p", "qa19-kicker", args.title || "CDPO"));
  const heading = element("h1", "", "Relire mes réponses");
  heading.tabIndex = -1;
  heading.dataset.heading = "";
  card.append(heading);
  const done = answeredCount();
  const left = questions.length - done;
  card.append(element("p", "muted", done + " / " + questions.length
    + " questions renseignées. Sélectionne une question pour revoir ta réponse."));
  card.append(answerMap());
  const actions = element("div", "navigation");
  if (left) {
    const first = state.answers.findIndex((a, i) => !isComplete(questions[i], a));
    actions.append(control("Aller à la première question à compléter", () =>
      navigate("question", first), {action: "unfinished"}, "primary"));
  } else if (args.preview) {
    // The trainer's rehearsal never sends answers, even after all 40 questions.
    const close = control("Terminer le test et revenir à l’éditeur", () => {
      close.disabled = true;
      post("streamlit:setComponentValue", {dataType: "json", value: {close_preview: true, version: args.version}});
    }, {action: "finish-preview"}, "primary");
    actions.append(close);
  } else {
    const submit = control(pending ? "Enregistrement…" : "Terminer et voir mon bilan", () => {
      if (sync) drainThen("submit");
      else submitAnswers(submit);
    }, {action: "submit"}, "primary");
    submit.disabled = pending;
    actions.append(submit);
  }
  card.append(actions);
  root.append(card);
}

function render() {
  root.replaceChildren();
  if (state.screen === "review" && !singlePreview()) reviewScreen();
  else questionScreen();
  if (sync) root.append(saveBar());
  saveStatus();
}

function post(type, data) {
  window.parent.postMessage({isStreamlitMessage: true, type, ...data}, parentOrigin || "*");
}

window.addEventListener("message", event => {
  if (event.source !== window.parent || event.data?.type !== "streamlit:render") return;
  parentOrigin = event.origin;
  const next = event.data.args;
  if (!Array.isArray(next?.questions) || !next.questions.length) return;
  const key = JSON.stringify([next.resume ? "quiz-resume" : "cdpo-domain-1",
    next.scope, next.attempt_id, next.version, next.preview, next.full_preview, next.number]);
  // Streamlit also sends render on frame resize, including when a native
  // disclosure opens. Keep the existing DOM, focus and pending submission.
  if (draftKey === key && args.title === next.title) {
    acknowledge(next.resume);
    return;
  }
  args = next;
  document.title = next.title || "Quiz · QA Services";
  questions = next.questions;
  if (draftKey !== key) {
    draftKey = key;
    clearTimeout(sync?.timer);
    clearTimeout(sync?.timeout);
    sync = args.resume && !args.preview ? {
      revision: args.resume.revision, dirty: {}, conflict: args.resume.conflict,
      error: args.resume.conflict ? args.resume.error : "",
    } : null;
    state = restore();
    contextOpen = null;
    activeSlot = null;
    pending = false;
  }
  render();
});
new ResizeObserver(() => {
  post("streamlit:setFrameHeight", {height: Math.ceil(document.body.getBoundingClientRect().height) + 2});
}).observe(document.body);
post("streamlit:componentReady", {apiVersion: 1});
