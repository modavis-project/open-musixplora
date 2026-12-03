"use strict";

const byId = id => document.getElementById(id);
const query = new URLSearchParams(location.search);
const lang = query.get("lang") === "de" ? "de" : "en";
const t = (en, de) => lang === "en" ? en : de;
const translated = value => typeof value === "string" ? value : value?.[lang] ?? value?.en ?? "";
const icon = "↗";
const newTab = t("opens in a new tab", "öffnet einen neuen Tab");
const kindLabel = {
  Event: ["Event", "Ereignis"], Object: ["Object", "Objekt"], Organization: ["Institution", "Institution"],
  Person: ["Person", "Person"], Place: ["Place", "Ort"], Resource: ["Resource", "Ressource"],
  Sound: ["Sound recording", "Klangaufnahme"], Entity: ["Entry", "Eintrag"],
};
const formatKind = node => t(...(kindLabel[node.type] || kindLabel.Entity));
const displayNames = {
  "3000335": ["Musical Instrument Museum", "Musikinstrumenten-Museum"],
};
const displayName = node => displayNames[node.id] ? t(...displayNames[node.id]) : node.label;
const roleLabels = {
  "/vocab/relationship-role/7~-1": ["Predecessor", "Vorgänger"],
  "/vocab/relationship-role/6~-1": ["Teacher", "Lehrer"],
  "/vocab/relationship-role/1~-1": ["Parent", "Elternteil"],
  "/vocab/relationship-role/6~1": ["Pupil", "Schüler"],
  "/vocab/relationship-role/7~0": ["Colleague", "Kollege"],
  "/vocab/contribution-role/02.": ["Performer", "Interpret"],
};


const create = (tag, text, cls) => {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (cls) element.className = cls;
  return element;
};
const canonical = value => {
  const url = new URL(value, EDITION.origin);
  if (url.origin !== EDITION.origin || !url.pathname.startsWith("/version/" + EDITION.number + "/")) {
    throw new Error("Expected an edition-specific catalogue link");
  }
  return url.href;
};
function newTabLink(link, url, title) {
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = title;
  link.setAttribute("aria-label", title + " (" + newTab + ")");
}

document.documentElement.lang = lang;
const graphKey = query.get("graph") || "kinoorgel";
const graph = Object.hasOwn(GRAPHS, graphKey) ? GRAPHS[graphKey] : null;
if (graph) {
  render(graph);
} else {
  const error = byId("error");
  error.hidden = false;
  error.append(document.createTextNode(t("This graph is unavailable. ", "Dieser Graph ist nicht verfügbar. ")));
  const link = create("a");
  newTabLink(link, "./graph.html?graph=kinoorgel&lang=" + lang, t("Open the Kinoorgel graph", "Kinoorgel-Graph öffnen"));
  error.append(link);
}
const source = byId("source");
newTabLink(source, EDITION.doi, "openMusiXplora · " + t("Data Edition ", "Datenausgabe ") + EDITION.number);
const issueDate = new Intl.DateTimeFormat(lang === "de" ? "de-DE" : "en-GB", {
  dateStyle: "long", timeZone: "UTC",
}).format(new Date(EDITION.issued + "T00:00:00Z"));
source.title = t("Data edition issued on ", "Datenausgabe vom ") + issueDate;

