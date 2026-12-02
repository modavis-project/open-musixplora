const mdvs = /^MDVS:(ENTY|LOCN):([0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z])$/u;
const area = /^locadmin:([a-f0-9]{48})$/u;
const hashHex = async data => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", data)),
  byte => byte.toString(16).padStart(2, "0")).join("");
const targetAddress = id => {
  const match = mdvs.exec(id);
  if (!match) return null;
  const person = match[1] === "ENTY";
  return {navigator_url: "https://navigator.modavis.org/" + (person ? "entities/" : "places/") + match[2],
    w3id: "https://w3id.org/modavis/" + (person ? "entity/" : "location/") + match[2]};
};

export function historicNavigatorLinks(profile, references) {
  const rows = [];
  for (const ref of references) {
    if (ref.scheme !== "modavis-actor" || !ref.value?.startsWith("MDVS:ENTY:")) continue;
    const addresses = targetAddress(ref.value);
    if (addresses && addresses.w3id === ref.uri) rows.push({
      relation:"identity", target_id:ref.value, target_label:profile.label, ...addresses
    });
  }
  return rows;
}

const authorityURI = /^https:\/\/(?:www\.wikidata\.org\/entity\/Q[1-9][0-9]*|d-nb\.info\/gnd\/[0-9][0-9X-]{3,15}|viaf\.org\/viaf\/[0-9]+)$/u;

export function navigatorEvidenceLabel(url) {
  const {hostname, pathname} = new URL(url);
  const names = {"d-nb.info":"GND", "www.wikidata.org":"Wikidata", "viaf.org":"VIAF"};
  return authorityURI.test(url) ? names[hostname] + " " + pathname.split("/").at(-1) : hostname.replace(/^www\./u, "");
}

function publicReference(value) {
  if (typeof value !== "string" || value.length > 1024 || /[\s\\\u0000-\u001f\u007f]/u.test(value)) return false;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password;
  } catch { return false; }
}

function validAuthorityNotes(notes) {
  if (!Array.isArray(notes) || !notes.length || notes.length > 16) return false;
  const seen = new Set();
  return notes.every(note => {
    if (!note || !authorityURI.test(note.authority) || seen.has(note.authority)) return false;
    seen.add(note.authority);
    const expected = note.scope === "chronology" ? "authority-reference-chronology" : "authority-reference-scope";
    return ["chronology", "family", "organization", "ensemble", "different-person"].includes(note.scope) &&
      note.code === expected && Array.isArray(note.references) && note.references.length > 0 && note.references.length <= 8 &&
      note.references.every(publicReference) && new Set(note.references).size === note.references.length &&
      [note.note?.de, note.note?.en].every(v => typeof v === "string" && v.trim().length && v.length <= 600);
  });
}

function areaToken(target) {
  const match = area.exec(target);
  if (!match) return null;
  const bytes = Uint8Array.from(match[1].match(/../gu), pair => parseInt(pair,16));
  return btoa(String.fromCharCode(...bytes)).replaceAll("+","-").replaceAll("/","_");
}

function validAdditionalAreas(row) {
  const views = row.additional_area_views;
  if (row.source_type !== "Place" || row.relation !== "geographic-context" ||
      row.method !== "place-us-census-verified-area-views" || !area.test(row.target_id) ||
      !Array.isArray(views) || views.length < 1 || views.length > 4) return false;
  const seen = new Set([row.target_id]);
  // The documented US city label is identical across the views. Keep the primary canonical slug.
  const slug = row.target_label.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-")
    .replace(/^-+|-+$/gu, "").slice(0, 64).replace(/-+$/u, "") || "area";
  const prefix = "https://navigator.modavis.org/areas/" + encodeURIComponent(slug) + "~";
  if (row.navigator_url !== prefix + areaToken(row.target_id)) return false;
  return views.every(view => {
    if (!view || typeof view !== "object" || Object.keys(view).length !== 3 ||
        view.target_label !== row.target_label || typeof view.target_id !== "string" ||
        seen.has(view.target_id)) return false;
    const token = areaToken(view.target_id);
    seen.add(view.target_id);
    return token !== null && view.navigator_url === prefix + token;
  });
}

const profileMethods = new Set(["pod-original-identifier", "documented-work-and-biography", "documented-instrument-and-actor"]);

function validPersonProfile(row) {
  const profile = row.person_profile;
  if (row.source_type !== "Person" || row.relation !== "identity" || !profile || typeof profile !== "object" ||
      Object.keys(profile).length !== 6 || typeof profile.target_id !== "string") return false;
  const match = mdvs.exec(profile.target_id);
  if (!match || match[1] !== "ENTY" || typeof profile.target_label !== "string" ||
      !profile.target_label.trim() || profile.target_label.length > 512) return false;
  return profile.navigator_url === "https://navigator.modavis.org/people/" + match[2] &&
    profile.w3id === "https://w3id.org/modavis/entity/" + match[2] && profileMethods.has(profile.method) &&
    Array.isArray(profile.evidence) && profile.evidence.length >= 1 && profile.evidence.length <= 64 &&
    profile.evidence.every(ref => typeof ref === "string" && ref.trim() && ref.length <= 512) &&
    (profile.target_id === row.target_id || (row.method === "pod-source-person-ledger" && profile.method !== "pod-original-identifier"));
}

