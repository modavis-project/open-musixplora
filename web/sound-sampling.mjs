const format = "openMusiXplora/sound-sampling/1";
const notesPerPage = 12;
const payloadLimit = 2 * 1024 * 1024;

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function link(label, href) {
  const item = element("a", label);
  item.href = href;
  return item;
}

function spanText(first, last) {
  return first === last ? String(first) : first + "–" + last;
}

export async function loadVerifiedSoundSampling(descriptor, base = location.href) {
  if (!descriptor || !/^[a-f0-9]{64}$/u.test(descriptor.sha256) ||
      !Number.isSafeInteger(descriptor.bytes) || descriptor.bytes < 1 || descriptor.bytes > payloadLimit) {
    throw new Error("Invalid sound sampling file descriptor");
  }
  const response = await fetch(new URL(descriptor.href, base), { mode: "same-origin" });
  if (!response.ok) throw new Error("Sound sampling file unavailable");
  const raw = await response.arrayBuffer();
  if (raw.byteLength !== descriptor.bytes) throw new Error("Sound sampling file length mismatch");
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", raw));
  const hex = Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("");
  if (hex !== descriptor.sha256) throw new Error("Sound sampling file checksum mismatch");
  const stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream("gzip"));
  const reader = stream.getReader();
  const text = new TextDecoder("utf-8", { fatal: true });
  let value = "";
  let length = 0;
  try {
    while (true) {
      const { done, value: block } = await reader.read();
      if (done) break;
      length += block.byteLength;
      if (length > payloadLimit) throw new Error("Sound sampling output exceeds size bound");
      value += text.decode(block, { stream: true });
    }
    return JSON.parse(value + text.decode());
  } finally {
    await reader.cancel();
  }
}

export function validateSoundSampling(data, instrument, edition) {
  if (data?.format !== format || data.instrument !== instrument || data.edition !== edition ||
      !Array.isArray(data.configurations) || !Array.isArray(data.unplotted) ||
      !Array.isArray(data.midi_notes) || !Number.isSafeInteger(data.linked_records)) {
    throw new Error("Sound sampling and requested record belong to different editions");
  }
  const notes = data.midi_notes;
  if (notes.some((note, index) => !Number.isInteger(note) || note < 0 || note > 127 ||
    (index && note <= notes[index - 1]))) {
    throw new Error("Invalid MIDI list");
  }
}

function keyboardGrid(table, getCells) {
  table.addEventListener("keydown", event => {
    const current = event.target.closest("button[data-row]");
    if (!current || event.altKey || event.metaKey || event.shiftKey) return;
    const cells = getCells();
    const row = Number(current.dataset.row);
    const column = Number(current.dataset.column);
    const lastRow = cells.length - 1;
    const lastColumn = cells[row].length - 1;
    let nextRow = row;
    let nextColumn = column;
    switch (event.key) {
      case "ArrowUp": nextRow = Math.max(0, row - 1); break;
      case "ArrowDown": nextRow = Math.min(lastRow, row + 1); break;
      case "ArrowLeft": nextColumn = Math.max(0, column - 1); break;
      case "ArrowRight": nextColumn = Math.min(lastColumn, column + 1); break;
      case "Home": nextColumn = 0; if (event.ctrlKey) nextRow = 0; break;
      case "End": nextColumn = lastColumn; if (event.ctrlKey) nextRow = lastRow; break;
      default: return;
    }
    event.preventDefault();
    cells[nextRow][nextColumn].focus();
  });
}

