"use strict";

// Le serveur limite les données au périmètre autorisé. Aucun identifiant de compte
// n'est nécessaire ici : les index de navigation ne valent que pour cet affichage.
const domains = [
  {id: 0, name: "Concepts, RGPD et conformité", short: "Concepts et conformité",
   mini: "Conformité", color: "#008373", light: "#e1f5ee"},
  {id: 1, name: "Rôles et responsabilités", short: "Rôles et responsabilités",
   mini: "Responsabilités", color: "#4768d1", light: "#eaf0ff"},
  {id: 2, name: "Mesures techniques et organisationnelles", short: "Mesures de sécurité",
   mini: "Sécurité", color: "#ce790e", light: "#fff0d6"},
];
const stages = ["Pré-assessment", "Ateliers", "Examen blanc QCM", "Examen blanc écrit"];
const brief = ["Initial", "Ateliers", "QCM blanc", "Écrit blanc"];
const units = [
  stages[0], "J1 · Concepts et conformité", "J2 · Rôles et responsabilités",
  "J3 · Mesures de protection", "J4 · Incidents, surveillance et audit", stages[2], stages[3],
  "P20 · Décisions", "P20+ · Décisions et confiance",
];
const workshopIndex = new Map([["J1",1],["J2",2],["J3",3],["J4",4],["P20",7],["P20+",8]]);
const stagesMap = [[0], [...workshopIndex.values()], [5], [6]];

function prepare(payload) {
  const people = [], topics = [];
  if (!Array.isArray(payload?.people) || !["trainer", "learner"].includes(payload.role) ||
      (payload.role === "learner" && payload.people.length !== 1)) return {people, topics};

  const labels = domains.map(() => new Map());
  const text = value => typeof value === "string" ? value.trim().normalize("NFC") : "";
  const valid = (got, total) => Number.isFinite(got) && Number.isFinite(total) &&
    total > 0 && total <= Number.MAX_SAFE_INTEGER && got >= 0 && got <= total;

  function detailsOf(rows) {
    const details = [];
    if (!Array.isArray(rows)) return details;
    for (const row of rows) {
      if (!Number.isInteger(row?.d) || !domains[row.d] || !valid(row.got, row.total)) continue;
      const {d, got, total} = row;
      const topic = text(row.topic).replace(/\s+/gu, " ");
      // Un domaine reste exploitable même si le libellé plus fin est absent.
      let key = null;
      if (topic) {
        const slug = topic.toLocaleLowerCase("fr");
        if (!labels[d].has(slug)) {
          const item = {key: d + "-" + labels[d].size, d, name: topic};
          labels[d].set(slug, item);
          topics.push(item);
        }
        key = labels[d].get(slug).key;
      }
      const count = Number.isSafeInteger(row.count) && row.count > 0 ? row.count : null;
      details.push({d, topic, key, got, total, count});
    }
    return details;
  }

  for (const entry of payload.people) {
    if (!entry || !Array.isArray(entry.attempts)) continue;
    const attempts = [], selected = units.map(() => null);
    // Ordre chronologique du serveur, y compris à date de remise identique.
    for (const record of entry.attempts) {
      if (!Number.isInteger(record?.stage) || !stagesMap[record.stage] ||
          !["published", "submitted", "draft"].includes(record.state)) continue;
      const {stage, state} = record;
      const unit = text(record.unit);
      const slot = stage === 1 ? workshopIndex.get(unit) : stagesMap[stage][0];
      if (slot === undefined) continue;
      const published = state === "published";
      if (published && !valid(record.score, record.max)) continue;
      const attempt = {
        id: attempts.length, stage, slot, state, unit, elapsed: record.elapsed === true,
        title: text(record.title) || units[slot], date: text(record.date),
        score: published ? record.score : null, max: published ? record.max : null,
        details: published ? detailsOf(record.details) : [],
      };
      attempts.push(attempt);
      // Référence initiale ; dernière note publiée pour chaque atelier distinct,
      // pour le QCM et pour l'écrit. Une reprise ne compte pas deux fois.
      if (published && (slot !== 0 || !selected[slot])) selected[slot] = attempt;
    }
    people.push({id: people.length, name: text(entry.name) || "Stagiaire", attempts, selected});
  }
  return {people, topics};
}

// scope : null = note officielle, nombre = domaine, chaîne = clé de sous-domaine.
// Les points absents d'une ventilation ne sont jamais imputés à un autre thème.
function result(who, scope, unitsToUse) {
  let got = 0, total = 0, n = 0, copies = 0;
  for (const person of who) {
    const previous = copies;
    for (const slot of unitsToUse) {
      const attempt = person.selected[slot];
      if (attempt?.state !== "published" || attempt.slot !== slot) continue;
      if (scope === null) {
        got += attempt.score;
        total += attempt.max;
        copies++;
        continue;
      }
      let included = false;
      for (const detail of attempt.details) {
        if (scope !== detail.d && scope !== detail.key) continue;
        got += detail.got;
        total += detail.total;
        included = true;
      }
      if (included) copies++;
    }
    if (copies !== previous) n++;
  }
  // Stabilise les sommes des notes décimales sans arrondir les taux à l'affichage.
  got = Number(got.toFixed(9));
  total = Number(total.toFixed(9));
  return {got, total, n, copies, pct: total > 0 ? got / total * 100 : null};
}

function grades(who, scope = null) {
  return stagesMap.map(slots => result(who, scope, slots));
}

// Le barème n'est pas un nombre de questions, notamment à l'écrit.
// En groupe on compte les observations, pas les questions distinctes du sujet.
function topicCounts(who, slots) {
  const counts = new Map();
  for (const person of who) for (const slot of slots) {
    const attempt = person.selected[slot];
    if (attempt?.state !== "published") continue;
    for (const {key, count} of attempt.details) {
      if (!key) continue;
      if (!count || counts.get(key) === null) counts.set(key, null);
      else counts.set(key, (counts.get(key) || 0) + count);
    }
  }
  return counts;
}

// Dernière note par série et par personne. Ce tableau descriptif ne modifie
// ni la tentative retenue pour le bilan ni les résultats comparés.
function seriesResults(who, slot) {
  const byUnit = new Map();
  for (const person of who) {
    const latest = new Map();
    for (const attempt of person.attempts) {
      if (attempt.slot === slot && attempt.state === "published") latest.set(attempt.unit, attempt);
    }
    for (const [unit, attempt] of latest) {
      if (!byUnit.has(unit)) byUnit.set(unit, {title:attempt.title, rows:[], retained:0});
      const entry = byUnit.get(unit);
      entry.rows.push({selected:{[slot]:attempt}});
      if (person.selected[slot] === attempt) entry.retained++;
    }
  }
  return [...byUnit.values()].map(({title, rows, retained}) => (
    {title, retained, score:result(rows, null, [slot])}
  ));
}

function change(who, scope, to = 2) {
  if (!Number.isInteger(to) || !stagesMap[to] || to === 0) return null;
  const paired = who.filter(person =>
    result([person], scope, stagesMap[0]).total && result([person], scope, stagesMap[to]).total
  );
  if (!paired.length) return null;
  const pre = result(paired, scope, stagesMap[0]);
  const end = result(paired, scope, stagesMap[to]);
  return {n: paired.length, value: end.pct - pre.pct, pre, end};
}
