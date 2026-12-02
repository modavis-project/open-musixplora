const NS = "http://www.w3.org/2000/svg";
const LIFE = ["birth", "death"];
const LABELS = {
  birth: ["Birth", "Geburt"],
  death: ["Death", "Tod"],
  first_mention: ["First attestation", "Erste Erwähnung"],
  last_mention: ["Last attestation", "Letzte Erwähnung"],
};
const exact = /^\d{4}-\d{2}-\d{2}$/u;
const t = (en, de) => document.documentElement.lang === "de" ? de : en;

function time(value) {
  if (typeof value !== "string" || !exact.test(value)) return null;
  const day = Date.parse(value);
  if (!Number.isFinite(day) || new Date(day).toISOString().slice(0, 10) !== value) return null;
  const year = Number(value.slice(0, 4));
  const first = Date.parse(value.slice(0, 4) + "-01-01");
  const last = Date.parse(value.slice(0, 4) + "-12-31");
  return year + (day - first) / (last - first + 86_400_000);
}

function node(tag, text, css) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (css) element.className = css;
  return element;
}

function shape(svg, tag, options, name) {
  const element = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(options)) element.setAttribute(key, value);
  if (name) {
    const title = document.createElementNS(NS, "title");
    title.textContent = name;
    element.append(title);
  }
  svg.append(element);
  return element;
}

function draw(track, svg, y, axis, className) {
  if (!track) return;
  const [start, startUpper] = track.start.map(time);
  const [endLower, end] = track.end.map(time);
  band(start, end, "wide");
  band(startUpper, endLower, "inside");

  function band(first, last, opacity) {
    if (!axis.overlaps(first, last)) return;
    const x = axis.at(first);
    const width = Math.max(axis.at(last) - x, 1);
    shape(svg, "rect", {x, y: y - 4, width, height: 8, rx: 2, class: className + " " + opacity});
  }
}

function mark(statement, svg, axis) {
  const lo = time(statement.earliest);
  const hi = time(statement.latest);
  if ((lo === null && hi === null) || (lo !== null && hi !== null && lo > hi)) return;
  const first = lo ?? hi;
  const last = hi ?? lo;
  if (!axis.overlaps(first, last)) return;
  const type = statement.type;
  const y = LIFE.includes(type) ? 12 : 28;
  const tag = LABELS[type] ? t(...LABELS[type]) : type;
  const wording = statement.source_value ?? statement.value ?? "";
  const caption = [tag, wording, statement.source_qualifier].filter(Boolean).join(" · ");
  const cls = "evidence-mark " + (LIFE.includes(type) ? "life" : "activity");
  if (lo !== null && hi !== null) {
    if (lo === hi) {
      const precise = statement.precision === "day" && !statement.source_qualifier;
      shape(svg, "circle", {cx: axis.at(lo), cy: y, r: 2.75, class: cls + (precise ? "" : " qualified")}, caption);
    } else {
      const start = axis.at(lo);
      const end = Math.max(axis.at(hi), start + 2);
      let path = `M ${start} ${y} H ${end}`;
      if (axis.overlaps(lo, lo)) path += ` M ${start} ${y - 4} v 8`;
      if (axis.overlaps(hi, hi)) path += ` M ${end} ${y - 4} v 8`;
      shape(svg, "path", {d: path, class: cls + " range"}, caption);
    }
  } else {
    const x = axis.at(first);
    const tip = x + (lo === null ? -6 : 6);
    shape(svg, "path", {d: `M ${x} ${y - 4} L ${tip} ${y} L ${x} ${y + 4} z`, class: cls}, caption);
  }
}

