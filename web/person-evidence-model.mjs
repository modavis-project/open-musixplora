// Read and compare the edition's documented assertions without resolving identities.
const COLLECTIONS = ["identifiers", "relationships", "statements", "evidence"];
const PAGE_SIZE = 100;

export class PersonEvidenceError extends Error {
  constructor(code, message) {
    super(message);
    this.name = "PersonEvidenceError";
    this.code = code;
  }
}

function invalid(message) {
  return new PersonEvidenceError("inconsistent", message);
}

function apiRoot(number) {
  if (!Number.isSafeInteger(number) || number < 1) {
    throw new PersonEvidenceError("edition", "A numbered data edition is required.");
  }
  return `/version/${number}/api/v1/`;
}

function profileKey(id) {
  if (typeof id !== "string" || !id || id.length > 250 || id === "." || id === ".." ||
      /[\u0000-\u001f\u007f]/u.test(id)) {
    throw new PersonEvidenceError("identifier", "An original catalogue identifier is required.");
  }
  return encodeURIComponent(id).replace(/[!'()*]/g, character =>
    "%" + character.charCodeAt(0).toString(16).toUpperCase());
}

async function requestJson(fetcher, url, { fingerprint, signal } = {}) {
  const response = await fetcher(url.href, {
    headers: { Accept: "application/json" },
    redirect: "error",
    signal,
  });
  if (response.status === 404) {
    throw new PersonEvidenceError("missing", "No matching resource in this data edition.");
  }
  if (!response.ok) {
    throw new PersonEvidenceError("http", `The request returned HTTP ${response.status}.`);
  }
  const editionHeader = response.headers?.get("X-Catalogue-Edition");
  if (editionHeader && fingerprint && editionHeader !== fingerprint) {
    throw invalid("The response identifies another data edition.");
  }
  return response.json();
}

export async function loadEdition(fetcher, origin, number, { signal } = {}) {
  const url = new URL(apiRoot(number) + "edition-description", origin);
  const data = await requestJson(fetcher, url, { signal });
  const issued = data?.edition;
  if (issued?.number !== number || !/^ed-[a-f\d]{20}$/u.test(issued.id) ||
      !/^mxp-[a-f\d]+$/u.test(issued.catalogue) || !/^ps-[a-f\d]+$/u.test(issued.place_snapshot)) {
    throw invalid("The edition description does not identify the requested numbered data.");
  }
  return {
    number,
    fingerprint: issued.id,
    catalogue: issued.catalogue,
    placeSnapshot: issued.place_snapshot,
    issued: issued.issued,
  };
}

function continuation(link, current, component, seen) {
  const url = new URL(link, current);
  if (url.origin !== current.origin || url.pathname !== current.pathname ||
      url.hash || url.username || url.password || url.searchParams.get("release") !== component) {
    throw invalid("The continuation does not refer to the same collection and component.");
  }
  if (seen.has(url.href)) {
    throw invalid("The collection returned a repeated continuation.");
  }
  return url;
}

async function loadCollection(fetcher, url, profile, kind, maxPages, signal) {
  url.searchParams.set("limit", String(PAGE_SIZE));
  const total = profile[kind + "_count"] ?? null;
  const seen = new Set();
  const items = [];
  let next = url;
  for (let page = 0; next && page < maxPages; page += 1) {
    seen.add(next.href);
    const body = await requestJson(fetcher, next, { fingerprint: profile.catalogue_edition, signal });
    if (body?.dataset_version !== profile.dataset_version || !Array.isArray(body.items) ||
        body.items.length > PAGE_SIZE) {
      throw invalid("The collection does not match the selected catalogue component.");
    }
    items.push(...body.items);
    next = body.next ? continuation(body.next, next, profile.dataset_version, seen) : null;
  }
  if (!next && total !== null && items.length !== total) {
    throw invalid("The collection length differs from the record's published count.");
  }
  return { items, complete: !next, loaded: true, total, next: next?.href ?? null };
}

export async function loadPersonEvidence(fetcher, origin, edition, id, {
  maxPages = 10,
  sections = COLLECTIONS,
  signal,
} = {}) {
  if (!Number.isSafeInteger(maxPages) || maxPages < 1 || maxPages > 25 ||
      !Array.isArray(sections) || sections.some(kind => !COLLECTIONS.includes(kind))) {
    throw new RangeError("Invalid collection selection or page budget.");
  }
  const path = apiRoot(edition.number) + "entities/" + profileKey(id);
  const url = new URL(path, origin);
  const profile = await requestJson(fetcher, url, { fingerprint: edition.fingerprint, signal });
  if (profile?.id !== id || profile.catalogue_edition !== edition.fingerprint ||
      ![edition.catalogue, edition.placeSnapshot].includes(profile.dataset_version)) {
    throw invalid("The response does not match the requested identifier and data edition.");
  }
  if (profile.type !== "Person") {
    throw new PersonEvidenceError("type", "The catalogue does not identify this record as a person.");
  }
  const collections = await Promise.all(COLLECTIONS.map(async kind => {
    if (!sections.includes(kind)) {
      return [kind, { items: [], complete: false, loaded: false, total: profile[kind + "_count"] ?? null, next: null }];
    }
    return [kind, await loadCollection(fetcher, new URL(path + "/" + kind, origin), profile, kind, maxPages, signal)];
  }));
  return { id, edition, profile, ...Object.fromEntries(collections) };
}

export async function loadPersonMatches(fetcher, origin, edition, criteria, { next, signal } = {}) {
  const endpoint = new URL(apiRoot(edition.number) + "person-matches", origin);
  const url = next ? new URL(next, endpoint) : new URL(endpoint);
  if (!next) url.search = new URLSearchParams({ ...criteria, limit: "8" });
  if (url.origin !== endpoint.origin || url.pathname !== endpoint.pathname ||
      url.hash || url.username || url.password ||
      Object.entries(criteria).some(([key, value]) => url.searchParams.get(key) !== value)) {
    throw invalid("The continuation does not refer to this match request.");
  }
  const body = await requestJson(fetcher, url, { fingerprint: edition.fingerprint, signal });
  if (body?.format !== "openMusiXplora-person-matches/1" || body.edition !== edition.fingerprint ||
      body.edition_number !== edition.number || !Number.isSafeInteger(body.total) || body.total < 0 ||
      !Array.isArray(body.items) || body.items.length > 8 ||
      body.items.some(item => !item.id || item.type !== "Person" || !Array.isArray(item.matches)) ||
      Object.entries(criteria).some(([key, value]) => body.criteria?.[key] !== value)) {
    throw invalid("The candidates could not be verified against the edition and query.");
  }
  return body;
}

function identifiersByKey(rows) {
  const grouped = new Map();
  for (const row of rows) {
    if (typeof row.scheme !== "string" || !row.scheme ||
        typeof row.value !== "string" || !row.value) continue;
    const key = JSON.stringify([row.scheme, row.value]);
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(row);
  }
  return grouped;
}

function connectionsById(rows, focus, other) {
  const grouped = new Map();
  for (const relationship of rows) {
    const { subject, object } = relationship;
    const endpoint = subject?.id === focus ? object : object?.id === focus ? subject : null;
    if (typeof endpoint?.id !== "string" || !endpoint.id ||
        typeof endpoint.url !== "string" || !endpoint.url ||
        endpoint.id === focus || endpoint.id === other) continue;
    if (!grouped.has(endpoint.id)) grouped.set(endpoint.id, []);
    grouped.get(endpoint.id).push({ endpoint, relationship });
  }
  return grouped;
}

export function comparePersonEvidence(left, right) {
  if (left.edition.fingerprint !== right.edition.fingerprint || left.edition.number !== right.edition.number) {
    throw invalid("Select records from the same data edition.");
  }
  const firstIdentifiers = identifiersByKey(left.identifiers.items);
  const secondIdentifiers = identifiersByKey(right.identifiers.items);
  const sharedIdentifiers = [];
  for (const [key, rows] of firstIdentifiers) {
    if (secondIdentifiers.has(key)) {
      const [scheme, value] = JSON.parse(key);
      sharedIdentifiers.push({ scheme, value, left: rows, right: secondIdentifiers.get(key) });
    }
  }
  const firstConnections = connectionsById(left.relationships.items, left.id, right.id);
  const secondConnections = connectionsById(right.relationships.items, right.id, left.id);
  const sharedConnections = [];
  for (const [id, rows] of firstConnections) {
    if (secondConnections.has(id)) {
      sharedConnections.push({ id, left: rows, right: secondConnections.get(id) });
    }
  }
  return {
    sharedIdentifiers,
    sharedConnections,
    complete: {
      identifiers: left.identifiers.complete && right.identifiers.complete,
      relationships: left.relationships.complete && right.relationships.complete,
    },
  };
}
