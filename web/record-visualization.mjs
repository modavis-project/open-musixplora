const families = {
  Person: ["People", "Personen"],
  Place: ["Places", "Orte"],
  Organization: ["Organisations", "Institutionen"],
  Object: ["Objects", "Objekte"],
  Event: ["Events", "Ereignisse"],
  Resource: ["Resources", "Ressourcen"],
  Sound: ["Sound recordings", "Klangaufnahmen"],
  Entity: ["Other entries", "Weitere Einträge"],
};
const sampleLimit = 12;

function addGroup(groups, type, entry, row) {
  if (!groups.has(type)) groups.set(type, {type, ids: new Set(), statements: 0, examples: []});
  const group = groups.get(type);
  group.statements++;
  if (group.ids.has(entry.id)) return;
  group.ids.add(entry.id);
  if (group.examples.length < sampleLimit) group.examples.push({...row, entry});
}

function present(groups) {
  return Object.keys(families).filter(type => groups.has(type)).map(type => {
    const {ids, ...group} = groups.get(type);
    return {...group, entries: ids.size};
  });
}

export function summarizeRelations(items, identifier) {
  const groups = new Map();
  const incoming = new Map();
  const outgoing = new Map();
  for (const row of items) {
    const {subject, object} = row;
    const entry = subject?.id === identifier ? object : object?.id === identifier ? subject : null;
    if (!entry?.id || entry.id === identifier) continue;
    const type = Object.hasOwn(families, entry.type) ? entry.type : "Entity";
    addGroup(groups, type, entry, row);
    if (row.direction === "incoming") addGroup(incoming, type, entry, row);
    if (row.direction === "outgoing") addGroup(outgoing, type, entry, row);
  }
  return {
    sample_limit: sampleLimit,
    groups: present(groups),
    directions: {incoming: present(incoming), outgoing: present(outgoing)},
  };
}

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function link(text, href) {
  const node = element("a", text);
  node.href = href;
  return node;
}

function label(term, lang) {
  return term?.labels?.[lang] || term?.label || term?.source_label || term?.code;
}

function description(row, lang, t) {
  const direction = {
    outgoing: t("From this entry", "Von diesem Eintrag aus"),
    incoming: t("To this entry", "Zu diesem Eintrag"),
  }[row.direction];
  const kind = label(row.controlled_term, lang) || label(row.source_term, lang) || row.label || (
    row.term_status === "unspecified"
      ? t("Relationship type unspecified", "Beziehungsart nicht angegeben")
      : t("Recorded association", "Überlieferte Beziehung")
  );
  const role = label(row.role_term, lang) || (lang === "de" ? row.source_role || row.role : row.role);
  return [direction, kind, role && role !== kind ? t("Role of the related entry", "Rolle des verknüpften Eintrags") + " · " + role : null]
    .filter(Boolean).join(" · ");
}