function mountGrid(content, data, { lang, recordURL, evidenceURL }) {
  const t = (en, de) => lang === "de" ? de : en;
  const number = new Intl.NumberFormat(lang);
  const decimal = new Intl.NumberFormat(lang, { maximumFractionDigits: 4 });
  const soundCount = count => count === 1 ? t("1 sound record", "1 Klangaufnahme") : t(
    `${number.format(count)} sound records`, `${number.format(count)} Klangaufnahmen`);
  const panel = content.closest("details");
  const configurations = data.configurations.map(group => {
    const byNote = new Map();
    for (const sample of group.samples) {
      if (!byNote.has(sample.midi_note)) byNote.set(sample.midi_note, []);
      byNote.get(sample.midi_note).push(sample);
    }
    return {
      label: group.modulators.map(mod => mod.label).join(" + "),
      count: group.samples.length,
      byNote,
    };
  });
  const plotted = configurations.reduce((count, group) => count + group.count, 0);
  if (!plotted) {
    content.textContent = t("This edition has no sound records with a comparable MIDI note and configuration.",
      "Diese Datenausgabe enthält keine Klangaufnahmen mit vergleichbarer MIDI-Note und Konfiguration.");
    return;
  }

  content.append(element("p", t(
    `${number.format(plotted)} linked sound records · ${number.format(data.midi_notes.length)} MIDI notes · ${number.format(configurations.length)} configurations`,
    `${number.format(plotted)} verknüpfte Klangaufnahmen · ${number.format(data.midi_notes.length)} MIDI-Noten · ${number.format(configurations.length)} Konfigurationen`,
  )));
  content.append(element("p", t("The matrix shows recording metadata. Each sound record shows whether audio is available.",
    "Die Matrix zeigt Aufnahmemetadaten. Die Verfügbarkeit von Audiodateien ist bei der jeweiligen Klangaufnahme angegeben."),
  "sound-sampling-key"));
  let ranges = [];
  let capacity = 0;
  const selector = element("select");
  const selectLabel = element("label", t("MIDI notes", "MIDI-Noten"));
  selectLabel.append(selector);
  const controls = element("div", undefined, "sound-sampling-controls");
  const marks = element("span", t(
    "• Sound record   ! Analysis note   – No record in this edition",
    "• Klangaufnahme   ! Analysevermerk   – Kein Eintrag in dieser Datenausgabe",
  ), "sound-sampling-key");
  controls.append(selectLabel, marks);
  content.append(controls);

  const inspector = element("div", undefined, "sound-sampling-detail");
  inspector.id = panel.id + "-details";
  const status = element("p", undefined, "sound-sampling-status");
  status.setAttribute("role", "status");
  const inspected = element("div");
  inspector.append(status, inspected);
  content.append(inspector);

  const viewport = element("div", undefined, "sound-sampling-viewport");
  const table = element("table");
  table.setAttribute("role", "grid");
  table.setAttribute("aria-label", t("Sound records by configuration and MIDI note",
    "Klangaufnahmen nach Konfiguration und MIDI-Note"));
  table.setAttribute("aria-description", t("Use the arrow keys to move between cells. Press Enter or Space to view a cell.",
    "Mit den Pfeiltasten wechseln Sie zwischen den Feldern. Mit der Eingabe- oder Leertaste zeigen Sie ein Feld an."));
  const head = element("thead");
  const body = element("tbody");
  table.append(head, body);
  viewport.append(table);
  content.append(viewport);

  if (data.unplotted.length) {
    const other = element("details", undefined, "sound-sampling-unplotted");
    other.append(element("summary", t(
      `${number.format(data.unplotted.length)} linked sound records without a comparable MIDI note or configuration`,
      `${number.format(data.unplotted.length)} verknüpfte Klangaufnahmen ohne vergleichbare MIDI-Note oder Konfiguration`,
    )));
    const list = element("ul");
    for (const row of data.unplotted) {
      const li = element("li");
      li.append(row.has_record ? link(row.id, recordURL(row.id)) : document.createTextNode(row.id));
      list.append(li);
    }
    other.append(list);
    content.append(other);
  }
  const sourceTitle = t("Source references", "Quellennachweise");

  function references(title, keys) {
    if (!keys.length) return null;
    const row = element("li", undefined, "sound-sampling-reference");
    row.append(document.createTextNode(title + " "));
    keys.forEach((id, i) => {
      if (i) row.append(" · ");
      const anchor = link(number.format(i + 1), evidenceURL(id));
      anchor.setAttribute("aria-label", title + " " + number.format(i + 1));
      row.append(anchor);
    });
    return row;
  }

  function renderSample(sample) {
    const item = element("div", undefined, "sound-sampling-inspected");
    item.append(link(t("Open sound record ", "Klangaufnahme öffnen ") + sample.id, recordURL(sample.id)));
    const facts = element("dl");
    function fact(key, value) {
      if (value === undefined || value === null || value === "") return;
      const group = element("div");
      group.append(element("dt", key), element("dd", String(value)));
      facts.append(group);
    }
    function measured(value, unit) {
      if (value === undefined || value === null || value === "") return null;
      const numeric = Number(value);
      return Number.isFinite(numeric) ? decimal.format(numeric) + unit : String(value);
    }
    fact(t("MIDI velocity", "MIDI-Anschlagstärke"), sample.midi_velocity);
    if (sample.recordings.length === 1) {
      const recording = sample.recordings[0];
      fact(t("Measured fundamental frequency", "Gemessene Grundfrequenz"),
        measured(recording.fundamental_frequency_hz, " Hz"));
      fact(t("Duration", "Dauer"), measured(recording.duration_seconds, " s"));
      fact(t("Sample rate", "Abtastrate"), measured(recording.sample_rate_hz, " Hz"));
      fact(t("Audio format", "Audioformat"), [recording.file_format, recording.bit_depth]
        .filter(Boolean).join(" · "));
      fact(t("Channels", "Kanäle"), recording.channels);
      fact(t("Recording date", "Aufnahmedatum"), recording.recording_date);
    } else if (sample.recordings.length > 1) {
      fact(t("Recording entries", "Aufnahmeeinträge"), sample.recordings.length);
    }
    item.append(facts);
    for (const note of sample.quality_notes) {
      const warning = element("p", undefined, "sound-sampling-note");
      warning.append(element("strong", t("Analysis note", "Analysevermerk")), " · ", note.text);
      item.append(warning);
    }
    const evidence = element("details", undefined, "sound-sampling-evidence");
    evidence.append(element("summary", sourceTitle));
    const sources = element("ul");
    const candidates = [
      [t("Link to the instrument", "Verknüpfung mit dem Instrument"), sample.evidence.instrument_link],
      [t("Sound description", "Klangbeschreibung"), sample.evidence.sound],
      [t("Configuration", "Konfiguration"), sample.evidence.configuration],
      [t("Recording metadata", "Aufnahmemetadaten"), sample.recordings.flatMap(row => row.evidence)],
      [t("Analysis note", "Analysevermerk"), sample.quality_notes.flatMap(row => row.evidence)],
    ];
    for (const [label, ids] of candidates) {
      const row = references(label, [...new Set(ids)]);
      if (row) sources.append(row);
    }
    if (sources.children.length) {
      evidence.append(sources);
      item.append(evidence);
    }
    return item;
  }

  let cells = [];
  let focused = null;
  let selected = null;
  function selectCell(button, samples, group, note) {
    if (selected) selected.setAttribute("aria-pressed", "false");
    selected = button;
    selected.setAttribute("aria-pressed", "true");
    const outcome = samples.length ? soundCount(samples.length)
      : t("No record in this edition", "Kein Eintrag in dieser Datenausgabe");
    const frequency = samples.length === 1 && samples[0].recordings.length === 1
      ? samples[0].recordings[0].fundamental_frequency_hz : undefined;
    status.textContent = [
      group.label, t("MIDI note ", "MIDI-Note ") + note, outcome,
      Number.isFinite(Number(frequency)) ? decimal.format(Number(frequency)) + " Hz" : null,
    ].filter(Boolean).join(" · ");
    inspected.replaceChildren(...samples.map(renderSample));
  }

  function renderPage(index) {
    const [first, lastNote] = ranges[index];
    const labels = element("tr");
    const configuration = element("th", t("Configuration", "Konfiguration"));
    configuration.scope = "col";
    labels.append(configuration);
    for (let note = first; note <= lastNote; note++) {
      const header = element("th", String(note));
      header.scope = "col";
      labels.append(header);
    }
    head.replaceChildren(labels);
    body.replaceChildren();
    cells = [];
    focused = null;
    selected = null;
    inspector.hidden = true;
    const rows = document.createDocumentFragment();
    let populated = null;
    for (const [rowIndex, group] of configurations.entries()) {
      const row = element("tr");
      const heading = element("th");
      heading.scope = "row";
      heading.append(document.createTextNode(group.label),
        element("small", number.format(group.count), "sound-sampling-total"));
      heading.setAttribute("aria-label", group.label + " · " +
        t(`${number.format(group.count)} records across all notes`, `${number.format(group.count)} Einträge für alle Noten`));
      row.append(heading);
      const buttons = [];
      for (let note = first; note <= lastNote; note++) {
        const samples = group.byNote.get(note) || [];
        const flagged = samples.some(sample => sample.quality_notes.length);
        const td = element("td");
        const mark = flagged ? "!" : (samples.length === 1 ? "•" : samples.length ? number.format(samples.length) : "–");
        const button = element("button", mark);
        button.type = "button";
        button.tabIndex = -1;
        button.dataset.row = String(rowIndex);
        button.dataset.column = String(note - first);
        button.dataset.mark = flagged ? "note" : samples.length ? "record" : "absent";
        button.setAttribute("aria-controls", inspector.id);
        button.setAttribute("aria-pressed", "false");
        button.setAttribute("aria-label", [
          group.label, t("MIDI note ", "MIDI-Note ") + note,
          samples.length ? soundCount(samples.length)
            : t("No record in this edition", "Kein Eintrag in dieser Datenausgabe"),
          flagged ? t("Analysis note", "Analysevermerk") : null,
        ].filter(Boolean).join(" · "));
        button.addEventListener("focus", () => {
          if (focused) focused.tabIndex = -1;
          focused = button;
          focused.tabIndex = 0;
        });
        button.addEventListener("click", () => {
          inspector.hidden = false;
          selectCell(button, samples, group, note);
        });
        if (!populated && samples.length) populated = button;
        td.append(button);
        row.append(td);
        buttons.push(button);
      }
      cells.push(buttons);
      rows.append(row);
    }
    body.append(rows);
    focused = populated || cells[0][0];
    focused.tabIndex = 0;
  }

  function fitRanges() {
    const width = viewport.clientWidth;
    if (!width) return;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const targetWidth = matchMedia("(pointer: coarse)").matches ? 3 * rem : 1.9 * rem;
    const fit = Math.max(1, Math.min(notesPerPage, Math.floor((width - 8.5 * rem) / targetWidth)));
    if (fit === capacity) return;
    capacity = fit;
    const retained = ranges[Number(selector.value)]?.[0] ?? data.midi_notes[0];
    const first = data.midi_notes[0];
    const last = data.midi_notes.at(-1);
    ranges = [];
    const options = document.createDocumentFragment();
    for (let note = first; note <= last; note += capacity) {
      const end = Math.min(last, note + capacity - 1);
      const option = element("option", spanText(note, end));
      option.value = String(ranges.length);
      options.append(option);
      ranges.push([note, end]);
    }
    selector.replaceChildren(options);
    const active = Math.floor((retained - first) / capacity);
    selector.value = String(active);
    renderPage(active);
  }

  selector.addEventListener("change", () => renderPage(Number(selector.value)));
  keyboardGrid(table, () => cells);
  new ResizeObserver(fitRanges).observe(viewport);
  fitRanges();
}

