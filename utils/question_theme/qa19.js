/* Quiz Formation — only presentation. No access to answers, state, timers or messages. */
(() => {
  "use strict";
  function part(tag, name, text) {
    const node = document.createElement(tag);
    node.className = "qa19-" + name;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function banner(host, { course, title, position, total, preview = false }) {
    const max = Math.max(1, Math.trunc(Number(total)) || 1);
    const current = Math.max(1, Math.min(max, Math.trunc(Number(position)) || 1));
    host.classList.add("qa19-banner");
    let identity = host.querySelector(":scope > .qa19-identity");
    if (!identity) {
      identity = part("div", "identity");
      identity.append(part("div", "course"), part("h2", "title"));
      host.prepend(identity);
    }
    const label = (course || "Quiz Formation") + (preview ? " · Aperçu formateur" : "");
    identity.children[0].textContent = label;
    identity.children[1].textContent = title || "Questionnaire";
    let tools = host.querySelector(":scope > .qa19-tools");
    if (!tools) {
      tools = part("div", "tools");
      host.append(tools);
    }
    if (!tools.children.length && !tools.textContent.trim()) tools.append(part("span", "count"));
    const count = tools.querySelector(":scope > .qa19-count");
    const text = "Question " + current + " sur " + max;
    if (count) count.textContent = text;
    let bar = host.querySelector(":scope > .qa19-progress");
    if (!bar) {
      bar = part("progress", "progress");
      bar.setAttribute("aria-label", "Position dans le questionnaire");
      host.append(bar);
    }
    bar.max = max;
    bar.value = current;
    bar.setAttribute("aria-valuetext", text);
    return host;
  }
  window.QA19 = Object.freeze({ banner });
})();
