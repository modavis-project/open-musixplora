import { validCoordinates } from "./evidence-map.mjs";

const pageSize = 16;
// Match the typed event-location links accepted by object_history.py.
const siteRoles = new Set(["21.03.", "21.05.", "21.06.", "21.07.", "21.08.", "21.09.", "21.10."]);
const svgNS = "http://www.w3.org/2000/svg";

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function link(text, href) {
  const anchor = element("a", text);
  anchor.href = href;
  return anchor;
}

function other(row, id) {
  if (row.subject?.id === id) return row.object;
  if (row.object?.id === id) return row.subject;
  return null;
}

function localized(term, lang) {
  return term?.labels?.[lang] || term?.label || term?.source_label || "";
}

export function eventKeys(relationships, id) {
  const events = new Map();
  for (const row of relationships || []) {
    const entry = other(row, id);
    if (entry?.type !== "Event" || !entry.url || !entry.id || ["shared_media", "source_redirect"].includes(row.type)) continue;
    if (!events.has(entry.id)) events.set(entry.id, []);
    events.get(entry.id).push(row);
  }
  return events;
}

function locationRole(row, otherEntry) {
  const term = row.controlled_term;
  return otherEntry?.type === "Place" && otherEntry.url && row.type === "contribution" &&
    term?.scheme === "musixplora:contribution-role" && siteRoles.has(term?.code);
}

export async function readPortable(linked, cursor, readRecord) {
  const wanted = [...linked.keys()].slice(cursor, cursor + pageSize);
  const places = new Map();
  function readPlace(id) {
    if (!places.has(id)) places.set(id, readRecord(id));
    return places.get(id);
  }
  async function getEvent(id) {
    const obj = await readRecord(id);
    if (obj?.profile?.id !== id || obj.profile.type !== "Event") throw Error("Event record missing");
    const actors = [], locations = [];
    for (const row of obj.relationships || []) {
      const entry = other(row, id);
      if (["Person", "Organization"].includes(entry?.type)) actors.push(row);
      else if (locationRole(row, entry)) locations.push([entry, row]);
    }
    const positionLists = await Promise.all(locations.map(async ([entry, row]) => {
      const location = await readPlace(entry.id);
      if (location?.profile?.id !== entry.id || location.profile.type !== "Place") throw Error("Place record missing");
      return (location.profile.facts || []).filter(fact => fact.type === "coordinates" && validCoordinates(fact.latitude, fact.longitude)).map(fact => ({
        id: entry.id, label: entry.label || entry.id, lat: fact.latitude, lon: fact.longitude, role: row.controlled_term,
        evidence: [...new Set([...(row.evidence || []), ...(fact.evidence || [])])].sort(),
      }));
    }));
    return { id, label: obj.profile.label || id, facts: (obj.profile.facts || []).filter(fact => fact.type === "event_statement"),
      links: linked.get(id), actors, places: positionLists.flat() };
  }
  const events = [];
  // A page may contain several event records from different archive blocks.
  for (let i = 0; i < wanted.length; i += 4) {
    events.push(...await Promise.all(wanted.slice(i, i + 4).map(getEvent)));
  }
  const end = cursor + wanted.length;
  return { events, total: linked.size, next: end < linked.size ? end : null };
}

function day(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const milliseconds = Date.parse(value + "T00:00:00Z");
  if (!Number.isFinite(milliseconds) || new Date(milliseconds).toISOString().slice(0, 10) !== value) return null;
  return milliseconds;
}

