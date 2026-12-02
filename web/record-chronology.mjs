const dayMillis = 86_400_000;
const svgNS = "http://www.w3.org/2000/svg";
const dateTypes = {
  birth: ["Born", "Geboren"],
  death: ["Died", "Gestorben"],
  first_mention: ["First documented", "Ersterwähnung"],
  last_mention: ["Last documented", "Letzterwähnung"],
  baptism: ["Baptised", "Getauft"],
  burial: ["Buried", "Bestattet"],
  marriage: ["Marriage", "Eheschließung"],
  foundation: ["Founded", "Gründung"],
  dissolution: ["Dissolved", "Auflösung"],
};

function day(value) {
  if (!/^(?!0000)\d{4}-\d{2}-\d{2}$/u.test(value ?? "")) return NaN;
  const time = Date.parse(value);
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === value ? time : NaN;
}

export function datedStatements(statements) {
  const rows = [];
  const seen = new Set();
  for (const statement of statements) {
    const earliest = day(statement.earliest);
    const latest = day(statement.latest);
    if (!Number.isFinite(earliest) || !Number.isFinite(latest) || latest < earliest) continue;
    const supplied = statement.source_value || statement.value;
    const key = JSON.stringify([statement.type, statement.source_role, supplied, earliest, latest]);
    if (!supplied || seen.has(key)) continue;
    seen.add(key);
    rows.push({
      type: statement.type, role: statement.source_role, value: statement.value, supplied,
      precision: statement.precision, earliest, latest,
    });
  }
  return rows.sort((a, b) => a.earliest - b.earliest || a.latest - b.latest);
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function line(svg, first, last, className) {
  const mark = document.createElementNS(svgNS, "line");
  mark.setAttribute("x1", first.toFixed(2));
  mark.setAttribute("x2", last.toFixed(2));
  mark.setAttribute("y1", "12");
  mark.setAttribute("y2", "12");
  mark.setAttribute("class", className);
  svg.append(mark);
}

export function renderChronology(statements, lang) {
  const rows = datedStatements(statements);
  if (rows.length < 2) return null;
  const first = rows[0].earliest;
  const last = Math.max(...rows.map(row => row.latest));
  if (first === last) return null;
  const t = (en, de) => lang === "de" ? de : en;
  const localDate = new Intl.DateTimeFormat(t("en-GB", "de-DE"), {
    day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
  });
  const year = value => new Date(value).getUTCFullYear();
  const shortSpan = last - first < 2 * 365 * dayMillis;
  const labelAxis = value => shortSpan ? localDate.format(value) : String(year(value));
  const toX = value => 8 + 984 * (value - first) / (last - first);
  const panel = element("section", undefined, "record-timeline");
  panel.id = "chronology";
  const title = element("h2", t("Chronology", "Chronologie"));
  title.id = "chronology-title";
  panel.setAttribute("aria-labelledby", title.id);
  panel.append(title, element("p", t(
    "Points mark exact days. Lines show the date bounds supplied with each statement.",
    "Punkte markieren auf den Tag genaue Angaben. Linien zeigen die jeweils angegebenen Zeitgrenzen.",
  ), "timeline-note"));
  const axis = element("div", undefined, "timeline-axis");
  axis.setAttribute("aria-hidden", "true");
  axis.append(element("span", labelAxis(first)), element("span", labelAxis(last)));
  panel.append(axis);
  const list = element("ol", undefined, "timeline-rows");
  for (const row of rows) {
    const item = element("li");
    const labels = dateTypes[row.type];
    const role = labels ? t(...labels) : row.role || t("Date statement", "Datierung");
    const exact = row.precision === "day" && row.earliest === row.latest;
    const approximate = !exact && !["month", "year"].includes(row.precision);
    const date = exact ? localDate.format(row.earliest) : row.supplied;
    const bounds = row.earliest === row.latest ? localDate.format(row.earliest) : (
      year(row.earliest) !== year(row.latest)
      && new Date(row.earliest).toISOString().slice(5, 10) === "01-01"
      && new Date(row.latest).toISOString().slice(5, 10) === "12-31"
        ? `${year(row.earliest)}–${year(row.latest)}`
        : `${localDate.format(row.earliest)} – ${localDate.format(row.latest)}`
    );
    const label = element("div", undefined, "timeline-label");
    label.append(element("strong", role), element("span", date));
    if (approximate && bounds !== row.supplied) {
      label.append(element("small", t("Date bounds ", "Zeitgrenzen ") + bounds));
    }
    const svg = document.createElementNS(svgNS, "svg");
    svg.setAttribute("viewBox", "0 0 1000 24");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", "timeline-plot");
    line(svg, 8, 992, "timeline-guide");
    const start = toX(row.earliest);
    const end = toX(row.latest);
    line(svg, start, Math.max(start + 0.02, end), exact ? "timeline-point" : "timeline-range");
    item.append(label, svg);
    list.append(item);
  }
  panel.append(list);
  if (location.hash === "#chronology") requestAnimationFrame(() => panel.scrollIntoView());
  return panel;
}

if (typeof document !== "undefined") {
  for (const mount of document.querySelectorAll("[data-chronology]")) {
    const chart = renderChronology(JSON.parse(mount.dataset.chronology), document.documentElement.lang);
    if (chart) mount.replaceWith(chart);
  }
}
