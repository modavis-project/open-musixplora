import { search, vocabulary } from "./search.mjs";

const params = new URLSearchParams(location.search);
const lang =
  params.get("lang") === "de" ||
  (params.get("lang") !== "en" && navigator.language.toLowerCase().startsWith("de"))
    ? "de"
    : "en";
const t = (en, de) => (lang === "de" ? de : en);
const locale = lang === "de" ? "de-DE" : "en-GB";
const count = (number) => new Intl.NumberFormat(locale).format(number);
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const $ = (selector) => document.querySelector(selector);
const main = $("#main");
const view = params.get("view") || "home";
const homeTitle = t("The Leipzig musiXplora dataset", "Der Leipziger musiXplora-Datenbestand");
const families = {
  Person: ["People", "Personen", "Person", "Person"],
  Place: ["Places", "Orte", "Place", "Ort"],
  Organization: ["Organisations", "Institutionen", "Organisation", "Institution"],
  Object: ["Objects", "Objekte", "Object", "Objekt"],
  Event: ["Events", "Ereignisse", "Event", "Ereignis"],
  Resource: ["Resources", "Ressourcen", "Resource", "Ressource"],
  Sound: ["Sound recordings", "Klangaufnahmen", "Sound recording", "Klangaufnahme"],
  Entity: ["Other entries", "Weitere Einträge", "Entry", "Eintrag"],
};
const schemes = {
  "cataloguing-level": ["Cataloguing level", "Erschließungsgrad"],
  confession: ["Religious affiliation", "Konfession"],
  "contribution-role": ["Contribution", "Mitwirkung"],
  "forename-type": ["Given name type", "Art des Vornamens"],
  "language-script": ["Language or script", "Sprache oder Schrift"],
  "media-format": ["Media format", "Medienformat"],
  "music-occupation": ["Musical occupation", "Musikberuf"],
  nationality: ["Nationality", "Nationalität"],
  "object-property": ["Object property", "Objektmerkmal"],
  "organization-name-type": ["Institutional name type", "Namensart bei Institutionen"],
  "other-occupation": ["Other occupation or status", "Sonstige Tätigkeit oder Stand"],
  "place-name-type": ["Place name type", "Art des Ortsnamens"],
  "place-role": ["Place role", "Ortsbezug"],
  "relationship-role": ["Relationship role", "Rolle in einer Beziehung"],
  "relationship-type": ["Relationship type", "Beziehungsart"],
  sector: ["Field of activity", "Tätigkeitsbereich"],
  "sex-classification": ["Sex as catalogued", "Geschlechtsangabe im Katalog"],
  "surname-type": ["Family name type", "Art des Familiennamens"],
  "work-form": ["Type of work", "Werkform"],
};
const schemeName = (key) => (schemes[key] ? t(...schemes[key]) : key);
const familyName = (key, plural = false) =>
  (families[key] || families.Entity)[(plural ? 0 : 2) + (lang === "de" ? 1 : 0)];
const label = (concept) =>
  concept.labels?.[lang] || concept.labels?.de || concept.labels?.en || concept.id;
const bdi = (text) => "<bdi>" + esc(text) + "</bdi>";
const fold = (value) =>
  String(value ?? "")
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLocaleLowerCase()
    .replace(/ß/g, "ss");
let site;
let latest = 0;
const names = {
  home: t("Dataset", "Datenbestand"),
  search: t("Search", "Suche"),
  vocabulary: t("Vocabulary", "Vokabular"),
  edition: t("Data edition", "Datenausgabe"),
};

function href(page, values = {}, file = "index.html") {
  const query = new URLSearchParams({ lang });
  if (page && page !== "home") query.set("view", page);
  for (const [key, value] of Object.entries(values)) {
    if (value !== null && value !== undefined && value !== "") query.set(key, String(value));
  }
  return "./" + file + "?" + query;
}
const entityHref = (key) => href("", { id: key }, "record.html");
const conceptHref = (key) => href("vocabulary", { concept: key });
const a = (url, text, attributes = "") =>
  '<a href="' + esc(url) + '" ' + attributes + ">" + esc(text) + "</a>";
// Keep composing characters out of incremental filtering and the shareable URL.
function onQueryChange(input, handler) {
  input.addEventListener("input", (event) => {
    if (!event.isComposing) handler();
  });
  input.addEventListener("compositionend", handler);
}

const options = (entries, selected) =>
  entries
    .map(
      ([key, name]) =>
        '<option value="' +
        esc(key) +
        '"' +
        (key === selected ? " selected" : "") +
        ">" +
        esc(name) +
        "</option>",
    )
    .join("");