function render(host, items, [left, last]) {
  const right = last + 1;
  const scale = {
    at: point => 9 + 582 * (Math.min(right, Math.max(left, point)) - left) / (right - left),
    overlaps: (start, end) => end >= left && start < right,
  };
  const legend = node("p", "", "cohort-legend");
  legend.append(node("span", t("Lifetime", "Lebensspanne"), "life"),
                node("span", t("Between attestations", "Zwischen Erwähnungen"), "activity"),
                node("span", t("Dot · exact date", "Punkt · genaues Datum")),
                node("span", t("Hollow dot · qualification or unclear precision", "Offener Punkt · Vorbehalt oder unklare Genauigkeit")),
                node("span", t("Bracket · date range", "Klammer · Datierungsspanne")),
                node("span", t("Arrow · open bound", "Pfeil · offene Grenze")));
  const wrap = node("div", "", "cohort-chart-scroll");
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", t("Timeline with a shared time axis", "Zeitleiste mit gemeinsamer Zeitachse"));
  const grid = node("div", "", "cohort-chart");
  const points = Array.from(new Set([left, Math.round((left + last) / 2), last]));
  const axis = document.createElementNS(NS, "svg");
  axis.setAttribute("viewBox", "0 0 600 24");
  axis.setAttribute("aria-hidden", "true");
  for (const [index, point] of points.entries()) {
    const label = shape(axis, "text", {x: scale.at(point), y: 15, "text-anchor": index === 0 ? "start" : index === points.length - 1 ? "end" : "middle"});
    label.textContent = point;
  }
  grid.append(node("span"), axis);
  for (const item of items) {
    const anchor = node("a", item.label);
    anchor.href = item.url;
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 600 40");
    svg.setAttribute("aria-hidden", "true");
    for (const point of points) {
      shape(svg, "line", {x1: scale.at(point), y1: 0, x2: scale.at(point), y2: 40, class: "gridline"});
    }
    draw(item.spans.lifetime, svg, 12, scale, "life");
    draw(item.spans.documented_activity, svg, 28, scale, "activity");
    for (const date of item.dates) mark(date, svg, scale);
    grid.append(anchor, svg);
  }
  wrap.append(grid);
  host.replaceChildren(legend, wrap);
  host.hidden = false;
}

function addZoom(charts) {
  const [{extent, host}] = charts;
  const show = years => charts.forEach(chart => render(chart.host, chart.items, years));
  show(extent);
  if (extent[0] === extent[1]) return;
  const zoom = node("form", "", "cohort-zoom");
  const label = node("label", t("Start year", "Erstes Jahr"));
  const end = node("label", t("End year", "Letztes Jahr"));
  const inputs = [label, end].map((field, index) => {
    const input = node("input");
    input.type = "number";
    input.required = true;
    input.min = extent[0];
    input.max = extent[1];
    input.value = extent[index];
    field.append(input);
    return input;
  });
  const apply = node("button", t("Zoom timeline", "Zeitleiste eingrenzen"));
  const restore = node("button", t("Reset zoom", "Zoom zurücksetzen"));
  restore.type = "button";
  const updateValidity = () => inputs[1].setCustomValidity(inputs[0].valueAsNumber > inputs[1].valueAsNumber
    ? t("Enter an end year at or after the start year.", "Das letzte Jahr darf dem ersten Jahr nicht vorausgehen.") : "");
  zoom.addEventListener("input", updateValidity);
  zoom.addEventListener("submit", event => {
    event.preventDefault();
    show(inputs.map(input => input.valueAsNumber));
  });
  restore.addEventListener("click", () => {
    inputs.forEach((input, index) => { input.value = extent[index]; });
    updateValidity();
    show(extent);
  });
  zoom.append(label, end, apply, restore);
  const mount = document.querySelector("[data-cohort-zoom]");
  if (mount) mount.replaceChildren(zoom);
  else host.before(zoom);
}

const charts = Array.from(document.querySelectorAll("[data-cohort-timeline]"), host => ({
  host, ...JSON.parse(host.dataset.cohortTimeline),
})).filter(({extent, items}) => extent && items.some(item =>
  item.dates.some(row => time(row.earliest) !== null || time(row.latest) !== null)));
if (charts.length) addZoom(charts);
