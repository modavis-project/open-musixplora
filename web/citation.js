"use strict";

document.querySelectorAll("[data-copy-citation]").forEach(button => {
    const box = button.closest(".citation-body");
    const citation = box.querySelector("[data-citation-text]");
    const status = box.querySelector("[data-copy-status]");
    const de = document.documentElement.lang === "de";
    button.hidden = false;
    button.addEventListener("click", async () => {
        try {
            await navigator.clipboard.writeText(citation.textContent.trim());
            status.textContent = de ? "Zitierangabe kopiert." : "Citation copied.";
        } catch {
            const range = document.createRange();
            range.selectNodeContents(citation);
            const selection = window.getSelection();
            selection.removeAllRanges();
            selection.addRange(range);
            status.textContent = de
                ? "Die Zitierangabe ist markiert. Kopieren Sie sie über das Menü Ihres Browsers."
                : "The citation is selected. Use your browser’s Copy command.";
        }
    });
});
