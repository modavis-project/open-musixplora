// Translate a catalogue URL into the URL of an actual file in this static edition.
export const registerFormat = "openMusiXplora-static-editions/1";

function invalid() {
  throw new Error("Unknown catalogue address or edition");
}

export function resolveStatic(address, site, register) {
  const url = new URL(address);
  const root = new URL(site);
  if (!root.pathname.endsWith("/") || root.origin !== url.origin ||
      !url.pathname.startsWith(root.pathname) || register.format !== registerFormat) invalid();
  const relative = url.pathname.slice(root.pathname.length).replace(/\/$/, "");
  const route = relative ? relative.split("/").map(decodeURIComponent) : [];
  if (route.some(segment => !segment || /[/\\\x00-\x1f\x7f]/.test(segment))) invalid();
  const query = url.searchParams;
  for (const key of ["edition", "lang", "id", "evidence", "view"]) {
    if (query.getAll(key).length > 1) invalid();
  }
  // The older source-package selectors cannot be equated with a numbered edition.
  if (query.has("release") || query.has("supplement")) invalid();
  let selector = query.get("edition");
  if (route[0] === "version") {
    route.shift();
    const pathSelector = route.shift();
    if (!pathSelector || (selector !== null && selector !== pathSelector)) invalid();
    selector = pathSelector;
  }
  const edition = register.editions.find(row => selector === null
    ? row.number === register.current
    : selector === String(row.number) || selector === row.id);
  if (!edition || !Number.isSafeInteger(edition.number) || edition.number < 1) invalid();

  let language = query.get("lang");
  if (["en", "de"].includes(route[0])) {
    const pathLanguage = route.shift();
    if (language !== null && language !== pathLanguage) invalid();
    language = pathLanguage;
  }
  if (language !== null && !["de", "en"].includes(language)) invalid();
  const params = new URLSearchParams();
  if (language) params.set("lang", language);

  let page = "index.html", anchor = "";
  function record(kind, key) {
    page = "record.html";
    if (kind) {
      if (!key || /[\x00-\x1f\x7f]/.test(key)) invalid();
      params.set(kind, key);
    }
  }
  function view(name) {
    if (!["home", "search", "vocabulary", "edition"].includes(name)) invalid();
    if (name !== "home") params.set("view", name);
    const fields = name === "search" ? ["q","family","concept","page"] :
        name === "vocabulary" ? ["q","scheme","concept","page"] : [];
    for (const field of fields) {
      if (query.has(field)) params.set(field, query.get(field));
    }
    if (name === "search" && query.has("type") && !params.has("family")) {
      params.set("family", query.get("type"));
    }
  }

  const [section, identifier, code] = route;
  if (route.length === 0 || (route.length === 1 && ["index.html","record.html","resolve.html"].includes(section))) {
    const keys = ["id","evidence"].filter(key => query.has(key));
    if (keys.length > 1 || (keys.length && query.has("view"))) invalid();
    if (keys.length) record(keys[0], query.get(keys[0]));
    else if (section === "record.html" || section === "resolve.html") record();
    else view(query.get("view") || "home");
    if (params.get("view") === "edition" && ["#citation","#evidence","#sources","#downloads","#photo"].includes(url.hash)) anchor = url.hash;
  } else if (route.length === 2 && ["id","mxp","resolve","evidence"].includes(section)) {
    record(section === "evidence" ? "evidence" : "id", identifier);
  } else if (route.length === 1 && section === "search") {
    view("search");
  } else if (section === "vocab" && route.length <= 3) {
    view("vocabulary");
    if (route.length === 2 && identifier !== "results") params.set("scheme", identifier);
    if (route.length === 3) params.set("concept", "/vocab/" + identifier + "/" + code);
  } else if (route.length === 1 && ["downloads","citation","about"].includes(section)) {
    view("edition");
    anchor = {downloads:"#downloads",citation:"#citation",about:"#sources"}[section];
  } else invalid();

  let editionRoot = root;
  if (Object.hasOwn(edition, "projectPath")) {
    const path = edition.projectPath;
    if (edition.number === register.current || typeof path !== "string" ||
        !/^\/(?:[A-Za-z0-9_-][A-Za-z0-9._-]*\/)*$/.test(path)) invalid();
    editionRoot = new URL(path, root);
    if (editionRoot.origin !== root.origin || editionRoot.pathname !== path) invalid();
  }
  const dest = new URL("version/" + edition.number + "/" + page, editionRoot);
  dest.search = params.toString();
  dest.hash = anchor;
  return dest;
}
