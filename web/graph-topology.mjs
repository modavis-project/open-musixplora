// Edition-pinned relationship topology. Full statements are read separately.
export const TOPOLOGY_FAMILIES = Object.freeze([
  "Person", "Place", "Organization", "Object", "Event", "Resource", "Sound", "Entity",
]);
export const TOPOLOGY_LINK_TYPES = Object.freeze([
  "relationship", "contribution", "property_event_context", "catalogue_link",
  "source_redirect", "shared_media",
]);
const MODE = Object.freeze({ typed: 0b111, catalogue: 0b1111, all: 0b111111 });
const FORMAT = "openMusiXplora-relationship-topology/1";
const ORDINAL_MASK = 0xfffff;
const DIRECTION_MASK = 0x3f;
const HEADER_BYTES = 44;
const MAX_GZIP_BYTES = 5_000_000;
const MAX_RAW_BYTES = 24_000_000;
const decoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

function scope(options) {
  const { mode = "typed", direction = "either", families = [], limit = 12, offset = 0 } = options;
  if (!Object.hasOwn(MODE, mode) || !["either", "forward", "reverse"].includes(direction)
      || !Array.isArray(families) || families.some(family => !TOPOLOGY_FAMILIES.includes(family))
      || !Number.isSafeInteger(limit) || limit < 1 || limit > 100
      || !Number.isSafeInteger(offset) || offset < 0) {
    throw new RangeError("Invalid relationship search scope or page");
  }
  const mask = MODE[mode];
  return {
    forward: direction === "reverse" ? 0 : mask,
    reverse: direction === "forward" ? 0 : mask,
    families: new Set(families),
    offset,
    limit,
  };
}

function directedMasks(arc, options, swapped = false) {
  const outgoing = (arc >>> 20) & DIRECTION_MASK;
  const incoming = arc >>> 26;
  return [(swapped ? incoming : outgoing) & options.forward, (swapped ? outgoing : incoming) & options.reverse];
}

function kinds(mask) {
  return TOPOLOGY_LINK_TYPES.filter((_, bit) => mask & (1 << bit));
}

class Topology {
  constructor(ids, families, offsets, arcs) {
    this.ids = ids;
    this.byId = new Map(ids.map((id, index) => [id, index]));
    this.families = families;
    this.offsets = offsets;
    this.arcs = arcs;
  }

  has(id) {
    return this.byId.has(id);
  }

  family(id) {
    return TOPOLOGY_FAMILIES[this.families[this.byId.get(id)]] ?? null;
  }

  at(index) {
    return this.offsets.getUint32(index * 4, true);
  }

  arc(index) {
    return this.arcs.getUint32(index * 4, true);
  }

  neighbors(id, options = {}) {
    const settings = scope(options);
    const focus = this.byId.get(id);
    const { offset, limit, families } = settings;
    const neighbors = [];
    let total = 0;
    if (focus !== undefined) {
      for (let i = this.at(focus), end = this.at(focus + 1); i < end; i++) {
        const arc = this.arc(i);
        const [forward, reverse] = directedMasks(arc, settings);
        if (!(forward || reverse)) continue;
        const target = arc & ORDINAL_MASK;
        const family = TOPOLOGY_FAMILIES[this.families[target]];
        if (families.size && !families.has(family)) continue;
        if (total >= offset && neighbors.length < limit) {
          neighbors.push({ id: this.ids[target], family, forward: kinds(forward), reverse: kinds(reverse) });
        }
        total++;
      }
    }
    return { neighbors, offset, total, more: offset + neighbors.length < total, missing: focus === undefined };
  }

  paths(from, to, options = {}) {
    const settings = scope(options);
    const source = this.byId.get(from), target = this.byId.get(to);
    const { offset, limit, families } = settings;
    const missing = [...new Set([from, to])].filter(id => !this.has(id));
    const direct = [], via = [];
    let viaTotal = 0;
    if (missing.length || source === target) {
      return { missing, direct, via, offset, total: 0, viaTotal, more: false };
    }

    let a = this.at(source), b = this.at(target);
    const aEnd = this.at(source + 1), bEnd = this.at(target + 1);
    const step = (start, end, arrow) => ({ from: start, to: end, forward: kinds(arrow[0]), reverse: kinds(arrow[1]) });

    // An exact intersection of the two sorted adjacency lists. The display
    // page limits the returned paths, and does not limit the search itself.
    for (; a < aEnd; a++) {
      const first = this.arc(a);
      const neighbor = first & ORDINAL_MASK;
      const firstArrow = directedMasks(first, settings);
      if (!(firstArrow[0] || firstArrow[1])) continue;
      if (neighbor === target) {
        direct.push(step(from, to, firstArrow));
        continue;
      }
      if (families.size && !families.has(TOPOLOGY_FAMILIES[this.families[neighbor]])) continue;
      while (b < bEnd && (this.arc(b) & ORDINAL_MASK) < neighbor) b++;
      if (b === bEnd || (this.arc(b) & ORDINAL_MASK) !== neighbor) continue;
      const secondArrow = directedMasks(this.arc(b), settings, true);
      if (!(secondArrow[0] || secondArrow[1])) continue;
      if (viaTotal >= offset && via.length < limit) {
        const id = this.ids[neighbor];
        via.push({ id, steps: [step(from, id, firstArrow), step(id, to, secondArrow)] });
      }
      viaTotal++;
    }
    return { missing, direct, via, offset, total: direct.length + viaTotal, viaTotal, more: offset + via.length < viaTotal };
  }
}

