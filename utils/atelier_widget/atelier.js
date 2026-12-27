"use strict";

// No answer keys are bundled here. Marks arrive from the server only after validation.
const labels = {
  single: "Choix unique", true_false: "Vrai ou faux", multiple: "Sélection multiple", fill: "Texte à compléter",
  match: "Appariement", order: "Remise en ordre", scenario: "Scénario à embranchements",
  sort: "Tri de cartes", image: "Image cliquable", decision: "Mise en situation décisionnelle",
};
const legacy = {
  single_choice: labels.single, fill_blank: labels.fill, true_false: labels.true_false,
  ordering: labels.order, matching: labels.match, image_hotspots: labels.image,
  branching_scenario: labels.scenario,
};
const paper = document.getElementById("paper");
const side = document.getElementById("side");
const footer = document.getElementById("footer");
const nav = document.getElementById("nav");
const formats = document.getElementById("formats");
const summary = document.getElementById("summary");
const banner = document.getElementById("banner");
const jump = document.getElementById("jump");
let args, parentOrigin, scope, pending, timeout, responseKey, failedMark;
let questions = [], drafts = [], marks = {}, decisions = [];
let index = 0, page = "case", error = "";

function el(tag, css = "", text) {
  const node = document.createElement(tag);
  if (css) node.className = css;
  if (text !== undefined) node.textContent = text;
  return node;
}

// Keep edited rich text inert, including in the correction panel.
function rich(node, value) {
  const text = String(value ?? "").replaceAll(" ?", " ?");
  const formats = /\*\*([^*\n]+)\*\*|:(small|yellow-background|blue-background|green-background|red-background|orange-background|violet-background)\[([^\]\n]+)\]/gu;
  let end = 0;
  for (const token of text.matchAll(formats)) {
    node.append(text.slice(end, token.index));
    if (token[1]) node.append(el("strong", "", token[1]));
    else if (token[2] === "small") node.append(el("small", "", token[3]));
    else node.append(el("mark", "mark-" + token[2].split("-")[0], token[3]));
    end = token.index + token[0].length;
  }
  node.append(text.slice(end));
  return node;
}

function button(text, fn, css = "", disabled = false, selected = null) {
  const b = el("button", css, text);
  b.type = "button";
  b.disabled = disabled || Boolean(pending);
  if (selected !== null) b.setAttribute("aria-pressed", String(selected));
  b.addEventListener("click", fn);
  return b;
}

function expandSide(open) {
  side.classList.toggle("show", open);
  nav.setAttribute("aria-expanded", String(open));
}
nav.onclick = () => expandSide(!side.classList.contains("show"));
summary.onclick = () => go("report");
formats.onclick = () => go("formats");
jump.onchange = () => go("case", jump.selectedIndex);

function position(i) {
  return args.preview && questions.length === 1 ? args.number || 1 : i + 1;
}

function showBanner() {
  const total = args.qa19?.total || questions.length;
  window.QA19.banner(banner, {
    course: args.qa19?.course || args.layout.scope || args.layout.domain,
    title: args.qa19?.title || args.layout.heading || args.title,
    position: position(index), total, preview: args.preview,
  });
  jump.replaceChildren(...questions.map((_, i) => new Option("Question " + position(i) + " sur " + total, String(i))));
  if (page === "case") jump.selectedIndex = index;
  else {
    const active = new Option(page === "report" ? "Bilan" : "Formats", "", false, true);
    active.disabled = true;
    jump.append(active);
  }
  jump.disabled = Boolean(pending || failedMark || args.save_error === "conflict" || questions.length === 1);
}

function go(view, next = index) {
  if (pending) return;
  page = view;
  index = next;
  expandSide(false);
  render();
  const heading = paper.querySelector("h1");
  heading.tabIndex = -1;
  heading.focus({preventScroll: true});
  document.querySelector("header").scrollIntoView({block: "start"});
}

function count() {
  return questions.filter((_, i) => marks[i]).length;
}