const editionName = () => t("Data edition ", "Datenausgabe ") + site.edition.number;
const editionDate = (date = site.edition.issued) =>
  new Intl.DateTimeFormat(locale, {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(date + "T12:00:00Z"));

function setLocation() {
  const p = new URLSearchParams(location.search);
  p.delete("lang");
  p.delete("view");
  const section = { home: "", search: "search", vocabulary: "vocab", edition: "downloads" }[view] ?? "";
  const concept = p.get("concept");
  const suffix =
    view === "vocabulary" && concept?.startsWith("/vocab/")
      ? concept.slice(1).split("/").map(encodeURIComponent).join("/")
      : section;
  if (view === "search" && p.has("family")) {
    p.set("type", p.get("family"));
    p.delete("family");
  }
  if (p.has("page")) {
    const offset = (pageNumber(p.get("page")) - 1) * pageSize;
    if (offset) {
      p.set("cursor", String(offset));
      p.set("limit", String(pageSize));
    }
    p.delete("page");
  }
  if (suffix !== section) p.delete("concept");
  $("#preview-address").textContent =
    t("Simulated URL", "Simulierte URL") +
    " · https://musixplora.modavis.org/version/" +
    site.edition.number +
    "/" +
    lang +
    "/" +
    suffix +
    (p.size ? "?" + p : "");
}

function shell() {
  document.documentElement.lang = lang;
  document.title = (view === "home" ? homeTitle : names[view] || names.home) + " · openMusiXplora Portable";
  $("#skip").textContent = t("Skip to content", "Zum Inhalt");
  $("#brand").href = $("#foot-brand").href = href("home");
  const navigation = Object.entries(names)
    .map(([key, name]) => a(href(key), name, key === view ? 'aria-current="page"' : ""))
    .join("") + a("./guides/" + lang + "/index.html", t("Guides", "Anleitungen")) +
    a("./visualizations-" + lang + ".html", t("Visualizations", "Visualisierungen"));
  for (const id of ["#navigation", "#menu-navigation"]) {
    const menu = $(id);
    menu.setAttribute("aria-label", t("Main navigation", "Hauptnavigation"));
    menu.innerHTML = navigation;
  }
  $("#menu-label").textContent = t("Menu", "Menü");
  const switchLang = lang === "de" ? "en" : "de";
  const other = $("#language");
  other.textContent = switchLang === "de" ? "Deutsch" : "English";
  other.lang = switchLang;
  other.hreflang = switchLang;
  $("#foot-edition").textContent = editionName() + " · " + editionDate();
  $("#foot-nav").setAttribute("aria-label", t("Edition information", "Informationen zur Datenausgabe"));
  $("#foot-nav").innerHTML =
    a("./citation-" + lang + ".html", t("Citations and source references", "Zitieren und Quellennachweise")) +
    a(href("edition") + "#sources", t("Sources", "Quellen")) +
    a(href("edition") + "#downloads", "Downloads") +
    a("./guides/" + lang + "/index.html", t("Research guides", "Forschungsanleitungen")) +
    a("./documentation/" + lang + "/index.html", t("System documentation", "Systemdokumentation")) +
    a("./imprint-" + lang + ".html", t("Legal notice", "Impressum")) +
    a("./privacy-" + lang + ".html", t("Privacy notice", "Datenschutz"));
  if (site.preview) {
    $("#location").hidden = false;
    $("#preview-state").textContent = t("Local preview", "Lokale Vorschau") + " · " + editionName();
  }
  updateNavigation();
}
function updateNavigation() {
  const switchURL = new URL(location.href);
  switchURL.searchParams.set("lang", lang === "de" ? "en" : "de");
  $("#language").href = switchURL.href;
  if (site.preview) setLocation();
}

function home() {
  const arrow = '<span class="landing-arrow" aria-hidden="true">→</span>';
  const homeLinks = ["Silbermann", "Leipzig", "Kinoorgel"].map((q) => a(href("search", { q }), q)).join("");
  const examples = [
    ["s4164", "Person", "Johann Heinrich Silbermann",
      t("Trace teaching relationships", "Ausbildungsbeziehungen nachvollziehen"),
      t("Find the source references for his teachers and pupils.",
        "Quellennachweise zu seinen Lehrern und Schülern prüfen."), "#catalogue-relationships"],
    ["4013925", "Object", t("Leipzig cinema organ", "Leipziger Kinoorgel"),
      t("Compare organ sounds", "Orgelklänge vergleichen"),
      t("Listen to the same key played with two different stops.",
        "Dieselbe Taste mit zwei unterschiedlichen Registern hören."), "#record-media"],
    ["4039020", "Object", t("Hupfeld piano roll 9020", "Hupfeld-Notenrolle 9020"),
      t("Check an attribution", "Eine Zuordnung prüfen"),
      t("Follow the evidence linking the reverse scan to the roll.",
        "Den Nachweisen zur Zuordnung des Rückseitenscans folgen."), "#record-media"],
  ];
  const featured = examples.map(([id, family, title, task, detail, anchor]) =>
    '<li><a href="' + esc(entityHref(id) + anchor) + '"><h3 class="landing-item-title">' +
    esc(task) + '</h3><span class="landing-item-name">' + esc(title) + '</span><span class="landing-item-meta">' +
    esc(familyName(family)) + " · " + bdi(id) + '</span><span class="landing-item-note">' + esc(detail) +
    "</span>" + arrow + "</a></li>",
  ).join("");
  const research = [
    ["./place-visualization-" + lang + ".html#compare-places", t("Compare place associations", "Ortsbezüge vergleichen")],
    ["./visualizations-" + lang + ".html", t("View relationship graphs", "Beziehungsgraphen ansehen")],
    ["./guides/" + lang + "/index.html", t("Open the research guides", "Forschungsleitfäden öffnen")],
  ];
  const tools = research.map(([url, title]) => "<li>" + a(url, title) + "</li>").join("");
  const categories = Object.keys(families).filter((key) => site.families[key]).map((key) =>
    '<li><a href="' + esc(href("search", { family: key })) + '"><span class="landing-family-name">' +
    esc(familyName(key, true)) + '</span><span class="landing-count">' + count(site.families[key]) +
    "</span>" + arrow + "</a></li>",
  ).join("");
  const placeCount = site.counts.snapshot_only_entities;
  const provenance = count(site.counts.base_entities) + t(" from the retained export", " aus dem erhaltenen Export") +
    (placeCount ? " · " + a("./guides/" + lang + "/places-and-sources.html",
      count(placeCount) + t(" from the Leipzig place retrieval", " aus dem Leipziger Ortsabruf")) : "");
  const archive = a(href("edition") + "#downloads", t("Download the data", "Daten herunterladen")) +
    a("./citation-" + lang + ".html", t("Cite the data", "Daten zitieren")) +
    a("./documentation/" + lang + "/index.html", t("Read the documentation", "Dokumentation lesen"));
  main.innerHTML =
    '<div class="landing"><section class="landing-hero" aria-labelledby="landing-title"><div class="landing-intro"><h1 id="landing-title">' +
    esc(homeTitle) +
    '</h1><p class="landing-lede">' +
    t(
      "People, instruments, places and sources in music history, with documented relationships and references.",
      "Personen, Instrumente, Orte und Quellen der Musikgeschichte mit dokumentierten Beziehungen und Nachweisen.",
    ) +
    '</p><form id="home-search" class="search-form" method="get" action="./index.html"><input type="hidden" name="view" value="search"><input type="hidden" name="lang" value="' +
    lang +
    '"><label for="home-query">' +
    t("Search the dataset", "Bestand durchsuchen") +
    '</label><div class="search-field"><input type="search" id="home-query" name="q" autocomplete="off" aria-controls="suggestions" aria-describedby="suggestion-status" placeholder="' +
    t("Name, title or ID", "Name, Titel, Kennung") +
    '"><button>' +
    t("Search", "Suchen") +
    '</button></div><div id="suggestions" class="suggestions" hidden></div><span id="suggestion-status" class="sr-only" role="status"></span></form><div class="landing-queries"><span>' +
    t("Try", "Suchbeispiele") + "</span>" +
    homeLinks +
    '</div><nav class="landing-shortcuts" aria-label="' + t("Quick access", "Direktzugang") + '">' +
    a("#landing-browse", t("Browse by type", "Nach Eintragstyp")) +
    a("#landing-edition", t("Data access", "Datenzugang")) +
    '</nav></div><figure class="landing-art"><picture><source srcset="./assets/ariston-4020101.webp" type="image/webp">' +
    '<img src="./assets/ariston-4020101.jpg" alt="' +
    t("Perforated cardboard disc with concentric tracks and a printed label", "Gelochte Pappplatte mit konzentrischen Spuren und bedrucktem Etikett") +
    '" width="1438" height="1440" fetchpriority="high"></picture><figcaption><strong>' +
    a(entityHref("4020101"), "Loreley Ich weiss nicht") + "</strong><span>" +
    t("Ariston cardboard disc", "Ariston-Pappplatte") + " · " +
    a(href("edition") + "#photo", "DISKOS · CC BY-SA 4.0") +
    '</span></figcaption></figure></section><section class="landing-browse" aria-labelledby="landing-browse">' +
    '<div class="landing-heading"><h2 id="landing-browse">' + t("Browse by record type", "Bestand nach Eintragstyp") +
    '</h2><p><strong>' + count(site.counts.records) + "</strong> " + t("original identifiers", "Originalkennungen") +
    '</p></div><ul class="landing-families">' + categories + '</ul></section>' +
    '<section class="landing-research" aria-labelledby="landing-records"><h2 id="landing-records">' + t("Research examples", "Recherchebeispiele") +
    '</h2><ul class="landing-featured">' + featured +
    '</ul><nav aria-label="' + t("More research tools", "Weitere Recherchewerkzeuge") + '">' +
    '<ul class="landing-tools">' + tools + '</ul></nav></section>' +
    '<section class="landing-edition" aria-labelledby="landing-edition"><div><h2 id="landing-edition">' +
    t("Data access", "Datenzugang") + "</h2><p>" + esc(editionName()) + " · " + esc(editionDate()) + "</p><p>" + provenance +
    '</p></div><nav aria-label="' + t("Data edition resources", "Zugänge zur Datenausgabe") + '">' + archive +
    "</nav></section></div>";
  const field = $("#home-query");
  const suggestions = $("#suggestions");
  let request = 0;
  let timer;
  const hide = () => {
    clearTimeout(timer);
    ++request;
    suggestions.hidden = true;
    suggestions.replaceChildren();
    $("#suggestion-status").textContent = "";
  };
  onQueryChange(field, () => {
    hide();
    const q = field.value;
    if (q.length < 2) return;
    const active = request;
    timer = setTimeout(async () => {
      try {
        const { items } = await search(q, { limit: 6 });
        if (active !== request || document.activeElement !== field) return;
        suggestions.innerHTML = items
          .map(
            (r) =>
              '<a href="' +
              esc(entityHref(r.id)) +
              '"><span>' +
              esc(r.label || r.id) +
              "</span><small>" +
              familyName(r.type) +
              " · " +
              bdi(r.id) +
              "</small></a>",
          )
          .join("");
        suggestions.hidden = items.length === 0;
        $("#suggestion-status").textContent = items.length
          ? t(
              "Suggestions available. Use the arrow keys to choose a record.",
              "Treffer verfügbar. Mit den Pfeiltasten wählen Sie einen Eintrag aus.",
            )
          : "";
      } catch {
        if (active === request) hide();
      }
    }, 120);
  });
  const form = $("#home-search");
  form.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "Escape") {
      hide();
      field.focus();
      return;
    }
    if (suggestions.hidden || !["ArrowDown", "ArrowUp"].includes(e.key)) return;
    e.preventDefault();
    const links = [...suggestions.querySelectorAll("a")];
    const i = links.indexOf(document.activeElement);
    if (e.key === "ArrowUp" && i <= 0) field.focus();
    else links[(i + (e.key === "ArrowDown" ? 1 : -1) + links.length) % links.length]?.focus();
  });
  form.addEventListener("focusout", (e) => {
    if (!form.contains(e.relatedTarget)) hide();
  });
}

