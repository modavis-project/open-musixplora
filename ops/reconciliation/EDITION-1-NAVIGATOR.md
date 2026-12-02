# openMusiXplora Data Edition 1 · MODAVIS identifiers and organ records

The official release date of Data Edition 1 is 1 December 2026. The cutoff for the original Leipzig musiXplora data is 13 July 2026. The Navigator reconciliation was prepared subsequently for this edition. Further data editions are expected annually. Its source-data fingerprint is `ed-3d4263b7e07af35d2133`. Navigator link revision `nl-5d29b6614a613e13fed8` connects original Leipzig identifiers to MODAVIS Pipe Organ Dataset (POD) version 1.6.0. The edition deposit has record number `24567547` and version DOI `10.5281/zenodo.24567547`. MODAVIS POD is a separate dataset. [POD 1.6.0 and its identifier ledger](https://doi.org/10.5281/zenodo.22308263)

## Which file should I open?

| Purpose | File in this deposit |
|---|---|
| Identify the release components and verify the downloads | `EDITION-1-FILES.json` |
| Find the three Navigator distributions, their checksums and data sources | `navigator-supplement-nl-5d29b6614a613e13fed8.json` |
| Look up a single Leipzig ID in the downloaded crosswalk | `nl-5d29b6614a613e13fed8.json.gz` |
| Analyse all matches as rows or RDF | `nl-5d29b6614a613e13fed8.csv.gz` or `nl-5d29b6614a613e13fed8.jsonld.gz` |
| Find the original Leipzig record, independent of the crosswalk | `record-locations.jsonl.gz` identifies the individual file in the numbered record ZIPs |
| Browse records, evidence and links on a static web server | The openMusiXplora Portable GitHub Pages ZIP |

The original `README.txt`, `manifest.json` and `SHA256SUMS` document the source export at the time it was prepared. Statements there about a DOI refer to that earlier stage. The edition-wide inventory and the Navigator supplement manifest cover the subsequent additions. Record ZIPs preserve the original public data bytes. To reconstruct the enriched view offline, join the record and the supplement on the exact Leipzig ID, preserving case, punctuation and spaces.

## What does a link mean?

The supplement covers **72,488 distinct Leipzig records**, comprising 2,608 people and 69,880 places. For places, 12,419 links identify the corresponding geographic area. A further 57,461 identify a documented enclosing area, for example the county containing a village. Four cities also have a second Navigator page documenting different organ holdings in the same city.

For people, the **MODAVIS identifier** opens a named register entry. Where a **person profile** is available, a second link opens the dedicated Navigator page with the source-backed information available for that person. The person profile is optional. Its absence documents the extent of the verified link data in this edition.

| Organ builders in musiXplora | People |
|---|---:|
| Original MODAVIS identifier verified, including 2,196 people with the controlled occupation *Orgelbauer* and two with an explicit historical occupation statement | 2,198 |
| Of these, person profile under the same MODAVIS identifier | 792 |
| Of these, independently verified person profile under a second MODAVIS identifier | 19 |
| Of these, register entry only | 1,387 |

Michael Hechenberger (`h0525`) and Matthias Schautz (`s0223`) are the two historical-occupation cases. Their original statements read *Orgelbauer* and *Orgel- und Instrumentenmacher*. The original field F34 retains that wording. The other 2,196 records carry the controlled occupation `18.05.02.` in F35.

The source-to-register match follows the original musiXplora identifier through the historical MODAVIS import to its person entity. Each resulting MODAVIS ID, label and canonical route was checked against the public identifier ledger distributed with POD 1.6.0. That ledger retains its 1.5.5 filename. Detailed profiles were checked against the separate public actor data. The 19 associations to a differently numbered profile retain the supporting historical sources. The downloadable crosswalk provides the result of the original-ID join for researchers working from public data.

## Two records from the edition

**Joseph Allgeyer** (`a0792`) has the original MODAVIS identifier `MDVS:ENTY:87HZ-TGE6-6`. His W3ID opens the named register entry. The supplement supplies his identifier and the evidence for it. [Joseph Allgeyer in the MODAVIS register](https://w3id.org/modavis/entity/87HZ-TGE6-6)

**Dom François Bédos de Celles** (`b3875`) has the original MODAVIS identifier `MDVS:ENTY:456H-7DSA-A`. The person profile documenting his organ-building activity uses `MDVS:ENTY:JWV0-52K9-9`. The native JSON keeps both identities and their evidence in the same assignment. The Leipzig ID is the lookup key throughout. [Original MODAVIS identifier](https://w3id.org/modavis/entity/456H-7DSA-A) · [Detailed Navigator profile](https://navigator.modavis.org/people/JWV0-52K9-9)

The following example uses Python's standard library. Run it in the directory containing the downloaded supplement manifest and its three distributions.

```python
import gzip
import json
from pathlib import Path

manifest_path, = Path(".").glob("navigator-supplement-nl-*.json")
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
native = next(f for f in manifest["files"] if f["name"].endswith(".json.gz"))
with gzip.open(manifest_path.parent / native["name"], "rt", encoding="utf-8") as file:
    records = json.load(file)["records"]

for source_id in ("a0792", "b3875"):
    link, = records[source_id]
    print(source_id, link["w3id"])
    if profile := link.get("person_profile"):
        print(profile["target_id"], profile["navigator_url"])
```

For `a0792` the example prints the original W3ID. For `b3875` it also prints the detailed profile URL ending in `/people/JWV0-52K9-9`. A Server installation with this supplement returns the same fields under `navigator_links.items` at `/version/1/api/v1/entities/b3875`. Portable reads the corresponding checksummed shard.

In CSV the optional `person_profile_json` column contains the profile's identifier, URL, method and evidence. In Web Annotation JSON-LD the primary annotation body identifies the registered identity. Its related profile is a separate resource. The two W3IDs of a documented match remain independently citable. When citing a relationship, give the Leipzig ID, data edition, the link revision in the supplement manifest, and the POD version. Source attributions and terms of use accompany the release components.