function menu() {
  const section = el("section");
  const title = el("div", "top");
  const n = count();
  title.append(el("b", "", "Mon parcours"), el("span", "small", n + " / " + questions.length));
  const progress = el("progress");
  progress.setAttribute("aria-label", "Cas validés");
  progress.max = questions.length;
  progress.value = n;
  section.append(title, progress);
  args.layout.chapters.forEach(({title: topic, start, end}, j) => {
    const title = el("p");
    title.append(el("b", "", String(j + 1).padStart(2, "0")), " · " + topic);
    const grid = el("div", "grid");
    for (let i = start; i < end; i++) {
      const mark = marks[i];
      const cls = mark ? (mark.ok ? "pass" : "miss") : drafts[i].length ? "on" : "";
      const b = button(i + 1, () => go("case", i), cls);
      if (page === "case" && index === i) {
        b.classList.add("here");
        b.setAttribute("aria-current", "step");
      }
      b.dataset.case = i + 1;
      b.title = "Cas " + (i + 1) + (mark ? (mark.ok ? " · Réussi" : " · À revoir") : "");
      grid.append(b);
    }
    if (grid.childElementCount) section.append(title, grid);
  });
  const report = button("Voir mon bilan", () => go("report"));
  report.id = "report";
  section.append(el("p", "", "Vert · Réussi   /   Ocre · À revoir"), report);
  const help = el("details", "small");
  help.open = side.querySelector("details")?.open || false;
  help.append(el("summary", "", "Mode d’emploi"),
    el("p", "", "Choisis un numéro pour explorer les activités. Valide chaque réponse pour la verrouiller et obtenir son corrigé."),
    el("p", "", "« Je ne sais pas encore » valide le cas sans réponse. Tu peux relire chaque corrigé dans ton parcours."));
  side.replaceChildren(section, help);
}

function change(next, focus) {
  if (pending || marks[index]) return;
  drafts[index] = next;
  render();
  const target = Array.from(paper.querySelectorAll("[data-pick]")).find(b => b.dataset.pick === focus);
  target?.focus({preventScroll: true});
}

function option(text, badge, active, key, fn, disabled = false, host = paper) {
  const b = button("", fn, active ? "opt on" : "opt", disabled || Boolean(marks[index]), active);
  b.classList.add("qa19-option");
  b.dataset.pick = key;
  b.append(el("span", "", badge), rich(el("div", "wording"), text));
  host.append(b);
  return b;
}

function letter(i) {
  return String.fromCharCode(65 + i);
}

function choices(q, values, hint) {
  hint.textContent = hasDecision(q) ? "Choisis une seule réponse." : "Choisis une réponse.";
  const group = el("div", "qa19-options");
  q.options.forEach((text, i) => {
    const selected = values.includes(i), key = "choice-" + i;
    const b = option(text, letter(i) + ".", selected, key, () => change([i], key), false, group);
    b.dataset.choice = i;
  });
  paper.append(group);
  return values.length === 1;
}

function hasDecision(q) {
  return q.mode === "single" && Boolean(q.decision);
}

function formatOf(q) {
  return hasDecision(q) ? "decision" : q.mode;
}

