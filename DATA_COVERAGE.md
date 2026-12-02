# Catalogue coverage

The cutoff for the original Leipzig musiXplora data in Edition 1 is **13 July 2026**. Edition 1 has the official release date **1 December 2026**. The cutoff applies to the source dataset. Later editorial annotations, Navigator reconciliation and technical package dates are documented separately.

A release describes the retained musiXplora export. Its scope is recorded by source hashes, original row positions, and a separate hash of the projection and vocabulary. Each original identity has a status. A master record has an entity entry in the retained catalogue. A reference-only identity occurs as a target or subject elsewhere in the export.

## Published records

| Record or assertion | Public fields and interpretation |
| --- | --- |
| People | Given and family names, original order, name type, birth, death, first and last mentions, source date expressions, precision, and documented bounds. Music occupations, other occupations, sectors, recorded nationality and religious affiliation retain their dictionary references. |
| Historical titles | F34 is a quoted catalogue expression. Each occurrence retains the source ordering value and exact Unicode string, including original markup escapes. An English heading can accompany the original expression. |
| Places | Original names, recorded language codes and name types, catalogue place classifications, recorded coordinates, and public reference links. A name in a place statement does not establish the identity of a geographical entity on its own. |
| Organizations | Names, recorded foundation and closure dates, alternate date bounds, organizational activities in their source order, descriptions, supplementary catalogue labels, chronologies, and bibliographic references. A term describing a firm's business is an activity of the organization. |
| Objects | Titles, work forms, recorded condition, named properties, values, units, original sequence, and event context. |
| Resources and media | Source titles, credited attribution and licence statements, descriptions, format and cataloguing classifications, bibliographic notes and BibTeX where available. Public image references link to the provider. Access-restricted source rows and local scan paths are excluded. |
| Events | Event descriptions, recorded dates, place wording and participation. A contributing person or organization can have more than one role in the same event. |
| Sound | MIDI note and velocity, variant designations, source tone ID and modulator order. Recording versions retain format, sample rate, bit depth, channels, date, duration, measurements, stated licence, rights holder and source file checksum. Technical quality notes join to the precise recording version by its file hash. |
| Relationships | Source subject, object, direction, class, directed role where available, and evidence. Original links without a role stay untyped. Redirects and event associations retain the meanings given in the source. |
| External identifiers | Distinct scheme and exact value, public HTTP link when available, original status codes and provenance for each occurrence. An authority link represents a catalogue assertion. |
| Evidence | Public collection title, original zero-based row number and the SHA-256 of the frozen source file. The release also contains the checksum of each publicly referenced original row. Raw source records, internal filenames and accounts remain in preservation. |
| Dictionaries | Retained classifications, role schemes, codes and dictionary wording. Preferred English/German labels, reviewed alternatives and positive term matches are versioned with the data. The original scheme remains part of a concept identity. |

## Preservation and public distribution

See [the retained-source inventory](source-dispositions.json) for exact row counts and field dispositions for all 110 files.

The original JSON files remain in private preservation, including incomplete exports and source material without a documented field meaning. A public release contains the descriptive data selected by the compiler. Original monograph and article text with unclear redistribution rights stays in preservation. Published article metadata can include a title, author, supplied date and the catalogue’s own brief biographical summary. Names, historical designations and external identifiers retain the catalogue’s original notation. Where the source citation is incomplete, the evidence reference identifies the surviving row. In the July place supplement, the source is an API response. Its recorded time, place identifier and checksum locate the response containing a name or a role membership. A reference-only entry can therefore be cited precisely even when a full record is missing.

Source search accelerators, crawling and configuration tables describe the historical application. The release builds a new search index from public records, names, identifiers and terms. Account information, logs, tests, local paths, depot details, unlinked working records, internal status flags and unpublished image entries remain outside the public database. TASTEN stock, storage and restoration work tables use separate identifiers. An unsupported match to a musiXplora object would introduce a false association.

A stored media reference describes the catalogue relationship. Access to a photograph or recording depends on the provider, the surviving media and the stated rights. A rights attribution in an individual record applies to its own described material.
