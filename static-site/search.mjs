// Static index files are relative to this module, including on a project Pages site.
const dataRoot = new URL("./discovery/", import.meta.url);
const cache = new Map();
const encoder = new TextEncoder();
let metadata;

function fold(text) {
  return text.normalize("NFKD").toLowerCase().replace(/\p{M}/gu, "").replace(/ß/g, "ss").replace(/ς/g, "σ");
}

const crcTable = Uint32Array.from({length: 256}, (_, byte) => {
  let value = byte;
  for (let n = 0; n < 8; n++) {
    value = (value >>> 1) ^ ((value & 1) ? 0xedb88320 : 0);
  }
  return value;
});

function bucket(key, size) {
  let crc = 0xffffffff;
  for (const octet of encoder.encode(key)) crc = (crc >>> 8) ^ crcTable[(crc ^ octet) & 255];
  return ((~crc) >>> 0) % size;
}

async function readAsset(name) {
  const response = await fetch(new URL(name, dataRoot));
  if (!response.ok) throw new Error("Static catalogue file unavailable: " + name);
  if (!name.endsWith(".gz")) return response.json();
  const bytes = new Uint8Array(await response.arrayBuffer());
  // Some hosts correctly advertise the file's Content-Encoding and fetch already decodes it.
  if (!(bytes[0] === 31 && bytes[1] === 139)) return JSON.parse(new TextDecoder().decode(bytes));
  const plain = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Response(plain).json();
}

function asset(name) {
  if (cache.has(name)) {
    const value = cache.get(name);
    cache.delete(name);
    cache.set(name, value);
    return value;
  }
  const result = readAsset(name).catch(error => {
    if (cache.get(name) === result) cache.delete(name);
    throw error;
  });
  cache.set(name, result);
  if (cache.size > 64) cache.delete(cache.keys().next().value);
  return result;
}

async function index() {
  if (!metadata) {
    metadata = asset("index.json").then(data => {
      if (data.format !== "openMusiXplora-static-search/1") throw new Error("Unknown search index");
      const ordinals = new Uint8Array(data.total);
      const starts = [];
      let offset = 0;
      data.families.forEach((family, i) => {
        starts.push(offset);
        ordinals.fill(i, offset, offset + data.counts[family]);
        offset += data.counts[family];
      });
      if (offset !== data.total) throw new Error("Incomplete catalogue index");
      return {...data, ordinals, starts};
    }).catch(error => { metadata = undefined; throw error; });
  }
  return metadata;
}

export async function searchInfo() {
  const {total, counts, families, edition, vocabularyCount} = await index();
  return {total, counts, families, edition, vocabularyCount};
}

export function vocabulary() {
  return asset("vocabulary.json.gz");
}

// Python and SQLite sort the index by Unicode scalar value, including supplementary characters.
function scalarCompare(left, right) {
  if (left === right) return 0;
  const a = left[Symbol.iterator]();
  const b = right[Symbol.iterator]();
  while (true) {
    const x = a.next(), y = b.next();
    if (x.done || y.done) return x.done ? -1 : 1;
    const delta = x.value.codePointAt(0) - y.value.codePointAt(0);
    if (delta) return delta;
  }
}

function setBest(found, ordinal, score) {
  if (!found.has(ordinal) || found.get(ordinal) > score) found.set(ordinal, score);
}

function unite(found, values, suffixCost) {
  let ordinal = 0;
  for (const encoded of values) {
    ordinal += encoded >>> 2;
    setBest(found, ordinal, (encoded & 3) * 2 + suffixCost);
  }
}

async function wordMatches(info, word) {
  const result = new Map();
  if ([...word].length <= 3) {
    const data = await asset("prefix-" + bucket(word, info.shortBuckets) + ".json.gz");
    for (const [key, values] of data) {
      if (key === word) unite(result, values, 1);
    }
    return result;
  }
  const upper = word + String.fromCodePoint(0x10ffff);
  const pages = info.termPages.map(([first, last], i) =>
    scalarCompare(last, word) >= 0 && scalarCompare(first, upper) <= 0 ? i : -1
  ).filter(i => i >= 0);
  for (const rows of await Promise.all(pages.map(i => asset("terms-" + i + ".json.gz")))) {
    for (const [key, values] of rows) {
      if (key.startsWith(word)) unite(result, values, key === word ? 0 : 1);
    }
  }
  return result;
}

