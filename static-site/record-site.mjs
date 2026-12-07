import {recordFileURL, recordMember, recordShard, zenodoMemberURL} from "./native-record-links.js";
import {historicNavigatorLinks, navigatorBinding, navigatorEvidenceLabel, readNavigatorLinks} from "./navigator-links.mjs";
import {renderChronology} from "./record-chronology.mjs";
import {relationshipPanel, summarizeRelations} from "./record-visualization.mjs";

const $ = id => document.getElementById(id);
const element = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
function link(label, href, cls) {
  const node = element("a", label, cls);
  node.href = href;
  return node;
}
function catalogue(lang, view, options = {}) {
  const query = new URLSearchParams({lang, ...options});
  if (view) query.set("view", view);
  return "./index.html?" + query;
}
function stylesheet(name) {
  const asset = element("link");
  asset.rel = "stylesheet";
  asset.href = new URL(name, import.meta.url);
  document.head.append(asset);
}
function external(label, href) {
  try {
    const url = new URL(href);
    if (["https:", "http:"].includes(url.protocol) && !url.username && !url.password) {
      const node = link(label || url.href, url.href);
      node.rel = "external noreferrer";
      return node;
    }
  } catch { /* Some historic identifiers lack a resolvable URL. */ }
  return element("span", label || href || "");
}
const siteInfo = fetch(new URL("site.json", import.meta.url), {mode:"same-origin"}).then(response => {
  if (!response.ok) throw Error("site.json");
  return response.json();
});
const dateText = (issued, lang) => new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "de-DE", {
  day:"numeric", month:"long", year:"numeric", timeZone:"UTC"
}).format(new Date(issued + "T12:00:00Z"));
function originalPage(edition, kind, key) {
  return "https://musixplora.modavis.org/version/" + edition.number + "/" + kind + "/" + encodeURIComponent(key);
}

export async function shell(lang, params) {
  const site = await siteInfo;
  const t = (en,de) => lang === "en" ? en : de;
  const k = params.has("evidence") ? "evidence" : "id";
  const key = params.get(k);
  const header = document.querySelector("body > header");
  const main = document.querySelector("main");
  main.id = "main";
  main.tabIndex = -1;
  main.className = "frame record-main";
  const skip = link(t("Skip to content", "Zum Inhalt"), "#main", "skip");
  header.before(skip);
  header.className = "masthead";
  const bar = element("div", undefined, "frame mast-inner");
  const brand = link("openMusiXplora Portable", catalogue(lang), "brand");
  const mark = element("span", undefined, "mark");
  mark.setAttribute("aria-hidden","true");
  for (let i = 0; i < 4; i++) mark.append(element("i"));
  brand.prepend(mark);
  const nav = element("nav");
  nav.id = "navigation";
  nav.setAttribute("aria-label", t("Main navigation", "Hauptnavigation"));
  for (const [view, label] of [["",t("Catalogue","Katalog")],["search",t("Search","Suche")],
      ["vocabulary",t("Vocabulary","Vokabular")],["edition",t("Data edition","Datenausgabe")]]) {
    nav.append(link(label,catalogue(lang,view)));
  }
  nav.append(link(t("Guides", "Anleitungen"), "./guides/" + lang + "/index.html"));
  const other = lang === "de" ? "en" : "de";
  const url = new URL(location.href);
  url.searchParams.set("lang",other);
  const language = link(other === "en" ? "English" : "Deutsch",url.href,"language");
  language.lang = language.hreflang = other;
  bar.append(brand,nav,language);
  header.replaceChildren(bar);
  if (site.preview) {
    const strip = element("div", undefined, "location");
    const frame = element("div", undefined, "frame location-inner");
    const state = element("span",t("Local preview · Data edition ","Lokale Vorschau · Datenausgabe ") + site.edition.number);
    const simulated = key ? originalPage(site.edition,k,key) : "https://musixplora.modavis.org/version/" + site.edition.number + "/" + lang + "/downloads";
    const address = element("span", t("Simulated URL · ","Simulierte URL · ") + simulated);
    state.id = "preview-state";
    address.id = "preview-address";
    frame.append(state,address);
    strip.append(frame);
    header.before(strip);
  }
  const lookup = element("details", undefined, "record-lookup");
  lookup.id = "id-lookup";
  lookup.open = !key;
  lookup.append(element("summary",t("Look up an identifier","Kennung nachschlagen")), $("intro"), $("lookup"), $("example"));
  main.append(lookup);
  $("heading").textContent = t("Identifier lookup","Abfrage nach Kennung");
  $("heading").hidden = Boolean(key);
  $("status").className = "read-status";
  const footer = document.querySelector("body > footer");
  footer.className = "foot";
  footer.firstElementChild.className = "frame record-footer";
  $("off-title").textContent = t("Offline access","Daten lokal verwenden");
  $("off-text").replaceChildren(link(t("Read and verify a record offline","Einen Datensatz lokal auslesen und prüfen"),
    "./guides/" + lang + "/offline-data.html"));
  $("offline").querySelector(".actions").replaceChildren(link(t("Edition downloads","Downloads zur Datenausgabe"),catalogue(lang,"edition") + "#downloads"));
  $("command").hidden = true;
  if (!key) $("key").focus();
}

