import {loadTopology, TOPOLOGY_FAMILIES} from "./graph-topology.mjs";
import {combineProjections, displayedGraph, graphExport, matchingAssertions} from "./graph-export.mjs";

const root = document.querySelector("#relationship-graph[data-topology]");
const lang = document.documentElement.lang === "de" ? "de" : "en";
const t = (en, de) => lang === "de" ? de : en;
const number = new Intl.NumberFormat(lang);
const svgNS = "http://www.w3.org/2000/svg";
const families = {
  Person: ["Person", "Person"], Place: ["Place", "Ort"],
  Organization: ["Organisation", "Institution"], Object: ["Object", "Objekt"],
  Event: ["Event", "Ereignis"], Resource: ["Resource", "Ressource"],
  Sound: ["Sound recording", "Klangaufnahme"], Entity: ["Other record", "Weiterer Eintrag"],
};
const kinds = {
  relationship: ["Relationship", "Beziehung"], contribution: ["Contribution", "Mitwirkung"],
  property_event_context: ["Event context", "Ereigniskontext"],
  catalogue_link: ["Generic reference", "Allgemeiner Verweis"],
};
const labelFamily = family => t(...(families[family] || families.Entity));
const labelKind = kind => t(...(kinds[kind] || kinds.catalogue_link));
const glyph = step => step.forward.length ? (step.reverse.length ? "↔" : "→") : "←";
const allKinds = step => [...new Set([...step.forward, ...step.reverse])];
const pointKinds = step => allKinds(step).map(labelKind).join(" · ");
const pairMatch = (row, a, b) => (
  (row.subject?.id === a && row.object?.id === b) ||
  (row.subject?.id === b && row.object?.id === a)
);
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
function link(text, href) {
  const element = node("a", text);
  element.href = href;
  return element;
}
function button(text, action, cls) {
  const element = node("button", text, cls);
  element.type = "button";
  element.addEventListener("click", action);
  return element;
}
async function json(url, signal) {
  const response = await fetch(url, {credentials: "same-origin", signal});
  if (!response.ok) throw new Error("Data unavailable");
  return response.json();
}

function editionAccess({recordPin, selector, edition}) {
  const portable = Boolean(recordPin);
  const prefix = "/version/" + encodeURIComponent(selector);
  const api = id => prefix + "/api/v1/entities/" + encodeURIComponent(id);
  const local = (key, id) => "record.html?" + new URLSearchParams({lang, [key]: id});
  let archive, annotations;
  async function read(id) {
    archive ??= import("./record-reader.mjs").then(({createRecordReader}) =>
      createRecordReader({pin: recordPin, t, siteMode: true}));
    return (await (await archive).read("id", id)).obj;
  }
  async function editionJSON(url) {
    const value = await json(url);
    if (value.edition !== edition) throw new Error("Graph data belong to another data edition");
    return value;
  }
  return {
    recordURL: id => portable ? local("id", id) : prefix + "/" + lang + "/id/" + encodeURIComponent(id),
    evidenceURL: id => portable ? local("evidence", id) : prefix + "/" + lang + "/evidence/" + encodeURIComponent(id),
    async cards(ids) {
      if (portable) return (await import("./search.mjs")).cardsForIDs(ids);
      const chunks = [];
      let selected = [];
      for (const id of ids) {
        if (JSON.stringify([...selected, id]).length > 580 && selected.length) {
          chunks.push(selected);
          selected = [];
        }
        selected.push(id);
      }
      if (selected.length) chunks.push(selected);
      return (await Promise.all(chunks.map(group => editionJSON(prefix + "/api/v1/graph/records?"
        + new URLSearchParams({ids: JSON.stringify(group)}))))).flatMap(doc => doc.items);
    },
    async suggest(value, signal) {
      if (portable) return (await (await import("./search.mjs")).search(value, {limit: 6})).items;
      return (await json(prefix + "/" + lang + "/search/suggestions?" + new URLSearchParams({q:value}), signal)).items;
    },
    async assertions(a, b) {
      if (!portable) return editionJSON(api(a) + "/graph-assertions?" + new URLSearchParams({other:b}));
      const [first, second] = await Promise.all([read(a), read(b)]);
      return combineProjections(a, b, first, second);
    },
    async pairNotes(a, b) {
      if (portable) {
        annotations ??= json("editorial-annotations.json");
        return (await annotations).notes.filter(note => pairMatch({subject:{id:note.subject}, object:{id:note.object}}, a, b));
      }
      return (await json(api(a) + "/annotations")).items.filter(note =>
        (note.subject === a && note.object === b) || (note.subject === b && note.object === a));
    },
  };
}

