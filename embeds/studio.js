"use strict";

const examples = {
  kinoorgel: { label: "Kinoorgel", id: "4013925" },
  busoni: { label: "Ferruccio Busoni", id: "b2834" },
};
const strings = {
  en: {
    catalogue: "Portable catalogue", guide: "Embedding guide", heading: "Embed a relationship graph",
    intro: "Bring selected relationships from the Leipzig musiXplora data into an article, exhibit or website.",
    edition: "Data Edition 1", preview: "Live preview", wide: "Wide", narrow: "Narrow", width: "Preview width",
    record: "Catalogue record", standalone: "Open standalone graph", settings: "Embed settings", returnPreview: "Back to preview",
    settingsIntro: "Choose a graph and how it should open.", graphLabel: "Relationship graph", language: "Language",
    view: "Opening view", auto: "Automatic", graph: "Graph", list: "List", publish: "Add it to your page",
    publishIntro: "Paste the HTML into a custom HTML block. Use the graph link in editors that filter iframes.",
    copyCode: "Copy embed HTML", copyLink: "Copy graph link", showCode: "View embed HTML", codeLabel: "HTML for the selected graph",
    local: "The copied snippet uses this local preview address. Generate it again from the published studio for a public website.",
    frameTitle: label => label + " relationship graph from openMusiXplora",
    fallback: label => "Open the " + label + " relationship graph (new tab)",
    copiedCode: "Embed HTML copied.", copiedLink: "Graph link copied.", newTab: "opens in a new tab",
    copyHelp: "The HTML is selected. Use your browser’s copy command.",
    copyLinkHelp: "Open the standalone graph and copy its address.",
  },
  de: {
    catalogue: "Portable-Katalog", guide: "Anleitung zum Einbetten", heading: "Einen Beziehungsgraphen einbetten",
    intro: "Zeigen Sie ausgewählte Beziehungen aus dem Leipziger musiXplora-Datenbestand in einem Beitrag, einer Ausstellung oder auf einer Website.",
    edition: "Datenausgabe 1", preview: "Interaktive Vorschau", wide: "Breit", narrow: "Schmal", width: "Breite der Vorschau",
    record: "Katalogeintrag", standalone: "Graph separat öffnen", settings: "Einbettung einrichten", returnPreview: "Zurück zur Vorschau",
    settingsIntro: "Wählen Sie den Graphen und seine Startansicht.", graphLabel: "Beziehungsgraph", language: "Sprache",
    view: "Startansicht", auto: "Automatisch", graph: "Graph", list: "Liste", publish: "Auf Ihrer Seite einfügen",
    publishIntro: "Fügen Sie den Code in einen HTML-Block ein. Wenn der Editor iFrames filtert, verwenden Sie den Link zum Graphen.",
    copyCode: "HTML-Code kopieren", copyLink: "Graph-Link kopieren", showCode: "HTML-Code anzeigen", codeLabel: "HTML-Code für den gewählten Graphen",
    local: "Der kopierte Code verweist auf diese lokale Vorschau. Erstellen Sie ihn auf der veröffentlichten Einbettungsseite erneut, um den Graphen öffentlich einzubetten.",
    frameTitle: label => "openMusiXplora-Beziehungsgraph zu " + label,
    fallback: label => "Beziehungsgraph zu " + label + " öffnen (neuer Tab)",
    copiedCode: "HTML-Code kopiert.", copiedLink: "Graph-Link kopiert.", newTab: "öffnet einen neuen Tab",
    copyHelp: "Der HTML-Code ist markiert. Nutzen Sie die Kopierfunktion des Browsers.",
    copyLinkHelp: "Öffnen Sie den Graphen separat und kopieren Sie seine Adresse.",
  },
};