function valid(row, type) {
  if (row.source_type !== type || typeof row.target_label !== "string" || !row.target_label.length) return false;
  if ("qualification" in row) {
    const q = row.qualification;
    const assessment = "https://navigator.modavis.org/api/workbench/occurrences?actor=" + row.target_id.split(":").at(-1) + "&status=authority_conflict";
    if (!q || type !== "Person" || row.method !== "pod-original-identifier" || q.code !== "authority-date-discrepancy" ||
        !["birth","death"].includes(q.event) || ![q.catalogue_year,q.authority_year].every(y => Number.isInteger(y) && y > 0 && y <= 9999) ||
        q.catalogue_year === q.authority_year || q.assessment !== assessment || !/^https:\/\/d-nb\.info\/gnd\/[0-9][0-9X-]{3,15}$/u.test(q.authority) ||
        ![q.note?.de,q.note?.en].every(v => typeof v === "string" && v.length && v.length <= 600)) return false;
  }
  if ("authority_qualifications" in row && (type !== "Person" || row.method !== "pod-original-identifier" ||
      !validAuthorityNotes(row.authority_qualifications))) return false;
  if (row.method === "pod-source-person-ledger" && type !== "Person") return false;
  if ("person_profile" in row && !validPersonProfile(row)) return false;
  if ("additional_area_views" in row && !validAdditionalAreas(row)) return false;
  const addresses = targetAddress(row.target_id);
  if (addresses) {
    return addresses.w3id === row.w3id && addresses.navigator_url === row.navigator_url && (
      (type === "Person" && row.target_id.startsWith("MDVS:ENTY:") && row.relation === "identity") ||
      (type === "Place" && row.target_id.startsWith("MDVS:LOCN:") && ["identity","geographic-context"].includes(row.relation)));
  }
  if (/^locadmin:statistikportal:[0-9]{8}:municipality$/u.test(row.target_id)) {
    return type === "Place" && ["geographic-context","enclosing-area"].includes(row.relation) && !row.w3id &&
      row.navigator_url === "https://navigator.modavis.org/areas/" + encodeURIComponent(row.target_id);
  }
  const token = areaToken(row.target_id);
  if (!token || type !== "Place" || !["geographic-context","enclosing-area"].includes(row.relation) || row.w3id) return false;
  const url = new URL(row.navigator_url);
  return url.origin === "https://navigator.modavis.org" && !url.search && !url.hash && !url.username && !url.password &&
    /^\/areas\/[^/]+$/u.test(url.pathname) && url.pathname.endsWith("~" + token);
}

const overlayBinding = null; // Filled only in an edition-bound Portable overlay.
export function navigatorBinding(site) {
  const descriptor = site.navigatorLinks || overlayBinding;
  if (!descriptor || descriptor.edition !== site.edition.id) return null;
  if (site.indexSha256 !== "5d7a352d0e4f387febc55802e4ab87fab92fbda9fe62a7fbe99d3fb9eba5d4cd") {
    throw Error("Navigator supplement source index mismatch");
  }
  return descriptor;
}

export async function readNavigatorLinks(site, key, type, fetchFile = fetch) {
  const descriptor = navigatorBinding(site);
  if (!descriptor || !["Person","Place"].includes(type)) return [];
  const expected = "nl-" + descriptor.sha256.slice(0,20);
  if (descriptor.edition !== site.edition.id || expected !== descriptor.version ||
      !/^[a-f0-9]{64}$/u.test(descriptor.sha256) || descriptor.directory !== "navigator-links/" + expected + "/") {
    throw Error("Invalid Navigator supplement binding");
  }
  const bucket = (await hashHex(new TextEncoder().encode(key))).slice(0,2);
  if (!Object.hasOwn(descriptor.shards, bucket)) return [];
  if (descriptor.shard_format !== "json.gz") throw Error("Unknown Navigator shard format");
  const href = new URL(descriptor.directory + bucket + ".json.gz", import.meta.url);
  const response = await fetchFile(href, {mode:"same-origin"});
  if (!response.ok) throw Error("Missing Navigator supplement shard");
  const bytes = new Uint8Array(await response.arrayBuffer());
  const gzipped = bytes[0] === 31 && bytes[1] === 139;
  const digest = gzipped ? descriptor.shards[bucket] : descriptor.decoded_shards?.[bucket];
  if (!digest || await hashHex(bytes) !== digest) throw Error("Navigator supplement checksum mismatch");
  const stream = new Blob([bytes]).stream();
  const rows = await new Response(gzipped ? stream.pipeThrough(new DecompressionStream("gzip")) : stream).json();
  if (!Object.hasOwn(rows,key)) return [];
  if (!Array.isArray(rows[key]) || !rows[key].every(row => valid(row,type))) throw Error("Invalid Navigator target");
  return rows[key];
}
