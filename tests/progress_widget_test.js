"use strict";

// Run: node tests/progress_widget_test.js (Node 18+, no npm install, browser or DB).
// Exercises the real component scripts. This small host stub tests generated
// markup & actions, not browser layout, printing or iframe sandbox policies.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const docKeys = new Map(), listeners = {}, notices = [];
const document = {
  querySelector(key) {
    if (!docKeys.has(key)) docKeys.set(key, {
      replaceChildren() { this.innerHTML = ""; },
      showModal() { this.open = true; },
      close() { this.open = false; },
      getBoundingClientRect() { return {top: 18}; },
      querySelector() { return {scrollIntoView() {}}; },
      focus() {}, scrollIntoView() {}, style: {},
    });
    return docKeys.get(key);
  },
  body: {hidden: true},
  addEventListener(name, fn) { listeners[name] = fn; },
};
const host = vm.createContext({
  assert, docKeys, document, listeners, notices, innerWidth: 1200, innerHeight: 950,
  window: {
    parent: {postMessage(message) { notices.push(message); }},
    addEventListener(name, fn) { listeners[name] = fn; },
  },
  matchMedia: () => ({addEventListener() {}}),
  ResizeObserver: class { observe() {} },
});

for (const filename of ["model.js", "app.js"]) {
  const script = path.join(__dirname, "..", "utils", "progress_widget", filename);
  vm.runInContext(fs.readFileSync(script, "utf8"), host, {filename});
}

