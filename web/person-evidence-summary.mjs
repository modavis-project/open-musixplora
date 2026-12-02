import { summarizeRelations } from "./record-visualization.mjs";

const families = {
  Person: ["People", "Personen"],
  Place: ["Places", "Orte"],
  Organization: ["Organisations", "Institutionen"],
  Object: ["Objects", "Objekte"],
  Event: ["Events", "Ereignisse"],
  Resource: ["Resources", "Ressourcen"],
  Sound: ["Sound recordings", "Klangaufnahmen"],
  Entity: ["Other records", "Weitere Einträge"],
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function personSummary(person) {
  const { id, label, relationships } = person;
  const { items, complete, total } = relationships;
  const documented = items.filter(row => {
    const { subject, object, evidence } = row;
    const other = subject?.id === id ? object : object?.id === id ? subject : null;
    return other?.id && other.id !== id && other.url &&
      Array.isArray(evidence) && evidence.some(link => typeof link === "string" && link);
  });
  const { groups } = summarizeRelations(documented, id);
  return {
    id, label, complete, total, loaded: items.length, documented: documented.length,
    groups: new Map(groups.map(group => [group.type, group])),
  };
}

export function renderPersonEvidenceSummary(people, lang = "en") {
  const columns = people.filter(person => Array.isArray(person?.relationships?.items)).map(personSummary);
  if (!columns.length) return null;

  const t = (en, de) => lang === "de" ? de : en;
  const format = new Intl.NumberFormat(lang === "de" ? "de" : "en");
  const number = value => format.format(value);
  const section = element("section", undefined, "person-evidence-summary");
  const heading = element("h2", t("Relationships with source links", "Beziehungen mit Quellennachweisen"));
  section.append(heading, element("p", t(
    "Counts use the loaded relationship rows that cite a source and link to another catalogue record. Several rows can link to the same record.",
    "Die Auswertung zählt geladene Beziehungszeilen mit Quellenverweis und Link zu einem anderen Katalogeintrag. Mehrere Zeilen können auf denselben Eintrag verweisen.",
  )));

  const scope = element("ul", undefined, "person-evidence-summary-scope");
  for (const column of columns) {
    const loaded = number(column.loaded);
    const shown = number(column.documented);
    const withTotal = Number.isSafeInteger(column.total) && column.total >= column.loaded;
    let comparable = t(`${loaded} rows loaded (partial)`, `${loaded} Zeilen geladen (Teilauszug)`);
    if (column.complete) {
      comparable = t(`${loaded} of ${loaded} rows loaded`, `${loaded} von ${loaded} Zeilen geladen`);
    } else if (withTotal) {
      const total = number(column.total);
      comparable = t(`${loaded} of ${total} rows loaded (partial)`, `${loaded} von ${total} Zeilen geladen (Teilauszug)`);
    }
    const item = element("li");
    item.append(element("strong", column.label || column.id), ` · ${comparable} · `,
      t(`${shown} ${column.documented === 1 ? "row" : "rows"} counted`,
        `${shown} ${column.documented === 1 ? "Zeile" : "Zeilen"} gezählt`));
    scope.append(item);
  }
  section.append(scope);

  const types = Object.keys(families).filter(type => columns.some(column => column.groups.has(type)));
  if (!types.length) {
    section.append(element("p", t("The loaded rows contain no relationships meeting these criteria.",
      "Die geladenen Zeilen enthalten keine Beziehungen, die diese Kriterien erfüllen.")));
    return section;
  }

  const maximum = Math.max(...types.flatMap(type => columns.map(column => column.groups.get(type)?.statements || 0)));
  const table = element("table", undefined, "person-evidence-summary-table");
  table.append(element("caption", t("Relationship rows and distinct linked records by record type",
    "Beziehungszeilen und unterschiedliche verknüpfte Einträge nach Eintragstyp")));
  const head = element("thead");
  const headings = element("tr");
  const typeHeading = element("th", t("Record type", "Eintragstyp"));
  typeHeading.scope = "col";
  headings.append(typeHeading);
  for (const column of columns) {
    const cell = element("th", column.label || column.id);
    cell.scope = "col";
    if (column.label && column.label !== column.id) cell.append(" ", element("small", column.id));
    headings.append(cell);
  }
  head.append(headings);

  const body = element("tbody");
  for (const type of types) {
    const row = element("tr");
    const [en, de] = families[type];
    const family = element("th", t(en, de));
    family.scope = "row";
    row.append(family);
    for (const column of columns) {
      const group = column.groups.get(type);
      const statements = group?.statements || 0;
      const entries = group?.entries || 0;
      const cell = element("td");
      const measure = element("meter");
      measure.max = maximum;
      measure.value = statements;
      measure.setAttribute("aria-hidden", "true");
      cell.append(measure, element("span", t(
        `${number(statements)} ${statements === 1 ? "row" : "rows"} · ${number(entries)} ${entries === 1 ? "record" : "records"}`,
        `${number(statements)} ${statements === 1 ? "Zeile" : "Zeilen"} · ${number(entries)} ${entries === 1 ? "Eintrag" : "Einträge"}`,
      )));
      row.append(cell);
    }
    body.append(row);
  }
  table.append(head, body);
  section.append(table);
  return section;
}