function paging(page, total, limit, values) {
  const pages = Math.ceil(total / limit);
  if (pages < 2) return "";
  const linkPage = (index, text) =>
    a(href(view, { ...values, page: index === 1 ? null : index }), text, 'class="button secondary"');
  return (
    '<nav class="pager" aria-label="' +
    t("Result pages", "Ergebnisseiten") +
    '">' +
    (page > 1 ? linkPage(page - 1, t("Previous", "Zurück")) : "") +
    "<span>" +
    t("Page ", "Seite ") +
    count(page) +
    t(" of ", " von ") +
    count(pages) +
    "</span>" +
    (page < pages ? linkPage(page + 1, t("Next", "Weiter")) : "") +
    "</nav>"
  );
}
const pageSize = 30;
const pageNumber = (value) => (/^\d{1,6}$/.test(value || "") ? Math.max(1, Number(value)) : 1);
const recordRow = (row) =>
  '<a class="record-link" href="' +
  esc(entityHref(row.id)) +
  '"><span class="record-title">' +
  esc(row.label || row.id) +
  '</span><span class="meta">' +
  familyName(row.type) +
  " · " +
  bdi(row.id) +
  "</span></a>";
function errorMessage(target) {
  target.innerHTML =
    '<p class="error" role="alert">' +
    t(
      "The data files could not be loaded. Reload this page after checking the connection to the static site.",
      "Die Datendateien konnten nicht geladen werden. Prüfen Sie die Verbindung zur statischen Website und laden Sie die Seite erneut.",
    ) +
    "</p>";
}