// Keep each unvalidated explanation with the option it refers to, in this
// frame only. Neither keyboard input nor switching cases submits an answer.
function decisionFields(config, optionIndex) {
  const cache = decisions[index];
  const draft = cache[optionIndex] ??= {};
  const panel = el("div", "decision-fields");

  function group(title, required, css) {
    const field = el("fieldset", css);
    field.disabled = Boolean(pending);
    const legend = el("legend", "", title);
    legend.append(el("span", "small", required ? " · obligatoire" : " · facultatif"));
    field.append(legend);
    panel.append(field);
    return field;
  }
  function ready() {
    if (config.confidence && !draft.confidence) return false;
    if (!config.required || config.justification === "none") return true;
    return config.justification === "choice"
      ? Number.isInteger(draft.justification) : Boolean(draft.justification?.trim());
  }
  function refresh() {
    paper.querySelector(".actions .main").disabled = Boolean(pending) || !ready();
  }
  function toggles(group, entries, key, attr) {
    const buttons = el("div", "decision-picks");
    for (const [value, label] of entries) {
      const active = draft[key] === value;
      const pick = button(label, () => {
        if (pending || marks[index]) return;
        if (draft[key] === value && key === "justification" && !config.required) delete draft[key];
        else draft[key] = value;
        for (const b of buttons.children) {
          const chosen = b.dataset[attr] === String(draft[key]);
          b.setAttribute("aria-pressed", String(chosen));
          b.classList.toggle("on", chosen);
        }
        refresh();
      }, active ? "on" : "", false, active);
      pick.dataset[attr] = value;
      buttons.append(pick);
    }
    group.append(buttons);
  }
  if (config.confidence) {
    toggles(group("Confiance dans ta décision", true, "confidence"),
      [["high", "Élevée"], ["medium", "Moyenne"], ["low", "Faible"]], "confidence", "confidence");
  }
  if (config.justification === "text" || config.justification === "choice") {
    const text = config.justification === "text";
    const prompt = config.prompt || (text ? "Quel fait motive ta décision ?" : "Quel argument motive ta décision ?");
    const field = group(prompt, config.required, "justification");
    const note = el("div", "small reason-note");
    note.id = "reason-note";
    note.append(el("span", "", args.preview ? "Justification hors barème · Aperçu sans enregistrement."
      : "Justification transmise au formateur, hors barème."));
    if (text) {
      const input = el("textarea");
      input.id = "reason";
      input.setAttribute("aria-label", prompt);
      input.setAttribute("aria-describedby", "reason-note");
      input.required = Boolean(config.required);
      input.maxLength = 600;
      input.rows = 3;
      input.value = draft.justification ?? "";
      const count = el("span", "", input.value.length + " / 600");
      input.oninput = () => {
        if (pending || marks[index]) return;
        draft.justification = input.value;
        count.textContent = input.value.length + " / 600";
        refresh();
      };
      note.append(count);
      field.append(input);
    } else {
      toggles(field, config.arguments.map((text, i) => [i, text]), "justification", "argument");
      if (!config.required) note.append(el("span", "", "Reclique pour retirer ton choix."));
    }
    field.append(note);
  }
  if (panel.childElementCount) paper.append(panel);
  return ready();
}

function caseAnswer(q, values) {
  const answer = {unknown: false, values};
  if (!hasDecision(q)) return answer;
  const draft = decisions[index][values[0]] ?? {};
  const details = {};
  if (q.decision.confidence && draft.confidence) details.confidence = draft.confidence;
  if (q.decision.justification === "choice" && Number.isInteger(draft.justification))
    details.justification = draft.justification;
  if (q.decision.justification === "text" && draft.justification?.trim())
    details.justification = draft.justification.trim();
  if (Object.keys(details).length) answer.decision = details;
  return answer;
}

function multiple(q, values, hint) {
  // Native controls keep keyboard focus and the live counter in place while editing.
  const group = el("div", "multiple qa19-options");
  group.setAttribute("role", "group");
  group.setAttribute("aria-labelledby", "hint");
  const boxes = [];
  const locked = Boolean(marks[index] || pending);

  function sync() {
    const full = values.length === q.needed;
    hint.textContent = "Sélectionne " + q.needed + (q.needed === 1 ? " proposition" : " propositions")
      + " · " + values.length + " / " + q.needed
      + (full && !locked ? " · Décoche une réponse pour la remplacer." : "");
    boxes.forEach((box, i) => {
      box.checked = values.includes(i);
      box.disabled = locked || (full && !box.checked);
      box.parentElement.classList.toggle("on", box.checked);
    });
    return full;
  }

  q.options.forEach((text, i) => {
    const label = el("label", "opt qa19-option");
    const box = el("input");
    box.type = "checkbox";
    box.dataset.choice = i;
    box.dataset.pick = "choice-" + i;
    box.setAttribute("aria-describedby", "hint");
    box.onchange = () => {
      if (locked || pending || marks[index]) return;
      const at = values.indexOf(i);
      if (box.checked && at < 0 && values.length < q.needed) values.push(i);
      else if (!box.checked && at >= 0) values.splice(at, 1);
      paper.querySelector(".actions .main").disabled = !sync();
      side.querySelector('[aria-current="step"]').classList.toggle("on", values.length > 0);
    };
    boxes.push(box);
    label.append(box, el("span", "", letter(i) + "."), rich(el("span", "wording"), text));
    group.append(label);
  });
  paper.append(group);
  return sync();
}

function sortCards(q, values) {
  q.rows.forEach((text, row) => {
    const card = el("div", "row");
    const caption = rich(el("div"), text);
    caption.id = "sort-label-" + row;
    const buttons = el("div");
    buttons.setAttribute("role", "group");
    buttons.setAttribute("aria-labelledby", caption.id);
    q.options.forEach((label, i) => {
      const selected = values[row] === i, key = "sort-" + row + "-" + i;
      const b = button(label, () => {
        const next = [...values];
        next[row] = i;
        change(next, key);
      }, selected ? "on" : "", Boolean(marks[index]), selected);
      b.dataset.pick = key;
      buttons.append(b);
    });
    card.append(caption, buttons);
    paper.append(card);
  });
  return q.rows.every((_, i) => Number.isInteger(values[i]));
}