export function decodeTopology(bytes, descriptor) {
  if (bytes.length < HEADER_BYTES || bytes.length > MAX_RAW_BYTES) {
    throw new Error("Unexpected relationship topology size");
  }
  const header = new DataView(bytes.buffer, bytes.byteOffset, HEADER_BYTES);
  const count = header.getUint32(32, true);
  const dictionaryLength = header.getUint32(36, true);
  const arcsCount = header.getUint32(40, true);
  const idsEnd = HEADER_BYTES + dictionaryLength;
  const offsetsStart = idsEnd + count;
  const arcsStart = offsetsStart + (count + 1) * 4;

  if (decoder.decode(bytes.subarray(0, 8)) !== "MXPTOPO1"
      || decoder.decode(bytes.subarray(8, 32)).replace(/\0+$/u, "") !== descriptor.edition
      || count !== descriptor.records || count > ORDINAL_MASK + 1 || arcsCount !== 2 * descriptor.pairs
      || bytes.length !== arcsStart + arcsCount * 4) {
    throw new Error("Relationship topology does not match this data edition");
  }

  const ids = decoder.decode(bytes.subarray(HEADER_BYTES, idsEnd)).split("\0");
  if (ids.pop() !== "" || ids.length !== count || ids.some(id => !id) || new Set(ids).size !== count) {
    throw new Error("Invalid relationship topology ID dictionary");
  }
  const families = bytes.subarray(idsEnd, offsetsStart);
  const offsets = new DataView(bytes.buffer, bytes.byteOffset + offsetsStart, (count + 1) * 4);
  const arcs = new DataView(bytes.buffer, bytes.byteOffset + arcsStart, arcsCount * 4);
  if (families.some(value => value >= TOPOLOGY_FAMILIES.length)
      || offsets.getUint32(0, true) !== 0 || offsets.getUint32(count * 4, true) !== arcsCount) {
    throw new Error("Invalid relationship topology offsets or record types");
  }
  for (let id = 0, start = 0; id < count; id++) {
    const end = offsets.getUint32((id + 1) * 4, true);
    if (end < start || end > arcsCount) throw new Error("Invalid relationship topology offsets");
    let previous = -1;
    for (; start < end; start++) {
      const arc = arcs.getUint32(start * 4, true);
      const neighbor = arc & ORDINAL_MASK;
      if (neighbor <= previous || neighbor === id || neighbor >= count || !(arc >>> 20)) {
        throw new Error("Invalid relationship topology neighbor");
      }
      previous = neighbor;
    }
  }
  return new Topology(ids, families, offsets, arcs);
}

export async function loadTopology(descriptor, expectedEdition, baseURL = location.href) {
  if (!descriptor || descriptor.format !== FORMAT || descriptor.edition !== expectedEdition
      || !/^ed-[a-f0-9]{20}$/u.test(expectedEdition) || !/^[a-f0-9]{64}$/u.test(descriptor.sha256)
      || !Number.isSafeInteger(descriptor.bytes) || descriptor.bytes < 20 || descriptor.bytes > MAX_GZIP_BYTES
      || !Number.isSafeInteger(descriptor.records) || descriptor.records < 0
      || !Number.isSafeInteger(descriptor.pairs) || descriptor.pairs < 0
      || typeof descriptor.path !== "string") {
    throw new Error("No verified relationship topology for this data edition");
  }
  const url = new URL(descriptor.path, baseURL);
  if (url.origin !== new URL(baseURL).origin) throw new Error("Unexpected relationship topology origin");
  const response = await fetch(url, { redirect: "error" });
  if (!response.ok) throw new Error("Relationship topology is unavailable");
  const compressed = await response.arrayBuffer();
  if (compressed.byteLength !== descriptor.bytes) throw new Error("Incomplete relationship topology");
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", compressed));
  if (Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("") !== descriptor.sha256) {
    throw new Error("Relationship topology checksum mismatch");
  }
  const stream = new Blob([compressed]).stream().pipeThrough(new DecompressionStream("gzip"));
  const raw = new Uint8Array(await new Response(stream).arrayBuffer());
  return decodeTopology(raw, descriptor);
}