async function searchPage() {
  const initialFamily = Object.hasOwn(families, params.get("family")) ? params.get("family") : "";
  const conceptId = params.get("concept") || "";
  const concepts = conceptId ? await vocabulary() : [];
  const term = concepts.find((c) => c.id === conceptId);
  const title = t("Catalogue search", "Katalogsuche");
  main.innerHTML =
    '<header class="page-head"><h1>' +
    title +
    "</h1><p>" +
    t(
      "Search by name, original identifier, external identifier or catalogue term.",
      "Suche nach Namen, Originalkennungen, externen Kennungen und Katalogbegriffen.",
    ) +
    "</p></header>" +
    (conceptId
      ? '<p class="status">' +
        t("Vocabulary term", "Begriff") +
        " · " +
        a(conceptHref(conceptId), term ? label(term) : conceptId) +
        " · " +
        a(href("search"), t("Clear filter", "Filter aufheben")) +
        "</p>"
      : "") +
    '<form class="filters" id="filters"><div><label for="q">' +
    t("Search terms", "Suchbegriffe") +
    '</label><input type="search" id="q" name="q" autocomplete="off" value="' +
    esc(params.get("q") || "") +
    '"></div><div><label for="category">' +
    t("Record type", "Eintragsart") +
    '</label><select id="category" name="family">' +
    options(
      [
        ["", t("All record types", "Alle Eintragsarten")],
        ...Object.keys(families).map((k) => [k, familyName(k, true)]),
      ],
      initialFamily,
    ) +
    "</select></div><button>" +
    t("Search", "Suchen") +
    '</button></form><p class="status" id="count" role="status" aria-live="polite"></p><div id="results"></div>';
  const field = $("#q"),
    category = $("#category"),
    result = $("#results"),
    status = $("#count");
  let timer;
  async function update(page, sync = false) {
    const active = ++latest;
    const q = field.value,
      family = category.value;
    const values = { q, family, concept: conceptId };
    if (sync) {
      history.replaceState(null, "", href(view, { ...values, page: page > 1 ? page : null }));
      updateNavigation();
    }
    status.textContent = t("Searching …", "Suche läuft …");
    result.setAttribute("aria-busy", "true");
    try {
      const offset = (page - 1) * pageSize;
      const { items, total, counts } = await search(q, {
        family,
        concept: conceptId,
        offset,
        limit: pageSize,
      });
      if (active !== latest) return;
      if (page > 1 && offset >= total) return update(Math.max(1, Math.ceil(total / pageSize)), true);
      status.textContent =
        count(total) + " " + (total === 1 ? t("record", "Eintrag") : t("records", "Einträge"));
      const grouped = new Map();
      for (const row of items) {
        if (!grouped.has(row.type)) grouped.set(row.type, []);
        grouped.get(row.type).push(row);
      }
      result.innerHTML =
        [...grouped]
          .map(
            ([key, rows]) =>
              '<section class="result-group"><h2>' +
              familyName(key, true) +
              (counts?.[key] ? ' <span class="number">· ' + count(counts[key]) + "</span>" : "") +
              '</h2><div class="rows">' +
              rows.map(recordRow).join("") +
              "</div></section>",
          )
          .join("") +
        (items.length
          ? ""
          : "<p>" +
            t(
              "No matching records. Try another name or identifier.",
              "Keine passenden Einträge. Versuchen Sie einen anderen Namen oder eine andere Kennung.",
            ) +
            "</p>") +
        paging(page, total, pageSize, values);
    } catch {
      if (active === latest) {
        status.textContent = "";
        errorMessage(result);
      }
    } finally {
      if (active === latest) result.removeAttribute("aria-busy");
    }
  }
  onQueryChange(field, () => {
    clearTimeout(timer);
    ++latest;
    timer = setTimeout(() => update(1, true), 140);
  });
  category.addEventListener("change", () => {
    clearTimeout(timer);
    update(1, true);
  });
  $("#filters").addEventListener("submit", (e) => {
    e.preventDefault();
    clearTimeout(timer);
    update(1, true);
  });
  await update(pageNumber(params.get("page")));
}