export function eventDates(fact) {
  const supplied = [];
  for (const row of fact?.dates || []) {
    const lower = day(row.earliest);
    const upper = day(row.latest);
    const source = row.source_value || row.value;
    if (!source && lower === null && upper === null) continue;
    supplied.push({ lower, upper, source, position: row.type, precision: row.precision });
  }
  const start = supplied.find(row => row.position === "start_in_source");
  const end = supplied.find(row => row.position === "end_in_source");
  const bounded = row => row && row.lower !== null && row.upper !== null && row.lower <= row.upper;
  if (bounded(start) && bounded(end) && start.lower <= end.upper && start.source !== end.source) {
    const core = start.upper < end.lower ? [start.upper, end.lower] : null;
    return { kind: "span", lower: start.lower, upper: end.upper, core, rows: supplied };
  }
  if (start && end && start.source !== end.source) return { kind: "unplotted", rows: supplied };
  const explicit = start || end || supplied[0];
  if (/^\s*(?:vor|nach|bis|seit|ab|before|after|until|since)\b/iu.test(explicit?.source || "")) {
    return { kind: "open", rows: supplied };
  }
  if (!bounded(explicit)) return { kind: "unplotted", rows: supplied };
  const kind = explicit.lower === explicit.upper && explicit.precision === "day" ? "day" : "bounds";
  return { kind, lower: explicit.lower, upper: explicit.upper, rows: supplied };
}

function iso(milliseconds) {
  return new Date(milliseconds).toISOString().slice(0, 10);
}

