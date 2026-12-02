"use strict";

for (const chart of document.querySelectorAll(".place-viz")) {
  const control = chart.querySelector(".place-viz__control");
  const select = control.querySelector("select");
  const panels = chart.querySelectorAll("[data-place-role]");
  const showRole = () => {
    for (const panel of panels) {
      const current = panel.dataset.placeRole === select.value;
      panel.hidden = !current;
      panel.open = current;
    }
  };
  for (const panel of panels) panel.querySelector("summary").hidden = true;
  showRole();
  select.addEventListener("change", showRole);
  control.hidden = false;
}
