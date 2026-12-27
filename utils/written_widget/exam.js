"use strict";
const view = document.querySelector("#view"),
  sync = document.querySelector("#sync"),
  recovery = document.querySelector("#recovery");
let origin = null,
  paper = null,
  answers = {},
  scratch = {},
  index = 0,
  review = false,
  version = 0;
let dirty = false,
  pending = null,
  timer = null,
  blocked = false,
  submitting = false;
function post(type, data) {
  window.parent.postMessage(
    { isStreamlitMessage: true, type, ...data },
    origin || "*",
  );
}
function el(tag, text, parent = view) {
  const n = document.createElement(tag);
  if (text != null) n.textContent = text;
  parent.append(n);
  return n;
}
function button(text, fn, parent, primary = false) {
  const b = el("button", text, parent);
  b.type = "button";
  b.onclick = fn;
  if (primary) b.className = "primary";
  return b;
}
function words(text) {
  return (text || "").trim().split(/\s+/u).filter(Boolean).length;
}
function oversized(i) {
  return paper.limits[i] > 0 && words(answers[i + 1]) > paper.limits[i];
}
function status(s) {
  sync.textContent = s;
}
function clock(timestamp) {
  const value = String(timestamp);
  const dt = new Date(
    value.includes("T") || value.includes("+")
      ? value
      : value.replace(" ", "T") + "Z",
  );
  return isNaN(dt) ? "" : dt.toLocaleString("fr-FR");
}
function send() {
  clearTimeout(timer);
  if (!paper || blocked || pending || (!dirty && !submitting)) return;
  pending = {
    copy: paper.id,
    event: crypto.randomUUID(),
    version,
    action: submitting ? "submit" : "save",
    answers: { ...answers },
    scratch: { ...scratch },
  };
  dirty = false;
  status(submitting ? "Remise en cours…" : "Enregistrement en cours…");
  post("streamlit:setComponentValue", { value: pending, dataType: "json" });
}
function changed() {
  dirty = true;
  status("Modifications en cours d’enregistrement…");
  clearTimeout(timer);
  timer = setTimeout(send, 650);
}
function nav(i) {
  index = i;
  review = false;
  render();
  send();
}
function isoCase(d) {
  const box = el("section");
  box.className = "iso-case";
  el("small", d.org, box);
  el("h3", d.title, box);
  el("p", d.mandat, box).className = "mandate";
  function pane(titleText, expanded = false) {
    const node = el("details", null, box);
    node.open = expanded;
    el("summary", titleText, node);
    return node;
  }
  const context = pane("Contexte et fonctionnement", index === 0);
  el("p", d.contexte, context);
  el("p", d.processus, context);
  el("p", d.regle, pane("P1 · " + d.p1));
  ["2","3"].forEach(n => {
    const node = pane("P" + n + " · " + d["p" + n]);
    const scroller = el("div", null, node);
    scroller.className = "scroll-tab";
    scroller.tabIndex = 0;
    scroller.setAttribute("role","region");
    scroller.setAttribute("aria-label",d["p"+n]);
    const table = el("table",null,scroller);
    const head = el("thead",null,table);
    const body = el("tbody",null,table);
    d["t"+n].forEach((row,i)=>{
      const tr = el("tr",null,i===0 ? head : body);
      row.forEach((value,k)=>{
        const cell = el(i===0 || k===0 ? "th" : "td",value,tr);
        if (!i || !k) cell.scope = i===0 ? "col" : "row";
      });
    });
    el("small",d["leg"+n],node);
  });
  el("p",d.piece,pane("P4 · " + d.p4));
  const help = pane("Méthode et grille de criticité",index === 4);
  el("p",d.methode,help);
  el("p",d.tip,help);
}
function render() {
  view.replaceChildren();
  if (!review) {
    const q = paper.questions[index],
      k = String(index + 1);
    el(
      "small",
      `Question ${index + 1} sur ${paper.questions.length} · ${q.points} points`,
    ).className = "meta";
    el("h2", q.title);
    const first = paper.questions[0];
    if (first.training_scope === "ISO27001_LA" && first.dossier) {
      isoCase(first.dossier);
    } else {
      el("h3", "Situation");
      el("p", q.context);
    }
    el("h3", "Travail demandé");
    el("p", q.task);
    const details = el("details");
    el("summary", "Mon brouillon", details);
    el("small", "Personnel. Seule ta réponse sera remise.", details);
    const notes = el("textarea", null, details);
    notes.setAttribute("aria-label", "Mon brouillon");
    notes.value = scratch[k] || "";
    notes.maxLength = 120000;
    notes.oninput = () => {
      scratch[k] = notes.value;
      changed();
    };
    const label = el("label", "Ma réponse");
    label.htmlFor = "answer";
    const area = el("textarea");
    area.id = "answer";
    area.rows = 9;
    area.maxLength = 120000;
    area.value = answers[k] || "";
    const count = el("small");
    count.id = "counter";
    function counter() {
      const n = words(area.value),
        max = paper.limits[index];
      count.textContent = max ? `${n} / ${max} mots` : `${n} mots`;
      count.className = oversized(index) ? "warning" : "";
    }
    area.oninput = () => {
      answers[k] = area.value;
      counter();
      changed();
    };
    counter();
    const bar = el("nav");
    button("Précédente", () => nav(index - 1), bar).disabled = index === 0;
    if (index + 1 < paper.questions.length)
      button("Suivante", () => nav(index + 1), bar, true);
    button(
      "Relire ma copie",
      () => {
        review = true;
        render();
        send();
      },
      bar,
      index === paper.questions.length - 1,
    );
  } else {
    el("h2", "Relire ma copie");
    const filled = paper.questions.filter(
      (q, i) => words(answers[i + 1]) > 0,
    ).length;
    el(
      "p",
      `${filled} réponse(s) renseignée(s) sur ${paper.questions.length}. Tu peux encore les modifier.`,
    );
    paper.questions.forEach((q, i) => {
      const row = el("div");
      row.className = "row";
      button(`${i + 1}. ${q.title}`, () => nav(i), row);
      const n = el(
        "small",
        oversized(i)
          ? "Limite dépassée"
          : words(answers[i + 1])
            ? "Renseignée"
            : "Sans réponse",
        row,
      );
      if (oversized(i)) n.className = "warning";
    });
    const note = el(
      "p",
      "La remise est définitive. Les réponses vides seront remises en l’état. Le brouillon personnel sera effacé.",
    );
    const commit = button(
      "Remettre ma copie",
      () => {
        submitting = true;
        render();
        send();
      },
      view,
      true,
    );
    commit.disabled =
      blocked || submitting || paper.questions.some((_, i) => oversized(i));
    if (paper.questions.some((_, i) => oversized(i)))
      note.textContent =
        "Raccourcis les réponses signalées avant de remettre la copie.";
    if (submitting)
      view.querySelectorAll("button").forEach((b) => (b.disabled = true));
  }
}
function adopt(p) {
  paper = p;
  version = p.version;
  answers = { ...p.answers };
  scratch = { ...p.scratch };
  dirty = false;
  blocked = false;
  submitting = false;
  pending = null;
  recovery.replaceChildren();
  render();
  status("Dernier enregistrement : " + clock(p.updated_at));
}
window.addEventListener("message", (e) => {
  if (e.source !== window.parent || e.data?.type !== "streamlit:render") return;
  origin = e.origin;
  const { paper: p, failure } = e.data.args;
  if (!paper || paper.id !== p.id) {
    index = 0;
    review = false;
    adopt(p);
    return;
  }
  if (
    pending &&
    failure?.id === pending.event &&
    p.last_event !== pending.event
  ) {
    blocked = true;
    submitting = false;
    pending = null;
    dirty = true;
    render();
    status(failure.message);
    recovery.replaceChildren();
    if (failure.retry) {
      button(
        "Réessayer l’enregistrement",
        () => {
          recovery.replaceChildren();
          blocked = false;
          send();
        },
        recovery,
      );
      return;
    }
    button(
      "Recharger la version enregistrée",
      () => {
        if (
          confirm(
            "Remplacer la saisie de cet onglet par la version enregistrée ?",
          )
        )
          adopt(p);
      },
      recovery,
    );
    return;
  }
  if (pending && p.last_event === pending.event) {
    pending = null;
    version = p.version;
    paper = p;
    status("Dernier enregistrement : " + clock(p.updated_at));
    send();
  } else if (!pending && !dirty && p.version > version) {
    adopt(p);
  }
});
window.addEventListener("beforeunload", (e) => {
  if (dirty || pending) {
    e.preventDefault();
    e.returnValue = "";
  }
});
new ResizeObserver(() =>
  post("streamlit:setFrameHeight", {
    height:
      Math.ceil(document.querySelector("main").getBoundingClientRect().height) +
      2,
  }),
).observe(document.querySelector("main"));
post("streamlit:componentReady", { apiVersion: 1 });
