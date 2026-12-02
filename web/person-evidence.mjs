import { comparePersonEvidence, loadEdition, loadPersonEvidence, loadPersonMatches } from "./person-evidence-model.mjs";
import { renderPersonEvidenceSummary } from "./person-evidence-summary.mjs";

const root = document.querySelector("[data-person-evidence]");
const lang = document.documentElement.lang;
const t = (en, de) => lang === "de" ? de : en;
const number = Number(root.dataset.edition);
const version = `/version/${number}`;
const api = version + "/api/v1/";
const params = new URL(location.href).searchParams;
const fields = ["a", "b"];
const inputs = fields.map(name => root.querySelector(`[name="${name}"]`));
const status = root.querySelector("[data-pe-status]");
const output = root.querySelector("[data-pe-results]");
const maximum = 3;
const expectedEdition = { number, fingerprint: root.dataset.fingerprint };
const sections = [
  ["statements", "Statements", "Angaben"],
  ["identifiers", "External identifiers", "Externe Kennungen"],
  ["relationships", "Relationships", "Beziehungen"],
  ["evidence", "Sources for the record", "Quellennachweise zum Eintrag"],
];
const statementLabels = {
  name: ["Name", "Name"],
  date: ["Date", "Datierung"],
  birth: ["Birth", "Geburt"],
  death: ["Death", "Tod"],
  first_mention: ["First mention", "Erste Erwähnung"],
  last_mention: ["Last mention", "Letzte Erwähnung"],
  place: ["Place", "Ort"],
  classification: ["Classification", "Klassifikation"],
  music_occupation: ["Musical occupation", "Musikberuf"],
  historical_occupation_or_title: ["Historical designation", "Historische Bezeichnung"],
  historical_catalogue_check: ["Historical catalogue lookup", "Historische Katalogabfrage"],
};
const datePrecision = {
  day: ["Day precision", "Tagesgenau"],
  month: ["Month precision", "Monatsgenau"],
  year: ["Year precision", "Jahresgenau"],
  unknown: ["Precision unknown", "Genauigkeit unbekannt"],
};

function element(tag, text, style) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (style) node.className = style;
  return node;
}

function localPath(address) {
  if (!address) return null;
  try {
    const url = new URL(address, location.origin);
    return url.origin === location.origin && !url.username && !url.password &&
      url.pathname.startsWith(version + "/") ? url : null;
  } catch {
    return null;
  }
}

function anchor(label, path) {
  const url = localPath(path);
  if (!url) return element("span", label);
  const node = element("a", label);
  node.href = url.href;
  return node;
}

function recordLink(id, label) {
  return anchor(label || id, `${version}/${lang}/id/${encodeURIComponent(id)}`);
}

function localized(value) {
  return value?.labels?.[lang] || value?.label || "";
}

function textValue(...values) {
  return values.find(item => typeof item === "string" && item) || "";
}

function textType(row) {
  const label = statementLabels[row.type] || statementLabels[row.category];
  return localized(row.controlled_term) || (label ? t(...label) : textValue(row.label));
}

function subjectLabel(row) {
  return textValue(row?.label, row?.id) || t("Unresolved endpoint", "Ziel nicht aufgelöst");
}

function evidenceLink(path, labels) {
  const url = localPath(path);
  if (!url) return null;
  const key = decodeURIComponent(url.pathname.split("/").at(-1));
  const label = labels.get(key) || key;
  if (url.pathname.startsWith(api + "evidence/")) {
    return anchor(label, `${version}/${lang}/evidence/${encodeURIComponent(key)}`);
  }
  return anchor(label, url);
}

function evidenceDetail(references, labels) {
  const links = [...new Set(references || [])].map(path => evidenceLink(path, labels)).filter(Boolean);
  if (!links.length) return null;
  const details = element("details");
  details.append(element("summary", t("Source references", "Quellennachweise") + ` (${links.length})`));
  const list = element("ul");
  for (const link of links) {
    const item = element("li");
    item.append(link);
    list.append(item);
  }
  details.append(list);
  return details;
}

