"""Attribution of the preservation edition and its Leipzig source project."""
from html import escape

AFFILIATION = "Digital Humanities, Friedrich-Schiller-University Jena"
ORCID = "https://orcid.org/0000-0002-7904-3892"
SOURCE = "https://fdhl.info/dh-projekte/"
INSTITUTION = "Musikinstrumentenmuseum der Universität Leipzig"
PERSON_URL = "https://musixplora.modavis.org/version/1/id/"
# Spelling and ordering follow the Leipzig project directory, 19 December 2022.
# Only assign an individual identifier when the source person can be distinguished.
SOURCE_PEOPLE = (
    ("Josef", "Focht", "f0394", "https://orcid.org/0000-0001-6053-7932"),
    ("Heike", "Fricke", "f1500", "https://orcid.org/0000-0002-4596-2161"),
    ("Kim", "Grote", "", ""),
    ("Birgit", "Heise", "h3127", "https://d-nb.info/gnd/113451709"),
    ("Veit", "Heller", "h3086", "https://d-nb.info/gnd/115443002"),
    ("Jörg", "Holzmann", "h3197", "https://d-nb.info/gnd/1165593475"),
    ("Philipp", "Hosbach", "h3198", ""),
    ("Veronika", "Keller", "", ""),
    ("Richard", "Khulusi", "k2722", "https://orcid.org/0000-0001-9964-8090"),
    ("Sebastian", "Kirsch", "k2531", "https://d-nb.info/gnd/1080434542"),
    ("Johannes", "Köppl", "k2602", "https://orcid.org/0000-0003-2820-8412"),
    ("Jakob", "Kusnick", "k2721", "https://orcid.org/0000-0002-1653-6614"),
)


def responsibilities():
    people = []
    for given, family, original, authority in SOURCE_PEOPLE:
        person = {"name": f"{given} {family}", "given_name": given, "family_name": family,
                  "role": "editor" if original == "f0394" else "source_project_contributor"}
        if original:
            person["url"] = PERSON_URL + original
        if authority:
            person["identifier"] = authority
        people.append(person)
    author = {"name": "Dominik Ukolov", "given_name": "Dominik", "family_name": "Ukolov",
              "affiliation": AFFILIATION, "orcid": ORCID, "url": PERSON_URL + "u0183"}
    return {
        "edition_creator": author,
        "source_catalogue": {"name": "musiXplora", "institution": INSTITUTION,
                             "team_as_listed": [p["name"] for p in people], "people": people,
                             "team_list_date": "2022-12-19", "source": SOURCE},
        "edition_publisher": {"name": "openMusiXplora", "project": "MODAVIS", "url": "https://modavis.org/"},
        "project_contact": {"name": author["name"], "url": "https://modavis.org/notebooks/about/contact/",
                            "email": "dominik.ukolov@uni-jena.de", "orcid": ORCID},
    }


def credits_schema():
    source = responsibilities()["source_catalogue"]
    people = []
    for person in source["people"]:
        obj = {"@type": "Person", "name": person["name"]}
        if url := person.get("identifier") or person.get("url"):
            obj["@id"] = url
        if person.get("url") and person.get("identifier"):
            obj["sameAs"] = person["url"]
        people.append(obj)
    return {"creator": {"@type": "Person", "@id": ORCID, "name": "Dominik Ukolov",
                        "affiliation": {"@type": "Organization", "name": AFFILIATION}},
            "source": {"editor": people[0], "contributor": people[1:]}}


def hdm_credits():
    """Graph additions for the root dataset, linked agents and their source dataset."""
    nodes = [{"@id": ORCID, "@type": "Person", "name": "Dominik Ukolov",
              "affiliation": {"@id": "#jena-digital-humanities"}},
             {"@id": "#jena-digital-humanities", "@type": "Organization", "name": AFFILIATION}]
    people = []
    for person in responsibilities()["source_catalogue"]["people"]:
        ident = person.get("identifier") or person.get("url") or "#source-person-" + person["family_name"].casefold()
        node = {"@id": ident, "@type": "Person", "name": person["name"]}
        if person.get("url") and person["url"] != ident:
            node["sameAs"] = {"@id": person["url"]}
            nodes.append({"@id": person["url"], "@type": "WebPage", "name": person["name"]})
        nodes.append(node)
        people.append({"@id": ident})
    nodes.extend([{"@id": "#leipzig-musixplora", "@type": "CreativeWork", "name": "musiXplora",
                   "editor": people[0], "contributor": people[1:], "url": {"@id": SOURCE}},
                  {"@id": SOURCE, "@type": "WebPage", "name": "DH-Projekte · Forum für Digital Humanities Leipzig"}])
    return {"creator": {"@id": ORCID}}, nodes, {"isBasedOn": {"@id": "#leipzig-musixplora"}}


def credits_html(lang):
    de = lang == "de"
    def link(url, label):
        return '<a href="' + escape(url, quote=True) + '">' + escape(label) + '</a>'

    roles = responsibilities()
    source = roles["source_catalogue"]
    names = [link(p["url"], p["name"]) if p.get("url") else escape(p["name"]) for p in source["people"]]
    return ('<section id="credits"><h2>' + ("Mitwirkende und Kontakt" if de else "Credits and contact")
            + '</h2><p><strong>' + ("Datenausgabe und Software" if de else "Data edition and software")
            + '</strong> · ' + link(ORCID, "Dominik Ukolov") + ", " + escape(AFFILIATION)
            + ' · ' + link(roles["project_contact"]["url"], "Kontakt" if de else "Contact")
            + '</p><p><strong>musiXplora</strong> · ' + escape(INSTITUTION) + '. '
            + ("Herausgeber" if de else "Editor") + ' · ' + names[0] + '.</p><p>'
            + ("Weitere Mitwirkende" if de else "Other source project contributors") + ' · ' + ', '.join(names[1:])
            + '. ' + link(SOURCE, "Leipziger Projektverzeichnis (2022)" if de else "Leipzig project directory (2022)")
            + '.</p></section>')