function conceptDetails(term, list) {
  const sections = [];
  const block = (title, content) =>
    '<section class="concept-section"><h2>' + esc(title) + "</h2>" + content + "</section>";
  if (term.forms?.length) {
    const formTypes = {
      actor: t("Person", "Person"),
      actor_feminine: t("Feminine form", "Weibliche Form"),
      action: t("Activity", "Tätigkeit"),
    };
    const rows = term.forms.map(
      (form) =>
        '<tr><th scope="row">' +
        esc(formTypes[form.type] || form.type) +
        '</th><td lang="de">' +
        esc(form.labels.de || "–") +
        '</td><td lang="en">' +
        esc(form.labels.en || "–") +
        "</td></tr>",
    );
    sections.push(
      block(
        t("Term forms", "Benennungsformen"),
        '<table><thead><tr><th scope="col">' +
          t("Use", "Verwendung") +
          '</th><th scope="col" lang="de">Deutsch</th><th scope="col" lang="en">English</th></tr></thead><tbody>' +
          rows.join("") +
          "</tbody></table>",
      ),
    );
  }
  if (term.relationship_type) {
    const kind = list.find((c) => c.scheme === "relationship-type" && c.code === term.relationship_type);
    const typeLink = kind ? a(conceptHref(kind.id), label(kind)) : esc(term.relationship_type);
    sections.push(
      block(
        t("Relationship type", "Beziehungsart"),
        "<p>" +
          typeLink +
          " · " +
          t("Direction code in the source", "Richtungscode im Ausgangsbestand") +
          " " +
          esc(term.source_direction) +
          "</p>",
      ),
    );
  }
  if (term.identifiers?.length) {
    const ids = term.identifiers.map((id) => {
      const value =
        id.scheme === "GND"
          ? a("https://d-nb.info/gnd/" + encodeURIComponent(id.value), id.value)
          : esc(id.value);
      return (
        "<li>" +
        esc(id.scheme) +
        " · " +
        value +
        (id.label_form
          ? " · " +
            esc(id.label_form === "feminine" ? t("feminine form", "weibliche Form") : id.label_form)
          : "") +
        "</li>"
      );
    });
    sections.push(
      block(t("Authority identifiers", "Normdatenkennungen"), "<ul>" + ids.join("") + "</ul>"),
    );
  }
  if (term.mappings?.length) {
    const rows = term.mappings.map((m) => {
      const scheme =
        m.scheme === "modavis_person_terminology"
          ? t("MODAVIS terminology for people", "MODAVIS-Personenterminologie")
          : m.scheme;
      const relation = m.relation === "exact" ? t("Exact match", "Exakte Entsprechung") : m.relation;
      return (
        "<li>" +
        esc(scheme) +
        " · " +
        esc(m.concept) +
        " · " +
        esc(relation) +
        " · " +
        esc(m.version) +
        "</li>"
      );
    });
    sections.push(
      block(
        t("Mappings to other vocabularies", "Zuordnungen zu anderen Vokabularen"),
        "<ul>" + rows.join("") + "</ul>",
      ),
    );
  }
  return sections.join("");
}

