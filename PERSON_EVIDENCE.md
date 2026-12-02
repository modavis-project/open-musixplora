# Evidence in person records

The bilingual workbench compares the documented assertions in up to two person records from one numbered openMusiXplora edition. It starts from original catalogue IDs and keeps each record’s dates, identifiers, roles and evidence visible in its own context.

## Research decisions

| Primary publication | Application in openMusiXplora |
| --- | --- |
| Chen et al., *Linking Historical Persons to Archival Documents*, SemDH at ESWC 2026, §§5–7. [Paper](https://ceur-ws.org/Vol-4212/paper1.pdf) | The authors’ interpretable metadata heuristic outperformed their BERT baseline on the State Papers Ireland evaluation. Including loosely matched locations reduced accuracy compared with the variant that omitted location. These results apply to that corpus and method. We show independent evidence for the chosen records and leave the identity judgement with the reader. |
| Yaman et al., *Digital Prosopographical Information in the Virtual Record Treasury of Ireland’s Knowledge Graph for Irish History*, SemDH at ESWC 2024, §§3–4. [Paper](https://ceur-ws.org/Vol-3724/paper2.pdf) | Distinguishing biographical fields help readers inspect results with similar names. The documented date wording and available bounds remain visible alongside authority assertions. The paper reports the system design. Its editor evaluation with historians was still in progress. |
| Tietz et al., *From Queries to Narratives*, DDS at ISWC 2026, §§4–5. [Paper](https://ceur-ws.org/Vol-4313/dds-paper4.pdf) | An inspectable query gives readers a route from a summary to the selected data. Shareable edition URLs, expandable source references and a JSON download provide that route here. The authors describe early workshop experience and report unreliable generated aggregates. Our summaries use the returned rows directly. |
| Rantala et al., *Exploring Medieval Religious Material Culture Using the ARCH-ON Ontology*, SWODCH at ISWC 2026, §§2–4. [Paper](https://ceur-ws.org/Vol-4320/paper11.pdf) | Their pilot separates aspects of a record for analysis and treats small-sample patterns as grounds for follow-up. We distinguish relationship rows from distinct linked records and display the observed coverage of each collection. |
| Draetta et al., *Exploring Cultural Knowledge Graphs with the TalkingGraphs Framework*, AVICH 2026, §§3 and 5. [Paper](https://ceur-ws.org/Vol-4252/paper6.pdf) | Progressive disclosure informed the summary and expandable rows. The usability study used ten convenience-sampled participants across two domains and found differences in perceived usefulness. It informs the design and does not evaluate this workbench. |

## URL and data contract

- English path `/version/1/en/person-evidence?a=s4223&b=s4224`
- German path `/version/1/de/person-evidence?a=s4223&b=s4224`
- Supply `a` for a single record and `b` for a second. Original IDs preserve case and significant whitespace. General person search remains available alongside the evidence finder.

The browser checks the numbered edition descriptor and validates the selected record’s original ID, type and edition. It reads the existing `entities/{id}` profile and the `statements`, `identifiers`, `relationships` and `evidence` collections under `/version/1/api/v1/`. Each collection follows up to three pages of at most 100 rows. Continuations stay on the same origin, collection and versioned data component. The page labels a partial reading explicitly.

## Finding candidates

Use the numbered `/version/1/api/v1/person-matches` endpoint with exactly one of these query shapes.

- `?name=Johann+Daniel+Silbermann` searches display labels and individually recorded name forms. It applies NFKC Unicode normalization, case folding and runs of whitespace. Accents, punctuation and token order retain their significance. A name component such as `Kuntsch` is an eligible recorded form. The service never constructs alternate full names from independently recorded components.
- `?scheme=GND&value=138453039` requires a case-sensitive match on both values in the same identifier assertion. The analogous DOPD request yields no candidates even though the person record also has a DOPD identifier. This contract is independent of the general catalogue's record-level identifier-scheme facet.
- `?id=s4223` starts from an original person ID and finds other entries using the normalized display label and exact shared authority assertions. Shared authorities rank first. Original IDs break ties deterministically. A shared relationship alone contributes no match.

The response includes the numbered edition, edition fingerprint, catalogue component, criteria and a stable continuation. Results contain original IDs, direct record and comparison links, matched assertions and source links. It preserves birth and death statements from the published catalogue component and reports non-overlapping bounds for a comparison only when both sides have known closed ranges. Source wording and source-specific names stay attached to their own evidence. Coverage is the Leipzig catalogue component of the selected edition. Place-retrieval-only occurrences remain accessible through general person search and the original-ID evidence view.

The comparison reports candidate evidence for review and preserves separate original identities. Neither dates nor names alone establish equivalence. The [2026 ReDH evaluation](https://ceur-ws.org/Vol-4314/ReDH7.pdf) gives examples of incorrect links and shows why absent candidates, unresolved identifiers and positive matches require distinct interpretations.

Shared authorities use exact `(scheme, value)` matches. Shared connections require the same resolved original ID of another catalogue record. Each direction, role, relationship type and source citation remains attached to its original row. The relationship visualization counts only loaded relationship rows with a source link and a linked catalogue record. Several relationship rows can refer to one record. A zero describes the loaded scope. The comparison leaves historical identity judgements to the reader.

## Worked Edition 1 comparison

Both `s4223` and `s4224` are labelled **Johann Daniel Silbermann**. The first profile records birth and death dated 31 May 1717 and 9 May 1766, and contains GND `138453039`. The second records the years 1745 and 1770. Their loaded relationship collections share one connected record, Johann Andreas Silbermann (`s4222`). The complete identifier collections contain no shared scheme and value. This is a comparison of the catalogue’s documented assertions. [First profile](https://musixplora.modavis.org/version/1/api/v1/entities/s4223) · [Second profile](https://musixplora.modavis.org/version/1/api/v1/entities/s4224) · [Connected profile](https://musixplora.modavis.org/version/1/api/v1/entities/s4222)

The **Download results (JSON)** action writes `openMusiXplora-person-evidence-1.json` in the browser. The file includes the edition fingerprint, requested IDs, retrieved records, collection completion and continuation fields, and any exact matches with their underlying rows. All retrieval uses same-origin read-only requests to the public API. The browser computes the display and download from those responses.

The tests exercise exact identifiers, version checks, bounded pagination, evidence-preserving comparison, the numbered page and its public assets. The worked example was checked against the live numbered API. Run `python3 -m unittest discover -s tests -p 'test_person_evidence*.py'` with Node available.

The application serves the page and its assets directly. For an existing application image, `ops/export_person_evidence.py` can render the same page and its exact asset dependencies as a small static bundle pinned to a reviewed edition description. Its optional proxy template serves that bundle on the catalogue origin, with the browser reading the numbered API. The proxy activation has a reversible route check. A future application-image rollout can serve the native route after removal of the temporary proxy locations.