function runTests() {
  const send = (payload, source = window.parent, origin = "https://test.invalid") =>
    listeners.message({source, origin, data: {type: "streamlit:render", args: {payload}}});
  const click = (action, key) => listeners.click({
    target: {closest() { return {dataset: {action, key: String(key)}}; }},
  });
  const choose = (pick, value) =>
    listeners.change({target: {dataset: {pick}, value: String(value)}});
  const check = () => {
    for (const elem of docKeys.values()) {
      if (elem.innerHTML) assert.doesNotMatch(elem.innerHTML, /NaN|undefined|<img|<b>bad|Infinity|<script/);
    }
  };

  // Synthetic records only. Deliberately include unsafe labels and scores
  // on unpublished papers to verify that the UI discards the latter.
  const tag = '<img src="w" onerror="bad">', name = "=RISK()" + tag;
  function exam(stage, unit, score, state = "published", date = "2026-01-02T09:30:01Z") {
    const max = [20, 40, 80, 75][stage];
    return {stage, unit, title: unit + tag, date, state, score, max, details: [
      {d: 0, topic: tag, got: score / 2, total: max / 2},
      {d: 2, topic: "Révision", got: score / 2, total: max / 2},
    ]};
  }
  const data = {
    role: "trainer", cohort: "<b>bad" + tag, writtenLocked: true,
    people: [
      {name, attempts: [
        exam(0, "initial", 0), exam(0, "initial", 18),
        exam(1, "J1", 24.55555), exam(1, "J1", 40), exam(1, "J2", 31),
        exam(1, "J3", 32.25), exam(1, "J4", 19),
        exam(2, "qcm:1", 21), exam(2, "qcm:2", 74), exam(2, "qcm:3", 66),
        exam(3, "written:a", 73), exam(3, "written:b", 64),
        exam(3, "written:c", 75, "submitted"), exam(3, "written:d", 70, "draft", ""),
        {...exam(3, "written:e", 70, "draft"), elapsed: true},
      ]},
      {name: "Other", attempts: [exam(2, "qcm:2", 10)]},
      {name: "Absent", attempts: []},
    ],
  };

  assert.equal(notices[0].type, "streamlit:componentReady");
  send(data, {});
  assert(!s, "the component must ignore a non-parent source");
  send(data);
  send({}, window.parent, "https://other.invalid");
  check();
  assert(group());
  assert.match($("#main").innerHTML, /&lt;img/);
  const scores = grades(who());
  assert.equal(scores[0].pct, 0, "a real zero on the first diagnostic is retained");
  assert.equal(scores[1].got, 122.25, "only the latest completed workshop per day counts");
  assert.equal(scores[1].copies, 4);
  assert.equal(scores[2].pct, 47.5);
  assert.equal(scores[3].got, 64);
  assert.equal(scores[3].n, 1);
  assert.equal(grades([who()[2]])[0].pct, null);
  assert.equal(grades(who(), 1)[2].pct, null);
  assert.equal(grades(who(), 0)[2].got, 38);
  assert.equal(grades(who(), "0-0")[2].got, 38);
  assert.equal(change(who(), null, 2).n, 1);
  assert.equal(change(who(), null, 2).value, 82.5);
  assert.equal(change(who(), 1, 2), null);
  for (const raw of who()[0].attempts.filter(a => a.state !== "published")) {
    assert.equal(raw.score, null);
    assert.equal(raw.max, null);
    assert.equal(raw.details.length, 0);
  }
  s.paired = true;
  render();
  assert.equal(who().length, 1);
  s.paired = false;

  choose("pick5", 1);
  assert.equal(grades(who())[2].got, 84, "group filter selects a single QCM series");
  choose("person", 0);
  const first = compareData();
  assert.equal(first.a.score, 21);
  assert.equal(first.b.score, 66);
  assert.equal(first.rows[1].diff.value, 56.25);
  assert.equal(first.rows[2].diff, null);
  choose("to", first.a.id);
  assert.equal(compareData().b.score, 21);
  assert.equal(compareData().a.score, 66);
  assert.equal(grades(who())[2].got, 66, "comparing does not alter the selected grade");
  choose("pick5", first.a.id);
  assert.equal(grades(who())[2].got, 21);
  click("compare", 6);
  assert.equal(compareData().slot, 6);
  assert.equal(compareData().b.score, 64);
  send(data);
  assert.equal(compareData().slot, 6, "duplicate Streamlit renders keep local state");
  click("expandAll"); check();
  click("step", 3); check(); click("close");
  click("topic", "0-0"); check(); click("close");
  click("view", "exams"); check();
  const html = $("#main").innerHTML;
  assert.match(html, /Non démarré/);
  assert.match(html, /À corriger/);
  assert.match(html, /Échéance passée/);
  assert.doesNotMatch(html, /75\s*\/\s*75/);

  const history = exportRows();
  const pending = history.find(row => row[1] === "written:c" + tag);
  assert(pending);
  assert.equal(pending[4], null);
  assert.equal(pending[5], null);
  assert.equal(csvCell('a;"b"'), '"a;""b"""');
  assert.equal(csvCell(12.25), '"12,25"');
  for (const formula of [name, " =1+4", "+2", "-3", "@A1", "\t=8", "\uFEFF@A1"]) {
    assert(csvCell(formula).startsWith("\"'"));
  }

  let count = 0;
  for (const role of ["learner", "trainer"]) {
    const subsets = role === "trainer" ? [data.people] : data.people.map(p => [p]);
    for (const people of subsets) {
      send({...data, role, people});
      for (innerWidth of [375, 1400])
      for (s.mode of ["domain", "global"])
      for (s.unit of ["pct", "points"])
      for (s.show of ["pie", "radar"])
      for (s.comparison of [1, 2, 3])
      for (s.paired of [true, false])
      for (s.view of ["overview", "exams"]) {
        s.expanded = new Set([0, 1, 2]);
        render();
        exportRows();
        check();
        if (role === "learner") assert.doesNotMatch($("#main").innerHTML, /Tout le groupe/);
        count++;
      }
    }
  }
  send({...data, role: "learner"});
  assert(!s, "multiple profiles are invalid for a learner");
  assert.doesNotMatch($("#main").innerHTML, /RISK/);
  assert(!notices.some(o => o.type === "streamlit:setComponentValue"));
  assert.equal(count, 768);
  return count;
}

const count = vm.runInContext("(" + String(runTests) + ")()", host, {filename: __filename});
console.log("Progression CDPO OK: " + count + " render cases, scoring, comparison, role isolation, CSV and escaping.");