function citation(section, title, edition, kind, key, lang, t, canonical, versionDoi) {
  const box = element("details", undefined, "citation-box");
  box.id = "citation";
  box.append(element("summary",kind === "id" ? t("Cite this record","Diesen Eintrag zitieren") : t("Cite this source reference","Diesen Quellennachweis zitieren")));
  const text = title + ". " + (kind === "id" ? "musiXplora " : t("Source reference ","Quellennachweis ")) + key + ". openMusiXplora, " +
    t("data edition ","Datenausgabe ") + edition.number + " (" + dateText(edition.issued,lang) + "). ";
  const body = element("p",text);
  body.append(external(canonical,canonical));
  if (versionDoi) body.append(" · ", t("Data edition DOI", "DOI der Datenausgabe") + " ", external(versionDoi, "https://doi.org/" + versionDoi));
  const tools = element("div",undefined,"actions citation-actions");
  const copy = element("button",t("Copy citation","Zitierangabe kopieren"),"secondary");
  copy.type = "button";
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(body.textContent);
      copy.textContent = t("Copied","Kopiert");
    } catch {
      const range = document.createRange();
      range.selectNodeContents(body);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      copy.textContent = t("Citation selected · copy with Ctrl/Cmd+C","Zitierangabe markiert · mit Strg/Cmd+C kopieren");
    }
  });
  const fields = [["TY","DATA"],["TI",title],["PB","openMusiXplora"],["ET",edition.number],["PY",edition.issued.slice(0,4)],
    ["DA",edition.issued.replaceAll("-","/") + "/"],[kind === "id" ? "NV" : "N1",key],["UR",canonical]];
  if (versionDoi) fields.push(["DO",versionDoi]);
  const ris = fields.map(([tag,value]) => tag + "  - " + String(value).replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]+/gu," ")).concat("ER  -","").join("\r\n");
  const download = link(t("Download RIS","RIS-Datei herunterladen"),"data:application/x-research-info-systems;charset=utf-8," + encodeURIComponent(ris));
  download.download = "openMusiXplora-" + key.replace(/[^A-Za-z0-9_-]+/gu,"-").slice(0,60) + "-v" + edition.number + ".ris";
  tools.append(copy,download,link(t("About citations","Hinweise zum Zitieren"),"./citation-" + lang + ".html#citation"));
  box.append(body,tools);
  section.querySelector(".actions").after(box);
}