async function vocabPage() {
  const list = await vocabulary();
  const wanted = params.get("concept");
  if (wanted) {
    const term = list.find((c) => c.id === wanted);
    if (!term) {
      main.innerHTML =
        '<header class="page-head"><h1>' +
        t("Unknown vocabulary term", "Unbekannter Begriff") +
        "</h1><p>" +
        bdi(wanted) +
        "</p></header>" +
        a(href("vocabulary"), names.vocabulary);
      return;
    }
    document.title = label(term) + " · openMusiXplora Portable";
    const pair = (k, v) => (v ? "<dt>" + esc(k) + "</dt><dd>" + esc(v) + "</dd>" : "");
    let graphDownload = "";
    if (site.vocabularyGraphCount && globalThis.crypto?.subtle) {
      const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(term.id)));
      const hash = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
      graphDownload = "<p>" +
        a("./vocabulary-graphs/" + hash + ".jsonld", t("Vocabulary graph (JSON-LD)", "Vokabulargraph (JSON-LD)"),
          'download="' + hash + '.jsonld"') +
        '</p><p class="meta">' + t(
          "The graph describes the concept in SKOS and includes SKOS-XL labels for source wording where available.",
          "Der Graph beschreibt den Begriff in SKOS. Soweit vorhanden, enthält er SKOS-XL-Bezeichnungen für den überlieferten Wortlaut.",
        ) + "</p>";
    }
    main.innerHTML =
      '<p class="status">' +
      a(href("vocabulary", { scheme: term.scheme }), schemeName(term.scheme)) +
      '</p><header class="term-head"><h1>' +
      esc(label(term)) +
      '</h1></header><dl class="term-info">' +
      pair("Deutsch", term.labels?.de) +
      pair("English", term.labels?.en || t("Translation pending", "Übersetzung steht aus")) +
      pair(t("German variants", "Deutsche Varianten"), (term.aliases?.de || []).join(" · ")) +
      pair(t("English variants", "Englische Varianten"), (term.aliases?.en || []).join(" · ")) +
      pair(t("Original code", "Originalcode"), term.code) +
      pair(t("Concept identifier", "Begriffskennung"), term.id) +
      "</dl>" +
      conceptDetails(term, list) +
      graphDownload +
      a(
        href("search", { concept: term.id }),
        t("Show catalogue records using this term", "Katalogeinträge zu diesem Begriff"),
        'class="button"',
      );
    return;
  }
  const groupIds = [...new Set(list.map((c) => c.scheme))].sort((a, b) =>
    schemeName(a).localeCompare(schemeName(b), locale),
  );
  const group = groupIds.includes(params.get("scheme")) ? params.get("scheme") : "";
  main.innerHTML =
    '<header class="page-head"><h1>' +
    names.vocabulary +
    "</h1><p>" +
    t(
      "Browse the catalogue’s controlled terms in German and English. Original codes and historical wording are retained.",
      "Kontrollierte Begriffe des Katalogs mit deutschen und englischen Benennungen. Originalcodes und historische Bezeichnungen bleiben erhalten.",
    ) +
    '</p></header><form class="filters" id="filters"><div><label for="q">' +
    t("Term, variant or original code", "Begriff, Variante oder Originalcode") +
    '</label><input type="search" name="q" id="q" autocomplete="off" value="' +
    esc(params.get("q") || "") +
    '"></div><div><label for="category">' +
    t("Vocabulary scheme", "Begriffssystem") +
    '</label><select id="category" name="scheme">' +
    options(
      [["", t("All schemes", "Alle Begriffssysteme")], ...groupIds.map((k) => [k, schemeName(k)])],
      group,
    ) +
    "</select></div><button>" +
    t("Search", "Suchen") +
    '</button></form><p role="status" class="status" id="count"></p><div id="results"></div>';
  const q = $("#q"),
    select = $("#category"),
    result = $("#results");
  const prepared = list
    .map((c) => [
      c,
      fold(
        [
          c.code,
          c.scheme,
          schemeName(c.scheme),
          ...Object.values(c.labels || {}),
          ...Object.values(c.aliases || {}).flat(),
          ...(c.forms || []).flatMap((form) => Object.values(form.labels || {})),
          ...(c.identifiers || []).map((id) => id.value),
          ...(c.mappings || []).map((mapping) => mapping.concept),
        ].join(" "),
      ),
    ])
    .sort(([a], [b]) => label(a).localeCompare(label(b), locale) || a.id.localeCompare(b.id));
  function update(page, sync) {
    const tokens = fold(q.value).trim().split(/\s+/u).filter(Boolean);
    const matches = prepared.filter(
      ([term, text]) =>
        (!select.value || term.scheme === select.value) && tokens.every((token) => text.includes(token)),
    );
    const values = { q: q.value, scheme: select.value };
    page = Math.min(page, Math.max(1, Math.ceil(matches.length / pageSize)));
    if (sync) {
      history.replaceState(null, "", href("vocabulary", { ...values, page: page > 1 ? page : null }));
      updateNavigation();
    }
    $("#count").textContent =
      count(matches.length) +
      " " +
      (matches.length === 1 ? t("term", "Begriff") : t("terms", "Begriffe"));
    result.innerHTML =
      matches
        .slice((page - 1) * pageSize, page * pageSize)
        .map(([term]) => {
          const other = term.labels?.[lang === "en" ? "de" : "en"];
          return (
            '<article class="term"><h2>' +
            a(conceptHref(term.id), label(term)) +
            '</h2><div class="meta">' +
            esc(schemeName(term.scheme)) +
            (term.code ? " · " + esc(term.code) : "") +
            "</div>" +
            (other && other !== label(term) ? "<div>" + esc(other) + "</div>" : "") +
            "</article>"
          );
        })
        .join("") +
      (matches.length ? "" : "<p>" + t("No matching terms.", "Keine passenden Begriffe.") + "</p>") +
      paging(page, matches.length, pageSize, values);
  }
  onQueryChange(q, () => update(1, true));
  select.addEventListener("change", () => update(1, true));
  $("#filters").addEventListener("submit", (e) => {
    e.preventDefault();
    update(1, true);
  });
  update(pageNumber(params.get("page")), false);
}