const frame = document.querySelector("#graph");
const preview = document.querySelector("#preview");
const directLink = document.querySelector("#graph-link");
const recordLink = document.querySelector("#record-link");
const guideLink = document.querySelector("#guide-link");
const settings = document.querySelector("#embed-settings");
const code = document.querySelector("#embed-code");
const status = document.querySelector("#copy-status");
const selection = document.querySelector("#selection");
const language = document.querySelector("#language");
const opening = document.querySelector("#opening-view");
const widthOptions = [...document.querySelectorAll("button[data-width]")];
const translatable = [...document.querySelectorAll("[data-copy]")];
const params = new URLSearchParams(location.search);
let width = params.get("width") === "narrow" ? "narrow" : "full";

selection.value = Object.hasOwn(examples, params.get("graph")) ? params.get("graph") : "kinoorgel";
language.value = params.get("lang") === "de" ? "de" : "en";
opening.value = ["graph", "list"].includes(params.get("view")) ? params.get("view") : "auto";

function snippet(url, title, fallbackText) {
  const iframe = document.createElement("iframe");
  iframe.src = url.href;
  iframe.title = title;
  iframe.width = "900";
  iframe.height = "644";
  iframe.setAttribute("loading", "lazy");
  iframe.setAttribute("sandbox", frame.getAttribute("sandbox"));
  iframe.setAttribute("referrerpolicy", "no-referrer");
  iframe.setAttribute("style", "display:block;width:100%;border:0");
  const fallback = document.createElement("a");
  fallback.href = url.href;
  fallback.target = "_blank";
  fallback.rel = "noopener noreferrer";
  fallback.textContent = fallbackText;
  return iframe.outerHTML.replace(/" (?=[a-z-]+=)/g, '"\n  ') + "\n<p>" + fallback.outerHTML + "</p>";
}

function update(persist = true) {
  const example = examples[selection.value];
  const lang = language.value;
  const copy = strings[lang];
  const url = new URL("widget/graph.html", location.href);
  url.searchParams.set("graph", selection.value);
  url.searchParams.set("lang", lang);
  if (opening.value !== "auto") url.searchParams.set("view", opening.value);

  document.documentElement.lang = lang;
  document.title = copy.heading + " · openMusiXplora";
  for (const element of translatable) element.textContent = copy[element.dataset.copy];
  document.querySelector("#width-options").setAttribute("aria-label", copy.width);
  guideLink.href = lang === "de" ? "guide.html#de" : "guide.html";
  directLink.href = url.href;
  directLink.setAttribute("aria-label", copy.standalone + " (" + copy.newTab + ")");
  recordLink.href = "https://musixplora.modavis.org/version/1/" + lang + "/id/" + example.id;
  recordLink.setAttribute("aria-label", copy.record + " (" + copy.newTab + ")");
  frame.title = copy.frameTitle(example.label);
  if (frame.src !== url.href) frame.src = url.href;
  code.value = snippet(url, frame.title, copy.fallback(example.label));
  status.textContent = "";
  document.querySelector("#local-note").hidden = !["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);

  preview.classList.toggle("is-narrow", width === "narrow");
  for (const button of widthOptions) button.setAttribute("aria-pressed", String(button.dataset.width === width));
  if (persist) {
    const updated = new URLSearchParams({ graph: selection.value, lang, view: opening.value, width });
    history.replaceState(null, "", "?" + updated.toString());
  }
}

async function copy(which) {
  const copy = strings[language.value];
  try {
    await navigator.clipboard.writeText(which === "code" ? code.value : directLink.href);
    status.textContent = which === "code" ? copy.copiedCode : copy.copiedLink;
  } catch {
    if (which === "code") {
      settings.open = true;
      code.focus();
      code.select();
      status.textContent = copy.copyHelp;
    } else {
      directLink.focus();
      status.textContent = copy.copyLinkHelp;
    }
  }
}

for (const select of [selection, language, opening]) select.addEventListener("change", () => update());
for (const button of widthOptions) button.addEventListener("click", () => {
  width = button.dataset.width;
  update();
});
document.querySelector("#copy-code").addEventListener("click", () => copy("code"));
document.querySelector("#copy-link").addEventListener("click", () => copy("link"));
update(false);