export function mountSoundSampling(container, options) {
  const { lang, load, instrument, edition, compareURL } = options;
  const t = (en, de) => lang === "de" ? de : en;
  const panel = element("details", undefined, "sound-sampling");
  panel.id = "sound-sampling";
  panel.append(element("summary", t("Sound recording coverage", "Abdeckung der Klangaufnahmen")));
  const content = element("div", undefined, "sound-sampling-content");
  const matrix = element("div", undefined, "sound-sampling-data");
  if (compareURL) {
    const action = element("p");
    action.append(link(t("Compare with another instrument", "Mit einem anderen Instrument vergleichen"), compareURL));
    content.append(action);
  }
  content.append(matrix);
  panel.append(content);
  container.append(panel);
  let started = false;

  async function show() {
    if (!panel.open || started) return;
    started = true;
    const loading = element("p", t("Loading sound records…", "Klangaufnahmen werden geladen …"));
    loading.setAttribute("role", "status");
    matrix.replaceChildren(loading);
    try {
      const data = await load();
      validateSoundSampling(data, instrument, edition);
      matrix.replaceChildren();
      mountGrid(matrix, data, options);
    } catch {
      started = false;
      const retry = element("button", t("Try again", "Erneut versuchen"));
      retry.type = "button";
      retry.addEventListener("click", show);
      matrix.replaceChildren(
        element("p", t("Sound coverage is temporarily unavailable.", "Die Übersicht ist vorübergehend nicht verfügbar.")),
        retry,
      );
    }
  }

  panel.addEventListener("toggle", show);
  const openFromHash = () => {
    if (location.hash !== "#" + panel.id) return;
    panel.open = true;
    requestAnimationFrame(() => panel.scrollIntoView({ block: "start" }));
  };
  window.addEventListener("hashchange", openFromHash);
  openFromHash();
  return panel;
}

if (typeof document !== "undefined") {
  for (const mount of document.querySelectorAll("[data-sound-sampling]")) {
    const { soundSampling, soundInstrument, soundEdition, soundRecordBase, soundEvidenceBase, soundCompareUrl } = mount.dataset;
    mountSoundSampling(mount, {
      lang: document.documentElement.lang,
      load: async () => {
        const answer = await fetch(soundSampling, { mode: "same-origin", headers: { Accept: "application/json" } });
        if (!answer.ok) throw new Error("Sound sampling endpoint unavailable");
        return answer.json();
      },
      instrument: soundInstrument,
      edition: soundEdition,
      compareURL: soundCompareUrl,
      recordURL: id => soundRecordBase + encodeURIComponent(id),
      evidenceURL: id => soundEvidenceBase + encodeURIComponent(id),
    });
  }
}