function render(graph) {
  const nodes = new Map(graph.nodes.map(node => [node.id, node]));
  const root = nodes.get(graph.root);
  const title = translated(graph.title) || root.label;
  const capitalize = label => label ? label[0].toLocaleUpperCase(lang) + label.slice(1) : "";
  const categoryLabel = edge => capitalize(translated(edge.category || edge.label));
  const shortRole = edge => edge?.role && nodes.has(edge.roleEndpoint)
    ? (roleLabels[edge.roleTermId] ? t(...roleLabels[edge.roleTermId]) : capitalize(translated(edge.role)))
    : "";
  const edgeLabel = edge => shortRole(edge) || translated(edge.eventContext?.label) || categoryLabel(edge);
  const diagram = byId("diagram");
  const list = byId("relationship-list");
  const card = byId("preview");
  const close = byId("preview-close");
  const narrow = matchMedia("(max-width: 649px)");
  const buttons = { graph: byId("diagram-button"), list: byId("list-button") };
  const topology = new Map();
  let active;
  let hideTimer;
  let skipFocus = false;
  let cardHovered = false;

  document.title = title + " · openMusiXplora";
  byId("heading").textContent = title;
  const count = new Intl.NumberFormat(lang).format(graph.totalRelationships);
  byId("subtitle").textContent = t(
    graph.edges.length + " of " + count + " catalogue relationships",
    graph.edges.length + " von " + count + " Beziehungen im Datenbestand",
  );
  byId("direction-key").textContent = t("Recorded direction", "Erfasste Richtung");
  byId("unspecified-key").textContent = t("Type unspecified", "Typ nicht angegeben");
  byId("views").hidden = false;
  byId("views").setAttribute("aria-label", t("Relationship view", "Darstellung der Beziehungen"));
  buttons.graph.textContent = t("Graph", "Graph");
  buttons.list.textContent = t("List", "Liste");
  close.setAttribute("aria-label", t("Close entity preview", "Vorschau schließen"));
  card.setAttribute("aria-label", t("Entity preview", "Vorschau des Eintrags"));
  diagram.tabIndex = 0;
  diagram.setAttribute("role", "region");
  diagram.setAttribute("aria-label", t("Relationship graph", "Beziehungsgraph"));

  function positionCard() {
    if (!active || card.hidden) return;
    const rect = active.anchor.getBoundingClientRect();
    const { width, height } = card.getBoundingClientRect();
    const inset = 8;
    const gap = 7;
    const viewportWidth = document.documentElement.clientWidth;
    const viewportHeight = window.innerHeight;
    const clamp = (value, min, max) => Math.max(min, Math.min(value, max));
    const options = [
      { x: rect.right + gap, y: rect.top },
      { x: rect.left - width - gap, y: rect.top },
      { x: rect.left, y: rect.bottom + gap },
      { x: rect.left, y: rect.top - height - gap },
    ];
    const screens = (diagram.hidden ? list : diagram).querySelectorAll(".entity, .edge-label");
    const occupied = [...screens, active.anchor].map(item => item.getBoundingClientRect());
    let best;
    for (const option of options) {
      const x = clamp(option.x, inset, viewportWidth - width - inset);
      const y = clamp(option.y, inset, viewportHeight - height - inset);
      const covered = bounds => Math.max(0, Math.min(x + width, bounds.right) - Math.max(x, bounds.left))
        * Math.max(0, Math.min(y + height, bounds.bottom) - Math.max(y, bounds.top));
      const overlap = occupied.reduce((area, bounds) => area + covered(bounds), 0);
      const distance = Math.abs(x - option.x) + Math.abs(y - option.y);
      const score = overlap + 100 * covered(rect) + 35 * distance;
      if (!best || score < best.score) best = { x, y, score };
    }
    const { x, y } = best;
    card.style.left = x + "px";
    card.style.top = y + "px";
  }

  function dismiss(restore = false) {
    clearTimeout(hideTimer);
    const previous = active;
    active = undefined;
    cardHovered = false;
    card.hidden = true;
    previous?.highlight?.forEach(element => element.classList.remove("highlight"));
    if (restore && previous?.trigger.isConnected) {
      skipFocus = true;
      previous.trigger.focus({ preventScroll: true });
      skipFocus = false;
    }
  }

  function deferDismiss() {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      if (!active?.pinned && !active?.anchor.matches(":hover") && !cardHovered
          && !card.contains(document.activeElement) && !active?.anchor.contains(document.activeElement)) {
        dismiss();
      }
    }, 230);
  }

  function openPreview(node, edge, anchor, trigger, pinned, highlight) {
    if (skipFocus) return;
    clearTimeout(hideTimer);
    active?.highlight?.forEach(element => element.classList.remove("highlight"));
    active = { anchor, trigger, pinned, highlight };
    highlight?.forEach(element => element.classList.add("highlight"));
    const relation = byId("preview-relation");
    const facts = byId("preview-facts");
    byId("preview-kind").textContent = formatKind(node) + " · " + node.id;
    byId("preview-title").textContent = node.label;

    relation.replaceChildren();
    if (edge) {
      const source = nodes.get(edge.source).label;
      const target = nodes.get(edge.target).label;
      relation.append(create("span", edgeLabel(edge), "preview-category"),
        create("span", source + " → " + target, "preview-direction"));
      if (shortRole(edge)) {
        const role = nodes.get(edge.roleEndpoint).label + " · " + translated(edge.role);
        relation.append(create("span", role, "preview-role"),
          create("span", t("Catalogue category · ", "Kategorie im Datenbestand · ") + categoryLabel(edge)));
      }
      if (edge.eventContext) {
        relation.append(create("span", t("Event record supplies the type. The catalogue link has no specified type.",
          "Der Ereigniseintrag liefert den Typ. Für den Katalogverweis ist kein Typ angegeben."), "preview-role"));
      }
    }
    relation.hidden = !edge;
    facts.replaceChildren();
    for (const { label, value } of (node.facts || []).slice(0, 3)) {
      if (translated(value)) facts.append(create("dt", translated(label)), create("dd", translated(value)));
    }
    newTabLink(byId("preview-record"), canonical(node.urls[lang]), t("Open catalogue record ", "Eintrag öffnen ") + icon);
    const count = edge?.evidenceCount;
    const edgeEvidenceLabel = edge?.eventContext ? t("Link evidence ", "Nachweis des Verweises ")
      : count > 1 ? t("First of " + count + " sources ", "Erster von " + count + " Nachweisen ")
        : t("Source evidence ", "Quellennachweis ");
    setEvidence("preview-evidence", edge?.evidence?.[0], edgeEvidenceLabel);
    setEvidence("preview-event-evidence", edge?.eventContext?.evidence?.[0],
      t("Event evidence ", "Ereignisnachweis "));
    card.hidden = false;
    positionCard();
    if (pinned) close.focus({ preventScroll: true });
  }

  function setEvidence(linkId, path, title) {
    const link = byId(linkId);
    link.hidden = !path;
    if (path) {
      const id = path.split("/").pop();
      newTabLink(link, canonical("/version/" + EDITION.number + "/" + lang + "/evidence/" + encodeURIComponent(id)),
        title + icon);
    }
  }

  let sequence = 0;
  function entity(node, edge, diagramMode) {
    const box = create("div", null, "entity" + (node.id === root.id ? " root" : ""));
    box.dataset.type = node.type;
    const link = create("a", null, "node-link");
    newTabLink(link, canonical(node.urls[lang]), node.label);
    link.textContent = displayName(node);
    const kind = formatKind(node);
    const role = edge?.roleEndpoint === node.id ? shortRole(edge) : "";
    link.prepend(create("span", role ? kind + " · " + role : kind, "node-type"));
    if (edge) {
      const endpoints = nodes.get(edge.source).label + " → " + nodes.get(edge.target).label;
      const relation = edgeLabel(edge);
      const description = create("span", endpoints + " · " + relation, "sr");
      description.id = "relationship-" + ++sequence;
      link.setAttribute("aria-describedby", description.id);
      box.append(description);
    }
    const info = create("button", "i", "entity-preview");
    info.title = t("Preview ", "Vorschau zu ") + node.label;
    info.type = "button";
    info.setAttribute("aria-label", t("Preview ", "Vorschau zu ") + node.label);
    info.addEventListener("click", () => preview(info, true));
    function preview(trigger, pinned = false) {
      const highlight = diagramMode && edge ? topology.get(edge) : undefined;
      openPreview(node, edge, box, trigger, pinned, highlight);
    }
    link.addEventListener("focus", () => preview(link));
    link.addEventListener("keydown", event => {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        preview(link, true);
      }
    });
    box.addEventListener("focusout", deferDismiss);
    box.addEventListener("pointerenter", event => {
      if (event.pointerType === "mouse" && !active?.pinned) preview(link);
    });
    box.addEventListener("pointerleave", deferDismiss);
    box.append(link, info);
    return box;
  }

  card.addEventListener("pointerenter", () => { cardHovered = true; clearTimeout(hideTimer); });
  card.addEventListener("pointerleave", () => { cardHovered = false; deferDismiss(); });
  card.addEventListener("focusout", deferDismiss);
  close.addEventListener("click", () => dismiss(card.contains(document.activeElement)));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && active) {
      event.preventDefault();
      dismiss(card.contains(document.activeElement));
    }
  });
  document.addEventListener("pointerdown", event => {
    if (active && !card.contains(event.target) && !active.anchor.contains(event.target)) dismiss();
  });
  window.addEventListener("scroll", positionCard, { passive: true, capture: true });
  window.addEventListener("resize", positionCard);

  const inner = create("div", null, "diagram-inner");
  diagram.prepend(inner);
  inner.append(byId("connections"));
  const pathGroup = byId("paths");
  const main = entity(root, null, true);
  main.style.left = "50%";
  main.style.top = "50%";
  inner.append(main);
  const entries = create("ul");
  list.append(entity(root, null, false), entries);

  const slots = [[11.7, 17], [88.3, 17], [11.7, 50], [88.3, 50], [11.7, 83], [88.3, 83]];
  const edges = graph.edges.map((edge, index) => {
    const other = nodes.get(edge.source === root.id ? edge.target : edge.source);
    const box = entity(other, edge, true);
    const [x, y] = slots[index];
    box.style.left = x + "%";
    box.style.top = y + "%";
    const caption = create("button", edgeLabel(edge), "edge-label");
    caption.type = "button";
    caption.dataset.kind = edge.kind;
    caption.setAttribute("aria-label", t("Inspect relationship: ", "Beziehung ansehen: ") + edgeLabel(edge)
      + " · " + nodes.get(edge.source).label + " → " + nodes.get(edge.target).label);
    caption.addEventListener("click", () => openPreview(other, edge, caption, caption, true, topology.get(edge)));

    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    if (edge.kind === "unspecified") path.classList.add("untyped");
    pathGroup.append(path);
    inner.append(box, caption);
    topology.set(edge, [path, caption]);

    const outgoing = edge.source === root.id;
    const item = create("li", null, "list-edge");
    const direction = create("span", null, "direction");
    const arrow = create("span", outgoing ? "→" : "←", "arrow");
    arrow.setAttribute("aria-hidden", "true");
    const category = create("span", edgeLabel(edge));
    category.append(create("span", outgoing ? t("From this entry", "Von diesem Eintrag")
      : t("To this entry", "Zu diesem Eintrag"), "direction-text"));
    direction.append(arrow, category);
    item.append(direction, entity(other, edge, false));
    entries.append(item);
    return { box, caption, path, right: x > 50, port: y === 17 ? -1 : y === 83 ? 1 : 0, outgoing };
  });

  function layOut() {
    if (diagram.hidden) return;
    const canvas = inner.getBoundingClientRect();
    const origin = main.getBoundingClientRect();
    for (const { box, caption, path, right, port, outgoing } of edges) {
      const node = box.getBoundingClientRect();
      const direction = right ? 1 : -1;
      const hub = [right ? origin.right - canvas.left + 2 : origin.left - canvas.left - 2,
        origin.top - canvas.top + origin.height * (0.5 + 0.21 * port)];
      const target = [right ? node.left - canvas.left - 4 : node.right - canvas.left + 4,
        node.top - canvas.top + node.height * 0.5];
      const dx = Math.abs(hub[0] - target[0]) * .40;
      const hubControl = [hub[0] + dx * direction, hub[1]];
      const targetControl = [target[0] - dx * direction, target[1]];
      const points = outgoing ? [hub, hubControl, targetControl, target] : [target, targetControl, hubControl, hub];
      path.setAttribute("d", "M " + points[0].join(" ") + " C " + points.slice(1).map(point => point.join(" ")).join(", "));
      caption.style.left = (hub[0] + target[0]) / 2 + "px";
      caption.style.top = (hub[1] + target[1]) / 2 - 11 + "px";
    }
  }

  function setView(view) {
    dismiss();
    diagram.hidden = view !== "graph";
    list.hidden = view !== "list";
    for (const [name, button] of Object.entries(buttons)) button.setAttribute("aria-pressed", String(name === view));
    layOut();
  }
  const automatic = () => setView(query.get("view") === "list" || narrow.matches && query.get("view") !== "graph" ? "list" : "graph");
  let selectedView = false;
  for (const [view, button] of Object.entries(buttons)) button.addEventListener("click", () => {
    selectedView = true;
    setView(view);
  });
  narrow.addEventListener("change", () => { if (!selectedView) automatic(); });
  new ResizeObserver(layOut).observe(inner);
  automatic();
}
