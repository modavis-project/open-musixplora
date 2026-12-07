import {loadTopology, TOPOLOGY_FAMILIES} from "./graph-topology.mjs";
import {combineProjections, displayedGraph, graphExport, matchingAssertions} from "./graph-export.mjs";

const root = document.querySelector("#relationship-graph[data-topology]");
const lang = document.documentElement.lang === "de" ? "de" : "en";
const t = (en, de) => lang === "de" ? de : en;
const number = new Intl.NumberFormat(lang);
const svgNS = "http://www.w3.org/2000/svg";
const embedded = Boolean(root?.dataset.recordPin) && new URLSearchParams(location.search).get("embed") === "1";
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
const conceptID = term => {
  const id = term?.id || term?.concept_id;
  return typeof id === "string" && /^\/vocab\/[a-z][a-z0-9-]*\/(?:[A-Za-z0-9_.~!$&'()*+,;=:@-]|%[A-Fa-f0-9]{2})+$/u.test(id)
    && !/\/(?:\.|%2e){1,2}$/iu.test(id) ? id : null;
};
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
function link(text, href) {
  const element = node("a", text);
  element.href = href;
  if (embedded && href !== "#") {
    element.target = "_blank";
    element.rel = "noopener noreferrer";
  }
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
  const records = new Map();
  async function read(id) {
    archive ??= import("./record-reader.mjs").then(({createRecordReader}) =>
      createRecordReader({pin: recordPin, t, siteMode: true, embedded}));
    if (!records.has(id)) {
      if (records.size >= 24) records.delete(records.keys().next().value);
      records.set(id, archive.then(reader => reader.read("id", id)).then(result => result.obj)
        .catch(error => { records.delete(id); throw error; }));
    }
    return records.get(id);
  }
  async function editionJSON(url) {
    const value = await json(url);
    if (value.edition !== edition) throw new Error("Graph data belong to another data edition");
    return value;
  }
  return {
    recordURL: id => portable ? local("id", id) : prefix + "/" + lang + "/id/" + encodeURIComponent(id),
    evidenceURL: id => portable ? local("evidence", id) : prefix + "/" + lang + "/evidence/" + encodeURIComponent(id),
    vocabularyURL: id => portable ? "index.html?" + new URLSearchParams({lang, view:"vocabulary", concept:id})
      : prefix + "/" + lang + id,
    boardURL: scope => (portable ? `graph-board-${lang}.html` : prefix + "/" + lang + "/visualizations/graph-board")
      + "?" + new URLSearchParams(scope),
    async cards(ids) {
      if (portable) return (await import("./search.mjs")).cardsForIDs(ids);
      const chunks = [];
      let selected = [];
      for (const id of ids) {
        if (selected.length >= 18 || (JSON.stringify([...selected, id]).length > 580 && selected.length)) {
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
    async roles(groups, eventIDs) {
      if (!groups.length) return {groups:[], events:{}};
      if (!portable) {
        const query = new URLSearchParams({groups:JSON.stringify(groups)}).toString();
        return query.length < 2650 ? editionJSON(prefix + "/api/v1/graph/roles?" + query) : {groups:[], events:{}};
      }
      const entries = await Promise.all(groups.map(async ([id, ...neighbors]) => {
        const set = new Set(neighbors);
        const rows = (await read(id)).relationships.filter(row =>
          (row.subject?.id === id && set.has(row.object?.id)) ||
          (row.object?.id === id && set.has(row.subject?.id)));
        return {id, items:rows, complete:true, truncated:[]};
      }));
      const events = await Promise.all(eventIDs.slice(0, 4).map(async id => {
        const fact = (await read(id)).profile.facts?.find(item =>
          item.type === "event_statement" && item.controlled_term);
        return [id, fact && {term:fact.controlled_term, evidence:fact.evidence}];
      }));
      return {groups:entries, events:Object.fromEntries(events)};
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
function diagram(columns, steps, layout, card, edgeButton) {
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
  graph.dataset.layout = layout;
  const boxes = new Map();
  for (const ids of columns) {
    const column = node("div", undefined, "graph-column");
    for (const id of ids) {
      const el = card(id);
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
    const control = edgeButton(step, true, "graph-edge-label");
    if (path.classList.contains("generic")) control.dataset.generic = "";
    control.addEventListener("click", () => {
      for (const line of svg.querySelectorAll(".graph-connection")) line.classList.remove("selected");
      path.classList.add("selected");
    });
    svg.append(path);
    graph.append(control);
    return {step, path, control};
  });
  const draw = () => {
    const bounds = graph.getBoundingClientRect();
    for (const {step, path, control} of lines) {
      const a = boxes.get(step.from).getBoundingClientRect();
      const b = boxes.get(step.to).getBoundingClientRect();
      const sign = a.x < b.x ? 1 : -1;
      const start = (sign === 1 ? a.right : a.left) - bounds.left + 3 * sign;
      const end = (sign === 1 ? b.left : b.right) - bounds.left - 4 * sign;
      const y1 = a.top + a.height / 2 - bounds.top;
      const y2 = b.top + b.height / 2 - bounds.top;
      const mid = (start + end) / 2;
      const lead = (end - start) * .27;
      const curve = `M ${start} ${y1} H ${start + lead} C ${mid} ${y1}, ${mid} ${y2}, ${end - lead} ${y2} H ${end}`;
      path.setAttribute("d", curve);
      const labelNearStart = layout === "pair" && step.to === columns.at(-1)[0] && columns.length === 3;
      control.style.left = (start + (end - start) * (labelNearStart ? .26 : .74)) + "px";
      control.style.top = (labelNearStart ? y1 : y2) + "px";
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
  const heading = root.previousElementSibling;
  const intro = root.querySelector(".graph-intro");
  const hint = root.querySelector("#graph-hint");
  const filters = root.querySelector(".graph-filters");
  const toolbar = node("div", undefined, "graph-toolbar");
  const eyebrow = node("p", t("Relationship graph", "Beziehungsgraph"), "graph-eyebrow");
  const headingMeta = node("p", undefined, "graph-heading-meta");
  heading.before(eyebrow);
  heading.after(headingMeta);
  root.prepend(toolbar);
  const switchRecord = button(t("Change record", "Eintrag wechseln"), () => openSearch(0), "graph-control");
  const compare = button(t("Compare", "Vergleichen"), () => openSearch(1), "graph-control");
  form.id = "graph-record-selection";
  for (const action of [switchRecord, compare]) action.setAttribute("aria-controls", form.id);
  toolbar.append(switchRecord, compare, filters);
  const visual = node("div", undefined, "graph-visual");
  const displayBar = node("div", undefined, "graph-display-bar");
  stats.before(displayBar);
  displayBar.append(stats);
  results.before(visual);
  visual.append(results, inspector);
  let view = "auto";
  let currentView;
  let renderedSelection;
  const embedActions = embedded ? null : embeddingControls();
  if (embedActions) toolbar.append(embedActions);
  function openSearch(index) {
    form.hidden = index === 0 && !form.hidden;
    for (const action of [switchRecord, compare]) action.setAttribute("aria-expanded", String(!form.hidden));
    if (!form.hidden) inputs[index].focus();
    else switchRecord.focus();
  }
  const preferredWidth = matchMedia("(max-width: 46rem)");
  const adaptiveView = Boolean(root.dataset.recordPin);
  if (adaptiveView) preferredWidth.addEventListener("change", () => { if (view === "auto") currentView?.(); });
  const name = id => cards.get(id)?.label || id;
  const title = id => name(id) === id ? id : name(id) + " · " + id;
  const recordLink = (id, cls) => {
    const anchor = link(title(id), access.recordURL(id));
    if (cls) anchor.className = cls;
    return anchor;
  };
  const otherLanguage = document.querySelector(".graph-language, .switch[hreflang]");
  const paramsAtLoad = new URLSearchParams(location.search);
  if (embedded) {
    document.body.classList.add("graph-embedded");
    if (paramsAtLoad.get("compact") === "1") document.body.classList.add("graph-compact");
    const footer = node("footer", undefined, "graph-embed-source");
    const edition = root.dataset.selector;
    const full = new URL(location.href);
    for (const key of ["embed", "compact"]) full.searchParams.delete(key);
    footer.append("openMusiXplora · ", link(t("Data Edition ", "Datenausgabe ") + edition, "index.html?lang=" + lang),
      " · ", link(t("Open full explorer", "Beziehungsgraph öffnen"), full));
    root.after(footer);
  }
  function populateURL() {
    const params = new URLSearchParams(location.search);
    inputs[0].value = params.get("focus") || "";
    inputs[1].value = params.get("target") || "";
    linkMode.value = params.get("links") === "catalogue" ? "catalogue" : "typed";
    direction.value = ["forward", "reverse"].includes(params.get("direction")) ? params.get("direction") : "either";
    family.value = TOPOLOGY_FAMILIES.includes(params.get("family")) ? params.get("family") : "";
    view = ["graph", "list"].includes(params.get("view")) ? params.get("view") : "auto";
    const offset = params.get("offset") || "0";
    return /^[0-9]{1,7}$/u.test(offset) ? Number(offset) : 0;
  }

  function embeddingControls() {
    const actions = node("div", undefined, "graph-embed-actions");
    const feedback = node("span", "", "graph-copy-status");
    feedback.setAttribute("role", "status");
    const dialog = node("dialog", undefined, "graph-embed-dialog");
    const caption = node("h2", t("Embed this graph", "Diesen Graphen einbetten"));
    caption.id = "graph-embed-title";
    dialog.setAttribute("aria-labelledby", caption.id);
    const fields = node("div", undefined, "graph-embed-fields");
    const field = (label, input) => {
      const wrapper = node("label", label);
      wrapper.append(input);
      fields.append(wrapper);
      return input;
    };
    const select = (label, entries) => {
      const input = field(label, node("select"));
      for (const [value, text] of entries) input.add(new Option(text, value));
      return input;
    };
    const language = select(t("Language", "Sprache"), [["en","English"], ["de","Deutsch"]]);
    const startView = select(t("Starting view", "Startansicht"),
      [["auto", t("Adapt to width", "An Breite anpassen")], ["graph", t("Graph", "Graph")], ["list", t("List", "Liste")]]);
    const height = field(t("Height in pixels", "Höhe in Pixeln"), node("input"));
    Object.assign(height, {type:"number", min:"320", max:"1600", step:"1", value:"620"});
    const density = select(t("Spacing", "Abstände"),
      [["standard", t("Standard", "Standard")], ["compact", t("Compact", "Kompakt")]]);
    const code = node("textarea");
    code.id = "graph-embed-code";
    code.readOnly = true;
    code.rows = 6;
    const codeLabel = node("label", "HTML");
    codeLabel.htmlFor = code.id;
    const feedbackInDialog = node("p", "", "graph-copy-status");
    feedbackInDialog.setAttribute("role", "status");
    const dialogButtons = node("div", undefined, "graph-dialog-buttons");
    const escapeHTML = value => String(value).replace(/[&<>"']/gu, char => ({
      "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;",
    })[char]);
    function markup(langCode, layout, pixels, spacing) {
      const {a, b, offset} = renderedSelection;
      const base = root.dataset.recordPin ? location.href :
        "https://modavis-project.github.io/open-musixplora/version/" + encodeURIComponent(root.dataset.selector) + "/";
      const page = new URL("graph-" + langCode + ".html", base);
      const params = new URLSearchParams({focus:a});
      if (b) params.set("target", b);
      for (const [key, value, fallback] of [["links",linkMode.value,"typed"],
        ["direction",direction.value,"either"], ["family",family.value,""], ["view",layout,"auto"]]) {
        if (value !== fallback) params.set(key, value);
      }
      if (offset) params.set("offset", offset);
      page.search = params.toString();
      const standalone = escapeHTML(page.href);
      page.searchParams.set("embed", "1");
      if (spacing === "compact") page.searchParams.set("compact", "1");
      const label = (langCode === "de" ? "Beziehungsgraph: " : "Relationship graph: ") + name(a) + (b ? " / " + name(b) : "");
      return '<iframe src="' + escapeHTML(page.href) + '" title="' + escapeHTML(label)
        + '" width="100%" height="' + pixels + '" loading="lazy" referrerpolicy="no-referrer"'
        + ' sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox" style="border:0"></iframe>\n'
        + '<p><a href="' + standalone + '">' + (langCode === "de" ? "Beziehungsgraph öffnen" : "Open relationship graph") + '</a></p>';
    }
    function refresh() {
      if (!renderedSelection) return;
      const pixels = Math.min(1600, Math.max(320, Math.round(height.valueAsNumber || 620)));
      code.value = markup(language.value, startView.value, pixels, density.value);
    }
    function open() {
      language.value = lang;
      startView.value = view;
      height.value = "620";
      density.value = "standard";
      feedbackInDialog.textContent = "";
      refresh();
      dialog.showModal();
    }
    async function copy(value, message, fail) {
      try {
        await navigator.clipboard.writeText(value);
        message.textContent = t("Iframe copied.", "Iframe-Code kopiert.");
      } catch {
        fail();
        feedbackInDialog.textContent = t("Clipboard unavailable. Select and copy the HTML.", "Kopieren Sie den markierten HTML-Code.");
        code.focus();
        code.select();
      }
    }
    const settings = button(t("Embed settings", "Einbettung anpassen"), open, "graph-control");
    settings.setAttribute("aria-haspopup", "dialog");
    const quickCopy = button(t("Copy iframe", "Iframe kopieren"),
      () => copy(markup(lang, view, 620, "standard"), feedback, open), "graph-control graph-copy");
    const copyCode = button(t("Copy HTML", "HTML kopieren"), () => copy(code.value, feedbackInDialog, () => {}), "graph-control graph-copy");
    dialogButtons.append(copyCode, button(t("Close", "Schließen"), () => dialog.close(), "graph-control"));
    const guide = root.dataset.recordPin ? "../../embeds/guide.html" :
      "https://modavis-project.github.io/open-musixplora/embeds/guide.html";
    dialog.append(caption, fields, codeLabel, code, dialogButtons, feedbackInDialog,
      link(t("Embedding guide", "Anleitung zum Einbetten"), guide + (lang === "de" ? "#de" : "")));
    fields.addEventListener("input", refresh);
    actions.append(quickCopy, settings, feedback, dialog);
    actions.hidden = true;
    return actions;
  }
  function updateURL(a, b, offset, push) {
    if (embedded) return;
    const params = new URLSearchParams({focus:a});
    if (b) params.set("target", b);
    if (linkMode.value !== "typed") params.set("links", linkMode.value);
    if (direction.value !== "either") params.set("direction", direction.value);
    if (family.value) params.set("family", family.value);
    if (offset) params.set("offset", offset);
    if (view !== "auto") params.set("view", view);
    const url = new URL(location.href);
    url.search = params.toString();
    if (url.href !== location.href) history[push ? "pushState" : "replaceState"](null, "", url);
    if (otherLanguage) otherLanguage.search = params.toString();
  }
  for (const kind of TOPOLOGY_FAMILIES) family.add(new Option(labelFamily(kind), kind));
  const initialOffset = populateURL();

  let topology, generation = 0, selection = 0;
  let roleData = {groups:[], events:{}};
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
    const role = row.role_term || {};
    const term = row.controlled_term || row.source_term || {};
    const primary = role.labels?.[lang] || (lang === "en" ? row.role : row.source_role || row.role)
      || role.label || term.labels?.[lang] || term.label;
    const source = row.source_role || role.source_label || row.source_term?.label || term.source_label;
    // Free source wording can be narrower than the controlled category.
    const identifies = candidate => [candidate?.label, candidate?.source_label, ...Object.values(candidate?.labels || {})]
      .includes(primary);
    const category = [row.controlled_term, row.source_term].find(candidate => conceptID(candidate) && identifies(candidate));
    return {primary, source:source && source !== primary ? source : null, id:conceptID(role) || conceptID(category)};
  }

  function termLink(label, id) {
    if (!id) return node("span", label);
    const anchor = link(label, access.vocabularyURL(id));
    anchor.className = "graph-term-link";
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    anchor.title = t("Open vocabulary entry in a new tab", "Vokabulareintrag in einem neuen Tab öffnen");
    return anchor;
  }

  function describe(step, anchor) {
    const group = roleData.groups.find(projection => projection.id === anchor);
    const items = matchingAssertions(group?.items || [], step);
    const terms = new Map();
    for (const row of items) {
      const {primary, id} = vocabulary(row);
      if (primary) terms.set(JSON.stringify([primary,id]), {label:primary,id});
    }
    if (terms.size) {
      const row = items[0];
      const other = step.from === anchor ? step.to : step.from;
      const proven = group.complete && !group.truncated.includes(other) && items.length === 1
        && row.role_term?.code && row.evidence?.[0]?.includes("/api/v1/evidence/");
      const entries = [...terms.values()];
      return {label:[...new Set(entries.map(term => term.label))].join(" · "), terms:entries,
        code:proven ? row.role_term.code : null, anchor};
    }
    if (allKinds(step).every(kind => kind === "catalogue_link")) {
      const event = [step.from, step.to].find(id => cards.get(id)?.type === "Event");
      const context = event && Object.hasOwn(roleData.events, event) && roleData.events[event];
      if (context?.term) {
        const label = context.term.labels?.[lang] || context.term.label;
        if (label) return {label, context, terms:[{label,id:conceptID(context.term)}]};
      }
    }
    return {label:pointKinds(step)};
  }

  function pairProjections(a, b, display) {
    return [a, b].filter(Boolean).map(id => [id, ...new Set(display.connections
      .filter(step => step.from === id || step.to === id)
      .map(step => step.from === id ? step.to : step.from))]).filter(group => group.length > 1);
  }

  function setFocus(id, anchor) {
    inputs[0].value = id;
    inputs[1].value = "";
    render(0, true, true);
    anchor?.blur();
  }

  function inspect(step, focusControl, fromGroup) {
    const serial = ++selection;
    const heading = node("h2", t("Relationship evidence", "Beziehungsnachweise"));
    const content = node("div", t("Loading statements…", "Quellenaussagen werden geladen …"));
    content.setAttribute("aria-live", "polite");
    const close = button(fromGroup ? t("Back to group", "Zurück zur Gruppe") : t("Close evidence", "Nachweise schließen"), () => {
      ++selection;
      if (fromGroup) { inspectGroup(...fromGroup); return; }
      inspector.hidden = true;
      (focusControl || results.querySelector("button"))?.focus();
    }, "graph-control");
    inspector.replaceChildren(heading, content, close);
    inspector.hidden = false;
    heading.tabIndex = -1;
    heading.focus({preventScroll:true});
    inspector.scrollIntoView({block:"nearest"});
    access.assertions(step.from, step.to).then(doc => {
      if (serial !== selection) return;
      const rows = matchingAssertions(doc.items, step);
      const summary = node("p");
      summary.append(recordLink(step.from), " " + glyph(step) + " ", recordLink(step.to));
      const context = node("p", undefined, "graph-event-context");
      if (step.description?.context) {
        context.append(t("Linked event classification", "Klassifikation des verknüpften Ereignisses"),
          " · ", termLink(step.description.label, conceptID(step.description.context.term)));
        for (const reference of evidenceLinks(step.description.context.evidence || [])) context.append(" · ", reference);
      }
      const list = node("ol", undefined, "graph-statements");
      for (const row of rows) {
        const item = node("li");
        const {primary, source, id} = vocabulary(row);
        const label = node("strong");
        label.append(termLink(primary || labelKind(row.type), id));
        const perspective = row.perspective ?? doc.perspective;
        item.append(recordLink(row.subject.id), " → ", recordLink(row.object.id), node("br"), label);
        if (source) item.append(" · ", source);
        if (primary && perspective) {
          item.append(" · " + t("Role as seen from ", "Rolle aus Sicht von "), recordLink(perspective));
        }
        if (row.other_projection) {
          const {primary:otherRole, source:otherSource, id:otherID} = vocabulary(row.other_projection);
          if (otherRole && (otherRole !== primary || otherSource !== source || otherID !== id)) {
            const otherLabel = node("strong");
            otherLabel.append(termLink(otherRole, otherID));
            item.append(node("br"), otherLabel);
            if (otherSource) item.append(" · ", otherSource);
            item.append(" · " + t("Role as seen from ", "Rolle aus Sicht von "), recordLink(row.other_projection.perspective));
          }
        }
        if (row.basis?.origin === "editorial_contribution") {
          item.append(" · " + t("Editorial contribution", "Redaktioneller Beitrag"));
        }
        const evidence = node("ul");
        for (const anchor of evidenceLinks([...(row.evidence ?? []), ...(row.other_projection?.evidence ?? [])])) {
          const reference = node("li");
          reference.append(anchor);
          evidence.append(reference);
        }
        if (evidence.childElementCount) item.append(evidence);
        list.append(item);
      }
      content.replaceChildren(summary, ...(context.hasChildNodes() ? [context] : []), rows.length ? list : node("p", t(
        "No statement details were returned for this connection.",
        "Zu dieser Verbindung konnten keine Quellenaussagen geladen werden.")));
    }).catch(() => {
      if (serial === selection) content.textContent = t("Statement details could not be loaded.", "Die Quellenaussagen konnten nicht geladen werden.");
    });
  }

  function evidenceLinks(sources) {
    return [...new Set(sources)].flatMap(source => {
      const match = String(source).match(/\/api\/v1\/evidence\/([^/#?]+)$/u);
      return match ? [link(t("Source reference", "Quellennachweis") + " · " + match[1],
        access.evidenceURL(decodeURIComponent(match[1])))] : [];
    });
  }

  function edgeButton(step, short = false, cls = "", fromGroup) {
    const text = step.description?.label || pointKinds(step);
    const pair = name(step.from) + " " + glyph(step) + " " + (step.group?.name || name(step.to));
    const statement = pair + " · " + text;
    const terms = step.description?.terms || [];
    const hasVocabulary = terms.some(term => term.id);
    const action = button(hasVocabulary ? "ⓘ" : short ? glyph(step) + " " + text : statement,
      () => step.group ? inspectGroup(step.group, action) : inspect(step, action, fromGroup),
      hasVocabulary ? "graph-edge-evidence" : "graph-edge " + cls);
    if (hasVocabulary) {
      const title = t("Relationship evidence", "Beziehungsnachweise") + " · " + statement;
      action.setAttribute("aria-label", title);
      action.title = title;
      const control = node("span", undefined, "graph-edge graph-edge-split " + cls);
      const labels = node("span", undefined, "graph-edge-text");
      labels.append(short ? glyph(step) + " " : pair + " · ");
      for (const [index, term] of terms.entries()) {
        if (index) labels.append(" · ");
        labels.append(termLink(term.label, term.id));
      }
      control.append(labels, action);
      return control;
    }
    action.setAttribute("aria-label", statement);
    action.title = statement;
    return action;
  }

  function inspectGroup(group, action) {
    ++selection;
    const heading = node("h2", group.name);
    const list = node("ol", undefined, "graph-edge-list");
    for (const step of group.members) {
      const row = node("li");
      row.append(recordLink(step.to), edgeButton(step, true, "", [group, action]));
      list.append(row);
    }
    const close = button(t("Close group", "Gruppe schließen"), () => {
      inspector.hidden = true;
      action.focus();
    }, "graph-control");
    inspector.replaceChildren(heading, list, close);
    inspector.hidden = false;
    heading.tabIndex = -1;
    heading.focus({preventScroll:true});
    inspector.scrollIntoView({block:"nearest"});
  }

  function card(id, endpoint, group) {
    const data = cards.get(id);
    const box = node("div", undefined, "graph-node");
    box.dataset.type = group?.type || data?.type || "Entity";
    if (endpoint) box.dataset.endpoint = "";
    const description = node("span", group ? t("Related records", "Verknüpfte Einträge") : labelFamily(data?.type), "graph-node-type");
    if (group) {
      const action = button(group.name, () => inspectGroup(group, action), "graph-node-link");
      action.prepend(description);
      box.append(action);
      return box;
    }
    const anchor = recordLink(id, "graph-node-link");
    anchor.replaceChildren(description, node("strong", name(id)));
    const preview = node("div", undefined, "graph-node-preview");
    preview.hidden = true;
    const toggle = button("ⓘ", () => show(!preview.hidden), "graph-preview-toggle");
    toggle.setAttribute("aria-label", t("Record preview", "Eintragsvorschau") + " · " + name(id));
    toggle.setAttribute("aria-expanded", "false");
    function show(value) {
      preview.hidden = !value;
      toggle.setAttribute("aria-expanded", String(value));
    }
    const detail = node("span", t("Original ID ", "Originalkennung ") + id);
    if (data?.record_status === "reference_only") {
      detail.append(node("br"), t("Documented by reference", "Durch Verweis belegt"));
    }
    const open = link(t("Open record", "Eintrag öffnen"), access.recordURL(id));
    preview.append(detail, open);
    if (!embedded && !endpoint) {
      preview.append(button(t("Explore from here", "Von hier aus erkunden"), () => setFocus(id, anchor), "graph-control"));
    }
    box.addEventListener("pointerenter", event => { if (event.pointerType === "mouse") show(true); });
    box.addEventListener("pointerleave", () => { if (!box.contains(document.activeElement)) show(false); });
    anchor.addEventListener("focus", () => show(true));
    box.addEventListener("focusout", event => { if (!box.contains(event.relatedTarget)) show(false); });
    box.addEventListener("keydown", event => {
      if (event.key === "Escape" && !preview.hidden) { anchor.focus(); show(false); }
      if (event.key === "ArrowDown" && document.activeElement === anchor) {
        event.preventDefault();
        show(true);
        open.focus();
      }
    });
    box.append(anchor, toggle, preview);
    return box;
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

  function groupNeighbors(steps) {
    const sets = new Map();
    const keys = new Map();
    for (const step of steps) {
      const type = cards.get(step.to)?.type;
      const label = name(step.to);
      const code = step.description.code;
      if (!code || !type || label === step.to || allKinds(step).length !== 1) continue;
      const key = JSON.stringify([type, label, code, step.forward, step.reverse]);
      if (!sets.has(key)) sets.set(key, []);
      sets.get(key).push(step);
      keys.set(step, key);
    }
    const visible = [];
    const consumed = new Set();
    for (const step of steps) {
      const key = keys.get(step);
      const members = sets.get(key);
      if (!members || members.length < 3) { visible.push(step); continue; }
      if (consumed.has(key)) continue;
      consumed.add(key);
      const label = name(step.to);
      const count = number.format(members.length);
      const nameOfGroup = label === "Metallplatte"
        ? count + " " + t("metal discs", "Metallplatten")
        : label + " × " + count;
      visible.push({...step, to:Symbol(), group:{members, name:nameOfGroup, type:cards.get(step.to).type}});
    }
    return visible;
  }

  function showConnections(a, b, data, offset, pageSize) {
    const rows = node("ol", undefined, "graph-edge-list graph-connection-list");
    let steps, columns;
    if (b) {
      for (const step of data.direct) step.description = describe(step, a);
      for (const path of data.via) {
        path.steps[0].description = describe(path.steps[0], a);
        path.steps[1].description = describe(path.steps[1], b);
      }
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
      columns = data.via.length ? [[a], data.via.map(path => path.id), [b]] : [[a], [b]];
    } else {
      steps = groupNeighbors(data.neighbors.map(row => {
        const step = {...row, from:a, to:row.id};
        return {...step, description:describe(step, a)};
      }));
      columns = [[a], steps.map(edge => edge.to)];
      for (const edge of steps) {
        const row = node("li");
        if (edge.group) {
          const label = button(edge.group.name, () => inspectGroup(edge.group, label), "graph-control");
          row.append(label);
        } else {
          row.append(card(edge.to, false));
        }
        row.append(edgeButton(edge, true));
        rows.append(row);
      }
    }
    const groups = new Map(steps.filter(step => step.group).map(step => [step.to, step.group]));
    const graphic = diagram(columns, steps, b ? (columns.length === 3 ? "pair" : "direct") : "fan",
      id => card(id, id === a || id === b, groups.get(id)), edgeButton);
    const legend = node("p", t(
      "Arrows show the recorded direction. Dashed lines mark references without a specified relationship type. Linked terms open the vocabulary. Select ⓘ for evidence.",
      "Pfeile zeigen die überlieferte Richtung. Gestrichelte Linien kennzeichnen Verweise ohne Beziehungstyp. Verlinkte Begriffe öffnen das Vokabular. Über ⓘ öffnen Sie die Nachweise."
    ), "meta graph-legend");
    const panel = node("div", undefined, "graph-views");
    const controls = node("div", undefined, "graph-view-controls");
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", t("Display", "Ansicht"));
    const choose = next => {
      view = next;
      currentView();
      updateURL(a, b, offset, false);
    };
    const graphButton = button(t("Graph", "Graph"), () => choose("graph"), "graph-control");
    const listButton = button(t("List", "Liste"), () => choose("list"), "graph-control");
    if (!b && !embedded) {
      const scope = {focus:a};
      if (linkMode.value === "catalogue") scope.links = linkMode.value;
      if (direction.value !== "either") scope.direction = direction.value;
      if (family.value) scope.family = family.value;
      const launch = link(t("Open node canvas", "Knotenansicht öffnen"), access.boardURL(scope));
      launch.className = "graph-control graph-board-link";
      controls.append(launch);
    }
    controls.append(graphButton, listButton);
    currentView = () => {
      const list = view === "list" ||
        (adaptiveView && view === "auto" && (preferredWidth.matches || (!b && steps.length > 8)));
      graphic.hidden = list;
      legend.hidden = list;
      rows.hidden = !list;
      graphButton.setAttribute("aria-pressed", String(!list));
      listButton.setAttribute("aria-pressed", String(list));
    };
    panel.append(graphic, legend, rows);
    if (b && data.direct.length && data.via.length) {
      const direct = node("p", t("Direct connection", "Direkte Verbindung") + " ");
      direct.append(edgeButton(data.direct[0], true));
      panel.append(direct);
    }
    currentView();
    if (b && data.via.length && !embedded) panel.append(compareMatrix(data.via, a, b));
    output.querySelector(".graph-display-bar").append(controls);
    results.append(panel);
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
    currentView = undefined;
    renderedSelection = undefined;
    if (embedActions) embedActions.hidden = true;
    output.querySelector(".graph-view-controls")?.remove();
    results.replaceChildren();
    interpretations.replaceChildren();
    inspector.hidden = true;
    const [a, b] = inputs.map(input => input.value);
    form.hidden = Boolean(a);
    for (const action of [switchRecord, compare]) action.setAttribute("aria-expanded", String(!form.hidden));
    heading.textContent = a || t("Relationship graph", "Beziehungsgraph");
    headingMeta.textContent = b ? a + " · " + b : a;
    eyebrow.hidden = !a;
    if (!a) {
      toolbar.hidden = true;
      intro.hidden = hint.hidden = false;
      output.hidden = true;
      return;
    }
    toolbar.hidden = embedded;
    intro.hidden = hint.hidden = true;
    updateURL(a, b, offset, push);
    if (a === b) {
      status(t("Choose a different comparison record.", "Wählen Sie einen anderen Vergleichseintrag."));
      return;
    }
    status(t("Loading the relationship graph…", "Der Beziehungsgraph wird geladen …"));
    try {
      const graph = await readTopology();
      if (serial !== generation) return;
      const missing = [a, b].filter(id => id && !graph.has(id));
      if (missing.length) {
        status(t("Original ID outside the base graph: ", "Originalkennung außerhalb des Grundexports: ") + missing.join(", "));
        return;
      }
      let pageSize = b ? 6 : 10;
      const scope = {mode:linkMode.value, direction:direction.value, families:family.value ? [family.value] : [], offset, limit:pageSize};
      let data = b ? graph.paths(a, b, scope) : graph.neighbors(a, scope);
      if (!b && data.total > pageSize && data.total <= 24) {
        pageSize = scope.limit = 24;
        data = graph.neighbors(a, scope);
      }
      if (offset && offset >= (b ? data.viaTotal : data.total)) {
        render(0, moveFocus);
        return;
      }
      const added = b ? data.via.map(row => row.id) : data.neighbors.map(row => row.id);
      const pending = [...new Set([a, b, ...added].filter(Boolean))].filter(id => !cards.has(id));
      for (const item of await access.cards(pending)) cards.set(item.id, item);
      if (serial !== generation) return;
      heading.textContent = b ? name(a) + " / " + name(b) : name(a);
      headingMeta.textContent = b ? a + " · " + b : labelFamily(cards.get(a)?.type) + " · " + a;
      if (embedActions && /^\d+$/u.test(root.dataset.selector)) {
        renderedSelection = {a, b, offset};
        embedActions.hidden = false;
      }
      if (!data.total) {
        status(b ? t("No direct or two-step connection under these filters.", "Unter diesen Filtern gibt es keine direkte Verbindung und keinen Pfad über einen Zwischeneintrag.")
          : t("No direct neighbors under these filters.", "Unter diesen Filtern gibt es keine direkten Nachbareinträge."));
        const selected = node("p");
        selected.append(recordLink(a));
        if (b) selected.append(" · ", recordLink(b));
        results.append(selected);
      } else {
        const displayed = displayedGraph(a, b, data);
        const groups = pairProjections(a, b, displayed);
        const eventIDs = displayed.nodes.filter(id => cards.get(id)?.type === "Event");
        const loaded = await access.roles(groups, eventIDs).catch(() => ({groups:[], events:{}}));
        if (serial !== generation) return;
        roleData = loaded;
        const count = number.format(data.total);
        const shown = number.format(added.length + (b ? data.direct.length : 0));
        status(b ? t(`${count} connections · ${shown} shown`, `${count} Verbindungen · ${shown} angezeigt`)
          : t(`${count} direct neighbors · ${shown} shown`, `${count} direkte Nachbareinträge · ${shown} angezeigt`));
        showConnections(a, b, data, offset, pageSize);
        const selected = {focus:a, target:b, links:scope.mode, direction:scope.direction, family:scope.families[0] || "", offset, limit:pageSize};
        if (!embedded) appendExport(selected, data, displayed, serial);
      }
      if (moveFocus) results.querySelector("button, a")?.focus();
      if (b && !embedded) {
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
  render(initialOffset);
}

if (root) init();