function relation(row, person) {
  const item = element("li");
  const other = row.subject?.id === person.id ? row.object : row.subject;
  const label = subjectLabel(other);
  item.append(other?.id && localPath(other.url) ? recordLink(other.id, label) : element("span", label));
  const direction = {
    incoming: t("Incoming", "Eingehend"),
    outgoing: t("Outgoing", "Ausgehend"),
  }[row.direction];
  const role = localized(row.role_term) || textValue(lang === "de" && row.source_role, row.role);
  const category = localized(row.controlled_term);
  const descriptions = [direction, category, role].filter(Boolean);
  if (descriptions.length) item.append(" · ", element("span", descriptions.join(" · "), "pe-meta"));
  if (row.source_role && row.source_role !== role) {
    item.append(element("div", t("Source wording", "Quellwortlaut") + " · " + row.source_role, "pe-meta"));
  }
  return item;
}

function rowItem(key, row, person, labels) {
  if (key === "evidence") {
    const item = element("li");
    const label = row.collection || row.id;
    const link = evidenceLink(row.href, labels);
    item.append(link || element("span", label));
    return item;
  }
  let item;
  if (key === "relationships") {
    item = relation(row, person);
  } else if (key === "identifiers") {
    item = element("li", [row.scheme, row.value].filter(Boolean).join(" · "));
  } else {
    const value = textValue(row.source_value, row.value, row.text, row.title, row.name, row.source_label, row.label);
    const label = textType(row);
    const bounds = [row.earliest, row.latest].filter(Boolean);
    item = element("li", [label, value !== label && value].filter(Boolean).join(" · ") || t("Catalogue statement", "Katalogangabe"));
    const precision = datePrecision[row.precision];
    if (bounds.length || precision) {
      item.append(element("div", [
        bounds.length && t("Recorded bounds", "Erfasster Datierungsrahmen") + " · " + [...new Set(bounds)].join(" – "),
        precision && t(...precision),
      ].filter(Boolean).join(" · "), "pe-meta"));
    }
  }
  const references = evidenceDetail(row.evidence, labels);
  if (references) item.append(references);
  return item;
}

function limitedList(parent, values, render, label) {
  const list = element("ul");
  const more = element("button", label, "pe-more");
  more.type = "button";
  let cursor = 0;
  function append() {
    const firstNew = list.children.length;
    list.append(...values.slice(cursor, cursor + 12).map(render));
    cursor += 12;
    if (document.activeElement === more && cursor >= values.length) {
      const item = list.children[firstNew];
      item.tabIndex = -1;
      item.focus();
    }
    more.hidden = cursor >= values.length;
  }
  if (values.length) append();
  else more.hidden = true;
  more.addEventListener("click", append);
  parent.append(list, more);
}

function sourceLabels(person) {
  return new Map(person.evidence.items.filter(row => row.id).map(row => [
    row.id, row.collection ? [row.collection, row.source_row].filter(value => value !== undefined).join(" · ") : row.id,
  ]));
}

function personCard(person) {
  const card = element("article", undefined, "pe-record");
  const heading = element("h2");
  heading.append(recordLink(person.id, person.profile.label));
  const links = element("nav", undefined, "pe-record-links");
  links.setAttribute("aria-label", t("Representations of this entry", "Darstellungen dieses Eintrags"));
  links.append(
    anchor(t("API record", "API-Datensatz"), person.profile.links?.self),
  );
  if (person.profile.links?.ontology) {
    const path = api + "entities/" + encodeURIComponent(person.id) + "/ontology";
    links.append(anchor(t("Linked data", "Linked Data"), path));
  }
  const recordStatus = {
    master: t("Catalogue record", "Katalogeintrag"),
    reference_only: t("Reference entry", "Verweiseintrag"),
    snapshot_reference: t("Place snapshot reference", "Verweis aus dem Ortsabruf"),
    historical_notice: t("Historical entry notice", "Hinweis zu einem früheren Eintrag"),
  }[person.profile.record_status];
  card.append(heading, element("p", [person.id, recordStatus].filter(Boolean).join(" · "), "pe-meta"), links);
  const labels = sourceLabels(person);
  const dates = person.statements.items.filter(row => row.category === "date" && ["birth", "death"].includes(row.type));
  if (dates.length) {
    const list = element("ul", undefined, "pe-dates");
    list.append(...dates.slice(0, 4).map(row => rowItem("statements", row, person, labels)));
    card.append(list);
  }
  for (const [key, en, de] of sections) {
    const collection = person[key];
    const details = element("details");
    const count = collection.complete ? collection.items.length : [collection.items.length, collection.total].filter(n => n !== null).join(" / ");
    details.append(element("summary", t(en, de) + ` (${count})`));
    if (!collection.complete) {
      details.append(element("p", t("This view shows part of the collection.", "Die Ansicht zeigt einen Teil der Sammlung."), "pe-meta"));
    }
    if (collection.items.length) limitedList(details, collection.items, row => rowItem(key, row, person, labels), t("Show more rows", "Weitere Zeilen anzeigen"));
    else details.append(element("p", t("No rows returned.", "Keine Zeilen im Ergebnis."), "pe-meta"));
    const source = anchor(t("Open collection in the API", "Sammlung in der API öffnen"), person.profile.links?.[key]);
    source.classList.add("pe-source-api");
    details.append(source);
    card.append(details);
  }
  if (person.profile.dataset_version === person.edition.catalogue) {
    const matches = element("details", undefined, "pe-candidates");
    const target = element("div");
    matches.append(element("summary", t("Find entries to compare", "Einträge für den Vergleich suchen")), target);
    matches.addEventListener("toggle", () => {
      if (matches.open && !target.childElementCount) showMatches(target, { id: person.id });
    });
    card.append(matches);
  }
  return card;
}