function dropdowns(q, values, title, hint) {
  let rows = q.rows;
  if (q.mode === "fill") {
    const sentences = q.prompt.split(/(?<=\.)\s+/);
    if (sentences.length === q.slots && sentences.every(s => /\[\d+\]/.test(s))) {
      title.textContent = "Complète chaque phrase avec le terme approprié.";
      rows = sentences.map(s => s.replace(/\[\d+\]/, "[…]"));
    } else rows = Array.from({length: q.slots}, (_, i) => "Champ " + (i + 1));
  }
  rows.forEach((text, row) => {
    const label = rich(el("label", "row"), text);
    const select = el("select");
    select.dataset.pick = "field-" + row;
    select.disabled = Boolean(marks[index] || pending);
    select.append(new Option("Choisir…", ""));
    q.options.forEach((name, i) => {
      const option = new Option(name, String(i), false, values[row] === i);
      option.disabled = values[row] !== i && values.includes(i);
      select.append(option);
    });
    select.onchange = () => {
      const next = [...values];
      next[row] = select.value === "" ? null : Number(select.value);
      change(next, select.dataset.pick);
    };
    label.append(select);
    paper.append(label);
  });
  return rows.every((_, i) => Number.isInteger(values[i]));
}

function orderSteps(q, values, hint) {
  hint.textContent = "Clique sur les étapes dans l’ordre. Clique à nouveau pour retirer une étape.";
  paper.append(el("h2", "", "Étapes à placer"));
  q.options.forEach((text, i) => {
    const key = "order-" + i;
    if (!values.includes(i)) option(text, "+", false, key, () => change([...values, i], key));
  });
  paper.append(el("h2", "", "Ton ordre"));
  values.forEach((i, j) => {
    const key = "order-" + i;
    option(q.options[i], j + 1, true, key, () => change(values.filter(v => v !== i), key));
  });
  if (!values.length) paper.append(el("p", "small", "Aucune étape placée."));
  return values.length === q.options.length;
}

function safeImage(src) {
  return typeof src === "string" && /^data:image\/(?:png|webp|jpeg);base64,/i.test(src);
}

function imageChoice(q, values, hint) {
  hint.textContent = "Clique sur l’image ou choisis un intitulé ci-dessous.";
  const picture = el("div", "pic"), checks = el("div", "checks");
  if (safeImage(q.image)) {
    const img = el("img");
    img.alt = q.alt || "";
    img.src = q.image;
    picture.append(img);
  }
  q.zones.forEach((zone, i) => {
    const selected = values.some(point => point.x === zone.x && point.y === zone.y);
    const pick = focus => {
      const point = {x: zone.x, y: zone.y};
      const next = selected ? values.filter(p => p.x !== zone.x || p.y !== zone.y) :
        q.needed === 1 ? [point] : [...values, point];
      if (next.length <= q.needed) change(next, focus);
    };
    const hit = button("", () => pick("area-" + i), selected ? "on" : "", Boolean(marks[index]), selected);
    hit.setAttribute("aria-label", zone.label);
    hit.dataset.pick = "area-" + i;
    Object.assign(hit.style, {left: (zone.x - 5.3) + "%", top: (zone.y - 8) + "%", width: "45%", height: "29%"});
    if (picture.querySelector("img")) picture.append(hit);
    const b = button(letter(i) + " · " + zone.label, () => pick("zone-" + i),
      selected ? "on" : "", Boolean(marks[index]), selected);
    b.dataset.pick = "zone-" + i;
    if (zone.description) b.append(el("small", "zone-detail", zone.description));
    checks.append(b);
  });
  paper.append(picture, checks);
  return values.length === q.needed;
}

