const origin = "https://musixplora.modavis.org";
const utf8 = new TextEncoder();

// Reuse the paginated topology result. A direct link can be shown alongside
// paths via a shared neighbor, even when it does not appear in the diagram.
export function displayedGraph(focus, target, data) {
  const paths = target
    ? [
        ...data.direct.map(step => ({kind:"direct", via:"", steps:[step]})),
        ...data.via.map(path => ({kind:"via", via:path.id, steps:path.steps})),
      ]
    : data.neighbors.map(({id, forward, reverse}) => ({
        kind:"direct", via:"", steps:[{from:focus, to:id, forward, reverse}],
      }));
  const nodes = new Set([focus, target].filter(Boolean));
  const connections = new Map();
  const pathRows = [];
  for (const [index, path] of paths.entries()) {
    for (const [stepIndex, step] of path.steps.entries()) {
      nodes.add(step.from);
      nodes.add(step.to);
      const key = JSON.stringify([step.from, step.to]);
      if (!connections.has(key)) connections.set(key, {id:`connection-${connections.size + 1}`, ...step});
      pathRows.push({path_id:`path-${index + 1}`, kind:path.kind, via:path.via,
        position:stepIndex + 1, connection_id:connections.get(key).id});
    }
  }
  return {nodes:[...nodes], connections:[...connections.values()], paths:pathRows, pathCount:paths.length};
}

export function matchingAssertions(items, step) {
  return items.filter(row => (
    row.subject?.id === step.from && row.object?.id === step.to && step.forward.includes(row.type)
  ) || (
    row.subject?.id === step.to && row.object?.id === step.from && step.reverse.includes(row.type)
  ));
}

function sourceAssertion(row) {
  const source = row.evidence?.[0];
  return typeof source === "string" && source.includes("/api/v1/evidence/")
    ? JSON.stringify([row.subject.id, row.object.id, row.type, source]) : null;
}

function byOriginalId(a, b) {
  const left = Array.from(a), right = Array.from(b);
  for (let i = 0; i < Math.min(left.length, right.length); i++) {
    const order = left[i].codePointAt(0) - right[i].codePointAt(0);
    if (order) return order;
  }
  return left.length - right.length;
}

// Match the graph-assertions API by reading both endpoints in the same order.
// The first evidence value originates in the source row; later ones can be vocabulary records.
export function combineProjections(a, b, first, second) {
  const isPair = row => [a, b].includes(row.subject?.id) && [a, b].includes(row.object?.id)
    && row.subject.id !== row.object.id;
  const collections = [[a, first], [b, second]].sort(([left, l], [right, r]) =>
    (l.profile.relationships_count ?? 0) - (r.profile.relationships_count ?? 0) || byOriginalId(left, right));
  const [[preferred, p], [other, o]] = collections;
  const items = p.relationships.filter(isPair).map(row => ({...row, perspective:preferred}));
  const perspective = items.length ? preferred : other;
  const available = new Map();
  for (const row of items) {
    const key = sourceAssertion(row);
    if (key) {
      if (!available.has(key)) available.set(key, []);
      available.get(key).push(row);
    }
  }
  for (const row of o.relationships.filter(isPair)) {
    const projection = {...row, perspective:other};
    const mirror = available.get(sourceAssertion(row))?.shift();
    if (mirror) mirror.other_projection = projection;
    else items.push(projection);
  }
  return {perspective:items.length ? perspective : preferred, items};
}

function assertionReferences(row) {
  const primary = row.evidence ?? [];
  // Preserve an assertion's full first view and any additional references from its second view.
  // Pair repeated references one-to-one so their multiplicity in a single view is retained.
  const remainder = new Map();
  for (const ref of primary) remainder.set(ref, (remainder.get(ref) ?? 0) + 1);
  const unpaired = [];
  for (const ref of row.other_projection?.evidence ?? []) {
    const count = remainder.get(ref) ?? 0;
    if (count) remainder.set(ref, count - 1);
    else unpaired.push(ref);
  }
  return primary.concat(unpaired);
}

function evidenceReference(reference, prefix) {
  const source = new URL(reference, origin);
  if (source.origin === origin && source.pathname.startsWith("/api/")) {
    source.pathname = prefix + source.pathname;
  }
  const found = source.pathname.match(/\/api\/v1\/evidence\/([^/]+)$/u);
  return {reference, evidence_id: found ? decodeURIComponent(found[1]) : "", evidence_api_url: source.href};
}

