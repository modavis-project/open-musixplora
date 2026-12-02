/* Navigational place matches for the page. The native JSON and its source assertions stay intact. */
const hexDigest = async value => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", value)),
  byte => byte.toString(16).padStart(2, "0")).join("");

function rowKey(row) {
  if (row.place) return null;
  if (row.type === "event_statement" && typeof row.place_label === "string")
    return JSON.stringify(["event", "", row.place_label]);
  if ((row.category === "place" || (!row.type && Object.hasOwn(row, "role"))) && typeof row.label === "string")
    return JSON.stringify(["place", row.controlled_term?.code || "", row.label]);
  return null;
}

export function withPlaceLinks(record, rows) {
  const links = new Map();
  for (const [kind, role, wording, place] of rows) {
    if (!["place", "event"].includes(kind) || typeof role !== "string" || typeof wording !== "string"
        || place?.type !== "Place" || typeof place.id !== "string" || !place.id || !place.url
        || !["source_attested", "catalogue_relationship", "exact_name"].includes(place.binding))
      throw Error("Invalid place reference");
    const key = JSON.stringify([kind, role, wording]);
    if (links.has(key)) throw Error("Duplicate place reference");
    links.set(key, place);
  }
  function decorate(rows) {
    if (!Array.isArray(rows)) return rows;
    return rows.map(row => {
      const place = links.get(rowKey(row));
      return place ? {...row, place} : row;
    });
  }
  const profile = {...record.profile};
  if (profile.places) profile.places = decorate(profile.places);
  if (profile.facts) profile.facts = decorate(profile.facts);
  return {...record, profile, ...(record.statements ? {statements: decorate(record.statements)} : {})};
}

let settings;
export async function presentedRecord(record, pin) {
  const groups = [record.profile?.places, record.profile?.facts, record.statements];
  if (!groups.some(rows => rows?.some(row => rowKey(row) !== null))) return record;
  settings ??= fetch(new URL("site.json", import.meta.url), {mode: "same-origin"}).then(response => {
    if (!response.ok) throw Error("Site settings unavailable");
    return response.json();
  });
  const site = await settings;
  const descriptor = site.placeLinks;
  if (!descriptor) return record;
  if (descriptor.format !== "openMusiXplora-portable-place-links/1" || descriptor.source_index_sha256 !== pin)
    throw Error("Place references belong to a different edition index");
  const id = record.profile.id;
  const key = (await hexDigest(new TextEncoder().encode(id))).slice(0, 2);
  if (!Object.hasOwn(descriptor.shards, key)) return record;
  const shard = descriptor.shards[key];
  if (shard.path !== "place-links/" + key + ".json" || !Number.isSafeInteger(shard.bytes) || shard.bytes < 2 || shard.bytes > (4 << 20))
    throw Error("Invalid place-reference shard");
  const response = await fetch(new URL(shard.path, import.meta.url), {mode: "same-origin"});
  if (!response.ok) throw Error("Place references unavailable");
  const bytes = await response.arrayBuffer();
  if (bytes.byteLength !== shard.bytes || await hexDigest(bytes) !== shard.sha256)
    throw Error("Place references differ from the edition descriptor");
  const records = JSON.parse(new TextDecoder().decode(bytes));
  return Object.hasOwn(records, id) ? withPlaceLinks(record, records[id]) : record;
}
