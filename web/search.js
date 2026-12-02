"use strict";

(() => {
    const german = document.documentElement.lang === "de";
    const t = (english, deutsch) => german ? deutsch : english;

    // Cancel immediately when the input changes, including during the debounce interval.
    function delayedRequest(delay) {
        let timer;
        let controller;
        function cancel() {
            clearTimeout(timer);
            controller?.abort();
        }
        return {
            cancel,
            run(callback, wait = delay) {
                cancel();
                controller = new AbortController();
                const { signal } = controller;
                timer = setTimeout(() => callback(signal), wait);
            }
        };
    }

    function formUrl(form) {
        const url = new URL(form.action);
        const params = new URLSearchParams(new FormData(form));
        for (const [name, value] of params) {
            if (value !== "") url.searchParams.set(name, value);
        }
        return url;
    }

    function announcer(form) {
        const status = document.createElement("span");
        status.className = "visually-hidden";
        status.setAttribute("role", "status");
        form.after(status);
        return status;
    }

    function catalogue(form, index) {
        const input = form.elements.q;
        const panel = form.querySelector("[data-suggestions]");
        if (!input || !panel) return;
        const list = document.createElement("ul");
        list.id = "catalogue-suggestions-" + index;
        list.setAttribute("role", "listbox");
        list.setAttribute("aria-label", t("Search suggestions", "Suchvorschläge"));
        panel.append(list);
        input.setAttribute("role", "combobox");
        input.setAttribute("aria-autocomplete", "list");
        input.setAttribute("aria-expanded", "false");
        input.setAttribute("aria-controls", list.id);

        const status = announcer(form);
        const pending = delayedRequest(220);
        let selected = -1;
        let choices = [];
        let composing = false;

        function close() {
            pending.cancel();
            selected = -1;
            choices = [];
            input.removeAttribute("aria-activedescendant");
            input.setAttribute("aria-expanded", "false");
            panel.hidden = true;
            panel.classList.remove("opens-above");
            list.replaceChildren();
            status.textContent = "";
        }

        function positionPanel() {
            if (panel.hidden) return;
            const rect = input.getBoundingClientRect();
            const viewport = window.visualViewport;
            const top = viewport?.offsetTop ?? 0;
            const bottom = top + (viewport?.height ?? window.innerHeight);
            const below = bottom - rect.bottom;
            panel.classList.toggle("opens-above", below < 180 && rect.top - top > below);
        }

        function suggest() {
            close();
            if (composing || input.value.trim().length < 2) return;
            const url = formUrl(form);
            url.pathname = url.pathname.replace(/\/$/, "") + "/suggestions";
            pending.run(async signal => {
                try {
                    const response = await fetch(url, { signal, headers: { Accept: "application/json" } });
                    if (!response.ok) return;
                    const data = await response.json();
                    if (signal.aborted || document.activeElement !== input) return;
                    const groups = [
                        [t("Records", "Einträge"), data.items ?? [], false],
                        [t("Vocabulary", "Vokabular"), data.concepts ?? [], true],
                    ];
                    for (const [heading, rows, vocabulary] of groups) {
                        if (!rows.length) continue;
                        const group = document.createElement("li");
                        group.setAttribute("role", "group");
                        group.setAttribute("aria-label", heading);
                        const title = document.createElement("span");
                        title.className = "suggestion-group-title";
                        title.textContent = heading;
                        title.setAttribute("aria-hidden", "true");
                        const options = document.createElement("ul");
                        options.setAttribute("role", "presentation");
                        for (const row of rows) {
                            const href = new URL(row.href, location.href);
                            if (href.origin !== location.origin) continue;
                            const item = document.createElement("li");
                            item.setAttribute("role", "presentation");
                            const option = document.createElement("a");
                            option.id = list.id + "-" + choices.length;
                            option.href = href.href;
                            option.setAttribute("role", "option");
                            option.setAttribute("aria-selected", "false");
                            option.tabIndex = -1;
                            const label = document.createElement("span");
                            label.className = "suggestion-title";
                            label.textContent = row.label;
                            option.append(label);
                            const detail = document.createElement("small");
                            detail.textContent = vocabulary
                                ? row.type_label + t(" · Add filter", " · Als Filter verwenden")
                                : row.type_label + " · " + row.id;
                            option.append(detail);
                            item.append(option);
                            options.append(item);
                            choices.push(option);
                        }
                        if (options.childElementCount) {
                            group.append(title, options);
                            list.append(group);
                        }
                    }
                    const n = choices.length;
                    status.textContent = n === 0 ? t("No suggestions.", "Keine Vorschläge.")
                        : n === 1 ? t("1 suggestion.", "1 Vorschlag.")
                        : n + t(" suggestions.", " Vorschläge.");
                    panel.hidden = !n;
                    positionPanel();
                    input.setAttribute("aria-expanded", String(Boolean(n)));
                } catch {
                    if (!signal.aborted) close();
                }
            });
        }

        function activate(position) {
            if (selected >= 0) choices[selected].setAttribute("aria-selected", "false");
            selected = position;
            choices[selected].setAttribute("aria-selected", "true");
            input.setAttribute("aria-activedescendant", choices[selected].id);
            choices[selected].scrollIntoView({ block: "nearest" });
        }

        input.addEventListener("input", event => { if (!event.isComposing) suggest(); });
        input.addEventListener("compositionstart", () => { composing = true; close(); });
        input.addEventListener("compositionend", () => { composing = false; suggest(); });
        input.addEventListener("keydown", event => {
            if (composing || event.isComposing) return;
            if (event.key === "Escape") {
                if (!panel.hidden) event.preventDefault();
                close();
            } else if (event.key === "Tab") {
                close();
            } else if (choices.length && ["ArrowDown", "ArrowUp"].includes(event.key)) {
                event.preventDefault();
                const next = event.key === "ArrowDown" ? selected + 1
                    : selected < 0 ? choices.length - 1 : selected - 1;
                activate((next + choices.length) % choices.length);
            } else if (event.key === "Enter" && selected >= 0) {
                event.preventDefault();
                choices[selected].click();
            }
        });
        form.addEventListener("change", event => { if (event.target !== input) close(); });
        form.addEventListener("submit", close);
        form.addEventListener("focusout", event => {
            if (event.relatedTarget && !panel.contains(event.relatedTarget) && event.relatedTarget !== input) close();
        });
        document.addEventListener("pointerdown", event => {
            if (event.target !== input && !panel.contains(event.target)) close();
        });
        // Keep text focus during a mouse selection. Native links retain their context menu.
        list.addEventListener("mousedown", event => {
            if (event.button === 0) event.preventDefault();
        });
        window.addEventListener("resize", positionPanel);
        window.addEventListener("scroll", positionPanel, { passive: true });
        window.visualViewport?.addEventListener("resize", positionPanel);
        window.visualViewport?.addEventListener("scroll", positionPanel);
        window.addEventListener("pagehide", close);
    }

    function vocabulary(form) {
        const region = document.getElementById("vocab-results");
        if (!region) return;
        const input = form.elements.q;
        const scheme = form.elements.scheme;
        const status = announcer(form);
        const pending = delayedRequest(160);
        let editing = false;
        let composing = false;

        function setLinks(url) {
            const links = document.querySelectorAll("a.switch, link[rel=canonical], link[rel=alternate][hreflang]");
            for (const link of links) {
                const destination = new URL(link.href);
                destination.search = url.search;
                link.href = destination.href;
            }
        }

        function refresh(url, fromHistory = false) {
            region.setAttribute("aria-busy", "true");
            const fragment = new URL(url);
            fragment.pathname = fragment.pathname.replace(/\/$/, "") + "/results";
            pending.run(async signal => {
                try {
                    const response = await fetch(fragment, { signal, headers: { Accept: "text/html" } });
                    if (!response.ok) throw new Error();
                    const parsed = new DOMParser().parseFromString(await response.text(), "text/html");
                    const results = parsed.getElementById("vocab-results");
                    if (!results) throw new Error();
                    if (signal.aborted) return;
                    region.replaceChildren(...results.childNodes);
                    region.hidden = false;
                    status.className = "visually-hidden";
                    status.textContent = region.querySelector("[data-vocab-count]").textContent;
                    if (!fromHistory && url.href !== location.href) {
                        if (editing) history.replaceState(null, "", url);
                        else history.pushState(null, "", url);
                        editing = true;
                    }
                    setLinks(url);
                } catch {
                    if (signal.aborted) return;
                    region.hidden = true;
                    status.className = "meta";
                    status.textContent = t("Use Search to load the results.", "Bitte wählen Sie „Suchen“, um die Treffer zu laden.");
                } finally {
                    if (!signal.aborted) region.removeAttribute("aria-busy");
                }
            }, fromHistory ? 0 : undefined);
        }

        function restore() {
            const url = new URL(location.href);
            input.value = url.searchParams.get("q") || "";
            scheme.value = url.searchParams.get("scheme") || "";
            editing = false;
            refresh(url, true);
        }

        input.addEventListener("input", event => { if (!composing && !event.isComposing) refresh(formUrl(form)); });
        input.addEventListener("compositionstart", () => { composing = true; pending.cancel(); region.removeAttribute("aria-busy"); });
        input.addEventListener("compositionend", () => { composing = false; refresh(formUrl(form)); });
        scheme.addEventListener("change", () => refresh(formUrl(form)));
        form.addEventListener("submit", pending.cancel);
        window.addEventListener("popstate", restore);
        window.addEventListener("pagehide", pending.cancel);
        window.addEventListener("pageshow", event => { if (event.persisted) restore(); });
    }

    if ("fetch" in window && "AbortController" in window) {
        document.querySelectorAll("form[data-catalogue-search]").forEach(catalogue);
        document.querySelectorAll("form[data-vocab-search]").forEach(vocabulary);
    }
})();