function comparisonPanel(left, right, matches) {
  const box = element("section", undefined, "pe-overlap");
  box.append(element("h2", t("Shared references and direct links", "Gemeinsame Bezüge und direkte Verbindungen")));
  box.append(element("p", t("Follow the source references to assess how the two entries are connected.", "Die Quellennachweise zeigen, wie die beiden Einträge miteinander verbunden sind."), "pe-meta"));
  const direct = left.relationships.items.filter(row =>
    (row.subject?.id === left.id && row.object?.id === right.id) ||
    (row.subject?.id === right.id && row.object?.id === left.id));
  const categories = [
    [t("Direct links in the first entry", "Direkte Verbindungen im ersten Eintrag"), direct, left.relationships.complete,
      row => rowItem("relationships", row, left, sourceLabels(left))],
    [t("Identical identifier assertions", "Übereinstimmende Kennungsangaben"), matches.sharedIdentifiers, matches.complete.identifiers,
      value => overlapRow(`${value.scheme} · ${value.value}`, value, "identifiers", left, right)],
    [t("Other records linked to both", "Weitere mit beiden verknüpfte Einträge"), matches.sharedConnections, matches.complete.relationships,
      value => overlapRow(recordLink(value.id, value.left[0].endpoint.label), value, "relationships", left, right)],
  ];
  for (const [label, rows, complete, render] of categories) {
    const group = element("details");
    group.open = rows.length > 0;
    group.append(element("summary", `${label} (${rows.length})`));
    if (!complete) group.append(element("p", t("Counts refer to the loaded rows.", "Die Anzahl bezieht sich auf die geladenen Zeilen."), "pe-meta"));
    if (rows.length) limitedList(group, rows, render, t("Show more matches", "Weitere Übereinstimmungen anzeigen"));
    else group.append(element("p", t("No matches in the loaded rows.", "Keine Übereinstimmung in den geladenen Zeilen."), "pe-meta"));
    box.append(group);
  }
  return box;
}

function overlapRow(label, value, kind, left, right) {
  const item = element("li");
  const detail = element("details");
  const summary = element("summary");
  summary.append(label);
  detail.append(summary);
  for (const [person, rows] of [[left, value.left], [right, value.right]]) {
    detail.append(element("strong", person.profile.label));
    limitedList(detail, rows, row => rowItem(kind, row.relationship || row, person, sourceLabels(person)), t("Show more rows", "Weitere Zeilen anzeigen"));
  }
  item.append(detail);
  return item;
}

let lastRequest = Promise.resolve();
function request(url, options = {}) {
  const promise = lastRequest.then(() => fetch(url, { ...options, signal: AbortSignal.timeout(14000) }));
  lastRequest = promise.catch(() => {});
  return promise;
}

