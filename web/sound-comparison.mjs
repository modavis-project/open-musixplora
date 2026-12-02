import { validateSoundSampling } from "./sound-sampling.mjs";

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function link(text, href) {
  const node = element("a", text);
  node.href = href;
  return node;
}

function notesFor(groups) {
  const notes = new Map();
  for (const group of groups) {
    const label = group.modulators.map(item => item.label).join(" + ");
    for (const sample of group.samples) {
      const note = sample.midi_note;
      if (!notes.has(note)) notes.set(note, []);
      notes.get(note).push({ id: sample.id, label, evidence: sample.evidence.instrument_link });
    }
  }
  return notes;
}

function matrix(content, pairs, { lang, recordURL, evidenceURL }) {
  const t = (en, de) => lang === "de" ? de : en;
  const number = new Intl.NumberFormat(lang);
  const first = Math.min(...pairs.flatMap(({ data }) => data.midi_notes));
  const last = Math.max(...pairs.flatMap(({ data }) => data.midi_notes));
  if (!Number.isInteger(first) || !Number.isInteger(last)) throw new Error("No comparable notes");

  content.append(element("p", t("Counts refer to catalogued sound records. Open a record for measurements, recording notes and playback availability.",
    "Gezählt werden katalogisierte Klangaufnahmen. Messwerte, Aufnahmehinweise und Angaben zur Audioverfügbarkeit stehen im jeweiligen Eintrag."), "sound-comparison-help"));

  const controls = element("div", undefined, "sound-comparison-controls");
  const rangeLabel = element("label", t("MIDI note range", "MIDI-Notenbereich"));
  const range = element("select");
  rangeLabel.append(range);
  controls.append(rangeLabel);
  const instruments = pairs.map(({ source, data }) => {
    const { configurations } = data;
    let select = null;
    if (configurations.length > 1) {
      const field = element("label", `${source.label} · ${t("Configuration", "Konfiguration")}`);
      select = element("select");
      select.append(new Option(t("All configurations", "Alle Konfigurationen"), ""));
      configurations.forEach((group, index) => select.append(new Option(
        group.modulators.map(item => item.label).join(" + "), String(index))));
      field.append(select);
      controls.append(field);
    }
    return { source, configurations, select, notes: notesFor(configurations) };
  });
  content.append(controls);
  const overview = element("p", undefined, "sound-comparison-overview");
  overview.setAttribute("role", "status");
  content.append(overview);

  const viewport = element("div", undefined, "sound-comparison-viewport");
  const table = element("table");
  const caption = element("caption", t("Select a MIDI note to inspect both instruments.", "Wählen Sie eine MIDI-Note, um beide Instrumente zu prüfen."));
  const head = element("thead");
  const body = element("tbody");
  table.append(caption, head, body);
  viewport.append(table);
  const detail = element("div", undefined, "sound-comparison-detail");
  detail.hidden = true;
  const heading = element("h3");
  heading.setAttribute("role", "status");
  const lists = element("div", undefined, "sound-comparison-lists");
  detail.append(heading, lists);
  content.append(viewport, detail);

  let windowSize = 0;
  let selectedNote = null;

  function renderDetails() {
    detail.hidden = selectedNote === null;
    if (detail.hidden) return;
    heading.textContent = `${t("MIDI note", "MIDI-Note")} ${selectedNote}`;
    lists.replaceChildren(...instruments.map(({ source, notes }) => {
      const section = element("section");
      const label = element("p");
      label.append(element("strong", `${source.label} · ${source.id}`));
      section.append(label);
      const samples = notes.get(selectedNote) || [];
      if (!samples.length) {
        section.append(element("p", t("No sound record for this selection.", "Für diese Auswahl ist keine Klangaufnahme verzeichnet.")));
        return section;
      }
      const list = element("ul");
      for (const sample of samples) {
        const row = element("li");
        row.append(link(sample.id, recordURL(sample.id)), ` · ${sample.label}`);
        if (evidenceURL && sample.evidence.length) {
          row.append(" · ", link(t("Instrument link evidence", "Nachweis der Instrumentenzuordnung"), evidenceURL(sample.evidence[0])));
        }
        list.append(row);
      }
      section.append(list);
      return section;
    }));
  }

  function selectNote(note) {
    selectedNote = note;
    for (const button of head.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(Number(button.dataset.note) === note));
    }
    for (const cell of body.querySelectorAll("td")) cell.dataset.selected = String(Number(cell.dataset.note) === note);
    renderDetails();
  }

  function redraw() {
    const from = Number(range.value);
    const to = Math.min(from + windowSize - 1, last);
    if (!range.options.length) return;
    if (selectedNote !== null && (selectedNote < from || selectedNote > to)) selectedNote = null;
    const columns = Array.from({ length: to - from + 1 }, (_, index) => from + index);
    const header = element("tr");
    const instrumentHeading = element("th", t("Instrument", "Instrument"));
    instrumentHeading.scope = "col";
    header.append(instrumentHeading);
    for (const note of columns) {
      const th = element("th");
      th.scope = "col";
      const button = element("button", String(note));
      button.type = "button";
      button.dataset.note = String(note);
      button.setAttribute("aria-label", `${t("Inspect MIDI note", "MIDI-Note prüfen")} ${note}`);
      button.setAttribute("aria-pressed", String(note === selectedNote));
      button.addEventListener("click", () => selectNote(note));
      th.append(button);
      header.append(th);
    }
    head.replaceChildren(header);
    body.replaceChildren(...instruments.map(({ source, notes }) => {
      const tr = element("tr");
      const th = element("th");
      th.scope = "row";
      const noteCount = t(`${number.format(notes.size)} MIDI notes`, `${number.format(notes.size)} MIDI-Noten`);
      th.append(link(source.label, recordURL(source.id)), element("small", `${source.id} · ${noteCount}`));
      tr.append(th);
      for (const note of columns) {
        const count = notes.get(note)?.length || 0;
        const td = element("td", count ? number.format(count) : "–");
        td.dataset.note = String(note);
        td.dataset.covered = String(Boolean(count));
        td.dataset.selected = String(note === selectedNote);
        if (!count) td.setAttribute("aria-label", t("No sound record", "Keine Klangaufnahme"));
        tr.append(td);
      }
      return tr;
    }));
    const [left, right] = instruments.map(({ notes }) => notes);
    const shared = [...left.keys()].filter(note => right.has(note)).length;
    overview.textContent = shared === 1 ? t("1 shared MIDI note", "1 gemeinsame MIDI-Note")
      : t(`${number.format(shared)} shared MIDI notes`, `${number.format(shared)} gemeinsame MIDI-Noten`);
    renderDetails();
  }

  for (const instrument of instruments) instrument.select?.addEventListener("change", () => {
    const { configurations, select } = instrument;
    instrument.notes = notesFor(select.value === "" ? configurations : [configurations[Number(select.value)]]);
    redraw();
  });
  range.addEventListener("change", redraw);

  function fit() {
    if (!viewport.clientWidth) return;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const button = matchMedia("(pointer: coarse)").matches ? 3.1 : 2.3;
    const columns = Math.max(1, Math.min(12, Math.floor((viewport.clientWidth / rem - 7.5) / button)));
    if (columns === windowSize) return;
    const previous = range.options.length ? Number(range.value) : first;
    windowSize = columns;
    range.replaceChildren();
    for (let from = first; from <= last; from += windowSize) {
      const to = Math.min(from + windowSize - 1, last);
      range.append(new Option(from === to ? String(from) : `${from}–${to}`, String(from)));
    }
    range.value = String(first + Math.floor((previous - first) / windowSize) * windowSize);
    redraw();
  }

  new ResizeObserver(fit).observe(viewport);
  fit();
}