const columns = {
  nodes: ["id", "label", "type", "record_status", "record_url"],
  connections: ["id", "from", "to", "forward", "reverse"],
  paths: ["path_id", "kind", "via", "position", "connection_id"],
  relationships: ["id", "connection_id", "subject", "object", "direction", "type", "perspective",
    "role", "source_role", "role_bearer", "source_direction_code", "controlled_term", "role_term", "basis",
    "other_perspective", "other_direction", "other_role", "other_source_role", "other_role_bearer"],
  evidence: ["assertion_id", "position", "evidence_id", "evidence_api_url", "reference"],
};

function csvValue(value) {
  if (value === undefined || value === null) return "";
  let text = typeof value === "object" ? JSON.stringify(value) : String(value);
  if (typeof value === "string" && (/^[\t\r\n]/u.test(value) || /^[=+@-]/u.test(value.trimStart()))) {
    text = "'" + text;
  }
  return /[",\n\r]/u.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text;
}

function csv(fields, rows) {
  return [fields.join(","), ...rows.map(row => fields.map(key => csvValue(row[key])).join(","))].join("\r\n") + "\r\n";
}

async function digest(bytes) {
  return Array.from(new Uint8Array(await globalThis.crypto.subtle.digest("SHA-256", bytes)),
    byte => byte.toString(16).padStart(2, "0")).join("");
}

function bytesJSON(value) {
  return utf8.encode(JSON.stringify(value, null, 2) + "\n");
}

function roleBearer(row) {
  if (typeof row.role_bearer === "string") return row.role_bearer;
  if (row.role_bearer?.id) return row.role_bearer.id;
  if (!row.role_term) return "";
  if (row.direction === "incoming") return row.subject.id;
  if (row.direction === "outgoing") return row.object.id;
  return "";
}

export async function graphExport({selection, data, display, cards, readAssertions, topology, selector, language, portable}) {
  const prefix = "/version/" + encodeURIComponent(selector);
  const nodes = display.nodes.map(id => {
    const card = cards.get(id);
    if (!card) throw new Error("A displayed node could not be read");
    return {id, label:card.label, type:card.type, record_status:card.record_status,
      record_url:origin + prefix + "/id/" + encodeURIComponent(id)};
  });
  const relationships = [];
  const evidence = [];
  // Fetch a bounded batch at a time. Browsing a high-degree record still exports
  // only the ten displayed neighbors (or two connections per displayed path).
  for (let start = 0; start < display.connections.length; start += 4) {
    const group = display.connections.slice(start, start + 4);
    const responses = await Promise.all(group.map(step => readAssertions(step.from, step.to)));
    for (const [idx, step] of group.entries()) {
      const doc = responses[idx];
      if (![step.from, step.to].includes(doc.perspective)) throw new Error("Unknown assertion perspective");
      const rows = matchingAssertions(doc.items, step);
      for (const [source, target, kinds] of [[step.from, step.to, step.forward], [step.to, step.from, step.reverse]]) {
        if (kinds.some(type => !rows.some(row => row.subject.id === source && row.object.id === target && row.type === type))) {
          throw new Error("A displayed relationship could not be read in its recorded direction");
        }
      }
      for (const row of rows) {
        const id = `assertion-${relationships.length + 1}`;
        const perspective = row.perspective ?? doc.perspective;
        const mirror = row.other_projection ?? {};
        relationships.push({id, connection_id:step.id, type:row.type, subject:row.subject.id,
          object:row.object.id, direction:row.direction ?? "", perspective,
          role:row.role ?? "", source_role:row.source_role ?? "", role_bearer:roleBearer(row),
          source_direction_code:row.source_direction_code ?? "", controlled_term:row.controlled_term?.id ?? "",
          role_term:row.role_term?.id ?? "", basis:row.basis ?? null, other_perspective:mirror.perspective ?? "",
          other_direction:mirror.direction ?? "", other_role:mirror.role ?? "", other_source_role:mirror.source_role ?? "",
          other_role_bearer:roleBearer(mirror), assertion:row});
        for (const [position, reference] of assertionReferences(row).entries()) {
          evidence.push({assertion_id:id, position:position + 1, ...evidenceReference(reference, prefix)});
        }
      }
    }
  }
  const tables = {nodes, connections:display.connections, paths:display.paths, relationships, evidence};
  const files = Object.fromEntries(Object.entries(tables).map(([name, rows]) => [name + ".csv", utf8.encode(csv(columns[name], rows))]));
  files["graph.json"] = bytesJSON(tables);
  const parameters = new URLSearchParams({focus:selection.focus, links:selection.links, direction:selection.direction});
  if (selection.target) parameters.set("target", selection.target);
  if (selection.family) parameters.set("family", selection.family);
  if (selection.offset) parameters.set("offset", selection.offset);
  const manifest = {
    schema:"openMusiXplora-relationship-graph-export/1",
    data_edition:{number:/^[1-9][0-9]*$/u.test(selector) ? Number(selector) : null, selector, fingerprint:topology.edition},
    graph_url:origin + prefix + "/" + language + "/visualizations/graph?" + parameters,
    topology:{format:topology.format, compressed_sha256:topology.sha256},
    selection, counts:{...Object.fromEntries(Object.entries(tables).map(([name, rows]) => [name, rows.length])),
      matching_paths:data.total, displayed_paths:display.pathCount},
    has_more_paths:data.more,
    construction:{
      scope:"Preserved base export. One current page of direct neighbors or two-step paths plus the direct connection when present.",
      paths:"The selected record type applies to neighbors or intermediaries. Direction is relative to each step from the start to the end of the path. A direct connection remains on each comparison page.",
      ordering:"Case-sensitive original IDs in the topology order. Direct comparison link precedes shared neighbors. Within each connection, assertions are ordered by the first endpoint collection, followed by assertions found only at the other endpoint.",
      connections:"The graph combines relationship types by endpoint pair and direction for display. The paths table gives each displayed path in order, as one or more connection references.",
      relationships:"One row per public assertion matching the displayed direction and type. Parallel statements and repeated evidence references are retained. Export IDs for paths, connections and assertions are local to this download; node and evidence IDs identify edition records.",
      mirrored_projections:"The two endpoint collections are paired one-to-one when the subject, object, type and primary source-row reference match. The second endpoint view is retained under other_projection. Rows without a matching primary source-row reference are kept separately.",
      role_bearer:"Uses an explicit role bearer when present. For a source role term the bearer is the subject of an incoming row or the object of an outgoing row, as in the ontology profile.",
      perspective:"Both endpoint collections are read. The endpoint with fewer relationships is listed first, breaking ties by original ID. Each row states its own perspective.",
      access:portable ? "Bundled Portable base relationships" : "Edition-scoped graph-assertions API",
      editorial_interpretations_included:false,
      csv:"UTF-8 comma-separated tables. Formula-shaped text has a leading apostrophe; graph.json preserves the original assertion fields.",
    },
    files:Object.fromEntries(await Promise.all(Object.entries(files).map(async ([name, bytes]) =>
      [name, {bytes:bytes.length, sha256:await digest(bytes)}]))),
  };
  return zipStored({"manifest.json":bytesJSON(manifest), ...files});
}

const crcTable = Uint32Array.from({length:256}, (_, byte) => {
  let crc = byte;
  for (let n = 0; n < 8; n++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
  return crc;
});

function crc32(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) crc = (crc >>> 8) ^ crcTable[(crc ^ byte) & 0xff];
  return (crc ^ 0xffffffff) >>> 0;
}

// The bounded bundle needs only standard ZIP32 STORE entries with fixed dates.
// Uncompressed members keep the download deterministic across browsers.
function zipStored(files) {
  const entries = [];
  const directory = [];
  let offset = 0;
  for (const [name, data] of Object.entries(files)) {
    const filename = utf8.encode(name);
    const local = new DataView(new ArrayBuffer(30));
    const central = new DataView(new ArrayBuffer(46));
    const crc = crc32(data);
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true);
    local.setUint16(6, 0x0800, true);
    local.setUint16(12, 0x0021, true);
    local.setUint32(14, crc, true);
    local.setUint32(18, data.length, true);
    local.setUint32(22, data.length, true);
    local.setUint16(26, filename.length, true);
    central.setUint32(0, 0x02014b50, true);
    central.setUint16(4, 20, true);
    central.setUint16(6, 20, true);
    central.setUint16(8, 0x0800, true);
    central.setUint16(14, 0x0021, true);
    central.setUint32(16, crc, true);
    central.setUint32(20, data.length, true);
    central.setUint32(24, data.length, true);
    central.setUint16(28, filename.length, true);
    central.setUint32(42, offset, true);
    entries.push(local.buffer, filename, data);
    directory.push(central.buffer, filename);
    offset += local.byteLength + filename.length + data.length;
    if (offset > 0xffffffff) throw new RangeError("The graph export exceeds the ZIP size limit");
  }
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, directory.length / 2, true);
  end.setUint16(10, directory.length / 2, true);
  end.setUint32(12, directory.reduce((sum, item) => sum + item.byteLength, 0), true);
  end.setUint32(16, offset, true);
  return new Blob([...entries, ...directory, end.buffer], {type:"application/zip"});
}