function scenario(q, values) {
  let id = q.start;
  for (let j = 0; j <= values.length; j++) {
    if (id === "END") return true;
    const node = q.nodes.find(n => n.id === id);
    if (!node) return false;
    paper.append(rich(el("h2"), (j + 1) + " · " + node.prompt));
    const choice = node.choices.find(c => c.id === values[j]);
    if (!choice) {
      node.choices.forEach((c, i) => {
        option(c.label, letter(i), false, "decision-" + j + "-" + i,
          () => change([...values, c.id], "modify-" + j));
      });
      return false;
    }
    const row = rich(el("div", "row"), choice.label);
    if (!marks[index]) {
      const edit = button("Modifier", () => change(values.slice(0, j), "decision-" + j + "-0"), "flat");
      edit.dataset.pick = "modify-" + j;
      row.append(edit);
    }
    paper.append(row);
    id = choice.next;
  }
  return false;
}

function decisionSummary(box, decision) {
  if (!decision) return;
  const section = el("section", "teach decision-summary");
  if (decision.confidence) section.append(el("p", "", "Confiance déclarée : " + decision.confidence));
  if (decision.diagnosis) section.append(el("strong", "", decision.diagnosis));
  if (decision.justification) {
    const wording = el("p", "reason-copy");
    wording.append(el("b", "", "Ta justification · "), decision.justification);
    section.append(wording);
  }
  if (section.childElementCount) box.append(section);
}

function reflection(box, decision) {
  if (!decision?.reflection) return;
  const section = el("section", "teach practice");
  section.append(el("h3", "", "Pour aller plus loin"), el("p", "", decision.reflection));
  box.append(section);
}

function correction(q, mark) {
  const box = el("section", mark.ok ? "answer" : "answer warn");
  box.id = "answer";
  box.tabIndex = -1;
  box.append(el("h2", "", mark.heading));
  if (args.resumable) box.append(el("p", "saved small", "Réponse enregistrée."));
  if (mark.sections?.length) {
    box.append(el("b", "", "Ta réponse"));
    for (const line of mark.selected) box.append(rich(el("p"), line));
    decisionSummary(box, mark.decision);
    for (const {title, body, kind} of mark.sections) {
      const part = el("section", "teach " + kind);
      part.append(el("h3", "", title));
      for (const line of body.split(/\n+/)) part.append(rich(el("p"), line));
      box.append(part);
    }
    reflection(box, mark.decision);
    paper.append(box);
    return;
  }
  const options = ["single", "multiple", "true_false"].includes(q.mode);
  const items = el(options ? "ul" : "ol");
  for (const [i, line] of mark.lines.entries()) {
    if (options && i === 0) box.append(rich(el("b"), line));
    else if (options) {
      const row = el("li");
      row.append(el("b", "", line.slice(0, 1)));
      items.append(rich(row, line.slice(1)));
    } else items.append(rich(el("li"), line.replace(/^([✓✗] )?\d+\. /u, "$1")));
  }
  if (items.childElementCount) box.append(items);
  decisionSummary(box, mark.decision);
  if (mark.explanation) box.append(rich(el("p"), mark.explanation));
  if (mark.remediation) box.append(rich(el("small"), mark.remediation));
  reflection(box, mark.decision);
  paper.append(box);
}