export function mountSoundComparison(container, { lang, sources, edition, recordURL, evidenceURL }) {
  const t = (en, de) => lang === "de" ? de : en;
  const panel = element("details", undefined, "sound-comparison");
  panel.id = "sound-comparison";
  panel.append(element("summary", t("Compare sound recording coverage", "Abdeckung der Klangaufnahmen vergleichen")));
  const content = element("div", undefined, "sound-comparison-content");
  panel.append(content);
  container.append(panel);
  let started = false;

  async function show() {
    if (!panel.open || started) return;
    started = true;
    const pending = element("p", t("Loading sound records…", "Klangaufnahmen werden geladen …"));
    pending.setAttribute("role", "status");
    content.replaceChildren(pending);
    try {
      const pairs = await Promise.all(sources.map(async source => {
        const url = new URL(source.url, location.href);
        if (url.origin !== location.origin) throw new Error("Unexpected sampling origin");
        const response = await fetch(url, { mode: "same-origin", headers: { Accept: "application/json" } });
        if (!response.ok) throw new Error("Sampling unavailable");
        const data = await response.json();
        validateSoundSampling(data, source.id, edition);
        return { source, data };
      }));
      content.replaceChildren();
      matrix(content, pairs, { lang, recordURL, evidenceURL });
    } catch {
      started = false;
      const retry = element("button", t("Try again", "Erneut versuchen"));
      retry.type = "button";
      retry.addEventListener("click", show);
      content.replaceChildren(element("p", t("Sound coverage is temporarily unavailable.", "Die Übersicht ist vorübergehend nicht verfügbar.")), retry);
    }
  }

  panel.addEventListener("toggle", show);
  function openFromHash() {
    if (location.hash !== "#" + panel.id) return;
    panel.open = true;
    requestAnimationFrame(() => panel.scrollIntoView({ block: "start" }));
  }
  window.addEventListener("hashchange", openFromHash);
  openFromHash();
  return panel;
}

if (typeof document !== "undefined") {
  for (const mount of document.querySelectorAll("[data-sound-compare]")) {
    const { soundCompare, soundEdition, soundRecordBase, soundEvidenceBase } = mount.dataset;
    const sources = JSON.parse(soundCompare);
    if (!Array.isArray(sources) || sources.length !== 2 || sources[0].id === sources[1].id) continue;
    mountSoundComparison(mount, {
      sources, edition: soundEdition, lang: document.documentElement.lang,
      recordURL: id => soundRecordBase + encodeURIComponent(id),
      evidenceURL: soundEvidenceBase ? id => soundEvidenceBase + encodeURIComponent(id) : null,
    });
  }
}