const dateTypes = {
  birth:["Born","Geboren"], death:["Died","Gestorben"], first_mention:["First documented","Ersterwähnung"],
  last_mention:["Last documented","Letzterwähnung"], baptism:["Baptised","Getauft"], burial:["Buried","Bestattet"],
  marriage:["Marriage","Eheschließung"], foundation:["Founded","Gründung"], dissolution:["Dissolved","Auflösung"],
};
function controlled(term, lang) {
  const id = term.id || term.concept_id;
  const label = term.labels?.[lang] || term.label || term.source_label || term.labels?.de || term.source_code || term.code || id;
  return id?.startsWith("/vocab/") ? link(label,catalogue(lang,"vocabulary",{concept:id})) : element("span",label);
}
function recordSummary(obj, lang, t, placeValue) {
  const summary = element("dl",undefined,"record-summary");
  const add = (label, children) => {
    const values = children.filter(value => value !== null && value !== undefined && value !== "");
    if (!values.length) return;
    const dd = element("dd");
    values.forEach((value,i) => { if (i) dd.append(" · "); dd.append(value); });
    summary.append(element("dt",label),dd);
  };
  for (const row of obj.profile.dates || []) {
    const label = dateTypes[row.type] ? t(...dateTypes[row.type]) : row.source_role || t("Date","Datierung");
    add(label,[row.source_value || row.value]);
  }
  const places = new Map();
  for (const row of obj.profile.places || []) {
    const role = row.controlled_term?.labels?.[lang] || row.source_role || row.role || t("Place","Ort");
    if (!places.has(role)) places.set(role,new Map());
    if (row.label) places.get(role).set(JSON.stringify([row.label, row.place?.id]), row);
  }
  for (const [role,rows] of places) add(role,[...rows.values()].map(row => placeValue(row,row.label)));
  const classes = new Map();
  for (const item of obj.profile.classifications || []) {
    const term = item.controlled_term;
    if (term) classes.set(term.id,controlled(term,lang));
  }
  add(t("Classification","Klassifikation"),[...classes.values()]);
  const facts = obj.profile.facts || [];
  const titles = [...new Set(facts.filter(f => f.type === "title" && f.value !== obj.profile.label).map(f=>f.value))];
  add(t("Catalogue titles","Titelangaben im Katalog"),titles);
  const place = obj.place_snapshot?.place;
  add(t("Type of place","Ortstyp"),place?.place_types || []);
  for (const row of place?.coordinates || []) add(t("Coordinates","Koordinaten"),[[row.latitude,row.longitude].join(", ")]);
  return summary;
}