function initFinder() {
  const panel = root.querySelector(".pe-finder");
  const target = panel.querySelector("[data-pe-matches]");
  panel.hidden = false;
  for (const form of panel.querySelectorAll("[data-pe-search]")) {
    form.addEventListener("submit", event => {
      event.preventDefault();
      showMatches(target, Object.fromEntries(new FormData(form)));
    });
  }
}

function matchReason(match, person) {
  const label = {
    authority: t("Exact identifier", "Exakte Kennung"),
    catalogue_label: t("Matching catalogue label", "Übereinstimmender Anzeigename"),
    recorded_name: t("Matching recorded name form", "Übereinstimmende überlieferte Namensform"),
  }[match.kind];
  const reason = element("li", [label, match.scheme, match.value].filter(Boolean).join(" · "));
  if (match.assertions?.length || match.anchor_assertions?.length) {
    const details = element("details");
    details.append(element("summary", t("Recorded wording and sources", "Überlieferter Wortlaut und Quellen")));
    for (const [rows, rowLabel] of [
      [match.assertions, t("Candidate", "Treffer") + " · " + person.id],
      [match.anchor_assertions, t("Starting entry", "Ausgangseintrag")],
    ]) {
      if (!rows?.length) continue;
      details.append(element("strong", rowLabel));
      const list = element("ul");
      list.append(...rows.map(row => rowItem(match.kind === "authority" ? "identifiers" : "statements", row, person, new Map())));
      details.append(list);
    }
    reason.append(details);
  }
  return reason;
}

function renderCandidate(person, startingId) {
  const item = element("li", undefined, "pe-match");
  item.append(recordLink(person.id, `${person.label} · ${person.id}`));
  const actions = element("div", undefined, "pe-match-actions");
  if (startingId) {
    const criteria = new URLSearchParams({ a: startingId, b: person.id });
    actions.append(anchor(t("Compare entries", "Einträge vergleichen"), `${version}/${lang}/person-evidence?${criteria}`));
  } else {
    inputs.forEach((input, position) => {
      const button = element("button", position === 0 ? t("Use as first", "Als ersten Eintrag wählen") : t("Use as second", "Als zweiten Eintrag wählen"));
      button.type = "button";
      button.addEventListener("click", () => { input.value = person.id; input.focus(); });
      actions.append(button);
    });
  }
  item.append(actions);
  const reasons = element("ul", undefined, "pe-match-reasons");
  reasons.append(...person.matches.map(match => matchReason(match, person)));
  item.append(reasons);
  if (person.date_conflicts?.length) {
    const conflict = element("p", undefined, "pe-meta");
    conflict.append(...person.date_conflicts.map(kind => element("span", kind === "birth"
      ? t("Recorded birth ranges do not overlap.", "Die erfassten Geburtszeiträume überschneiden sich nicht.")
      : t("Recorded death ranges do not overlap.", "Die erfassten Sterbezeiträume überschneiden sich nicht."))));
    item.append(conflict);
  }
  if (person.dates?.length) {
    const dates = element("ul", undefined, "pe-match-dates");
    dates.append(...person.dates.map(row => rowItem("statements", row, person, new Map())));
    item.append(dates);
  } else {
    item.append(element("p", t("The catalogue export provides no birth or death date for this entry.",
      "Der Datenexport enthält für diesen Eintrag kein Geburts- oder Sterbedatum."), "pe-meta"));
  }
  return item;
}

function showMatches(target, criteria) {
  const message = element("p", undefined, "pe-meta");
  message.setAttribute("role", "status");
  const list = element("ul", undefined, "pe-match-list");
  const more = element("button", t("More results", "Weitere Treffer"), "pe-more");
  more.type = "button";
  more.hidden = true;
  target.replaceChildren(message, list, more);
  let next = null;
  async function loadPage() {
    message.textContent = t("Searching…", "Suche läuft …");
    more.disabled = true;
    try {
      const result = await loadPersonMatches(request, location.origin, expectedEdition, criteria, { next });
      const firstNew = list.children.length;
      list.append(...result.items.map(person => renderCandidate(person, criteria.id)));
      if (result.items.length && document.activeElement === more) list.children[firstNew].querySelector("a")?.focus();
      next = result.next;
      more.hidden = !next;
      more.textContent = t("More results", "Weitere Treffer");
      message.textContent = result.total
        ? t(`${list.children.length} of ${result.total} matching entries`, `${list.children.length} von ${result.total} Treffern`)
        : t("No matching person records in this search.", "Keine passenden Personeneinträge für diese Suche.");
    } catch {
      message.textContent = t("The match search could not be completed.", "Die Suche nach Übereinstimmungen konnte nicht abgeschlossen werden.");
      more.textContent = t("Retry", "Erneut versuchen");
      more.hidden = false;
    } finally {
      more.disabled = false;
    }
  }
  more.addEventListener("click", loadPage);
  loadPage();
}