export function relationshipPanel(lang, getOverview, recordURL, allURL) {
  const t = (en, de) => lang === "de" ? de : en;
  const number = new Intl.NumberFormat(lang);
  const formatCount = value => number.format(value);
  const panel = element("details", undefined, "record-relationships-viz");
  panel.id = "relationship-overview";
  panel.append(element("summary", t("Explore related entries", "Verknüpfte Einträge erkunden")));
  const content = element("div", undefined, "record-relationships-content");
  const status = element("p", undefined, "record-relationships-status");
  status.setAttribute("role", "status");
  const full = link(t("All relationship statements and evidence", "Alle Beziehungsangaben mit Quellennachweisen"), allURL);
  if (allURL.startsWith("#")) full.addEventListener("click", () => {
    const list = document.getElementById(allURL.slice(1));
    if (list?.tagName === "DETAILS") list.open = true;
  });
  const fullLink = element("p", undefined, "record-relationships-full");
  fullLink.append(full);
  panel.append(content, status, fullLink);

  function render({groups, directions, sample_limit: limit}) {
    if (!groups.length) {
      status.textContent = t("There are no other entries directly linked through recorded relationships.",
        "In den Beziehungsangaben sind keine weiteren Einträge direkt verknüpft.");
      return;
    }
    const note = element("p", t(
      "Each bar counts distinct entries directly linked to this record. Choose a type to see examples and use the direction filter to follow incoming or outgoing links.",
      "Jeder Balken zählt unterschiedliche Einträge, die direkt mit diesem Eintrag verknüpft sind. Wählen Sie einen Eintragstyp für Beispiele und filtern Sie bei Bedarf nach der Richtung der Verweise.",
    ), "record-relationships-note");
    const direction = element("label", t("Direction", "Richtung"), "record-relationship-direction");
    const selector = element("select");
    for (const [value, option] of [
      ["all", t("All directions", "Alle Richtungen")],
      ["outgoing", t("From this entry", "Von diesem Eintrag aus")],
      ["incoming", t("To this entry", "Zu diesem Eintrag")],
    ]) {
      const control = element("option", option);
      control.value = value;
      control.disabled = value !== "all" && !directions[value].length;
      selector.append(control);
    }
    direction.append(selector);
    const controls = element("div", undefined, "record-relationship-types");
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", t("Types of related entry", "Typen verknüpfter Einträge"));
    const examples = element("div", undefined, "record-relationship-examples");
    const list = element("ul");
    examples.append(list);
    content.append(note, direction, controls, examples);
    examples.prepend(status);
    const buttons = new Map();
    let selectedType;

    function select(group) {
      selectedType = group.type;
      for (const [type, button] of buttons) button.setAttribute("aria-pressed", String(type === group.type));
      const [en, de] = families[group.type];
      const entries = formatCount(group.entries);
      const statements = formatCount(group.statements);
      const sizeNote = t(
        (group.examples.length < group.entries ? "Examples shown: " + formatCount(limit) + ". " : "") +
          "One statement shown per entry.",
        (group.examples.length < group.entries ? "Angezeigte Beispiele: " + formatCount(limit) + ". " : "") +
          "Pro Eintrag ist eine Beziehungsangabe dargestellt.",
      );
      status.textContent = t(
        en + " · " + entries + (group.entries === 1 ? " entry" : " entries") + " · " +
          statements + (group.statements === 1 ? " statement. " : " statements. "),
        de + " · " + entries + (group.entries === 1 ? " Eintrag" : " Einträge") + " · " +
          statements + (group.statements === 1 ? " Angabe. " : " Angaben. "),
      ) + sizeNote;
      list.replaceChildren(...group.examples.map(row => {
        const item = element("li");
        const caption = row.entry.label || row.entry.id;
        item.append(row.entry.url ? link(caption, recordURL(row.entry.id)) : element("span", caption),
          element("small", description(row, lang, t)));
        return item;
      }));
    }

    function renderTypes(filtered) {
      const maximum = Math.max(...groups.map(group => group.entries));
      const largest = filtered.reduce((best, group) => best.entries >= group.entries ? best : group);
      buttons.clear();
      controls.replaceChildren();
      for (const group of filtered) {
        const button = element("button");
        button.type = "button";
        const text = element("span", t(...families[group.type]));
        const count = element("span", formatCount(group.entries));
        const bar = element("meter");
        bar.max = maximum;
        bar.value = group.entries;
        bar.setAttribute("aria-hidden", "true");
        button.append(text, count, bar);
        button.addEventListener("click", () => select(group));
        buttons.set(group.type, button);
        controls.append(button);
      }
      select(filtered.find(group => group.type === selectedType) || largest);
    }
    selector.addEventListener("change", () => renderTypes(directions[selector.value] || groups));
    renderTypes(groups);
  }

  let started = false;
  panel.addEventListener("toggle", async () => {
    if (!panel.open || started) return;
    started = true;
    status.textContent = t("Loading relationships…", "Beziehungen werden geladen …");
    try {
      render(await getOverview());
    } catch {
      status.textContent = t("The overview could not be loaded. Use the full relationships list below.",
        "Die Übersicht konnte nicht geladen werden. Die vollständige Liste ist unten verlinkt.");
      started = false;
    }
  });
  if (location.hash === "#relationship-overview") {
    panel.open = true;
    requestAnimationFrame(() => panel.scrollIntoView());
  }
  return panel;
}

if (typeof document !== "undefined") {
  for (const mount of document.querySelectorAll("[data-relationship-overview]")) {
    const {relationshipOverview, relationshipRecordBase, relationshipAll} = mount.dataset;
    mount.replaceWith(relationshipPanel(document.documentElement.lang, async () => {
      const response = await fetch(relationshipOverview, {mode: "same-origin"});
      if (!response.ok) throw Error("Could not load relationship overview");
      return response.json();
    }, id => relationshipRecordBase + encodeURIComponent(id), relationshipAll));
  }
}