function relatedSections(context, section, historicDoi, navigatorTargets) {
  const {obj, lang, list, local, t, word, renderFields} = context;
  const entity = value => value.id ? link(value.label || value.labels?.join(" / ") || value.id,local("id",value.id)) : element("span",value.label || "");
  const line = (...nodes) => {
    const node = element("span");
    nodes.filter(Boolean).forEach((item,i) => { if (i) node.append(" · "); node.append(item); });
    return node;
  };
  const snapshot = obj.place_snapshot;
  const place = snapshot?.place;
  if (place) {
    const source = element("details", undefined, "place-source");
    source.id = "place-source";
    source.open = location.hash === "#place-source";
    source.append(element("summary", t("Archived Leipzig place response", "Archivierte Leipziger Ortsabfrage")));
    source.append(element("p", t(
      "These details describe the separate response retrieved from the Leipzig catalogue.",
      "Diese Angaben stammen aus der separat abgerufenen Antwort des Leipziger Katalogs.",
    )));
    source.append(renderFields(place, ["id", "label", "names", "coordinates", "hierarchies",
      "role_groups", "links", "identifiers", "link_placeholders"]));
    list(source, t("Names in the Leipzig retrieval", "Namen im Leipziger Abruf"), place.names, row => renderFields(row));
    list(source, t("Coordinates as recorded", "Koordinaten in der Quelle"), place.coordinates, row => renderFields(row));
    list(source, t("References without a URL", "Quellenverweise ohne URL"), place.link_placeholders, row => renderFields(row));
    section.append(source);
    if (source.open) requestAnimationFrame(() => source.scrollIntoView());
  }
  for (const hierarchy of place?.hierarchies || []) {
    for (const [kind,path] of Object.entries(hierarchy)) {
      if (!Array.isArray(path) || !path.length) continue;
      list(section, kind === "before" ? t("Geographic hierarchy", "Geografische Hierarchie") : t("Subordinate places", "Untergeordnete Orte"), path, node =>
        line(entity(node), node.labels?.slice(1).join(" / "), word(node.catalogue_status)));
    }
  }
  if (place?.role_groups?.length) {
    const groups = element("div",undefined,"record-subsection");
    groups.id = "place-roles";
    groups.append(element("h2",t("Entries associated with this place","Einträge mit Bezug zu diesem Ort")));
    for (const role of place.role_groups) {
      if (!role.members?.length) continue;
      const label = role.labels?.[lang] || role.source_label || role.source_code;
      list(groups, label, role.members, member => {
        const item = element("div");
        const caption = element("p");
        caption.append(line(entity(member), element("code", member.id, "original-identifier")));
        item.append(caption, renderFields(member, ["id", "label"]));
        return item;
      });
      const last = groups.lastElementChild;
      if (last?.tagName === "DETAILS" && (role.concept_id || role.source_code)) {
        const p = element("p");
        p.append(line(controlled(role,lang), role.source_code));
        last.querySelector("summary").after(p);
      }
      if (last?.tagName === "DETAILS" && role.source_code) {
        last.id = "place-role-" + role.source_code;
        if (location.hash === "#" + encodeURIComponent(last.id)) {
          last.open = true;
          requestAnimationFrame(() => last.scrollIntoView());
        }
      }
    }
    section.append(groups);
  }
  list(section,t("Places in the Leipzig retrieval","Ortsbezüge im Leipziger Abruf"),snapshot?.attestations,
    row => {
      const item = element("div");
      const placeLink = link(row.place_label || row.place_id, local("id", row.place_id) + "#place-source");
      item.append(line(controlled(row.role,lang), placeLink), renderFields(row.member || {}));
      return item;
    });
  list(section,t("Other geographic hierarchies in the Leipzig retrieval","Weitere Ortsbezüge in Leipziger Hierarchien"),
    snapshot?.hierarchy_appearances, row => {
      const item = element("div");
      item.append(link(row.place_label || row.place_id, local("id", row.place_id) + "#place-source"),
        renderFields(row, ["place_label"]));
      return item;
    });
  list(section,t("Place links in the Leipzig retrieval","Ortsverweise im Leipziger Abruf"),place?.links,
    row=>line(external(row.label,row.uri),row.category));
  list(section,t("Place identifiers in the Leipzig retrieval","Ortskennungen im Leipziger Abruf"),place?.identifiers,
    row => {
      const item = element("div");
      item.append(line(row.scheme, external(row.value, row.uri)), renderFields(row, ["scheme", "value", "uri"]));
      return item;
    });
  const references = obj.external_concordance?.items || [];
  const publications = references.filter(row => row.scheme !== "modavis-actor" || !navigatorTargets.has(row.value)).map(row => {
    if (row.scheme !== "zenodo-json") return line(row.scheme === "modavis-actor" ? "MODAVIS" : row.scheme, external(row.value || row.uri, row.uri), row.source);
    const match = /^https:\/\/zenodo\.org\/api\/records\/([1-9][0-9]*)\/files\/[^/?#]+\/content$/u.exec(row.uri);
    let publication;
    if (match) {
      const sameDoi = historicDoi === "10.5281/zenodo." + match[1];
      publication = link(t("Publication", "Veröffentlichung"), sameDoi ? "https://doi.org/" + historicDoi : "https://zenodo.org/records/" + match[1]);
      if (sameDoi) historicDoi = null;
    }
    return line(t("Earlier musiXplora publication on Zenodo", "Frühere musiXplora-Veröffentlichung auf Zenodo"), publication,
      external(t("Download JSON", "JSON herunterladen"), row.uri),
      t("Source: musiXplora Zenodo dictionary", "Quelle: musiXplora-Verzeichnis auf Zenodo"));
  });
  if (historicDoi) publications.push(link(t("Earlier publication on Zenodo", "Frühere Veröffentlichung auf Zenodo"), "https://doi.org/" + historicDoi));
  list(section,t("Related catalogue records and historical deposits", "Verknüpfte Katalogeinträge und historische Veröffentlichungen"),publications,node => node);
  const media = (obj.profile.facts || []).filter(f=>f.type === "media_reference");
  list(section,t("Media references","Medienverweise"),media,row=>line(external(row.label || row.uri || row.value,row.uri),row.credit));
  const notes = (obj.profile.facts || []).filter(f=>["citation","source_reference_note","note","license_statement","attribution_statement"].includes(f.type));
  list(section,t("Source texts and notes","Quellentexte und Anmerkungen"),notes,row=>line(row.source_role,row.value));
}

async function archiveAccess(site, id, section, t) {
  const raw = $("json-open");
  const download = $("json-download");
  let direct;
  if (site.native?.mode === "loose") direct = recordFileURL(id,new URL(site.native.base,location.href));
  else if (site.samples && Object.hasOwn(site.samples,id)) direct = new URL(site.samples[id],location.href).href;
  if (direct) raw.href = download.href = direct;
  if (!site.native?.manifest) return;
  const manifestURL = new URL(site.native.manifest,location.href);
  const response = await fetch(manifestURL,{mode:"same-origin"});
  if (!response.ok) return;
  const bytes = await response.arrayBuffer();
  if (site.native.manifestSha256) {
    const actual = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
    if (actual !== site.native.manifestSha256) return;
  }
  const manifest = JSON.parse(new TextDecoder().decode(bytes));
  if (manifest.edition?.id !== site.edition.id || manifest.edition?.number !== site.edition.number || manifest.source_index_sha256 !== site.indexSha256) return;
  const shard = recordShard(id,manifest);
  if (!shard) return;
  if (site.zenodo?.archiveLayout === "native-zip-members" && site.native.manifestSha256) {
    const address = zenodoMemberURL(id,manifest,site.zenodo.recordId,site.native.archiveNames);
    if (address) {
      const hosted = external(t("From Zenodo", "Über Zenodo"), address);
      hosted.setAttribute("aria-label", t("Download archival record from Zenodo (JSON)", "Archivdatensatz von Zenodo herunterladen (JSON)"));
      download.after(" · ", hosted);
    }
  }
  const panel = element("details",undefined,"archive-source");
  panel.id = "archive-member";
  panel.append(element("summary",t("JSON file in the edition archive","JSON-Datei im Archiv der Datenausgabe")));
  const dl = element("dl");
  const entry = (name, value) => {
    const dd = element("dd");
    dd.append(value);
    dl.append(element("dt",name),dd);
  };
  entry(t("Download ZIP","ZIP-Datei herunterladen"),link(shard.name,new URL(shard.name,manifestURL)));
  entry(t("File in ZIP","Datei im ZIP-Archiv"),element("code",recordMember(id)));
  entry(t("ZIP checksum","SHA-256 der ZIP-Datei"),element("code",shard.sha256));
  panel.append(dl);
  section.append(panel);
}

async function dataFormats(actions, site, key, lang, t) {
  const menu = element("details", undefined, "record-formats");
  const formats = element("ul");
  const add = (...children) => {
    const item = element("li");
    item.append(...children);
    formats.append(item);
  };
  const archive = $("json-open");
  const download = $("json-download");
  archive.textContent = t("Archival record (JSON)", "Archivdatensatz (JSON)");
  download.textContent = t("Download", "Herunterladen");
  download.setAttribute("aria-label", t("Download archival record (JSON)", "Archivdatensatz herunterladen (JSON)"));
  add(archive, " · ", download);
  if (site.apiSnapshot?.complete || site.apiSnapshot?.ids?.includes(key)) {
    const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(key)));
    const hex = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
    const source = "representations/entities/" + hex.slice(0, 2) + "/" + hex + "/";
    add(link(t("API record summary (JSON)", "Eintragsprofil der API (JSON)"), source + "record.json"));
    add(link(t("Record description in JSON-LD (Schema.org)", "Eintragsbeschreibung in JSON-LD (Schema.org)"),
      source + "native.jsonld"));
  }
  const files = Object.hasOwn(site.graphFiles || {}, key) ? site.graphFiles[key] : {};
  const fallback = Object.hasOwn(site.graphSamples || {}, key) ? site.graphSamples[key] : null;
  for (const [label, file] of [
    [t("Exchange graph using MODAVIS-ON and OMARO (JSON-LD)",
       "Austauschgraph mit MODAVIS-ON und OMARO (JSON-LD)"), files.modon || fallback],
    [t("CIDOC CRM graph (Turtle)", "CIDOC-CRM-Graph (Turtle)"), files["cidoc-crm"]],
  ]) {
    const path = typeof file === "string" ? file : file?.href || file?.path;
    if (path) add(link(label, path));
  }
  add(link(t("Generate this record’s RDF files offline", "RDF-Dateien für diesen Eintrag lokal erzeugen"),
    "./guides/" + lang + "/linked-data.html"));
  menu.append(element("summary", t("Data formats", "Datenformate")), formats);
  actions.replaceWith(menu);
}