function errorText(error) {
  switch (error?.code) {
    case "missing": return t("No record in this data edition.", "Kein Eintrag in dieser Datenausgabe.");
    case "type": return t("This identifier belongs to another record type.", "Diese Kennung gehört zu einem anderen Eintragstyp.");
    case "identifier": return t("Enter a valid original identifier.", "Geben Sie eine gültige Originalkennung ein.");
    case "inconsistent": return t("The response could not be verified against the edition.", "Die Antwort ließ sich der Datenausgabe nicht eindeutig zuordnen.");
    default: return t("The data could not be retrieved. Reload to try again.", "Die Daten konnten nicht abgerufen werden. Laden Sie die Seite erneut.");
  }
}

function saveButton(payload, edition) {
  const button = element("button", t("Download results (JSON)", "Ergebnis herunterladen (JSON)"), "pe-more");
  button.type = "button";
  button.addEventListener("click", () => {
    const bytes = JSON.stringify(payload, null, 2) + "\n";
    const url = URL.createObjectURL(new Blob([bytes], { type: "application/json" }));
    const a = element("a");
    a.href = url;
    a.download = `openMusiXplora-person-evidence-${edition.number}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  return button;
}

async function start() {
  initFinder();
  const selected = fields.map(field => params.get(field) || "");
  inputs.forEach((input, index) => { input.value = selected[index]; });
  const language = document.querySelector("header .switch");
  if (language && location.search) {
    language.href = new URL(language.href).pathname + location.search;
  }
  if (!selected.some(Boolean)) return;
  if (fields.some(field => params.getAll(field).length > 1) || (selected[0] && selected[0] === selected[1])) {
    status.textContent = t("Choose one or two different original identifiers.", "Wählen Sie eine oder zwei unterschiedliche Originalkennungen.");
    return;
  }
  status.textContent = t("Reading the edition and its sources…", "Datenausgabe und Quellen werden abgerufen …");
  try {
    const edition = await loadEdition(request, location.origin, number);
    if (edition.fingerprint !== root.dataset.fingerprint) {
      status.textContent = errorText({ code: "inconsistent" });
      return;
    }
    const ids = selected.filter(Boolean);
    const responses = await Promise.allSettled(ids.map(id => loadPersonEvidence(request, location.origin, edition, id, { maxPages: maximum })));
    const records = responses.filter(item => item.status === "fulfilled").map(item => item.value);
    status.textContent = "";
    responses.forEach((result, index) => {
      if (result.status === "rejected") output.append(element("p", ids[index] + " · " + errorText(result.reason), "notice"));
    });
    if (!records.length) return;
    const matches = records.length === 2 ? comparePersonEvidence(...records) : null;
    const toolbar = element("div", undefined, "pe-toolbar");
    toolbar.append(
      anchor(t("Edition description (JSON)", "Beschreibung der Datenausgabe (JSON)"), api + "edition-description"),
      saveButton({ format: "openMusiXplora-person-evidence/1", edition, requestedIds: ids,
        maximumPagesPerCollection: maximum, records, matches }, edition),
    );
    output.append(toolbar);
    const grid = element("div", undefined, "pe-records");
    grid.append(...records.map(personCard));
    output.append(grid);
    if (matches) output.append(comparisonPanel(...records, matches));
    const chart = element("div", undefined, "pe-chart");
    chart.tabIndex = 0;
    chart.setAttribute("role", "region");
    chart.setAttribute("aria-label", t("Relationship counts", "Anzahl der Beziehungen"));
    chart.append(renderPersonEvidenceSummary(records.map(person => ({ ...person, label: person.profile.label })), lang));
    output.append(chart);
  } catch (error) {
    status.textContent = errorText(error);
  }
}

start();
