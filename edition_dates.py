"""Public dates of the numbered data editions and compatibility with frozen Edition 1 files."""

EDITION_ID = "ed-3d4263b7e07af35d2133"
PUBLICATION_DATE = "2026-12-01"
SOURCE_DATA_CUTOFF = "2026-07-13"
SNAPSHOT_ISSUED = "2026-11-20"
EXPECTED_FREQUENCY = "annual"


def public_dates(edition):
    """Return citation metadata; retain other editions' own issue dates."""
    issued = edition.get("issued")
    if edition.get("number") != 1 or edition.get("id") != EDITION_ID:
        return {"issued": issued}
    if issued not in (SNAPSHOT_ISSUED, PUBLICATION_DATE):
        raise ValueError("Unrecognised date for openMusiXplora Data Edition 1")
    return {"issued": PUBLICATION_DATE, "source_data_cutoff": SOURCE_DATA_CUTOFF,
            "expected_frequency": EXPECTED_FREQUENCY}


def same_registration(left, right):
    """Compare the public identity, accounting for the archived Edition 1 snapshot date."""
    return (all(key in left and key in right for key in ("id", "number", "issued"))
            and left["id"] == right["id"] and left["number"] == right["number"]
            and public_dates(left)["issued"] == public_dates(right)["issued"])


def dataset_date_fields(edition, lang):
    """Schema.org publication date and source-scoped metadata for a data edition."""
    dates = public_dates(edition)
    result = {}
    if dates.get("issued"):
        result["datePublished"] = dates["issued"]
    if dates.get("source_data_cutoff"):
        result["additionalProperty"] = {
            "@type": "PropertyValue", "propertyID": "source_data_cutoff",
            "name": "Stichtag der musiXplora-Quelldaten" if lang == "de" else "musiXplora source-data cutoff",
            "value": dates["source_data_cutoff"],
        }
    if dates.get("expected_frequency") == "annual":
        result["isPartOf"] = {
            "@type": "CreativeWorkSeries", "name": "openMusiXplora",
            "description": "Weitere Datenausgaben sind jährlich vorgesehen." if lang == "de"
                           else "Further data editions are expected annually.",
            "http://purl.org/dc/terms/accrualPeriodicity": {
                "@id": "http://publications.europa.eu/resource/authority/frequency/ANNUAL"
            },
        }
    return result
