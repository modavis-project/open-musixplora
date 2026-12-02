"""Edition-specific filters for catalogue search."""

from html import escape

from catalogue import page_link

STATUS = {
    "master": ("Catalogue record", "Eigenständiger Eintrag"),
    "reference_only": ("Reference only", "Nur als Verweis überliefert"),
    "snapshot_reference": ("Reference from the July 2026 place retrieval", "Verweis aus dem Ortsabruf vom Juli 2026"),
}
PRESENCE = {
    "evidence": ("Source references", "Quellennachweise"),
    "identifiers": ("External identifiers", "Externe Kennungen"),
    "relationships": ("Relationships", "Beziehungen"),
    "statements": ("Recorded statements", "Überlieferte Angaben"),
}
BASIS = {
    "birth": ("Birth", "Geburt"),
    "death": ("Death", "Tod"),
    "first_mention": ("First documented mention", "Ersterwähnung"),
    "event_start": ("Start of an event", "Beginn eines Ereignisses"),
    "manufacture": ("Start of a linked manufacture event", "Beginn eines verknüpften Herstellungsereignisses"),
}
MATCH = {
    "overlap": ("Include partial overlaps", "Teilweise Überschneidungen einschließen"),
    "within": ("Wholly within the range", "Vollständig im Zeitraum"),
    "bounded": ("With complete date bounds", "Mit vollständigen Datierungsgrenzen"),
    "unbounded": ("Without complete date bounds", "Ohne vollständige Datierungsgrenzen"),
}
SORT = {"relevance": ("Catalogue order", "Katalogreihenfolge"),
        "name": ("Name or title A–Z", "Name oder Titel A–Z"),
        "id": ("Original ID", "Originalkennung")}
INSTRUMENT = {
    "keys": ("Keys", "Tasten"),
    "manuals": ("Manuals", "Manuale"),
    "registers": ("Registers", "Register"),
}
IDENTIFIERS = {"gnd": "GND", "wikidata": "Wikidata", "viaf": "VIAF",
               "isni": "ISNI", "lccn": "LCCN", "orcid": "ORCID", "rism": "RISM",
               "catalogue_number": "Catalogue number"}
BASE_FIELDS = ("q", "type", "field", "concept", "concepts", "wording",
               "sampling", "match", "exact", "release", "supplement", "limit")
ADVANCED_FIELDS = (
    "status", "identifier_scheme", "has", "place", "place_role", "sort",
    "date_basis", "year_from", "year_to", "date_match",
    *(f"{key}_{edge}" for key in INSTRUMENT for edge in ("min", "max")),
)


def localized(lang, pair):
    return pair[1] if lang == "de" else pair[0]


def status_label(lang, status):
    return localized(lang, STATUS.get(status, ("", "")))


def scheme_label(scheme):
    label = IDENTIFIERS.get(scheme.casefold())
    if label and scheme != label and scheme != scheme.lower():
        return f"{label} ({scheme})"
    return label or scheme.replace("_", " ")


def _esc(value):
    return escape(str(value), quote=True)


def _hidden(query, keys):
    return "".join(f'<input type="hidden" name="{key}" value="{_esc(query[key])}">'
                   for key in keys if query.get(key))


def _select(name, title, choices, selected):
    options = "".join(
        f'<option value="{_esc(key)}"{" selected" if key == selected else ""}>{_esc(label)}</option>'
        for key, label in choices
    )
    return f'<label>{_esc(title)}<select name="{name}">{options}</select></label>'


def _num(name, title, value, *, minimum, maximum=None):
    upper = f' max="{maximum}"' if maximum is not None else ""
    return (f'<label>{_esc(title)}<input type="number" name="{name}" inputmode="numeric"'
            f' min="{minimum}"{upper} step="1" value="{_esc(value)}"></label>')


def _role_name(lang, role):
    labels = role.get("labels", {})
    return labels.get(lang) or labels.get("en") or labels.get("de") or role["code"]