function showCase(openContext) {
  const q = questions[index], mark = marks[index];
  const values = mark?.answer?.values ?? drafts[index];
  const top = el("div", "top");
  const suffix = q.difficulty ? "   ·   " + q.difficulty : "";
  top.append(el("span", "qa19-kicker", "Cas " + position(index)),
    el("span", "small", labels[formatOf(q)] + suffix));
  paper.append(top);
  if (q.context?.text) {
    const context = el("details", "context qa19-context");
    context.open = openContext;
    context.dataset.index = index;
    context.append(rich(el("summary"), q.context.title || "Contexte"), rich(el("p"), q.context.text));
    paper.append(context);
  }
  const title = rich(el("h1", "qa19-prompt"), q.prompt);
  const hint = el("p", "small");
  hint.id = "hint";
  hint.setAttribute("role", "status");
  paper.append(title);
  if (safeImage(q.illustration?.url)) {
    const figure = el("figure", "illustration");
    const img = el("img");
    img.alt = q.illustration.alt || "";
    img.src = q.illustration.url;
    figure.append(img);
    if (q.illustration.caption) figure.append(el("figcaption", "small", q.illustration.caption));
    paper.append(figure);
  }
  paper.append(hint);
  let ready = false;
  switch (q.mode) {
    case "single": case "true_false": ready = choices(q, values, hint); break;
    case "multiple": ready = multiple(q, values, hint); break;
    case "sort":
      hint.textContent = "Choisis une catégorie pour chaque carte. Une catégorie peut servir plusieurs fois.";
      ready = sortCards(q, values);
      break;
    case "fill": case "match": ready = dropdowns(q, values, title, hint); break;
    case "order": ready = orderSteps(q, values, hint); break;
    case "image": ready = imageChoice(q, values, hint); break;
    case "scenario": ready = scenario(q, values); break;
  }
  if (mark) {
    if (mark.answer?.unknown) hint.textContent = "Je ne sais pas encore";
    correction(q, mark);
  } else if (ready && hasDecision(q)) {
    ready = decisionFields(q.decision, values[0]);
  }
  const sheet = el("div", "qa19-sheet");
  sheet.append(...paper.childNodes);
  paper.append(sheet);
  const actions = el("div", "actions qa19-controls");
  actions.append(button("Précédente", () => go("case", index - 1), "qa19-prev", index === 0));
  if (args.preview && args.full_preview) {
    actions.append(button("Modifier cette question", () => submit("edit_question", {index}), "flat"));
  }
  if (mark) {
    let next = questions.findIndex((_, i) => i > index && !marks[i]);
    if (next < 0) next = questions.findIndex((_, i) => !marks[i]);
    actions.append(next < 0 ? button("Voir le bilan", () => go("report"), "main qa19-next")
      : button("Cas suivant", () => go("case", next), "main qa19-next"));
  } else {
    actions.append(button("Je ne sais pas encore", () => submit("mark", {index, answer: {unknown: true, values: []}}), "qa19-unknown"),
      button(pending?.action === "mark" ? "Validation…" : "Valider",
        () => submit("mark", {index, answer: caseAnswer(q, values)}), "main qa19-next", !ready));
  }
  paper.append(actions);
  if (args.preview && (q.source_id || q.id || q.objective)) {
    const details = el("details", "small");
    const info = el("p");
    if (q.source_id) info.append("Source " + q.source_id + " · " + (legacy[q.source_type] || q.source_type || labels[q.mode]));
    if (q.id) {
      if (q.source_id) info.append(el("br"));
      info.append("Variante " + q.id + " · " + labels[formatOf(q)]);
    }
    details.append(el("summary", "", "Repères formateur"), info, rich(el("p"), q.objective));
    paper.append(details);
  }
}

function showReport() {
  const n = count(), left = questions.length - n;
  const successes = questions.filter((_, i) => marks[i]?.ok).length;
  const misses = questions.map((_, i) => i).filter(i => marks[i] && !marks[i].ok);
  paper.append(el("span", "tag", args.layout.domain + " · Synthèse"), el("h1", "", "Ton bilan d’entraînement"),
    el("div", "number", successes + " / " + n),
    el("p", "", "Cas entièrement réussis sur les cas validés. " +
      (left === 1 ? "1 reste à traiter." : left + " restent à traiter.")));
  const scores = Object.values(marks).map(mark => mark.score);
  if (scores.some(score => score > 0 && score < 1)) {
    const points = scores.reduce((sum, score) => sum + score, 0).toLocaleString("fr-FR", {maximumFractionDigits: 2});
    paper.append(el("p", "small", "Score avec les points partiels : " + points + " / " + n + "."));
  }
  args.layout.chapters.forEach(({title: topic, start, end}) => {
    const done = questions.slice(start, end).map((_, i) => marks[start + i]).filter(Boolean);
    const row = el("div", "row");
    row.append(el("b", "", topic), el("br"), done.filter(m => m.ok).length + " réussis sur " + done.length + " traités");
    paper.append(row);
  });
  const actions = el("div", "actions");
  actions.append(button("Retour", () => go("case"), "flat"));
  if (left) {
    const next = questions.findIndex((_, i) => !marks[i]);
    actions.append(button("Poursuivre", () => go("case", next), "main"));
  } else if (!args.preview) {
    actions.append(button(pending ? "Enregistrement…" : "Enregistrer mon bilan", () => submit("finish"), "main"));
  }
  if (args.preview) actions.append(button("Recommencer", () => {
    if (window.confirm("Effacer les réponses de l’aperçu et recommencer ?")) submit("reset");
  }, "flat"));
  paper.append(actions);
  const priority = misses.filter(i => hasDecision(questions[i]) && marks[i].answer?.decision?.confidence === "high");
  if (priority.length) {
    const block = el("section", "decision-priority");
    block.append(el("h2", "", "À revoir en priorité"),
      el("p", "", priority.length === 1 ? "Une erreur malgré une confiance élevée." :
        priority.length + " erreurs malgré une confiance élevée."));
    for (const i of priority) {
      const link = button("Cas " + (i + 1), () => go("case", i));
      link.dataset.priority = i + 1;
      link.title = marks[i].objective || questions[i].prompt;
      block.append(link);
    }
    paper.append(block);
  }
  const others = misses.filter(i => !priority.includes(i));
  if (others.length) paper.append(el("h2", "review", priority.length ? "Autres points à revoir" : "Points à revoir"));
  for (const i of others) {
    const title = marks[i].objective || questions[i].prompt;
    paper.append(button((i + 1) + " · " + title, () => go("case", i), "opt"));
  }
  if (args.layout.scope && args.layout.scope !== "CDPO") return;
  const ref = el("p", "small", "Références RGPD · ");
  ["Champ et définitions", "Principes et licéité", "Droits des personnes"].forEach((text, i) => {
    const link = el("a", "", text);
    link.href = "https://www.cnil.fr/fr/reglement-europeen-protection-donnees/chapitre" + (i + 1);
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    if (i) ref.append(" · ");
    ref.append(link);
  });
  paper.append(ref);
}