function suggest(input, access) {
  const list = input.parentElement.querySelector(".graph-suggestions");
  let controller, timer;
  const clear = () => {
    clearTimeout(timer);
    controller?.abort();
    list.hidden = true;
    list.replaceChildren();
  };
  input.addEventListener("input", () => {
    clear();
    const value = input.value.trim();
    if (value.length < 2) return;
    controller = new AbortController();
    const signal = controller.signal;
    timer = setTimeout(async () => {
      try {
        const cards = await access.suggest(value, signal);
        if (signal.aborted) return;
        for (const card of cards) {
          const item = node("li");
          item.append(button(card.label + " · " + card.id, () => {
            input.value = card.id;
            input.focus();
            clear();
          }));
          list.append(item);
        }
        list.hidden = !cards.length;
      } catch { /* Exact original IDs remain usable. */ }
    }, 180);
  });
  input.parentElement.addEventListener("focusout", event => {
    if (!input.parentElement.contains(event.relatedTarget)) clear();
  });
  input.parentElement.addEventListener("keydown", event => {
    if (event.key === "Escape" && !list.hidden) {
      input.focus();
      clear();
    }
  });
  return clear;
}

function svgElement(name, attributes) {
  const element = document.createElementNS(svgNS, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  return element;
}

let graphSequence = 0;
let currentResize;
function diagram(columns, steps, label, recordLink, inspect) {
  currentResize?.disconnect();
  const graph = node("div", undefined, "graph-diagram");
  const svg = svgElement("svg", {"aria-hidden":"true"});
  const defs = svgElement("defs", {});
  const markerId = "graph-arrow-" + ++graphSequence;
  const mark = svgElement("marker", {id:markerId, markerWidth:7, markerHeight:7,
    markerUnits:"userSpaceOnUse", refX:6, refY:3.5, orient:"auto-start-reverse"});
  mark.append(svgElement("path", {d:"M 0 0 L 7 3.5 L 0 7 Z"}));
  defs.append(mark);
  svg.append(defs);
  graph.append(svg);
  const boxes = new Map();
  for (const ids of columns) {
    const column = node("div", undefined, "graph-column");
    for (const id of ids) {
      const el = recordLink(id, "graph-node");
      const name = label(id);
      el.replaceChildren(node("strong", name), node("small", id));
      boxes.set(id, el);
      column.append(el);
    }
    graph.append(column);
  }
  const lines = steps.map(step => {
    const path = svgElement("path", {class:"graph-connection"
      + (allKinds(step).every(kind => kind === "catalogue_link") ? " generic" : "")});
    if (step.forward.length) path.setAttribute("marker-end", "url(#" + markerId + ")");
    if (step.reverse.length) path.setAttribute("marker-start", "url(#" + markerId + ")");
    const hit = svgElement("path", {class:"graph-hit"});
    hit.addEventListener("click", () => {
      for (const line of svg.querySelectorAll(".graph-connection")) line.classList.remove("selected");
      path.classList.add("selected");
      inspect(step);
    });
    svg.append(path, hit);
    return {step, path, hit};
  });
  const draw = () => {
    const bounds = graph.getBoundingClientRect();
    for (const {step, path, hit} of lines) {
      const a = boxes.get(step.from).getBoundingClientRect();
      const b = boxes.get(step.to).getBoundingClientRect();
      const sign = a.x < b.x ? 1 : -1;
      const start = (sign === 1 ? a.right : a.left) - bounds.left + 3 * sign;
      const end = (sign === 1 ? b.left : b.right) - bounds.left - 4 * sign;
      const y1 = a.top + a.height / 2 - bounds.top;
      const y2 = b.top + b.height / 2 - bounds.top;
      const mid = (start + end) / 2;
      const curve = `M ${start} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${end} ${y2}`;
      path.setAttribute("d", curve);
      hit.setAttribute("d", curve);
    }
  };
  currentResize = new ResizeObserver(draw);
  currentResize.observe(graph);
  for (const box of boxes.values()) currentResize.observe(box);
  requestAnimationFrame(draw);
  return graph;
}

function init() {
  const access = editionAccess(root.dataset);
  const form = root.querySelector("form");
  const output = root.querySelector(".graph-output");
  const results = root.querySelector(".graph-result");
  const stats = root.querySelector(".graph-status");
  const inspector = root.querySelector(".graph-inspector");
  const interpretations = root.querySelector(".graph-interpretation");
  const inputs = [form.elements.namedItem("focus"), form.elements.namedItem("target")];
  const clearHints = inputs.map(input => suggest(input, access));
  const linkMode = root.querySelector("[name=links]");
  const direction = root.querySelector("[name=direction]");
  const family = root.querySelector("[name=family]");
  const cards = new Map();
  const descriptor = JSON.parse(root.dataset.topology);
  const name = id => cards.get(id)?.label || id;
  const title = id => name(id) === id ? id : name(id) + " · " + id;
  const recordLink = (id, cls) => {
    const anchor = link(title(id), access.recordURL(id));
    if (cls) anchor.className = cls;
    return anchor;
  };
  const otherLanguage = document.querySelector(".graph-language, .switch[hreflang]");
  function populateURL() {
    const params = new URLSearchParams(location.search);
    inputs[0].value = params.get("focus") || "";
    inputs[1].value = params.get("target") || "";
    linkMode.value = params.get("links") === "catalogue" ? "catalogue" : "typed";
    direction.value = ["forward", "reverse"].includes(params.get("direction")) ? params.get("direction") : "either";
    family.value = TOPOLOGY_FAMILIES.includes(params.get("family")) ? params.get("family") : "";
    const offset = params.get("offset") || "0";
    return /^[0-9]{1,7}$/u.test(offset) ? Number(offset) : 0;
  }
  function updateURL(a, b, offset, push) {
    const params = new URLSearchParams({focus:a});
    if (b) params.set("target", b);
    if (linkMode.value !== "typed") params.set("links", linkMode.value);
    if (direction.value !== "either") params.set("direction", direction.value);
    if (family.value) params.set("family", family.value);
    if (offset) params.set("offset", offset);
    const url = new URL(location.href);
    url.search = params.toString();
    if (url.href !== location.href) history[push ? "pushState" : "replaceState"](null, "", url);
    if (otherLanguage) otherLanguage.search = params.toString();
  }
  for (const kind of TOPOLOGY_FAMILIES) family.add(new Option(labelFamily(kind), kind));
  const initialOffset = populateURL();

  let topology, generation = 0, selection = 0;
  async function readTopology() {
    topology ??= loadTopology(descriptor, root.dataset.edition).catch(error => {
      topology = undefined;
      throw error;
    });
    return topology;
  }

  function status(text) {
    stats.textContent = text;
    output.hidden = false;
  }

  function vocabulary(row) {
    const role = row.role_term || row.controlled_term || row.source_term || {};
    const primary = role.labels?.[lang] || (lang === "en" ? row.role : row.source_role) || role.label;
    const source = row.source_role || role.source_label || (row.source_term?.label);
    return [primary, source && source !== primary ? source : null].filter(Boolean);
  }

  function inspect(step, focusControl) {
    const serial = ++selection;
    const heading = node("h2", t("Relationship evidence", "Beziehungsnachweise"));
    const content = node("div", t("Loading statements…", "Quellenaussagen werden geladen …"));
    content.setAttribute("aria-live", "polite");
    const pivot = button(t("Explore from this record", "Von diesem Eintrag aus erkunden"), () => {
      inputs[0].value = step.to;
      inputs[1].value = "";
      render(0, false, true);
      inputs[0].focus();
    });
    const close = button(t("Close evidence", "Nachweise schließen"), () => {
      ++selection;
      inspector.hidden = true;
      (focusControl || results.querySelector("button"))?.focus();
    });
    inspector.replaceChildren(heading, content, pivot, close);
    inspector.hidden = false;
    heading.tabIndex = -1;
    heading.focus({preventScroll:true});
    inspector.scrollIntoView({block:"nearest"});
    access.assertions(step.from, step.to).then(doc => {
      if (serial !== selection) return;
      const rows = matchingAssertions(doc.items, step);
      const summary = node("p");
      summary.append(recordLink(step.from), " " + glyph(step) + " ", recordLink(step.to));
      const list = node("ol", undefined, "graph-statements");
      for (const row of rows) {
        const item = node("li");
        const [primary, source] = vocabulary(row);
        const label = node("strong", primary || labelKind(row.type));
        const perspective = row.perspective ?? doc.perspective;
        item.append(recordLink(row.subject.id), " → ", recordLink(row.object.id), node("br"), label);
        if (source) item.append(" · ", source);
        if (primary && perspective) {
          item.append(" · " + t("Role as seen from ", "Rolle aus Sicht von "), recordLink(perspective));
        }
        if (row.other_projection) {
          const [otherRole, otherSource] = vocabulary(row.other_projection);
          if (otherRole && (otherRole !== primary || otherSource !== source)) {
            item.append(node("br"), node("strong", otherRole));
            if (otherSource) item.append(" · ", otherSource);
            item.append(" · " + t("Role as seen from ", "Rolle aus Sicht von "), recordLink(row.other_projection.perspective));
          }
        }
        if (row.basis?.origin === "editorial_contribution") {
          item.append(" · " + t("Editorial contribution", "Redaktioneller Beitrag"));
        }
        const evidence = node("ul");
        for (const href of new Set([...(row.evidence ?? []), ...(row.other_projection?.evidence ?? [])])) {
          const match = String(href).match(/\/api\/v1\/evidence\/([^/#?]+)$/u);
          if (!match) continue;
          const reference = node("li");
          reference.append(link(t("Source reference", "Quellennachweis") + " · " + match[1],
            access.evidenceURL(decodeURIComponent(match[1]))));
          evidence.append(reference);
        }
        if (evidence.childElementCount) item.append(evidence);
        list.append(item);
      }
      content.replaceChildren(summary, rows.length ? list : node("p", t(
        "No statement details were returned for this connection.",
        "Zu dieser Verbindung konnten keine Quellenaussagen geladen werden.")));
    }).catch(() => {
      if (serial === selection) content.textContent = t("Statement details could not be loaded.", "Die Quellenaussagen konnten nicht geladen werden.");
    });
  }

  function edgeButton(step, short = false) {
    const text = short ? glyph(step) + " " + pointKinds(step)
      : name(step.from) + " " + glyph(step) + " " + name(step.to) + " · " + pointKinds(step);
    const action = button(text, () => inspect(step, action), "graph-edge");
    if (short) action.setAttribute("aria-label", name(step.from) + " " + glyph(step) + " "
       + name(step.to) + " · " + pointKinds(step));
    return action;
  }

  function compareMatrix(paths, a, b) {
    const matrix = node("details", undefined, "graph-matrix");
    matrix.append(node("summary", t("Connection matrix", "Verbindungsmatrix")));
    const table = node("table");
    table.append(node("caption", t("Shared neighbors shown on this page", "Gemeinsame Nachbareinträge auf dieser Seite")));
    const header = node("tr");
    for (const title of [t("Shared neighbor", "Gemeinsamer Nachbareintrag"), name(a), name(b)]) {
      const heading = node("th", title);
      heading.scope = "col";
      header.append(heading);
    }
    const head = node("thead");
    head.append(header);
    const body = node("tbody");
    for (const via of paths) {
      const row = node("tr");
      const heading = node("th");
      heading.scope = "row";
      heading.append(recordLink(via.id), node("small", labelFamily(cards.get(via.id)?.type)));
      row.append(heading);
      for (const edge of via.steps) {
        const item = node("td");
        item.append(edgeButton(edge, true));
        row.append(item);
      }
      body.append(row);
    }
    table.append(head, body);
    matrix.append(table);
    return matrix;
  }

  function showConnections(a, b, data, offset, pageSize) {
    const pair = Boolean(b);
    let steps, columns;
    const rows = node("ol", undefined, "graph-edge-list");
    if (pair) {
      for (const edge of data.direct) {
        const row = node("li");
        row.append(node("strong", t("Direct connection", "Direkte Verbindung")), edgeButton(edge));
        rows.append(row);
      }
      for (const path of data.via) {
        const row = node("li");
        const caption = node("strong");
        caption.append(t("Via ", "Über "), recordLink(path.id));
        row.append(caption, ...path.steps.map(step => edgeButton(step)));
        rows.append(row);
      }
      steps = data.via.length ? data.via.flatMap(path => path.steps) : data.direct;
      columns = [[a], data.via.map(path => path.id), [b]];
    } else {
      steps = data.neighbors.map(row => ({...row, from:a, to:row.id}));
      const incoming = steps.filter(edge => !edge.forward.length).map(edge => edge.to);
      const outgoing = steps.filter(edge => edge.forward.length).map(edge => edge.to);
      columns = [incoming, [a], outgoing];
      for (const edge of steps) {
        const row = node("li");
        row.append(recordLink(edge.to), edgeButton(edge, true));
        rows.append(row);
      }
    }
    const list = node("details", undefined, "graph-text");
    list.append(node("summary", t("Connections and evidence", "Verbindungen und Nachweise")), rows);
    list.open = matchMedia("(max-width: 42rem)").matches;
    const legend = node("p", t(
      "Arrows show the documented direction. Dashed lines mark generic references. Select a connection for its evidence.",
      "Pfeile zeigen die überlieferte Richtung. Gestrichelte Linien kennzeichnen allgemeine Verweise. Wählen Sie eine Verbindung für die zugehörigen Nachweise."
    ), "meta graph-legend");
    results.append(diagram(columns, steps, name, recordLink, inspect), legend);
    if (pair && data.direct.length && data.via.length) {
      const direct = node("p", t("Direct connection", "Direkte Verbindung") + " ");
      direct.append(edgeButton(data.direct[0], true));
      results.append(direct);
    }
    results.append(list);
    if (pair && data.via.length) results.append(compareMatrix(data.via, a, b));
    if (offset || data.more) {
      const pager = node("div", undefined, "graph-pager");
      if (offset) pager.append(button(t("Previous connections", "Vorherige Verbindungen"), () => render(Math.max(0, offset - pageSize), true, true)));
      if (data.more) pager.append(button(t("Next connections", "Weitere Verbindungen"), () => render(offset + pageSize, true, true)));
      results.append(pager);
    }
  }

  function appendExport(selection, data, display, serial) {
    const controls = node("div", undefined, "graph-export");
    const feedback = node("span", "", "meta");
    feedback.setAttribute("role", "status");
    const action = button(t("Download displayed graph (ZIP)", "Angezeigten Graphen herunterladen (ZIP)"), async () => {
      action.disabled = true;
      feedback.textContent = t("Preparing graph download…", "Der Graph-Export wird vorbereitet …");
      try {
        const archive = await graphExport({selection, data, display, cards, readAssertions:access.assertions,
          topology:descriptor, selector:root.dataset.selector, language:lang, portable:Boolean(root.dataset.recordPin)});
        if (serial !== generation) return;
        const url = URL.createObjectURL(archive);
        const download = link("", url);
        download.download = `openMusiXplora-graph-v${root.dataset.selector}-${selection.offset}.zip`;
        download.click();
        setTimeout(() => URL.revokeObjectURL(url), 30_000);
        feedback.textContent = t("Graph download ready.", "Der Graph-Export steht zum Download bereit.");
      } catch {
        feedback.textContent = t("The download could not be prepared. Try again to reload the relationship evidence.",
          "Der Download konnte nicht erstellt werden. Versuchen Sie es erneut, um die Beziehungsnachweise neu zu laden.");
      } finally {
        action.disabled = false;
      }
    });
    controls.append(action, feedback);
    results.append(controls);
  }

  async function render(offset = 0, moveFocus = false, push = false) {
    const serial = ++generation;
    ++selection;
    clearHints.forEach(clear => clear());
    currentResize?.disconnect();
    results.replaceChildren();
    interpretations.replaceChildren();
    inspector.hidden = true;
    const [a, b] = inputs.map(input => input.value);
    if (!a) { output.hidden = true; return; }
    updateURL(a, b, offset, push);
    if (a === b) {
      status(t("Choose a different comparison record.", "Wählen Sie einen anderen Vergleichseintrag."));
      return;
    }
    status(t("Loading the relationship graph…", "Der Beziehungsgraph wird geladen …"));
    const pageSize = b ? 6 : 10;
    try {
      const graph = await readTopology();
      if (serial !== generation) return;
      const missing = [a, b].filter(id => id && !graph.has(id));
      if (missing.length) {
        status(t("Original ID outside the base graph: ", "Originalkennung außerhalb des Grundexports: ") + missing.join(", "));
        return;
      }
      const scope = {mode:linkMode.value, direction:direction.value, families:family.value ? [family.value] : [], offset, limit:pageSize};
      const data = b ? graph.paths(a, b, scope) : graph.neighbors(a, scope);
      if (offset && offset >= (b ? data.viaTotal : data.total)) {
        render(0, moveFocus);
        return;
      }
      const added = b ? data.via.map(row => row.id) : data.neighbors.map(row => row.id);
      const pending = [...new Set([a, b, ...added].filter(Boolean))].filter(id => !cards.has(id));
      for (const item of await access.cards(pending)) cards.set(item.id, item);
      if (serial !== generation) return;
      if (!data.total) {
        status(b ? t("No direct or two-step connection under these filters.", "Unter diesen Filtern gibt es keine direkte Verbindung und keinen Pfad über einen Zwischeneintrag.")
          : t("No direct neighbors under these filters.", "Unter diesen Filtern gibt es keine direkten Nachbareinträge."));
        const selected = node("p");
        selected.append(recordLink(a));
        if (b) selected.append(" · ", recordLink(b));
        results.append(selected);
      } else {
        const count = number.format(data.total);
        const shown = number.format(added.length + (b ? data.direct.length : 0));
        status(b ? t(`${count} connections · ${shown} shown`, `${count} Verbindungen · ${shown} angezeigt`)
          : t(`${count} direct neighbors · ${shown} shown`, `${count} direkte Nachbareinträge · ${shown} angezeigt`));
        showConnections(a, b, data, offset, pageSize);
        const selected = {focus:a, target:b, links:scope.mode, direction:scope.direction, family:scope.families[0] || "", offset, limit:pageSize};
        appendExport(selected, data, displayedGraph(a, b, data), serial);
      }
      if (moveFocus) results.querySelector("button, a")?.focus();
      if (b) {
        access.pairNotes(a, b).then(notes => {
          if (serial !== generation || !notes.length) return;
          const box = node("details");
          box.append(node("summary", t("Editorial interpretation", "Redaktionelle Einordnung")));
          for (const note of notes) {
            const body = node("p", note.labels?.[lang] || note.labels?.en);
            body.append(" ", link(t("Read the interpretation and its evidence", "Einordnung und Nachweise lesen"), access.recordURL(note.subject)));
            box.append(body);
          }
          interpretations.replaceChildren(box);
        }).catch(() => {});
      }
    } catch {
      if (serial === generation) status(t("The graph could not be loaded. The record pages remain available.",
        "Der Graph konnte nicht geladen werden. Die Eintragsseiten sind weiterhin verfügbar."));
    }
  }

  form.addEventListener("submit", event => { event.preventDefault(); render(0, false, true); });
  window.addEventListener("popstate", () => render(populateURL()));
  for (const control of [linkMode, direction, family]) control.addEventListener("change", () => render());
  if (inputs[0].value) render(initialOffset);
}

if (root) init();
