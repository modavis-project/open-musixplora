"""Bilingual public concept registry for the retained musiXplora catalogue.

Call enrich() on a public JSON object before serializing it. Historical source
statements (F34), names, evidence, and identifier values remain verbatim.

vocabulary-data.json is the versioned editorial registry. Keep existing IDs
when revising labels. A null source code is genuine; never replace it with the
local URI key. Untranslated headwords retain their original language.
Contribution forms distinguish actor, actor_feminine and action; direction
roles are scoped to the original relationship class and endpoint viewpoint.
For a public search index, read labels and aliases by language, and include
source-specific forms. The file also records source authority identifiers and
explicit exact/contextual MODAVIS terminology mappings where documented.

"""
import json
from functools import cache
from pathlib import Path


@cache
def _registry():
    records = json.loads(Path(__file__).with_name("vocabulary-data.json").read_text(encoding="utf-8"))
    by_code, uncoded, roles = {}, {}, {}
    for term in records:
        scheme = term["scheme"]
        if term.get("code") not in ("", None):
            by_code[scheme, str(term["code"])] = term
        else:
            for label in (term["labels"].get("de"), *term.get("aliases", {}).get("de", [])):
                if label:
                    uncoded[scheme, label] = term
        if scheme == "relationship-role":
            roles[term["relationship_type"], term["labels"]["de"]] = term
    return records, by_code, uncoded, roles


def list_concepts():
    """Public concept records. Treat these cached read-only dictionaries as immutable."""
    return list(_registry()[0])


def _lookup(term):
    scheme = str(term.get("scheme", "")).removeprefix("musixplora:")
    code = term.get("code")
    if code not in ("", None):
        return _registry()[1].get((scheme, str(code)))
    return _registry()[2].get((scheme, term.get("source_label") or term.get("label")))


def _apply(term, record):
    source_label = term.get("source_label") or term.get("label") or record["labels"].get("de")
    labels = record["labels"]
    for form in record.get("forms", []):
        if form["labels"].get("de") == source_label:
            labels = form["labels"]
            break
    term["id"] = record["id"]
    term["labels"] = labels.copy()
    if source_label:
        term["source_label"] = source_label
    language = "en" if labels.get("en") else "de"
    if labels.get(language):
        term["label"] = labels[language]
        term["language"] = language
    term["translation_status"] = "available" if language == "en" else "pending"
    return term


def enrich(document):
    """Enrich nested projected concepts in place and return the original object."""
    if isinstance(document, list):
        for item in document:
            enrich(item)
    elif isinstance(document, dict):
        if document.get("type") == "historical_occupation_or_title":
            return document
        scheme = document.get("scheme")
        if isinstance(scheme, str) and scheme.startswith("musixplora:") and ("label" in document or "code" in document):
            record = _lookup(document)
            if record is not None:
                _apply(document, record)
            else:
                document["translation_status"] = "pending"
                if original := document.get("label"):
                    document.setdefault("source_label", original)
            return document
        for name, item in tuple(document.items()):
            if name not in ("evidence", "source_term", "raw", "source", "role_term"):
                if isinstance(item, (list, dict)):
                    enrich(item)
        concept = document.get("controlled_term") or document.get("concept")
        if isinstance(concept, dict) and concept.get("id"):
            if document.get("label") == concept.get("source_label"):
                document["source_label"] = document["label"]
                document["label"] = concept["label"]
            role = document.get("source_role") or document.get("role")
            if role and concept.get("scheme") == "musixplora:relationship-type":
                role_record = _registry()[3].get((str(concept.get("code", "")), role))
                if role_record:
                    role_term = _apply({"scheme": "musixplora:relationship-role",
                                        "code": role_record["code"], "label": role}, role_record)
                    document.update(source_role=role, role=role_term["label"], role_term=role_term)
            elif document.get("role") == concept.get("source_label"):
                document["source_role"] = document["role"]
                document["role"] = concept["label"]
    return document