function showFormats() {
  paper.append(el("span", "tag", args.preview ? "Repères formateur" : args.layout.domain),
    el("h1", "", "Explorer les formats"), el("p", "", "Chaque bouton ouvre un cas. Le numéro identifie sa place dans l’atelier."));
  if (args.preview && questions.every(q => legacy[q.source_type])) {
    const changed = questions.filter(q => legacy[q.source_type] !== labels[formatOf(q)]).length;
    const context = el("div", "context");
    context.append(el("b", "", changed + " modalités adaptées sur " + questions.length + "."),
      " Les autres cas conservent leur format. Les variantes sont distinctes des fiches de la banque.");
    paper.append(context);
  }
  for (const [mode, label] of Object.entries(labels)) {
    const ids = questions.map((_, i) => i).filter(i => formatOf(questions[i]) === mode);
    if (!ids.length) continue;
    const section = el("details"), summary = el("summary");
    summary.append(el("b", "", label + " · " + ids.length));
    section.append(summary);
    for (const i of ids) {
      const q = questions[i];
      const b = button("", () => go("case", i), "opt");
      const wording = rich(el("div", "wording"), q.objective || q.prompt);
      if (args.preview && q.source_id) {
        const source = "Source " + q.source_id + " · " + (legacy[q.source_type] || q.source_type || label);
        wording.append(el("br"), el("small", "", source + (q.difficulty ? " · " + q.difficulty : "")));
      }
      b.append(el("span", "", i + 1), wording);
      section.append(b);
    }
    paper.append(section);
  }
  const actions = el("div", "actions");
  actions.append(button("Retour au cas " + (index + 1), () => go("case"), "main"));
  paper.append(actions);
}

function leave() {
  const unsaved = failedMark || drafts.some((draft, i) => !marks[i] && draft.length);
  if (unsaved && !window.confirm("Seuls les cas validés sont enregistrés. Quitter sans les choix non validés ?")) return;
  submit("leave");
}