export async function enhance(context) {
  const {obj,kind,key,lang,index,t,local,loadRecord,placeValue} = context;
  const site = await siteInfo;
  const section = $("result");
  const title = $("label").textContent;
  document.title = title + " · openMusiXplora Portable";
  const heading = element("h1",title);
  heading.id = "label";
  $("label").replaceWith(heading);
  $("id-lookup").before($("status"));
  const crumb = element("p",undefined,"record-crumb");
  crumb.append(link(t("Catalogue","Katalog"),catalogue(lang))," / ",link(t("Search","Suche"),catalogue(lang,"search")));
  section.prepend(crumb);
  const actions = section.querySelector(".actions");
  actions.classList.add("record-actions");
  actions.lastElementChild.remove();
  const canonical = originalPage(index.edition,kind,key);
  citation(section,title,site.edition,kind,key,lang,t,canonical,site.zenodo?.versionDoi);
  const evidenceInfo = link(t("About source references","Hinweise zu den Quellennachweisen"),"./citation-" + lang + ".html#evidence");
  if (kind === "evidence") {
    if (obj.citation) section.append(element("p",obj.citation));
    section.append(evidenceInfo);
    return;
  }
  if (site.relationshipGraph && obj.relationships?.some(row => !["shared_media", "source_redirect"].includes(row.type))) {
    const graph = link(t("Explore relationships", "Beziehungen erkunden"),
      "graph-" + lang + ".html?" + new URLSearchParams({focus:key}));
    const entry = element("p", undefined, "record-graph-link");
    entry.append(graph);
    heading.after(entry);
  }
  await dataFormats(actions, site, key, lang, t);
  if (Object.hasOwn(site.mediaPanels || {}, key)) {
    $("citation").insertAdjacentHTML("afterend", site.mediaPanels[key][lang]);
  }
  const panels = site.annotationPanels && Object.hasOwn(site.annotationPanels, key) ? site.annotationPanels[key][lang] : [];
  for (const markup of panels || []) {
    // Built by the same escaping renderer as the web catalogue, then bound to the edition.
    $("citation").insertAdjacentHTML("afterend", markup);
  }
  const summary = recordSummary(obj,lang,t,placeValue);
  if (summary.childElementCount) $("citation").after(summary);
  const relations = $("catalogue-relationships");
  const chronology = renderChronology(obj.profile.dates || [], lang);
  if (chronology) (summary.isConnected ? summary : $("citation")).after(chronology);
  if (relations) {
    relations.before(relationshipPanel(lang, () => summarizeRelations(obj.relationships, key),
      id => local("id", id), "#catalogue-relationships"));
  }
  const historic = historicNavigatorLinks(obj.profile, obj.external_concordance?.items || []);
  let assigned = [];
  try {
    assigned = await readNavigatorLinks(site, key, obj.profile.type);
  } catch {
    section.append(element("p", t("The Navigator links for this record could not be verified.",
      "Die Navigator-Verweise zu diesem Eintrag konnten nicht geprüft werden.")));
  }
  const targets = new Set(assigned.flatMap(item => item.person_profile ? [item.target_id, item.person_profile.target_id] : [item.target_id]));
  for (const item of historic) {
    if (!targets.has(item.target_id)) {
      assigned.push(item);
      targets.add(item.target_id);
    }
  }
  if (assigned.length) {
    const panel = element("section", undefined, "record-navigator");
    panel.append(element("h2", "MODAVIS Navigator"));
    const links = element("ul", undefined, "rows");
    const labels = {
      identity: t("Open in MODAVIS Navigator", "Im MODAVIS Navigator öffnen"),
      "geographic-context": t("Geographic context in Navigator", "Räumlicher Zusammenhang im Navigator"),
      "enclosing-area": t("Organs in the surrounding administrative area", "Orgelbestand im übergeordneten Verwaltungsgebiet")
    };
    for (const item of assigned) {
      const row = element("li");
      const actor = item.person_profile;
      if (actor || item.method === "pod-source-person-ledger") {
        row.append(external(t("MODAVIS identifier", "MODAVIS-Kennung") + " · " + item.target_id, item.w3id));
        if (actor) {
          const line = element("p");
          line.append(external(t("Person and organ records", "Person und Orgelnachweise") + " · " + actor.target_label, actor.navigator_url));
          if (actor.target_id !== item.target_id) {
            line.append(" · ", external(t("Profile identifier", "Kennung des Profils") + " · " + actor.target_id, actor.w3id));
          }
          row.append(line);
        }
      } else {
        row.append(external(labels[item.relation] + " · " + item.target_label, item.navigator_url));
        if (item.w3id) row.append(" · ", external("W3ID " + item.target_id, item.w3id));
      }
      if (item.additional_area_views) {
        const more = t("Further organ records for this city", "Weitere Orgelnachweise für diese Stadt");
        item.additional_area_views.forEach((area, index, list) => {
          const line = element("p");
          const suffix = list.length > 1 ? ` (${index + 1}/${list.length})` : "";
          line.append(external(more + suffix, area.navigator_url));
          row.append(line);
        });
      }
      if (item.qualification) {
        const q = item.qualification;
        const note = element("p", t(q.note.en,q.note.de) + " ", "navigator-qualification");
        note.append(external("GND", q.authority), " · ",
          external(t("POD attribution assessment","Werkzuschreibungen im POD"), q.assessment));
        row.append(note);
      }
      if (item.authority_qualifications) {
        const details = element("details");
        details.append(element("summary", t("Notes on external identifiers", "Hinweise zu externen Identifikatoren")));
        const notes = element("ul");
        for (const note of item.authority_qualifications) {
          const line = element("li", t(note.note.en, note.note.de) + " ");
          const urls = [...new Set([note.authority, ...note.references])];
          urls.forEach((url, index) => {
            if (index) line.append(" · ");
            line.append(external(navigatorEvidenceLabel(url), url));
          });
          notes.append(line);
        }
        details.append(notes);
        row.append(details);
      }
      links.append(row);
    }
    panel.append(links);
    if (assigned.some(item => item.method)) {
      const binding = navigatorBinding(site);
      const note = element("p");
      const data = {source_id: key, edition: site.edition.id, navigator_links: {
        version: binding.version, items: assigned.filter(item => item.method)
      }};
      const recordDownload = element("a", t("Download links for this record (JSON)", "Verweise zu diesem Eintrag herunterladen (JSON)"));
      recordDownload.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2) + "\n"], {type: "application/json"}));
      recordDownload.download = "navigator-" + encodeURIComponent(key) + ".json";
      note.append(recordDownload, " · ", link(t("All assignments and evidence (JSON)", "Alle Zuordnungen und Nachweise (JSON)"),
        new URL(binding.directory + binding.file, import.meta.url)));
      panel.append(note);
    }
    (summary.isConnected ? summary : $("citation")).after(panel);
  }
  relatedSections(context, section, Object.hasOwn(site.historicPublications || {}, key) ? site.historicPublications[key] : null, targets);
  if (relations && site.relationshipGraph && obj.profile.record_status !== "snapshot_reference") {
    const explore = element("p");
    explore.append(link(t("Explore in the relationship graph", "Beziehungen im Graphen erkunden"),
      "./graph-" + lang + ".html?" + new URLSearchParams({focus:key})));
    relations.before(explore);
  }
  if (obj.profile.type === "Object" && obj.relationships.some(row =>
    row.subject?.type === "Event" || row.object?.type === "Event")) {
    const {eventKeys, historyPanel, readPortable} = await import("./object-history.mjs");
    const events = eventKeys(obj.relationships, key);
    if (events.size) {
      stylesheet("object-history.css");
      stylesheet("evidence-map.css");
      section.append(historyPanel({
        lang, read: cursor => readPortable(events, cursor, loadRecord),
        recordHref: id => local("id", id), evidenceHref: id => local("evidence", id),
      }));
    }
  }
  if (site.soundSampling && Object.hasOwn(site.soundSampling, key)) {
    stylesheet("sound-sampling.css");
    const {loadVerifiedSoundSampling, mountSoundSampling} = await import("./sound-sampling.mjs");
    const mount = element("div");
    section.append(mount);
    mountSoundSampling(mount, {lang, load: () => loadVerifiedSoundSampling(site.soundSampling[key]),
      recordURL: id => local("id", id), evidenceURL: id => local("evidence", id),
      instrument: key, edition: site.edition.id});
  }
  const evidence = $("catalogue-evidence");
  if (evidence) {
    const note = element("p", obj.profile.record_status === "snapshot_reference"
      ? t("These links identify the separately archived Leipzig place responses.",
          "Diese Verweise bezeichnen die separat archivierten Leipziger Ortsabfragen.")
      : t("Source references identify rows in the retained Leipzig export. The references beside a statement link directly to its supporting rows.",
          "Die Quellennachweise bezeichnen Zeilen im erhaltenen Leipziger Export. Die Nachweise zu einer Angabe führen direkt zu den zugehörigen Zeilen."));
    evidence.querySelector("summary").after(note);
  }
  const p = element("p",undefined,"record-evidence-help");
  p.append(evidenceInfo);
  section.append(p);
  try {
    await archiveAccess(site,key,section,t);
  } catch { /* The verified JSON in memory remains available if an optional mirror fails. */ }
  const anchor = location.hash;
  if (anchor === "#record-media" || anchor === "#catalogue-relationships") {
    requestAnimationFrame(() => {
      if (location.hash === anchor) $(anchor.slice(1))?.scrollIntoView();
    });
  }
}
