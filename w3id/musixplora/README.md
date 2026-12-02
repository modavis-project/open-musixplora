# musiXplora archive

The proposed namespace `https://w3id.org/musixplora/` identifies original catalogue records and vocabulary concepts. The application is openMusiXplora, hosted at https://musixplora.modavis.org/.

* `id/a0003` identifies the original musiXplora record. A browser receives its entry page and a client requesting `application/json` receives its API document. Append `/json` to choose JSON explicitly. Request `application/ld+json` for the linked-data document.
* `version/1/id/a0003` identifies the record in data edition 1. The numbered route preserves the original ID and forwards representation choice to the catalogue. `version/1/downloads` identifies the distribution page for that edition.
* The suffix `/modon` selects the openMusiXplora exchange graph, which uses the MODAVIS Ontology Network (MODAVIS-ON) and OMARO in JSON-LD. The suffix `/cidoc-crm` selects the CIDOC CRM mapping in Turtle. For example, `version/1/id/4013925/modon` identifies the exchange graph for the Kinoorgel in data edition 1.
* `vocab/{scheme}/{key}` identifies a concept in its vocabulary. It supports the same HTML and JSON choices.
* Identifier spelling, case, punctuation and significant spaces are preserved. Encode spaces as `%20` and other reserved characters as URL path data.
* Redirect targets are limited to the named archive host. Error handling and reference-only records are handled there.

Maintainer: [MODAVIS project](https://github.com/modavis-project), GitHub username `modavis-project`.