async function exactMatches(info, raw) {
  const found = new Map();
  const text = fold(raw), trimmed = text.trim();
  const keys = [...new Set([text, trimmed])];
  const pages = [...new Set(keys.map(key => bucket(key, info.exactBuckets)))];
  for (const rows of await Promise.all(pages.map(i => asset("keys-" + i + ".json.gz")))) {
    for (const [key, ordinals] of rows) {
      let score;
      if (key === "i" + raw) score = -3;
      else if (key === "l" + trimmed) score = -2;
      else if (keys.some(k => key === "a" + k)) score = -1;
      else continue;
      for (const n of ordinals) setBest(found, n, score);
    }
  }
  return found;
}

async function members(info, concept) {
  const rows = await asset("keys-" + bucket(concept, info.exactBuckets) + ".json.gz");
  const ids = [];
  for (const [key, values] of rows) {
    if (key === "v" + concept) for (const n of values) ids.push(n);
  }
  return new Set(ids);
}

async function find(info, raw) {
  const words = [...new Set(fold(raw).match(/[\p{L}\p{N}]+/gu) || [])].slice(0, 12);
  const [exact, ...matches] = await Promise.all([
    exactMatches(info, raw), ...words.map(word => wordMatches(info, word))
  ]);
  matches.sort((a,b) => a.size - b.size);
  if (matches.length) {
    for (const [n, first] of matches[0]) {
      let score = first, matched = true;
      for (let i = 1; i < matches.length; i++) {
        const next = matches[i].get(n);
        if (next === undefined) { matched = false; break; }
        score += next;
      }
      if (matched) setBest(exact, n, score);
    }
  }
  return exact;
}

async function readCard(info, ordinal) {
  const page = Math.floor(ordinal / info.pageSize);
  const cards = await asset("cards-" + page + ".json.gz");
  const [id,label,record_status] = cards[ordinal % info.pageSize];
  return {id, label, type: info.families[info.ordinals[ordinal]], record_status};
}

export async function search(query = "", {family = "", concept = "", offset = 0, limit = 30} = {}) {
  const info = await index();
  if (typeof query !== "string" || !Number.isSafeInteger(offset) || offset < 0 ||
      !Number.isSafeInteger(limit) || limit < 1 || limit > 500 ||
      (family && !info.families.includes(family))) throw new Error("Invalid catalogue search");
  let total = 0, ordinals = [], counts = {...info.counts};
  if (!query && !concept) {
    const first = family ? info.starts[info.families.indexOf(family)] : 0;
    total = family ? counts[family] : info.total;
    const end = Math.min(offset + limit, total);
    for (let i = offset; i < end; i++) ordinals.push(first + i);
  } else {
    const [found, selection] = await Promise.all([
      query ? find(info, query) : Promise.resolve(null),
      concept ? members(info, concept) : Promise.resolve(null)
    ]);
    const groups = info.families.map(() => []);
    if (found) {
      for (const [ordinal, score] of found) {
        if (!selection || selection.has(ordinal)) groups[info.ordinals[ordinal]].push([ordinal, score]);
      }
    } else {
      for (const ordinal of selection) groups[info.ordinals[ordinal]].push([ordinal, 0]);
    }
    counts = {};
    for (const [i, group] of groups.entries()) {
      const type = info.families[i];
      counts[type] = group.length;
      if (family && family !== type) continue;
      const localStart = Math.max(0, offset - total);
      const localEnd = Math.min(group.length, offset + limit - total);
      if (localEnd > localStart) {
        group.sort((a,b) => a[1] - b[1] || a[0] - b[0]);
        for (const [n] of group.slice(localStart, localEnd)) ordinals.push(n);
      }
      total += group.length;
    }
  }
  const items = await Promise.all(ordinals.map(n => readCard(info, n)));
  return {total, counts, items, offset, limit};
}

export async function cardsForIDs(ids) {
  const info = await index();
  return (await Promise.all(ids.map(async id => {
    const result = await exactMatches(info, id);
    for (const [ordinal, score] of result) {
      if (score === -3) return readCard(info, ordinal);
    }
    return null;
  }))).filter(Boolean);
}
