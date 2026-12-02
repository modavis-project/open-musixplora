# Edition 1 place reconciliation

The worker reads the public, masked openMusiXplora edition and the published POD public core SQLite database. It evaluates every original `Place` record. It writes one disposition per original ID and separates accepted navigation links from unresolved candidates. The target labels and geographic scopes come from POD 1.6.0.

```sh
python3 ops/reconciliation/places.py \
  --source inputs/catalogue.jsonl.gz --snapshot inputs/place-snapshot.json \
  --pod inputs/pod.sqlite --output runs/places
```

Use a new output directory. Verify the input file checksums against the Edition 1 distribution register and POD version DOI before running. The SQLite connection is immutable and read-only. The process uses the Python standard library. The GPU candidate search and model review use separate outputs.

## How to interpret an accepted link

| Public relation | Example | What opening the page shows |
| --- | --- | --- |
| `geographic-context` | Leipzig, original ID `1002679` | Navigator's Leipzig municipality page, including its organ records. The link refers to the same named area. |
| `enclosing-area` | A historical French commune whose published hierarchy places it in Ain | Navigator's Ain département page. Its contents refer to the wider area. |
| `identity` | Reserved for an explicit, typed MODAVIS place identifier already recorded by the source | The identified POD location page and its registered W3ID. |

The ordinary administrative pages have `locadmin:` identifiers and Navigator URLs. They have no registered MODAVIS location W3ID. A nearby building or organ site may corroborate geography. Its `MDVS:LOCN:` identifier is an evidence reference. It does not identify the settlement.

## Evidence and decisions

1. Read the preferred and authorised place names, original place type and coordinates. Separate alternate-language names, search aids and names of constituent districts. An alternate-language name requires additional geographic support. For example, the historical source records *Munich* as a variant of *Münchberg*.
2. Recover the internal geopolitical hierarchy from the recorded `STAT_Dot` components. Require agreement with the companion `STAT` value. Resolve each relevant parent through an actual Edition 1 record and its exact, unique component sequence. For example, `X.A.DE.09.4.71.185.` identifies Scheßlitz in its recorded Bavarian and Bamberg contexts. Statistical fragments can vary by country, period and local cataloguing practice.
3. Identify POD areas through published administrative nodes and their containment assertions. Compare country, geographic role and the named regional or county context. A local geographic corroboration can use a documented exact organ-site position within 2 km. Centroids and fallback coordinates never satisfy this test. Source–target conflicts, unresolved parents and competing qualifying matches can leave an entry unlinked.
4. A changed regional division can leave a département or other county without a matching regional name. For such cases, require its own name, national scope and three distinct municipalities inside it. Each municipality name must independently select a single supported source and target municipality in the country. Record the three source records, POD municipal nodes and place witnesses. No county decision may supply evidence for its own municipal witnesses.
5. The roles of counties differ across national systems. Scope-specific handling covers Hungarian *megye/vármegye*, the Swedish *län* and Luxembourg's *canton*. A historical Hungarian *kistérség* can supply an intermediate step in an explicitly recorded chain. It does not identify a modern *járás*. [Hungarian Central Statistical Office](https://www.ksh.gov.hu/regionalatlas_administrative_units) · [Statistics Sweden](https://www.scb.se/en/finding-statistics/regional-statistics/regional-divisions/counties-and-municipalities/) · [STATEC Luxembourg](https://statistiques.public.lu/en/donnees/themes/statistiques-niveau-geographique.html)
6. An official-statistics node can identify its own administrative unit only at the declared role. The municipality `locadmin:statistikportal:09677166:municipality` carries the eight-digit official key for Neustadt am Main. The code, preferred forms and source scope agree with original ID `1001601`. Its county and region nodes reuse the digits in their internal names and do not declare that municipal identifier for themselves. [Municipal register](https://www.statistikportal.de/de/gemeindeverzeichnis/09677166) · [Navigator area](https://navigator.modavis.org/areas/locadmin%3Astatistikportal%3A09677166%3Amunicipality)
7. When no direct page qualifies, follow the recorded hierarchy to the nearest accepted county or municipality. Require a unique, named source master at every intervening level. Preserve the public references to the original place, intermediate places and linked parent. Generic links to a state or country are excluded from this fallback.

## Outputs and independent checks

`places-accepted.jsonl` contains the public candidates for packaging. `places-review.jsonl` contains bounded shortlists and source context for examination. `places-dispositions.jsonl` accounts for all source places, including reference-only entries, and `places-summary.json` reports totals. A place with an accepted enclosing-area page can still have a private unresolved shortlist for its own locality.

The independent French check uses current official commune codes, names and département assignments. It reports separately the present-day communes whose names differ and the historical codes absent from the current register. No current name replaces the name in Edition 1. [French geographic API](https://geo.api.gouv.fr/decoupage-administratif/communes)

```sh
python3 ops/reconciliation/verify_french_geography.py \
  --catalogue inputs/catalogue.jsonl.gz --accepted runs/places/places-accepted.jsonl \
  --communes verification/fr-communes.json --departments verification/fr-departements.json
python3 -m unittest discover -s tests -p test_place_reconciliation.py
```