function render() {
  formats.disabled = summary.disabled = Boolean(pending);
  showBanner();
  menu();
  // Keep the context folded across a choice on this case only.
  const context = paper.querySelector(".qa19-context");
  const openContext = !context || Number(context.dataset.index) !== index || context.open;
  paper.replaceChildren();
  paper.classList.toggle("qa19-sheet", page !== "case");
  if (page === "case") showCase(openContext);
  else if (page === "report") showReport();
  else showFormats();
  if (failedMark || args.save_error === "conflict") {
    // A lost acknowledgement may mean that this exact choice is already locked.
    // Do not allow a second, different selection before resolving the retry.
    formats.disabled = summary.disabled = true;
    // The mobile Parcours toggle now lives inside main. It only opens the locked menu.
    for (const control of document.querySelectorAll("main button:not(#nav), main select, main input, main textarea")) {
      control.disabled = true;
    }
  }
  if (error) {
    const box = el("div", "status", error);
    box.setAttribute("role", "alert");
    if (failedMark) {
      const {index, answer} = failedMark;
      box.append(button("Réessayer", () => submit("mark", {index, answer}), "main"));
    }
    paper.append(box);
  }
  footer.replaceChildren();
  if (args.preview) {
    footer.append("Aperçu formateur · Aucune tentative enregistrée. ",
      button("Revenir à l’éditeur", () => submit("close_preview"), "flat"));
  } else if (args.resumable) {
    const message = error ? "" : pending?.action === "mark" ? "Enregistrement…"
      : count() === questions.length ? "Tous les cas sont enregistrés. Pense à remettre ton bilan."
      : count() ? "Progression enregistrée · " + count() + " / " + questions.length + " cas validés"
      : "Chaque réponse validée sera enregistrée.";
    const status = el("span", "saved", message);
    status.setAttribute("role", "status");
    footer.append(status, button("Quitter et reprendre plus tard", leave, "flat"));
  } else {
    footer.append("Entraînement individuel · Valide chaque réponse puis enregistre ton bilan à la fin du parcours.");
  }
}

function post(type, data) {
  window.parent.postMessage({isStreamlitMessage: true, type, ...data}, parentOrigin || "*");
}

function submit(action, data = {}) {
  if (pending) return;
  const request = crypto.randomUUID?.() || String(Date.now());
  pending = {action, request, attempt_id: args.attempt_id, version: args.version, ...data};
  error = "";
  render();
  post("streamlit:setComponentValue", {dataType: "json", value: pending});
  timeout = setTimeout(() => {
    if (pending?.request !== request) return;
    if (args.resumable && pending.action === "mark") failedMark = pending;
    pending = null;
    error = "Le serveur ne répond pas. Vérifie ta connexion et réessaie sans quitter l’atelier.";
    render();
  }, 20000);
}

// A correction can double the height of the embedded page. Wait for
// Streamlit to resize the iframe before scrolling its parent to the answer.
function revealCorrection(answer) {
  function reveal() {
    window.removeEventListener("resize", reveal);
    clearTimeout(fallback);
    requestAnimationFrame(() => {
      if (!answer?.isConnected) return;
      answer.focus({preventScroll: true});
      answer.scrollIntoView({block: "start"});
    });
  }
  const fallback = setTimeout(reveal, 350);
  window.addEventListener("resize", reveal, {once: true});
}

window.addEventListener("message", event => {
  if (event.source !== window.parent || event.data?.type !== "streamlit:render") return;
  parentOrigin = event.origin;
  const next = event.data.args;
  if (!Array.isArray(next?.questions) || !next.questions.length) return;
  const key = JSON.stringify([next.scope, next.attempt_id, next.version, next.preview, next.full_preview, next.number]);
  // Streamlit also sends renders on disclosure and resize. Keep the active DOM
  // intact until a fresh, server-acknowledged mark or error actually arrives.
  const reply = JSON.stringify([next.request, next.error, Object.keys(next.marks || {})]);
  if (scope === key && responseKey === reply) return;
  const fresh = scope !== key;
  const ack = !fresh && pending && next.request === pending.request;
  const action = ack && pending.action;
  if (fresh || next.save_error === "conflict" || (failedMark && next.marks?.[failedMark.index])) {
    failedMark = null;
  }
  if (action === "mark") failedMark = next.save_error === "retry" ? pending : null;
  if (fresh || ack) {
    clearTimeout(timeout);
    pending = null;
  }
  scope = key;
  responseKey = reply;
  args = next;
  questions = next.questions;
  document.title = next.layout.heading;
  marks = next.marks || {};
  error = next.error || "";
  if (fresh || (action === "reset" && !error)) {
    drafts = questions.map(() => []);
    decisions = questions.map(() => ({}));
    page = next.resumable && count() === questions.length ? "report" : "case";
    index = Math.max(0, Math.min(questions.length - 1, next.resume_at ?? ((next.number || 1) - 1)));
  }
  render();
  if (action === "mark" && marks[index]) {
    decisions[index] = {};
    revealCorrection(document.getElementById("answer"));
  }
});
new ResizeObserver(() => {
  post("streamlit:setFrameHeight", {height: Math.ceil(document.body.getBoundingClientRect().height) + 2});
}).observe(document.body);
post("streamlit:componentReady", {apiVersion: 1});
