import {createNodeBoard} from "./node-board.mjs";
import {crossLinks, genericLabel, graphAccess, label, termID} from "./graph-board-data.mjs";

const $ = id => document.getElementById(id);
const root = $("graph-board");
const de = document.documentElement.lang === "de";
const language = de ? "de" : "en";
const t = (en,german) => de ? german : en;
const format = new Intl.NumberFormat(language);
const sort = new Intl.Collator(language,{numeric:true});
const mobile = matchMedia("(max-width: 770px)");
const types = Object.fromEntries(Object.entries({
  Person:["Person","Person"], Resource:["Resource","Ressource"], Organization:["Institution","Institution"],
  Place:["Place","Ort"], Event:["Event","Ereignis"], Object:["Object","Objekt"],
  Sound:["Sound recording","Klangaufnahme"], Entity:["Record","Eintrag"],
}).map(([key,words]) => [key,t(...words)]));
const typeGroups = Object.fromEntries(Object.entries({
  Person:["People","Personen"], Resource:["Resources","Ressourcen"], Organization:["Institutions","Institutionen"],
  Place:["Places","Orte"], Event:["Events","Ereignisse"], Object:["Objects","Objekte"],
  Sound:["Sound recordings","Klangaufnahmen"], Entity:["Records","Einträge"],
}).map(([key,words]) => [key,t(...words)]));
const directions = {
  birth:["Birth","Geburt"], death:["Death","Tod"], first_mention:["First documented mention","Erster Nachweis"],
  last_mention:["Last documented mention","Letzter Nachweis"], active_from:["Active from","Tätig ab"],
  active_until:["Active until","Tätig bis"], foundation:["Foundation","Gründung"],
};

function el(tag,text,cls) {
  const part = document.createElement(tag);
  if (text) part.textContent = text;
  if (cls) part.className = cls;
  return part;
}

function external(text,href) {
  const anchor = el("a",text);
  anchor.href = href;
  anchor.rel = "noopener noreferrer";
  anchor.target = "_blank";
  return anchor;
}

function normalize(text) {
  return text.toLocaleLowerCase(language).normalize("NFD").replace(/\p{M}/gu,"").replaceAll("ß","ss");
}

function roleLabel(row) {
  return row.roleLabel || row.sourceRole || genericLabel(row.type,language);
}

function termSummary(term,row) {
  const definition = term?.definitions?.[language] || term?.description?.[language] || term?.definition?.[language];
  if (typeof definition === "string" && definition) return definition;
  if (row.category && row.category !== roleLabel(row)) return t(
    `Role in the relationship category “${row.category}”, from the perspective of the starting record.`,
    `Rolle in der Beziehungskategorie „${row.category}“, aus Sicht des Ausgangseintrags.`);
  if (row.type === "contribution") return t("Controlled term for a recorded contribution.","Kontrollierter Begriff für eine dokumentierte Mitwirkung.");
  return t("Controlled term for this recorded relationship.","Kontrollierter Begriff für diese dokumentierte Beziehung.");
}

