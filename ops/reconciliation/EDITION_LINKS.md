# Navigator links in Edition 1

Edition 1 links each verified Leipzig person to a MODAVIS identifier. The W3ID opens the named entry in the public POD identifier register. When the POD also provides a verified person profile, **Person and organ records** opens its detailed Navigator page. A geographic link opens the relevant administrative area and its organ holdings. For a smaller place the label names the enclosing area.

The archived edition remains reproducible from its original data files. Cite an individual record by its numbered Edition 1 URL. Cite the reconciliation by its separate content fingerprint. Existing POD references in the original external concordance remain visible on both platforms even when a supplement is unavailable.

## Server and API

The API adds `navigator_links` and `links.navigator_crosswalk` to an accepted record. The assignment contains the primary target label and ID, its Navigator identifier-page URL, the relation, the decision rule and supporting references. A registered MODAVIS entity or location PID also has a `w3id`. A separately verified person profile appears under `person_profile` with its own ID, W3ID, detailed page URL, method and evidence. Records with only the identifier entry omit this field.

| Edition 1 person | MODAVIS identifier | Detailed organ records |
|---|---|---|
| Joseph Allgeyer, `a0792` | [87HZ-TGE6-6](https://w3id.org/modavis/entity/87HZ-TGE6-6) | The edition has verified the identifier only. |
| Stephan Cuntz, `k1159` | [28S1-FV1N-N](https://w3id.org/modavis/entity/28S1-FV1N-N) | [Person profile under the same ID](https://navigator.modavis.org/people/28S1-FV1N-N) |
| Dom François Bédos de Celles, `b3875` | [456H-7DSA-A](https://w3id.org/modavis/entity/456H-7DSA-A) | [Person profile under JWV0-52K9-9](https://navigator.modavis.org/people/JWV0-52K9-9). The POD assigns this profile a distinct identifier. |

All 2,196 original people with the controlled occupation *Orgelbauer* have a MODAVIS identifier. Two additional people have an explicit historical occupational description, Michael Hechenberger and Matthias Schautz. Across these 2,198 records, 792 have a verified person profile under the original ID, 19 have evidence for a profile under a different ID, and 1,387 link to their original identifier alone. A later discovery can establish that a further profile belongs to one of these people. These figures describe the verified coverage of this edition.

- `/version/1/api/v1/entities/b3875` returns the primary target `MDVS:ENTY:456H-7DSA-A` and the separate profile target `MDVS:ENTY:JWV0-52K9-9`. The latter carries the supporting documentary evidence. The two W3IDs remain independently resolvable.
- `/version/1/api/v1/entities/1002679` returns Leipzig's geographic assignment. Its contextual link opens the corresponding area in Navigator. [Leipzig area](https://navigator.modavis.org/areas/leipzig~YroKkr8Lc0tsxOmRGhQ-AW7bLc-0eIeV)
- `/version/1/api/v1/navigator-links` returns the supplement version, checksum and bulk JSON download route.

The entity's native JSON-LD uses `schema:sameAs` for the primary identity and `rdfs:seeAlso` for the detailed person profile or geographic context. The CSV stores the optional profile object in `person_profile_json`. In the Web Annotation JSON-LD the primary identity is the annotation body. The detailed profile is a separate `dcterms:relation` with type `person-profile`, its W3ID under `oa:hasSource`, its page under `foaf:page` and its own evidence under `dcterms:source`. These links document a scholarly correspondence and make no changes to the POD's identifiers or redirects.

The frozen Leipzig archive and original graph members retain their edition checksums. To reconstruct the enriched representations offline, look up the exact source ID in `records` in the versioned bulk JSON. Its value is an array of assignments. Portable can download the verified assignments for the open record directly from the Navigator panel. [POD 1.6.0 and public identifier ledger](https://zenodo.org/records/22308263)

## Acceptance and packaging

The packaging command accepts adjudicated public JSON Lines from the reconciliation. Cite only published evidence. Keep candidate packets and reviewer material in the internal research directory. Original source identifiers are compared as exact strings, including case and significant whitespace. The packager checks every accepted identifier and type against the pinned locator covering all 221,004 Edition 1 records. It verifies ID namespaces, target routes, relation compatibility, absence of conflicting identities and manifest integrity. The published POD version and checksum are part of the crosswalk.

```sh
python3 ops/reconciliation/package_links.py \
  --accepted accepted.jsonl \
  --locator /path/to/record-locations.jsonl.gz \
  --output /path/to/new-candidate
```

The candidate contains a `server/<edition-fingerprint>/` directory, a static file overlay, its ZIP and a packaging receipt. The bulk JSON is a standalone distribution included alongside the frozen Leipzig files in the edition deposit. When an accepted rule uses GeoNames, the crosswalk credits GeoNames under CC BY 4.0 and records the retrieved gazetteer files and their checksums. Its SHA-256 checksum appears in its filename. Each public assignment belongs to exactly one shard, chosen from the first two hexadecimal digits of SHA-256 over the UTF-8 bytes of its original identifier. Both applications read the same checksummed gzip shards. The server caches at most twelve decoded shards and streams bulk downloads from disk.

For a local Server rehearsal set `OPENMXP_NAVIGATOR_LINKS=/path/to/new-candidate/server` before starting the application with the corrected Edition 1 catalogue. The default installation directory is `public-data/navigator-links` in the application. The build-context validator qualifies all assignments and shards before copying the explicitly listed public files.

For Portable, prepare a new copy of the exact Pages tree. This also integrates the bulk crosswalk into the downloads section.

```sh
python3 ops/reconciliation/apply_portable.py \
  /path/to/extracted/Pages /path/to/new-candidate /path/to/Pages-with-links
python3 ops/github_pages.py check /path/to/Pages-with-links \
  --edition-id ed-3d4263b7e07af35d2133 \
  --index-sha256 5d7a352d0e4f387febc55802e4ab87fab92fbda9fe62a7fbe99d3fb9eba5d4cd
```

The smaller overlay ZIP can also be extracted into a working copy of the matching site. It binds the lookup to the same edition and index, adds the Navigator panel to record pages and provides a bulk download from that panel. The original package is the rollback point. For a fresh build, install the same Server directory or set the environment variable before running `build_static_site.py`. The static output is self-contained and uses ordinary HTTPS requests to the Pages host.

## Biographical qualifications

A person link can have a `qualification` when POD records the original musiXplora identifier and its attribution assessment identifies conflicting dates in the linked authority record. The link still leads to the documented POD person. The bilingual note gives the two dates and links to the GND entry and the actor-specific POD assessment. Attributions to particular instruments are evaluated separately.

For example, the Leipzig record for Johann Nikolaus Seeber gives 1739 as the year of death. GND lists April 1730. The optional JSON object uses `event: "death"`, `catalogue_year: 1739` and `authority_year: 1730`. Server and Portable display the note with its sources. In a distribution containing qualified rows, `qualification_json` preserves the object in CSV. Its Web Annotation carries the two language-tagged comments, references and a structured RDF JSON literal. Previous distributions keep their original headers and bytes. [POD attribution assessment](https://navigator.modavis.org/api/workbench/occurrences?actor=ZX7S-R4GE-E&status=authority_conflict) · [GND authority record](https://d-nb.info/gnd/13330406X)

An inherited person link can also have `authority_qualifications`. Each note identifies one external reference, describes its scope in German and English, and cites the supporting sources. For example, Wikidata Q1788786 describes the Schmid company. Its occurrence in two biographies is recorded as `scope: "organization"`. The two personal Navigator destinations remain distinct. The web pages show these notes under “Notes on external identifiers”. The JSON preserves the individual scope and evidence. CSV carries the optional column `authority_qualifications_json`, and the Web Annotation includes one related textual body for each qualified reference.


### Additional organ records for a US city

Some incorporated cities have several Navigator area pages. Distinct POD geographic nodes can group different organ sites within the same municipal boundary. In these cases Edition 1 retains a single primary geographic assignment. The direct links below it open the independently checked additional holdings. For New Haven, original place `1079327`, the native JSON contains this fragment.

```json
{
  "method": "place-us-census-verified-area-views",
  "relation": "geographic-context",
  "target_label": "New Haven",
  "navigator_url": "https://navigator.modavis.org/areas/new-haven~d9dOy4Os-_bfkXskP3wbJQD7H-vYGM36",
  "additional_area_views": [
    {
      "target_id": "locadmin:7d878dcca3cd653358eac681980fd81916fda8c4202d6637",
      "target_label": "New Haven",
      "navigator_url": "https://navigator.modavis.org/areas/new-haven~fYeNzKPNZTNY6saBmA_YGRb9qMQgLWY3"
    }
  ]
}
```

The reconciliation checks the incorporated place, county and state, together with the organ-site evidence for each page. The export validates distinct identifiers, identical city labels and the canonical URL of each view. A single assignment may have up to four additional views. Entity JSON-LD uses `rdfs:seeAlso` for each geographic view. The CSV includes `additional_area_views_json` when the release contains such views, with an empty cell for other records. A Web Annotation retains its single primary `oa:hasBody`. Each further view is a related `oa:SpecificResource` under `dcterms:relation`, carrying its URL, Navigator identifier and city label.
