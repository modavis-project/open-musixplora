"use strict";

for (const panel of document.querySelectorAll("[data-event-cohort]")) {
  const form = panel.querySelector("form");
  const dateMatch = form.elements.date_match;
  const updateRange = () => {
    const undated = dateMatch.value === "unbounded";
    form.elements.year_from.disabled = undated;
    form.elements.year_to.disabled = undated;
  };
  dateMatch.addEventListener("change", updateRange);
  updateRange();

  const input = form.elements.actor;
  const picker = input.closest(".event-actor-control");
  const options = picker.querySelector(".event-actor-suggestions");
  const updates = picker.querySelector(".event-actor-updates");
  const german = panel.lang === "de";
  let debounce, request;

  function clear() {
    clearTimeout(debounce);
    request?.abort();
    options.replaceChildren();
    options.hidden = true;
    updates.textContent = "";
  }

  function choose(item) {
    input.value = item.id;
    clear();
    updates.textContent = item.label;
    input.focus();
  }

  async function suggest(q) {
    request = new AbortController();
    const signal = request.signal;
    try {
      const matches = await Promise.all(["Person", "Organization"].map(async type => {
        const params = new URLSearchParams({ q, type, limit: 3 });
        const response = await fetch(panel.dataset.searchApi + "?" + params, {
          headers: { "Accept": "application/json" }, signal,
        });
        if (!response.ok) throw Error("Actor search unavailable");
        return (await response.json()).items;
      }));
      if (signal.aborted) return;
      const results = matches.flat();
      const exactFirst = results.sort((a, b) => Number(b.id === q) - Number(a.id === q));
      for (const item of exactFirst) {
        const li = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = item.label + " · " + item.id;
        button.addEventListener("click", () => choose(item));
        li.append(button);
        options.append(li);
      }
      options.hidden = exactFirst.length === 0;
      if (exactFirst.length) {
        updates.textContent = german ? "Suchvorschläge verfügbar" : "Search suggestions available";
      }
    } catch {
      // Exact ID entry continues to work during a failed autocomplete request.
    }
  }

  input.addEventListener("input", () => {
    clear();
    picker.querySelector(".event-selected-actor")?.remove();
    const q = input.value.trim();
    if (q.length >= 2) debounce = setTimeout(() => suggest(q), 220);
  });
  picker.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !options.hidden) {
      event.preventDefault();
      clear();
      input.focus();
    }
  });
  picker.addEventListener("focusout", (event) => {
    if (!picker.contains(event.relatedTarget)) clear();
  });
}