function sourceId(href) {
  const last = String(href).match(/\/evidence\/([^\/#?]+)(?:[?#].*)?$/)?.[1];
  if (!last) return null;
  try { return decodeURIComponent(last); } catch { return null; }
}

function refs(rows) {
  return [...new Set(rows.flatMap(row => row?.evidence || []).map(sourceId).filter(Boolean))];
}

function track(dates, axis) {
  const plot = document.createElementNS(svgNS, "svg");
  plot.setAttribute("viewBox", "0 0 400 16");
  plot.setAttribute("preserveAspectRatio", "none");
  plot.setAttribute("aria-hidden", "true");
  plot.classList.add("object-history-track");
  const [left, right] = axis;
  function line(x, end, style) {
    const mark = document.createElementNS(svgNS, "line");
    mark.setAttribute("x1", x);
    mark.setAttribute("x2", end);
    mark.setAttribute("y1", "8");
    mark.setAttribute("y2", "8");
    mark.setAttribute("class", style);
    mark.setAttribute("vector-effect", "non-scaling-stroke");
    plot.append(mark);
  }
  const x = value => 6 + (value - left) * 388 / Math.max(86400000, right - left);
  line(6, 394, "history-rule");
  if (dates.lower !== undefined) {
    const from = x(dates.lower), to = x(dates.upper);
    if (dates.kind === "day") line(from - 1, from + 1, "history-day");
    else {
      line(from, Math.max(from + 1, to), "history-bounds");
      if (dates.core) line(...dates.core.map(x), "history-span");
    }
  }
  return plot;
}

function wording(dates, t) {
  const items = dates.rows.map(row => row.source || (row.lower !== null ? iso(row.lower) : "")).filter(Boolean);
  if (!items.length) return t("Undated", "Undatiert");
  if (dates.kind === "span") return items.slice(0, 2).join("–") + " · " + t("Recorded start and end", "Überlieferter Beginn und Abschluss");
  const raw = [...new Set(items)].join(" · ");
  if (dates.kind === "open") return raw + " · " + t("Open-ended date", "Offene Datierung");
  if (dates.kind === "unplotted") return raw + " · " + t("Date bounds incomplete", "Datierungsgrenzen unvollständig");
  if (dates.kind === "bounds" && dates.rows[0].precision === "unknown") {
    return raw + " · " + t("Date bounds ", "Datierungsgrenzen ") + iso(dates.lower) + "–" + iso(dates.upper);
  }
  return raw;
}

function showEvents(events, lang, recordHref, evidenceHref) {
  const t = (en, de) => lang === "de" ? de : en;
  const entries = events.flatMap(event => (event.facts?.length ? event.facts : [{}]).map(fact => ({ event, fact, dates: eventDates(fact) })));
  entries.sort((a, b) => (a.dates.lower ?? Infinity) - (b.dates.lower ?? Infinity));
  const boundRows = entries.filter(entry => entry.dates.lower !== undefined);
  const axis = boundRows.length ? [Math.min(...boundRows.map(row => row.dates.lower)), Math.max(...boundRows.map(row => row.dates.upper))] : null;
  const list = element("ol", undefined, "object-history-entries");
  const content = element("div");
  function attachEvidence(target, keys) {
    keys.forEach((id, index) => target.append(index ? " · " : "", link(t("Source ", "Nachweis ") + (index + 1), evidenceHref(id))));
  }
  if (axis) {
    const year = milliseconds => String(new Date(milliseconds).getUTCFullYear());
    const ticks = element("div", undefined, "object-history-scale");
    ticks.setAttribute("aria-hidden", "true");
    ticks.append(element("span", year(axis[0])), element("span", axis[1] - axis[0] < 86400000 ? "" : year(axis[1])));
    const legend = element("p", t("Dots mark exact days. Dashed bars show date bounds. Solid bars mark spans between a recorded start and end.",
      "Punkte markieren taggenaue Datierungen. Gestrichelte Balken zeigen Datierungsgrenzen, durchgezogene Balken den Zeitraum zwischen überliefertem Beginn und Ende."), "history-legend");
    content.append(legend, ticks);
  }
  for (const {event, fact, dates} of entries) {
    const item = element("li", undefined, "object-history-event");
    const header = element("div", undefined, "object-history-row");
    const description = element("div");
    const title = localized(fact.controlled_term, lang) || fact.source_role || event.label;
    description.append(link(title, recordHref(event.id)));
    const date = element("span", wording(dates, t), "history-timing");
    description.append(date);
    if (fact.place_label) {
      const place = element("span", t("Place in source: ", "Ortsangabe in der Quelle: "), "history-location-text");
      place.append(fact.place?.id ? link(fact.place_label, recordHref(fact.place.id)) : fact.place_label);
      if (fact.place?.binding === "exact_name") place.append(t(" (matched by name)", " (über Ortsnamen zugeordnet)"));
      description.append(place);
    }
    header.append(description);
    if (axis && dates.lower !== undefined) header.append(track(dates, axis));
    item.append(header);
    const sources = refs([fact, fact.place, ...(fact.dates || [])]);
    const objectSources = refs(event.links || []);
    if (sources.length || objectSources.length || event.actors?.length) {
      const details = element("details", undefined, "object-history-context");
      details.append(element("summary", t("Context and sources", "Kontext und Quellennachweise")));
      if (event.actors?.length) {
        const contributors = element("ul");
        for (const actor of event.actors) {
          const entry = other(actor, event.id);
          if (!entry) continue;
          const row = element("li");
          const name = entry.label || entry.id || t("Unnamed entry", "Eintrag ohne Bezeichnung");
          row.append(entry.url ? link(name, recordHref(entry.id)) : name);
          const role = localized(actor.role_term || actor.controlled_term, lang) || actor.role || actor.source_role || actor.source_term?.label;
          row.append(" · ", role || t("Relationship type unspecified", "Beziehungsart nicht überliefert"));
          const evidence = refs([actor]);
          if (evidence.length) {
            row.append(" · ");
            attachEvidence(row, evidence);
          }
          contributors.append(row);
        }
        details.append(contributors);
      }
      if (sources.length) {
        const p = element("p", t("Event statement ", "Ereignisangabe ") + "· ");
        attachEvidence(p, sources);
        details.append(p);
      }
      if (objectSources.length) {
        const p = element("p", t("Link to this object ", "Verknüpfung mit diesem Objekt ") + "· ");
        attachEvidence(p, objectSources);
        details.append(p);
      }
      item.append(details);
    }
    list.append(item);
  }
  content.append(list);
  return content;
}

function optionalMap(events, lang, recordHref, evidenceHref) {
  const t = (en, de) => lang === "de" ? de : en;
  const points = new Map();
  let withCoordinates = 0;
  for (const event of events) {
    const locations = (event.places || []).filter(p => validCoordinates(p.lat, p.lon));
    if (locations.length) withCoordinates += 1;
    for (const place of locations) {
      const key = JSON.stringify([place.id, place.lat, place.lon]);
      if (!points.has(key)) points.set(key, { ...place, href: recordHref(place.id), roles: new Set(), sources: new Set() });
      const item = points.get(key);
      item.roles.add(localized(place.role, lang));
      for (const id of refs([place])) item.sources.add(evidenceHref(id));
    }
  }
  if (!points.size) return null;
  const panel = element("details", undefined, "object-history-map");
  panel.append(element("summary", t("Map of documented places", "Karte belegter Orte")));
  const label = t(`${withCoordinates} of ${events.length} displayed events have a typed place link and recorded coordinates`,
    `${withCoordinates} von ${events.length} angezeigten Ereignissen sind über eine Ortsrolle mit überlieferten Koordinaten verknüpft`);
  let started = false;
  panel.addEventListener("toggle", async () => {
    if (started || !panel.open) return;
    started = true;
    try {
      const { evidenceMap } = await import("./evidence-map.mjs");
      const map = await evidenceMap({ lang, label, points: [...points.values()].map(point => ({
        ...point, note: [...point.roles].filter(Boolean).join(" · "), sources: [...point.sources],
      })) });
      if (map) panel.append(map);
    } catch {
      panel.append(element("p", t("The map could not be loaded.", "Die Karte konnte nicht geladen werden.")));
    }
  });
  return panel;
}

export function historyPanel({ lang, read, recordHref, evidenceHref }) {
  const t = (en, de) => lang === "de" ? de : en;
  const panel = element("details", undefined, "object-history");
  panel.id = "object-history";
  const status = element("p", undefined, "object-history-status");
  status.setAttribute("role", "status");
  const content = element("div");
  const more = element("button", t("Load more events", "Weitere Ereignisse laden"), "secondary");
  more.type = "button";
  more.hidden = true;
  panel.append(element("summary", t("Event history", "Ereignisgeschichte")), status, content, more);
  const events = [];
  let cursor = 0;
  let loading = false;
  async function load() {
    if (cursor === null || loading) return;
    loading = true;
    more.disabled = true;
    status.textContent = t("Loading events…", "Ereignisse werden geladen …");
    try {
      const page = await read(cursor);
      events.push(...page.events);
      cursor = page.next;
      const list = showEvents(events, lang, recordHref, evidenceHref);
      const map = optionalMap(events, lang, recordHref, evidenceHref);
      const mapOpen = content.querySelector(".object-history-map")?.open;
      content.replaceChildren(...(map ? [list, map] : [list]));
      if (map && mapOpen) map.open = true;
      status.textContent = t(`${events.length} of ${page.total} linked events`, `${events.length} von ${page.total} verknüpften Ereignissen`);
      if (cursor === null && document.activeElement === more) panel.querySelector("summary").focus();
      more.hidden = cursor === null;
    } catch {
      status.textContent = t("Events could not be loaded.", "Die Ereignisse konnten nicht geladen werden.");
      more.hidden = false;
    } finally {
      more.disabled = false;
      loading = false;
    }
  }
  more.addEventListener("click", load);
  panel.addEventListener("toggle", () => { if (panel.open && !events.length) load(); });
  if (location.hash === "#object-history") {
    panel.open = true;
    requestAnimationFrame(() => panel.scrollIntoView());
  }
  return panel;
}

if (typeof document !== "undefined") {
  for (const mount of document.querySelectorAll("[data-object-history]")) {
    const { objectHistory, recordBase, evidenceBase } = mount.dataset;
    mount.replaceWith(historyPanel({
      lang: document.documentElement.lang,
      async read(cursor) {
        const url = new URL(objectHistory, location.href);
        url.searchParams.set("cursor", cursor);
        const response = await fetch(url, { mode: "same-origin" });
        if (!response.ok) throw Error(String(response.status));
        return response.json();
      },
      recordHref: id => recordBase + encodeURIComponent(id),
      evidenceHref: id => evidenceBase + encodeURIComponent(id),
    }));
  }
}