function profileFields(profile,access) {
  const details = el("dl");
  const add = (title, items) => {
    if (!items.length) return;
    const value = el("dd");
    for (const [i,item] of items.entries()) {
      if (i) value.append(" · ");
      value.append(item);
    }
    details.append(el("dt",title),value);
  };
  if (profile.type === "Person") {
    const occupations = (profile.classifications || []).filter(row =>
      ["music_occupation","historical_occupation_or_title","occupation","non_music_occupation"].includes(row.type));
    add(t("Occupation or historical role","Beruf oder historische Bezeichnung"), [...new Set(occupations.map(row =>
      label(row.controlled_term,language) || row.value || row.label).filter(Boolean))].slice(0,4));
  }
  for (const row of (profile.dates || []).filter(row => Object.hasOwn(directions,row.type)).slice(0,5)) {
    const value = row.source_value || row.value;
    if (typeof value === "string" && value) add(t(...directions[row.type]),[value]);
  }
  const places = (profile.places || []).filter(row => row.label).slice(0,4).map(row => {
    const text = row.label + ((label(row.controlled_term,language) || row.role)
      ? " · " + (label(row.controlled_term,language) || row.role) : "");
    return row.place?.id ? external(text,access.record(row.place.id)) : text;
  });
  add(t("Documented places","Belegte Orte"),places);
  const known = (profile.identifiers || []).filter(row =>
    ["GND","VIAF","Wikidata"].includes(row.scheme) && /^https?:\/\//u.test(row.uri || "")).slice(0,3);
  add(t("Authority identifiers","Normdaten"),known.map(row => external(row.scheme + " " + row.value,row.uri)));
  return details;
}

function init() {
  const params = new URLSearchParams(location.search);
  const access = graphAccess(root,language);
  const dialog = $("dialog");
  let board, data, visible, selected, activeRole, loading, serial = 0;
  let allWires = false, showCross = false, connections = [];

  function pane(key) {
    $("body").dataset.mobilePane = key;
    for (const button of $("mobile-views").querySelectorAll("button")) {
      button.setAttribute("aria-pressed",String(button.dataset.pane === key));
    }
  }

  function paint() {
    connections = showCross ? crossLinks(data,visible) : [];
    $("graph-note").textContent = showCross
      ? format.format(connections.length) + t(" cross-links in the selection"," Querverbindungen in der Auswahl")
      : t("Drag cards · scroll to zoom","Karten ziehen · Scrollen zum Zoomen");
    board.update(visible,{selected:selected?.id,allWires,crossLinks:connections,activeRole});
  }

  function viewDetails() {
    const serialNow = ++serial;
    const detail = $("detail");
    const entry = selected;
    const row = activeRole;
    if (!entry) {
      detail.replaceChildren(
        el("p",t("Select a card to see record details and evidence. Select a role label for its vocabulary entry.",
          "Wählen Sie eine Karte für Eintragsdetails und Nachweise. Über die Rollenbezeichnung gelangen Sie zum Vokabular.")),
        external(t("Data edition","Datenausgabe"),access.editionLink));
      return;
    }
    const chunks = [];
    if (row) {
      const term = el("section",undefined,"term-card");
      const summary = el("p");
      const id = termID(row.term);
      term.append(el("h3",roleLabel(row)),summary);
      if (id) {
        summary.textContent = termSummary(row.term,row);
        term.append(external(t("Open vocabulary entry ↗","Vokabulareintrag öffnen ↗"),access.concept(id)));
        access.term(id).then(doc => {
          if (serialNow === serial && doc) summary.textContent = termSummary(doc,row);
        }).catch(() => {});
      } else {
        summary.textContent = row.type === "catalogue_link"
          ? t("The source does not assign a relationship type to this reference.","Die Quelle weist diesem Verweis keinen Beziehungstyp zu.")
          : t("This link has no separate vocabulary entry.","Zu dieser Verbindung ist kein eigener Vokabulareintrag hinterlegt.");
      }
      chunks.push(term);
    }
    const heading = el("h3",entry.label);
    heading.id = "selected-title";
    heading.tabIndex = -1;
    const brief = el("div",undefined,"board-entry-details");
    brief.append(el("p",t("Loading record details…","Eintragsdetails werden geladen …"),"context"));
    chunks.push(heading,el("p",(types[entry.type] || entry.type) + " · " + entry.id,"context"),
      external(t("Open record ↗","Eintrag öffnen ↗"),access.record(entry.id)),brief);
    access.profile(entry.id).then(profile => {
      if (serialNow !== serial) return;
      const fields = profileFields(profile,access);
      brief.replaceChildren(...(fields.childElementCount ? [fields] : []));
    }).catch(() => {
      if (serialNow === serial) brief.replaceChildren();
    });

    for (const statement of entry.assertions || []) {
      const section = el("section",undefined,"statement");
      const outgoing = statement.subject === data.center.id;
      const route = [data.center.label,entry.label];
      const role = el("button",roleLabel(statement),"term-label");
      role.type = "button";
      role.addEventListener("click",() => choose(entry,false,statement));
      section.append(role,el("p",outgoing ? route.join(" → ") : route.reverse().join(" → ")));
      if (statement.topologyOnly) section.append(el("p",t("The index records this link. Open the comparison for its source statements.",
        "Der Index verzeichnet diese Verbindung. Öffnen Sie den Vergleich für die zugehörigen Quellenaussagen.")),
        external(t("Open comparison","Vergleich öffnen"),access.compare(data.center.id,entry.id)));
      if (statement.evidence.length) {
        const list = el("ul");
        for (const id of statement.evidence) {
          const item = el("li");
          item.append(external(t("Source reference","Quellennachweis"),access.evidence(id)),el("small",id));
          list.append(item);
        }
        section.append(list);
      }
      chunks.push(section);
    }
    if (showCross) {
      const pairs = connections.filter(pair => pair.from === entry.id || pair.to === entry.id);
      if (pairs.length) {
        const other = new Map(visible.map(item => [item.id,item.label]));
        const box = el("details",undefined,"statement");
        const list = el("ul");
        for (const pair of pairs) {
          const id = pair.from === entry.id ? pair.to : pair.from;
          const item = el("li");
          item.append(external(other.get(id),access.compare(entry.id,id)));
          list.append(item);
        }
        box.append(el("summary",t("Cross-links","Querverbindungen") + " · " + format.format(pairs.length)),list);
        chunks.push(box);
      }
    }
    detail.replaceChildren(...chunks);
  }

  function choose(entry,fromList,row=null) {
    selected = entry;
    activeRole = row;
    for (const button of $("results").querySelectorAll("button")) {
      if (button.dataset.id === entry.id) button.setAttribute("aria-current","true");
      else button.removeAttribute("aria-current");
    }
    if (fromList) board.reveal(entry.id);
    paint();
    viewDetails();
    if (mobile.matches) {
      pane("evidence");
      $("selected-title")?.focus();
    }
  }

  function applyFilters() {
    const query = normalize($("query").value.trim()), type = $("type").value, direction = $("direction").value;
    const checked = new Set([...$("roles").querySelectorAll("input:checked")].map(input => input.value));
    visible = data.records.filter(entry => {
      entry.activeRows = entry.assertions.filter(row => checked.has(row.role)
        && (!direction || (row.subject === data.center.id ? "outgoing" : "incoming") === direction));
      return (!type || entry.type === type) && entry.search.includes(query) && entry.activeRows.length;
    });
    if (selected !== data.center && !visible.includes(selected)) {
      selected = null;
      activeRole = null;
    }
    $("count").textContent = format.format(visible.length) + t(" of "," von ") + format.format(data.records.length);
    for (const id of ["no-results","empty-graph"]) $(id).hidden = Boolean(visible.length);
    $("results").replaceChildren(...visible.map((entry,index) => {
      const item = el("li"), button = el("button"), type = el("small"), marker = el("span",
        (types[entry.type] || entry.type) + " · " + entry.id,"node-type-key");
      marker.dataset.type = entry.type;
      button.dataset.id = entry.id;
      if (entry === selected) button.setAttribute("aria-current","true");
      Object.assign(button,{type:"button",tabIndex:index === 0 ? 0 : -1});
      type.append(marker);
      button.append(el("strong",entry.label),type);
      button.addEventListener("click",() => choose(entry,true));
      item.append(button);
      return item;
    }));
    paint();
    viewDetails();
    if (visible.length && visible.length <= 8 && !mobile.matches) board.fit();
  }

  function bind(dataset) {
    data = dataset;
    $("dialog-title").textContent = data.center.label;
    if (data.total > data.records.length) {
      $("board-scope").hidden = false;
      $("board-scope").textContent = t(
        `Showing ${format.format(data.records.length)} of ${format.format(data.total)} direct neighbors. Use the compact graph filters to narrow the full selection.`,
        `${format.format(data.records.length)} von ${format.format(data.total)} direkten Nachbareinträgen. Im Beziehungsgraphen lässt sich die vollständige Auswahl weiter eingrenzen.`);
    }
    data.records.sort((a,b) => sort.compare(a.label,b.label) || sort.compare(a.id,b.id));
    const facets = new Map();
    for (const entry of data.records) {
      entry.search = normalize(entry.label + " " + entry.id);
      for (const row of entry.assertions) {
        if (!facets.has(row.role)) facets.set(row.role,{row,ids:new Set()});
        facets.get(row.role).ids.add(entry.id);
      }
    }
    board = createNodeBoard({data,types,typeGroups,language,onSelect:entry => choose(entry,false),
      onRole:(entry,row) => choose(entry,false,row)});
    for (const type of new Set(data.records.map(entry => entry.type))) $("type").add(new Option(types[type] || type,type));
    for (const [value,{row,ids}] of [...facets].sort((a,b) => b[1].ids.size-a[1].ids.size)) {
      const wrapper = el("label"), checkbox = el("input"), dot = el("span",undefined,"dot");
      Object.assign(checkbox,{type:"checkbox",value,checked:true});
      dot.style.setProperty("--tone",row.type === "catalogue_link" ? "#aa7954" : "#587b6f");
      wrapper.append(checkbox,dot,roleLabel(row),el("small",format.format(ids.size)));
      $("roles").append(wrapper);
    }
    $("loading").hidden = true;
    $("body").hidden = false;
    $("mobile-views").hidden = false;
    $("maximize").hidden = false;
    applyFilters();
  }

  function open() {
    dialog.showModal();
    if (board || loading) return;
    $("loading").textContent = t("Loading connections…","Die Verbindungen werden geladen …");
    loading = access.read(params).then(bind).catch(() => {
      $("loading").textContent = t("The connections could not be loaded. Close the canvas to return to the relationship graph.",
        "Die Verbindungen konnten nicht geladen werden. Schließen Sie die Knotenansicht, um zum Beziehungsgraphen zurückzukehren.");
      loading = undefined;
    });
  }

  $("open").addEventListener("click",open);
  $("close").addEventListener("click",() => dialog.close());
  dialog.addEventListener("close",() => $("open").focus());
  $("maximize").addEventListener("click",event => {
    const maximized = dialog.classList.toggle("maximized");
    event.currentTarget.setAttribute("aria-pressed",String(maximized));
    $("maximize-text").textContent = maximized ? t("Windowed view","Fensteransicht") : t("Fill window","Fenster füllen");
  });
  $("mobile-views").addEventListener("click",event => {
    const button = event.target.closest("[data-pane]");
    if (button) pane(button.dataset.pane);
  });
  $("results").addEventListener("focusin",event => {
    if (!event.target.matches("button")) return;
    for (const button of $("results").querySelectorAll('button[tabindex="0"]')) button.tabIndex = -1;
    event.target.tabIndex = 0;
  });
  $("results").addEventListener("keydown",event => {
    const row = event.target.closest("li");
    const targets = {ArrowDown:row?.nextElementSibling,ArrowUp:row?.previousElementSibling,
      Home:$("results").firstElementChild,End:$("results").lastElementChild};
    if (!Object.hasOwn(targets,event.key)) return;
    event.preventDefault();
    targets[event.key]?.querySelector("button")?.focus();
  });
  $("query").addEventListener("input",applyFilters);
  for (const id of ["type","direction","roles"]) $(id).addEventListener("change",applyFilters);
  $("clear").addEventListener("click",() => {
    for (const id of ["query","type","direction"]) $(id).value = "";
    for (const input of $("roles").querySelectorAll("input")) input.checked = true;
    board.home();
    applyFilters();
  });
  $("show-edges").addEventListener("click",event => {
    allWires = !allWires;
    event.currentTarget.setAttribute("aria-pressed",String(allWires));
    paint();
  });
  $("show-cross").addEventListener("click",event => {
    showCross = !showCross;
    event.currentTarget.setAttribute("aria-pressed",String(showCross));
    paint();
    viewDetails();
  });
  if (!root.dataset.localSource && params.has("focus")) {
    const back = $("graph-board-back");
    back.search = params.toString();
    open();
  }
}

if (root) init();
