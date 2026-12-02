# Research workflows from the musiXplora publications

Technical evaluation · 30 November 2026

This review uses the publications on the research interface, close and distant reading, interactive biography charts and geographic analysis. It compares the scholarly tasks supported by each interface. The original examples used a changing data collection. Edition 1 fixes the source material, public projection and vocabulary independently of the application. [Khulusi et al., 2020](https://doi.org/10.5220/0008977100760087) · [Khulusi et al., EADH 2021](https://imada.sdu.dk/u/stjaenicke/data/papers/EADH_2020_2021_mXp.pdf) · [Khulusi et al., 2022](https://doi.org/10.1007/978-3-030-94893-1_8) · [Interactive Chart of Biography, 2019](https://imada.sdu.dk/u/stjaenicke/data/papers/An_Interactive_Chart_of_Biography.pdf) · [Fuhry et al., 2022](https://ul.qucosa.de/api/qucosa%3A82079/attachment/ATT-0/)

## Research access

| Workflow in the publications | openMusiXplora implementation and scope |
| --- | --- |
| Locate an entry and investigate its names, classifications, relationships, technical properties and identifiers | Search groups records by type. Exact original IDs open a numbered record with all public assertions and source links. The same edition supports paginated API, archives and static record access. Person Evidence compares name assertions, authority identifiers and conflicting date evidence. |
| Combine distinct fields, Boolean operators and wildcard searches | **Search recorded names and places** combines up to three public recorded-field conditions with AND, OR or NOT. It handles given, family and other recorded names and source place wording with role restrictions. The ordinary catalogue retains its existing indexed search and controlled-vocabulary filters. |
| Survey people across occupations, institutional relationships and time | **Biographical overview** shows the selected population and grouped classifications, including institutional affiliations. Users can inspect distribution counts, compare two groups, and inspect lifetime and attestation charts on a shared scale. Links open the original date and relationship evidence. The anniversary filter uses only unambiguous, published dates with day precision. |
| Compare birth, death and activity geography across selected people | **Geography of people** compares four recorded roles. Place controls and person links lead to the corresponding table selection. The JSON and CSV carry the same observations, source wording and coordinate evidence. Inferred unique label matches are identified separately from the recorded place links. |
| Compare historical periods and pedagogical generations | Fuhry’s two research pathways are available as editable studies. The tuba-player study has three period views with a common map extent. The Wenzel Hause study follows directed source relationships for training and keeps the shortest documented generation and parent evidence. Researchers can vary the starting ID, depth, selected generation and region. |
| Examine a group of instruments through documented manufacture and other events | **Explore events by date** accepts a linked object-title search alongside the action, participant, role and date filters. The Viola d’amore study connects the map, timeline, original objects, participants and export. The map distinguishes existing links from proposed matches of source labels, reports coverage and preserves unresolved places in the evidence list. |
| Inspect the local relationship context and find connected records | The graph shows direct connections and evidenced two-step paths with directional filters. Its ZIP export includes the displayed nodes, paths, directed assertions, both endpoint perspectives where recorded, and evidence. Person matching provides a separate, evidence-backed route for names and authority identifiers. |
| Read instrument and media entries together | Physical objects, roll content, scans, images and recorded sound retain their distinct identifiers and links. Available public media are shown when the record supports them. Reachability, rights and edition-specific editorial interpretation remain visible. |

## Edition 1 studies

The URLs below are relative to an application candidate serving Edition 1. Each route can use the German language segment `de` in place of `en`.

- **Tuba players.** Open `/version/1/en/search/geography?concept=%2Fvocab%2Fmusic-occupation%2F02.01.09.&geo_role=3.&region=bavaria&period_a=1840-1870&period_b=1875-1900&period_c=1900-1930`. The period qualifies first and last documented mentions for activity roles. Where only one usable date is present, it qualifies solely as a dated attestation. This establishes eligibility for the timeframe while retaining each location's independent dating status.
- **Prague School.** Open `/version/1/en/search/geography?teacher=h3098&depth=3&geo_role=3.%2C3.1.`. Wenzel Hause's training relationships are the seed. The resulting set expresses directed educational links in Edition 1. It is a reproducible view of the surviving evidence, with a different selection basis from the authors’ separately curated double-bass research subset. An occupation filter can further constrain the displayed members.
- **Institution.** Open `/version/1/en/search/cohort?institution=3020001` for the Bayerische Staatsoper. The visible date span describes each person's biography. The relationship evidence describes the institutional connection.
- **Anniversary.** Add `anniversary=03-17&anniversary_event=birth` to a biographical selection to find people with a published exact birthday on 17 March. Missing, approximate or conflicting dates cannot contribute a match.
- **Instrument group.** Open `/version/1/en/search/events?object_q=Viola%20d%E2%80%99amore&action=04.&year_from=1701&year_to=1741`. The object-title condition selects related event IDs. The action and date conditions operate on the public event statements. From each result, the associated instrument and recorded participants can be inspected.

## Interpreting differences from the original interface

- Activity roles can remain undated. A date associated with a person's biography is displayed as biographical evidence. No career starting age is estimated. When an exact source place label yields a single matching place entry, the analysis shows that lookup as a proposed location. Homonyms without a unique match remain visible in the evidence table. The bounding box described as Bavaria and surroundings is a geographic extent.
- The papers describe both operating interfaces and separate research prototypes or proposed work. The recovered data do not establish every historical curated subset as a versioned membership list. Searches over preserved authorities and controlled concepts can supply a documented alternative.
- Original feedback forms and account-dependent editing were retired from the public successor. Weighted musician profiling and the MIMO–RISM instrument/performance matcher are separate projects. Their proposed similarities and links are hypotheses. The openMusiXplora graph, timeline and map identify the underlying assertions and label separately inferred place matches. [Musician profiling](https://doi.org/10.1109/TVCG.2015.2467620) · [MIMO–RISM matching](https://doi.org/10.5220/0008990502400251)
- The EuroVis paper describes a separate digitisation and analysis programme for piano rolls and discs. Scan segmentation, timing and pitch extraction, and aligned comparison with a score require images and reviewed annotations. The catalogue links the surviving roll, scan, recording and related records where public evidence is available. [Khulusi and Fricke, 2022](https://doi.org/10.2312/evp.20221135)
- The bilingual landing pages organise access around search, documented examples, analysis and reuse. The server provides dynamic searches and comparisons. Portable ships independent record, search and evidence access and its graph export. Its landing page marks research routes that require the online service.

## Interfaces

| Numbered API path | Output |
| --- | --- |
| `/api/v1/field-search` | Original name and place assertions matching the recorded-field conditions, with evidence. The browser form supplies the field and operator parameters. |
| `/api/v1/cohort-overview` | Group distributions, documented date coverage, period counts and pageable date evidence. Optional institution, comparison and anniversary filters preserve the selected edition. |
| `/api/v1/geography` | Role observations and coverage for the selected people and periods. Use `format=csv` for the equivalent tabular export. |
| `/api/v1/event-cohorts` | Source-linked events and timeline with object-title, participant, role, action and date conditions. Add `geography=1` to an object-title selection of up to 250 events to include map observations. The event export uses the same selection filters. |

The results are bounded to keep the catalogue responsive. For a wider study, use the SQLite and JSONL distributions. Cite the original ID and exact data edition together with the saved query, evidence and any working filters used to derive a result.

## Verification with Datenausgabe 1

The verification used edition `ed-3d4263b7e07af35d2133`, with 220,042 base records and 962 reference records from the place retrieval. The teaching selection begins at `h3098` and includes 408 people connected by up to three directed teaching generations. The two activity roles yield 644 source observations, of which 637 have map coordinates. The Viola d’amore study returns 13 manufacturing events across nine places. All 13 are mapped. The institutional overview lists 2,769 people with qualifying recorded ties to the Bayerische Staatsoper. These are counts of the selection and edition documented here.

The Portable archive was rebuilt from the checksum-verified public exports. The original index and ZIP checksums matched, and all 221,004 native record JSON members were checked. The relationship topology independently produced identical bytes from the SQLite and JSON Lines distributions. The research guides in both application variants point to exact original identifiers.
