"use strict";

(() => {
  const german = document.documentElement.lang === "de";
  const t = (en, de) => german ? de : en;
  const number = new Intl.NumberFormat(german ? "de-DE" : "en-GB");
  const groups = [
    ["record_statuses", t("Record status", "Erschließungsstand"), {
      master: t("Catalogue record", "Eigenständiger Eintrag"),
      reference_only: t("Reference only", "Nur als Verweis überliefert"),
      snapshot_reference: t("Reference only in the July place retrieval", "Verweis aus dem Ortsabruf vom Juli"),
    }],
    ["records_with", t("Records with at least one", "Einträge mit Angaben der jeweiligen Art"), {
      evidence: t("Source reference", "Quellennachweis"),
      identifiers: t("External identifier", "Externe Kennung"),
      relationships: t("Relationship", "Beziehung"),
      statements: t("Recorded statement", "Überlieferte Aussage"),
    }],
    ["profile_dates", t("Date statements on the selected records", "Datierungen in den ausgewählten Einträgen"), {
      bounded: t("At least one date with two published bounds", "Mindestens eine Datierung mit zwei veröffentlichten Grenzen"),
      partial: t("Date statements without two bounds", "Datierungen ohne zwei Grenzen"),
      undated: t("No recorded date statement", "Keine Datierung überliefert"),
    }],
  ];

  function node(tag, text) {
    const result = document.createElement(tag);
    if (text !== undefined) result.textContent = text;
    return result;
  }

  function render(out, data) {
    out.replaceChildren();
    if (!data.coverage) {
      out.append(node("p", t("Narrow the search to inspect its coverage.", "Grenzen Sie die Suche ein, um die Überlieferung zu prüfen.")));
      return;
    }
    const total = number.format(data.record_total);
    out.append(node("p", t(`Selected records · ${total}`, `Einträge in der Auswahl · ${total}`)));
    const content = node("div");
    content.className = "selection-coverage-groups";
    for (const [key, heading, labels] of groups) {
      const block = node("section");
      block.append(node("h3", heading));
      const counts = node("dl");
      for (const [status, label] of Object.entries(labels)) {
        const row = node("div");
        row.append(node("dt", label), node("dd", number.format(data.coverage[key][status] || 0)));
        counts.append(row);
      }
      block.append(counts);
      content.append(block);
    }
    out.append(content, node("p", t("Counts refer to the statements accessible in this data edition.",
      "Die Zahlen beziehen sich auf die Angaben, die in dieser Datenausgabe zugänglich sind.")));
  }

  for (const panel of document.querySelectorAll("[data-selection-coverage]")) {
    const out = panel.querySelector("[data-coverage-results]");
    if (!out) continue;
    let loaded = false;
    async function load() {
      if (!panel.open || loaded) return;
      loaded = true;
      out.textContent = t("Loading coverage…", "Überlieferungsstatistik wird geladen …");
      try {
        const response = await fetch(panel.dataset.selectionCoverage);
        if (!response.ok) throw new Error(response.status);
        out.removeAttribute("role");
        render(out, await response.json());
      } catch {
        out.setAttribute("role", "status");
        out.textContent = t("Coverage is temporarily unavailable. Reopen this panel to retry.",
          "Die Überlieferungsstatistik ist vorübergehend nicht verfügbar. Öffnen Sie diesen Abschnitt erneut.");
        loaded = false;
      }
    }
    panel.addEventListener("toggle", load);
    if (panel.open) load();
  }
})();
