"use strict";

(() => {
  const german = document.documentElement.lang === "de";
  const t = (en, de) => german ? de : en;
  for (const form of document.querySelectorAll("[data-advanced-search]")) {
    const field = name => form.elements.namedItem(name);
    const basis = field("date_basis"), mode = field("date_match");
    if (basis && mode) {
      const setDateAvailability = () => {
        mode.disabled = !basis.value;
        const ranged = basis.value && !["bounded", "unbounded"].includes(mode.value);
        for (const name of ["year_from", "year_to"]) field(name).disabled = !ranged;
      };
      basis.addEventListener("change", setDateAvailability);
      mode.addEventListener("change", setDateAvailability);
      setDateAvailability();
    }
    const place = field("place"), role = field("place_role");
    if (place && role) {
      const sync = () => { role.disabled = !place.value; };
      place.addEventListener("change", sync);
      sync();
    }

    const picker = form.querySelector("[data-vocabulary-picker]");
    if (!picker) continue;
    picker.hidden = false;
    const input = picker.querySelector("input[type=search]");
    const list = picker.querySelector("[data-vocabulary-results]");
    const status = picker.querySelector("[data-vocabulary-status]");
    const previous = field("concept");
    const selected = new Set((field("concepts")?.value || previous?.value || "").split(",").filter(Boolean));
    const additions = new Map();
    let packed = field("concepts");
    const added = document.createElement("ul");
    added.className = "advanced-added";
    added.hidden = true;
    picker.append(added);
    let timer, controller;

    function close() {
      clearTimeout(timer);
      controller?.abort();
      list.replaceChildren();
      list.hidden = true;
    }
    function save() {
      if (!packed) {
        packed = document.createElement("input");
        packed.type = "hidden";
        packed.name = "concepts";
        form.append(packed);
      }
      previous?.remove();
      packed.value = [...selected].sort().join(",");
      added.replaceChildren();
      for (const [id, label] of additions) {
        const item = document.createElement("li");
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = label + " ×";
        remove.setAttribute("aria-label", t("Remove ", "Entfernen: ") + label);
        remove.addEventListener("click", () => {
          selected.delete(id);
          additions.delete(id);
          save();
          input.focus();
        });
        item.append(remove);
        added.append(item);
      }
      added.hidden = !additions.size;
    }
    function choose(item) {
      if (selected.has(item.id)) {
        status.textContent = t("This concept is already selected.", "Dieser Begriff ist bereits ausgewählt.");
      } else if (selected.size >= 6) {
        status.textContent = t("You can combine up to six concepts.", "Sie können bis zu sechs Begriffe kombinieren.");
      } else {
        selected.add(item.id);
        additions.set(item.id, item.label);
        save();
        status.textContent = t("Concept added. Apply filters to update results.", "Begriff hinzugefügt. Wenden Sie die Filter an.");
      }
      close();
      input.value = "";
      input.focus();
    }
    input.addEventListener("input", () => {
      close();
      status.textContent = "";
      const q = input.value.trim();
      if (q.length < 2) return;
      controller = new AbortController();
      const signal = controller.signal;
      timer = setTimeout(async () => {
        try {
          const url = new URL(form.action);
          url.pathname += "/suggestions";
          url.search = new URLSearchParams({q}).toString();
          const response = await fetch(url, {signal});
          if (!response.ok) throw Error("Vocabulary lookup failed");
          const {concepts} = await response.json();
          if (signal.aborted) return;
          if (!concepts.length) {
            status.textContent = t("No matching concepts.", "Keine passenden Begriffe.");
            return;
          }
          for (const concept of concepts) {
            const item = document.createElement("li");
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = concept.label + " · " + concept.type_label;
            button.addEventListener("click", () => choose(concept));
            item.append(button);
            list.append(item);
          }
          list.hidden = false;
          status.textContent = t("Choose a suggested concept.", "Wählen Sie einen Begriff aus den Vorschlägen.");
        } catch {
          if (!signal.aborted) status.textContent = t("Vocabulary search unavailable.", "Die Begriffssuche ist derzeit nicht erreichbar.");
        }
      }, 180);
    });
    picker.addEventListener("focusout", event => {
      if (!picker.contains(event.relatedTarget)) close();
    });
    picker.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        close();
        input.focus();
      } else if (event.key === "ArrowDown" && event.target === input && !list.hidden) {
        event.preventDefault();
        list.querySelector("button")?.focus();
      } else if (event.key === "Enter" && event.target === input && !list.hidden) {
        event.preventDefault();
        list.querySelector("button")?.click();
      }
    });
  }
})();
