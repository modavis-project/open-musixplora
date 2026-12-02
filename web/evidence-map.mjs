// Geospatial marks use source coordinates on resolved place records only.
const ns = "http://www.w3.org/2000/svg";

export function validCoordinates(lat, lon) {
  return Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
}

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function svg(tag, attributes, text) {
  const node = document.createElementNS(ns, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

function anchor(text, href) {
  const node = element("a", text);
  node.href = href;
  return node;
}

function view(points) {
  const radians = Math.PI / 180;
  const width = 620;
  const height = 270;
  const sorted = points.map(p => p.lon).sort((a, b) => a - b);
  let maxGap = -1;
  let seam = sorted[0];
  for (const [i, lon] of sorted.entries()) {
    const next = sorted[(i + 1) % sorted.length];
    const gap = next + (i + 1 === sorted.length ? 360 : 0) - lon;
    if (gap > maxGap) {
      maxGap = gap;
      seam = next;
    }
  }
  const unwrap = lon => lon < seam ? lon + 360 : lon;
  const longitudes = points.map(p => unwrap(p.lon));
  const latitudes = points.map(p => p.lat);
  const west = Math.min(...longitudes);
  const east = Math.max(...longitudes);
  const south = Math.min(...latitudes);
  const north = Math.max(...latitudes);
  const center = [(west + east) / 2, (south + north) / 2];
  const ratio = Math.max(0.18, Math.cos(center[1] * radians));
  const scale = Math.min((width - 96) / Math.max(15 * ratio, (east - west) * ratio), (height - 70) / Math.max(9, north - south));
  const halfLong = width / 2 / scale / ratio;
  const halfLat = height / 2 / scale;
  return {
    width, height, unwrap, bounds: [center[0] - halfLong, center[1] - halfLat, center[0] + halfLong, center[1] + halfLat],
    point(lon, lat) {
      return [(width / 2 + (lon - center[0]) * ratio * scale).toFixed(1), (height / 2 - (lat - center[1]) * scale).toFixed(1)];
    },
  };
}

function basemap(canvas, layout, land) {
  const [west, south, east, north] = layout.bounds;
  const landLayer = svg("g", { class: "evidence-map-land" });
  for (const polygon of land) {
    const outer = polygon[0];
    const x = outer.map(pair => pair[0]);
    const y = outer.map(pair => pair[1]);
    if (Math.max(...y) < south || Math.min(...y) > north) continue;
    for (const offset of [-360, 0, 360, 720]) {
      if (Math.max(...x) + offset < west || Math.min(...x) + offset > east) continue;
      const ringPath = polygon.map(ring => "M" + ring.map(([lon, lat]) => layout.point(lon + offset, lat).join(",")).join(" L") + "Z");
      landLayer.append(svg("path", { d: ringPath.join(" "), "fill-rule": "evenodd" }));
    }
  }
  canvas.append(landLayer);
  const grid = svg("g", { class: "evidence-map-grid" });
  const step = [1, 2, 5, 10, 20, 30, 45, 90].find(value => value * 7 >= Math.max(east - west, north - south)) || 90;
  const line = ([x1, y1], [x2, y2]) => svg("line", { x1, y1, x2, y2 });
  for (let lon = Math.ceil(west / step) * step; lon < east; lon += step) {
    grid.append(line(layout.point(lon, Math.max(-90, south)), layout.point(lon, Math.min(90, north))));
  }
  for (let lat = Math.ceil(Math.max(-90, south) / step) * step; lat < Math.min(90, north); lat += step) {
    grid.append(line(layout.point(west, lat), layout.point(east, lat)));
  }
  canvas.append(grid);
}

function drawRoles(marker, segments) {
  const total = segments.reduce((value, part) => value + part.count, 0);
  let position = 0;
  for (const {count, color} of segments) {
    const width = 100 * count / total;
    marker.append(svg("path", { d: "M 0,-8 a 8,8 0 1,1 -.01,0", pathLength: 100,
      fill: "none", stroke: color, "stroke-width": 4, "stroke-dasharray": width + " " + (100 - width),
      "stroke-dashoffset": -position }));
    position += width;
  }
}

export async function evidenceMap({ lang, points, label, extent = [] }) {
  const measured = points.filter(point => validCoordinates(point.lat, point.lon));
  if (!measured.length) return null;
  const t = (en, de) => lang === "de" ? de : en;
  const { land } = await import("./map-land.mjs");
  const reference = extent.filter(point => validCoordinates(point[0], point[1])).map(([lat, lon]) => ({lat, lon}));
  const layout = view(reference.length ? reference : measured);
  const shell = element("figure", undefined, "evidence-map");
  const canvas = svg("svg", { viewBox: `0 0 ${layout.width} ${layout.height}`, "aria-hidden": "true" });
  basemap(canvas, layout, land);
  const control = element("label", t("Place", "Ort"));
  const select = element("select");
  const detail = element("p", undefined, "evidence-map-selection");
  detail.setAttribute("aria-live", "polite");
  const locale = new Intl.NumberFormat(lang === "de" ? "de-DE" : "en-GB", { maximumFractionDigits: 6 });
  const groups = [];
  for (const [index, point] of measured.entries()) {
    const [x, y] = layout.point(layout.unwrap(point.lon), point.lat);
    const cluster = groups.find(item => Math.hypot(x - item.x, y - item.y) <= 15);
    if (cluster) cluster.indices.push(index);
    else groups.push({ x, y, indices: [index] });
    const option = element("option", point.label);
    option.value = String(index);
    select.append(option);
  }
  const markers = groups.map(group => {
    const dot = svg("g", { class: "evidence-map-marker", transform: `translate(${group.x} ${group.y})` });
    dot.append(svg("title", {}, group.indices.map(i => measured[i].label).join(", ")),
      svg("circle", { r: group.indices.length === 1 ? 6 : 10 }));
    const roles = new Map();
    for (const index of group.indices) {
      for (const {color, count} of measured[index].segments || []) {
        if (/^#[0-9a-f]{6}$/iu.test(color) && Number.isInteger(count) && count > 0) {
          roles.set(color, (roles.get(color) || 0) + count);
        }
      }
    }
    if (roles.size) {
      drawRoles(dot, [...roles].map(([color, count]) => ({color, count})));
    }
    if (group.indices.length > 1) {
      dot.append(svg("text", { "text-anchor": "middle", y: 4 }, group.indices.length));
    }
    dot.addEventListener("click", () => {
      const selected = group.indices.indexOf(Number(select.value));
      select.value = String(group.indices[(selected + 1) % group.indices.length]);
      update();
    });
    canvas.append(dot);
    return { dot, indices: group.indices };
  });
  function update() {
    const selected = Number(select.value);
    const point = measured[selected];
    for (const marker of markers) marker.dot.classList.toggle("is-selected", marker.indices.includes(selected));
    detail.replaceChildren(
      anchor(point.label, point.href),
      " · ", t("lat. ", "Breite "), locale.format(point.lat), " · ", t("lon. ", "Länge "), locale.format(point.lon),
    );
    if (point.note) detail.append(" · ", point.note);
    if (point.results) detail.append(" · ", anchor(t("Filter to this place", "Auf diesen Ort eingrenzen"), point.results));
    for (const [index, ref] of (point.sources || []).entries()) {
      detail.append(" · ", anchor(t("Source ", "Nachweis ") + (index + 1), ref));
    }
  }
  select.addEventListener("change", update);
  control.append(select);
  const tools = element("div", undefined, "evidence-map-controls");
  tools.append(control, detail);
  const caption = element("figcaption", label + " · ");
  caption.append(anchor("Natural Earth", "https://www.naturalearthdata.com/about/terms-of-use/"));
  shell.append(canvas, tools, caption);
  update();
  return shell;
}

if (typeof document !== "undefined") {
  for (const panel of document.querySelectorAll("details[data-place-map]")) {
    const container = panel.querySelector("[data-map-render]");
    let started = false;
    async function render() {
      if (!panel.open || started) return;
      started = true;
      try {
        const map = await evidenceMap({ lang: panel.lang, points: JSON.parse(panel.dataset.placeMap),
          label: panel.dataset.mapLabel, extent: JSON.parse(panel.dataset.mapExtent || "[]") });
        if (map) container.replaceChildren(map);
      } catch {
        container.textContent = panel.lang === "de" ? "Die Karte konnte nicht geladen werden." : "The map could not be loaded.";
      }
    }
    panel.addEventListener("toggle", render);
    if (location.hash === "#place-map") panel.open = true;
    if (panel.open) render();
  }
}