def render(lang, query, options):
    t = lambda en, de: localized(lang, (en, de))
    path = "/" + lang + "/search"
    base = {k: query[k] for k in BASE_FIELDS if query.get(k)}
    active = {k: query[k] for k in ADVANCED_FIELDS if query.get(k)}
    if active.get("sort") == "relevance":
        del active["sort"]
    place_options = options.get("places", ())
    presence = set(query.get("has", "").split(","))
    chips = []

    def chip(text, without, **replacement):
        target = {k: v for k, v in query.items() if k not in (*without, "cursor")}
        target.update(replacement)
        href = page_link(path, target)
        chips.append(f'<li><a href="{_esc(href)}" aria-label="{_esc(t("Remove filter", "Filter entfernen") + " · " + text)}">'
                     f'{_esc(text)} ×</a></li>')

    if status := query.get("status"):
        chip(status_label(lang, status), ("status",))
    if scheme := query.get("identifier_scheme"):
        chip(t("Identifier", "Kennung") + " · " + scheme_label(scheme), ("identifier_scheme",))
    for key, labels in PRESENCE.items():
        if key in presence:
            chip(localized(lang, labels), ("has",), has=",".join(sorted(presence - {key})))
    if selected_place := query.get("place"):
        found = next((entry for entry in place_options if entry["id"] == selected_place), None)
        label = found["label"] if found else selected_place
        if code := query.get("place_role"):
            role = next((entry for entry in found["roles"] if entry["code"] == code), None) if found else None
            label += " · " + (_role_name(lang, role) if role else code)
        chip(label, ("place", "place_role"))
    if basis := query.get("date_basis"):
        when = (query.get("year_from"), query.get("year_to"))
        label = localized(lang, BASIS[basis])
        if any(when):
            label += " · " + "–".join(str(year) if year else "…" for year in when)
        if mode := query.get("date_match"):
            label += " · " + localized(lang, MATCH[mode])
        chip(label, ("date_basis", "year_from", "year_to", "date_match"))
    for key, labels in INSTRUMENT.items():
        low, high = query.get(key + "_min"), query.get(key + "_max")
        if low is not None or high is not None:
            text = localized(lang, labels) + " · "
            text += f"{low if low is not None else '…'}–{high if high is not None else '…'}"
            chip(text, (key + "_min", key + "_max"))
    if sort := active.get("sort"):
        chip(localized(lang, SORT[sort]), ("sort",))

    statuses = [("", t("Any record status", "Alle Erschließungsstände"))]
    statuses += [(key, status_label(lang, key)) for key in options["statuses"]]
    schemes = [("", t("Any identifier scheme", "Alle Kennungssysteme"))]
    identifier_schemes = options["identifier_schemes"]
    label_counts = {}
    for name in identifier_schemes:
        label = scheme_label(name)
        label_counts[label] = label_counts.get(label, 0) + 1
    for name in identifier_schemes:
        label = scheme_label(name)
        schemes.append((name, f"{label} ({name})" if label_counts[label] > 1 and name != label else label))
    ordered = [("", localized(lang, SORT["relevance"]))]
    ordered += [(key, localized(lang, SORT[key])) for key in ("name", "id")]

    record = _select("status", t("Record status", "Erschließungsstand"), statuses, query.get("status", ""))
    record += _select("identifier_scheme", t("Identifier scheme", "Kennungssystem"), schemes,
                      query.get("identifier_scheme", ""))
    record += _select("sort", t("Sort within each record type", "Sortierung je Eintragsart"), ordered,
                      active.get("sort", ""))
    checks = "".join(
        f'<label><input type="checkbox" name="has_{key}" value="1"{" checked" if key in presence else ""}>'
        f' {_esc(localized(lang, PRESENCE[key]))}</label>'
        for key in options["presence"]
    )
    record += '<div class="advanced-checks"><strong>' + t("Must include", "Erforderliche Angaben") + "</strong>" + checks + "</div>"

    basis_options = [("", t("Any date", "Beliebige Datierung"))]
    basis_options += [(k, localized(lang, label)) for k, label in BASIS.items() if k in options.get("date_bases", BASIS)]
    dates = _select("date_basis", t("Date field", "Datierungsfeld"), basis_options, query.get("date_basis", ""))
    dates += _select("date_match", t("Date match", "Datumsabgleich"),
                     [("", t("Default match", "Standardabgleich")), *((k, localized(lang, label)) for k, label in MATCH.items())],
                     query.get("date_match", ""))
    dates += '<div class="advanced-range">' + _num("year_from", t("First year", "Erstes Jahr"),
        query.get("year_from", ""), minimum=1, maximum=9999)
    dates += _num("year_to", t("Last year", "Letztes Jahr"), query.get("year_to", ""), minimum=1, maximum=9999) + "</div>"
    dates += '<small>' + t("Year filters use published date bounds.", "Jahresfilter verwenden die veröffentlichten Datierungsgrenzen.") + "</small>"

    choices = [("", t("Any place", "Alle Orte")), *((p["id"], p["label"]) for p in place_options)]
    places = _select("place", t("Recorded place", "Überlieferter Ort"), choices, query.get("place", ""))
    roles = {role["code"]: role for place in place_options for role in place["roles"]}
    choices = [("", t("Any place role", "Alle Ortsbezüge"))]
    choices += [(code, _role_name(lang, role)) for code, role in sorted(roles.items())]
    places += _select("place_role", t("Place role", "Ortsbezug"), choices, query.get("place_role", ""))
    places += '<small>' + t("This filter covers the separately preserved Leipzig place retrieval of July 2026.",
                             "Dieser Filter bezieht sich auf den separat überlieferten Leipziger Ortsabruf vom Juli 2026.") + "</small>"

    measurements = ""
    for key, label in INSTRUMENT.items():
        if key not in options.get("measurements", INSTRUMENT):
            continue
        title = localized(lang, label)
        measurements += '<div class="advanced-range">'
        measurements += _num(key + "_min", title + " · " + t("minimum", "Minimum"), query.get(key + "_min", ""), minimum=0, maximum=9999)
        measurements += _num(key + "_max", title + " · " + t("maximum", "Maximum"), query.get(key + "_max", ""), minimum=0, maximum=9999)
        measurements += "</div>"

    vocabulary = _select("match", t("Combine controlled concepts", "Kontrollierte Begriffe kombinieren"), [
        ("", t("Alternatives within a vocabulary", "Alternativen innerhalb eines Vokabulars")),
        ("all", t("Require all selected concepts", "Alle ausgewählten Begriffe verlangen")),
    ], query.get("match", ""))
    lookup = (
        '<div class="advanced-concept" data-vocabulary-picker hidden><label>' + t("Find a controlled concept", "Kontrollierten Begriff suchen")
        + '<input type="search" autocomplete="off" maxlength="100" placeholder="'+ t("Name of the concept", "Bezeichnung des Begriffs") +'"></label>'
        '<ul hidden data-vocabulary-results></ul><span class="meta" role="status" data-vocabulary-status></span></div>'
    )
    sections = [
        (t("Records and evidence", "Einträge und Nachweise"), record),
        (t("Dates", "Datierungen"), dates if options.get("structured") else ""),
        (t("Place associations", "Ortsbezüge"), places if place_options else ""),
        (t("Instrument measurements", "Instrumentenmerkmale"), measurements if options.get("structured") else ""),
        (t("Vocabulary", "Vokabular"), vocabulary + lookup),
    ]
    fields = "".join(f'<fieldset><legend>{title}</legend>{fields}</fieldset>' for title, fields in sections if fields)
    options_html = '<ul class="search-active" aria-label="' + t("Active advanced filters", "Aktive erweiterte Filter") + '">' + "".join(chips) + "</ul>" if chips else ""
    reset = page_link(path, base)
    summary = t("Advanced filters", "Erweiterte Filter")
    return (
        options_html + f'<details class="advanced-search"{" open" if chips else ""}><summary>{summary}</summary>'
        f'<form action="{path}" method="get" data-advanced-search>'
        + _hidden(query, (key for key in BASE_FIELDS if key != "match"))
        + '<div class="advanced-fields">' + fields + '</div><div class="advanced-actions">'
        + '<button type="submit">' + t("Apply filters", "Filter anwenden") + '</button>'
        + f'<a href="{_esc(reset)}">' + t("Clear advanced filters", "Erweiterte Filter zurücksetzen")
        + '</a></div></form></details>'
    )
