"use strict";

const de = document.documentElement.lang === "de";
const translate = (en, german) => de ? german : en;

for (const container of document.querySelectorAll("[data-pick-controls]")) {
  const toggle = container.querySelector("[data-pick-toggle]");
  const action = container.querySelector("[data-pick-compare]");
  const status = container.querySelector("[data-pick-status]");
  const rows = document.querySelectorAll(".result-group [data-record-id]");
  const allowed = value => typeof value === "string" && value.length > 0 && value.length <= 250
    && !/[\u0000-\u001f]/u.test(value);
  const hashKey = "#compare=";
  function fromHash() {
    if (!location.hash.startsWith(hashKey)) return [];
    try {
      const value = JSON.parse(decodeURIComponent(location.hash.slice(hashKey.length)));
      return Array.isArray(value) ? [...new Set(value.filter(allowed))].slice(0, 4) : [];
    } catch {
      return [];
    }
  }
  const selected = new Set(fromHash());
  const disclosure = container.closest("details[data-search-research]");
  if (selected.size && disclosure) disclosure.open = true;
  let picking = selected.size > 0;
  const inputs = [];
  for (const row of rows) {
    const key = row.dataset.recordId;
    const check = document.createElement("input");
    check.type = "checkbox";
    check.className = "research-pick";
    check.setAttribute("aria-label", translate("Select for comparison", "Zum Vergleich auswählen")
      + " · " + (row.dataset.recordLabel || key) + " · " + key);
    check.addEventListener("change", () => {
      if (check.checked) selected.add(key);
      else selected.delete(key);
      update(true);
    });
    row.prepend(check);
    inputs.push([key, check]);
  }
  function update(remember = false) {
    container.hidden = !inputs.length;
    toggle.setAttribute("aria-pressed", String(picking));
    toggle.textContent = picking
      ? translate("Clear selection", "Auswahl aufheben")
      : translate("Select records to compare", "Einträge zum Vergleich auswählen");
    for (const [key, check] of inputs) {
      check.hidden = !picking;
      check.checked = selected.has(key);
      check.disabled = selected.size >= 4 && !check.checked;
    }
    action.hidden = !picking || selected.size < 2;
    const url = new URL(container.dataset.comparePath, location.origin);
    [...selected].forEach((key, i) => url.searchParams.set("id" + (i + 1), key));
    action.href = url.href;
    status.textContent = picking ? translate(selected.size + " of 4 selected", selected.size + " von 4 ausgewählt") : "";
    if (remember) {
      const here = new URL(location.href);
      if (selected.size) here.hash = hashKey + encodeURIComponent(JSON.stringify([...selected]));
      else if (here.hash.startsWith(hashKey)) here.hash = "";
      history.replaceState(history.state, "", here.href);
    }
  }
  toggle.addEventListener("click", () => {
    picking = !picking;
    if (!picking) selected.clear();
    update(true);
  });
  document.addEventListener("click", event => {
    const link = event.target.closest("a");
    if (!link || !selected.size || !location.hash.startsWith(hashKey)) return;
    const target = new URL(link.href, location.href);
    if (target.origin === location.origin && target.pathname === location.pathname && target.search) {
      target.hash = location.hash;
      link.href = target.href;
    }
  });
  for (const form of document.querySelectorAll("form")) {
    form.addEventListener("submit", () => {
      if (selected.size && location.hash.startsWith(hashKey)) {
        const target = new URL(form.action);
        if (target.origin === location.origin && target.pathname === location.pathname) {
          target.hash = location.hash;
          form.action = target.href;
        }
      }
    });
  }
  update();
}

for (const root of document.querySelectorAll("[data-comparison]")) {
  const toggle = root.querySelector("[data-differences]");
  if (!toggle) continue;
  toggle.parentElement.hidden = false;
  const update = () => {
    for (const group of root.querySelectorAll(".compare-group")) {
      const rows = [...group.querySelectorAll("tbody tr")];
      for (const row of rows) row.hidden = toggle.checked && row.hasAttribute("data-equal");
      const none = rows.every(row => row.hidden);
      group.querySelector(".compare-scroll").hidden = none;
      group.querySelector(".compare-equal-note").hidden = !none;
    }
  };
  toggle.addEventListener("change", update);
  update();
}