function bytes(n) {
  if (!Number.isFinite(n)) return "";
  if (n < 1000) return n + " B";
  const exp = Math.min(3, Math.floor(Math.log10(n) / 3));
  return (
    new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(n / Math.pow(1000, exp)) +
    " " +
    ["B", "kB", "MB", "GB"][exp]
  );
}
function download(entry) {
  const fileURL = new URL(entry.href, location.href);
  if (!["https:", "http:"].includes(fileURL.protocol)) return "";
  const title = entry.title?.[lang] || entry.title?.en || entry.href;
  const description = entry.description?.[lang] || "";
  return (
    '<li class="file-row">' +
    a(fileURL.href, title, entry.navigation === true ? "" : "download") +
    (entry.bytes == null ? "" : ' <span class="meta">· ' + bytes(entry.bytes) + "</span>") +
    (description ? "<p>" + esc(description) + "</p>" : "") +
    (entry.sha256
      ? "<details><summary>SHA-256</summary><code>" + esc(entry.sha256) + "</code></details>"
      : "") +
    "</li>"
  );
}
function structuredAccess() {
  const sample = site.samples?.s4164
    ? a("./" + site.samples.s4164, t("Archival JSON for Johann Heinrich Silbermann (s4164)", "Archiv-JSON zu Johann Heinrich Silbermann (s4164)"))
    : a(entityHref("s4164"), t("Record for Johann Heinrich Silbermann (s4164)", "Eintrag zu Johann Heinrich Silbermann (s4164)"));
  const api = site.apiSnapshot ? a("./representations/index-" + lang + ".html",
    t("Static API files and graph downloads", "Statische API-Dateien und Graphen")) + " · " : "";
  const guide = a("./guides/" + lang + "/offline-data.html", t("Read and verify a record offline", "Einen Datensatz lokal auslesen und prüfen"));
  const readers = ["static_editions_reader.py", "portable_records.py"].map(name => a("./" + name, name, "download"));
  return '<section id="structured-access"><h2>' + t("Structured access", "Strukturierter Datenzugang") + '</h2><p>' +
    api + sample + ' · ' + guide + '</p><p>' + t("Python readers", "Python-Leseprogramme") + ' · ' + readers.join(' · ') +
    '</p><p>' + a("./search.mjs", t("Catalogue search module (JavaScript)", "Modul für die Katalogsuche (JavaScript)")) + '</p></section>';
}
function archiveDeposit() {
  if (site.zenodo?.status !== "verified") {
    return "<p>" + t("A Zenodo deposit is planned for this data edition.", "Eine Veröffentlichung dieser Datenausgabe auf Zenodo ist vorgesehen.") + "</p>";
  }
  const {recordUrl, versionDoi} = site.zenodo;
  return "<p>" + a(recordUrl,t("Data edition on Zenodo", "Datenausgabe auf Zenodo")) + " · " +
    a("https://doi.org/" + versionDoi, versionDoi) + "</p>";
}
function editionPage() {
  const edition = editionName();
  main.innerHTML =
    '<article class="doc"><header class="page-head"><h1>' +
    edition +
    "</h1><p>" +
    editionDate() +
    (site.preview ? " · " + t("Local preview", "Lokale Vorschau") : "") +
    "</p></header>" +
    (site.edition.source_data_cutoff ? "<p>" +
      t("Source data cutoff for musiXplora", "Stichtag des musiXplora-Datenbestands") + " · " +
      editionDate(site.edition.source_data_cutoff) + ". " + (site.edition.expected_frequency === "annual" ?
        t("Further data editions are planned annually.", "Weitere Datenausgaben sind jährlich vorgesehen.") : "") + "</p>" : "") +
    '<section id="sources"><h2>' + t("Sources and coverage", "Quellen und Umfang") + '</h2><p>' +
    a("./edition-description-" + lang + ".html", t("Scope, attribution and terms of reuse", "Bestand, Verantwortlichkeiten und Nutzungsbedingungen")) +
    "</p><p>" + count(site.counts.records) + " " +
    t("original identifiers", "Originalkennungen") + " · " + count(site.counts.concepts) + " " +
    t("controlled terms", "kontrollierte Begriffe") + "</p></section>" +
    '<section id="citation"><h2>' + t("Citations and source references", "Zitieren und Quellennachweise lesen") + '</h2><p>' +
    a("./citation-" + lang + ".html#citation", t("Cite a record or editorial annotation", "Einen Eintrag oder eine redaktionelle Anmerkung zitieren")) +
    ' · <span id="evidence">' + a("./citation-" + lang + ".html#evidence", t("Read a source reference", "Einen Quellennachweis lesen")) + '</span></p></section>' +
    structuredAccess() +
    '<section id="downloads"><h2>' +
    t("Data downloads", "Daten herunterladen") +
    "</h2><p>" +
    t(
      "Individual record pages also offer the complete record as a JSON file. Linked images and recordings may have separate rights and credits.",
      "Auf den Eintragsseiten steht jeder vollständige Datensatz auch als JSON-Datei zur Verfügung. Für verknüpfte Bilder und Tonaufnahmen gelten die jeweiligen Nutzungsbedingungen und Urheberangaben.",
    ) +
    '</p>' + archiveDeposit() + '<ul class="files">' +
    site.downloads.map(download).join("") +
    "</ul></section>" +
    '<section id="photo"><h2>' +
    t("Homepage photograph", "Fotografie auf der Startseite") +
    "</h2><p>" +
    a(entityHref("4020101"), "Loreley Ich weiss nicht") + " · " +
    t("Ariston cardboard disc, MIMUL 4059-1", "Ariston-Pappplatte, MIMUL 4059-1") + "</p><p>" +
    t("Photograph from the DISKOS project at the DIGITAL ORGANOLOGY Research Centre, Museum of Musical Instruments at Leipzig University (2023). The homepage uses a resized copy.",
      "Fotografie aus dem DISKOS-Projekt der Forschungsstelle DIGITAL ORGANOLOGY am Musikinstrumentenmuseum der Universität Leipzig (2023). Die Startseite zeigt eine verkleinerte Fassung.") +
    "</p><p>" + a(entityHref("5070081"), t("Photograph record", "Eintrag zur Fotografie")) + " · " +
    a(
      "https://github.com/digital-organology/hmsm/blob/efaef689d9958f6496e52692671f1afa942094f7/assets/5070081_11.JPG",
      t("Original photograph", "Originalfotografie"),
    ) +
    " · " +
    a("https://creativecommons.org/licenses/by-sa/4.0/", "CC BY-SA 4.0") +
    "</p></section></article>";
}
async function start() {
  const response = await fetch(new URL("./site.json", import.meta.url));
  if (!response.ok) throw Error("Edition description unavailable");
  site = await response.json();
  shell();
  if (view === "home") home();
  else if (view === "search") await searchPage();
  else if (view === "vocabulary") await vocabPage();
  else if (view === "edition") editionPage();
  else {
    main.innerHTML =
      "<h1>" +
      t("Page unavailable", "Seite nicht gefunden") +
      "</h1><p>" +
      a(href("home"), names.home) +
      "</p>";
  }
  const target = document.getElementById(location.hash.slice(1));
  if (target) target.scrollIntoView();
}
start().catch(() => errorMessage(main));
