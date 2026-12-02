"""Attribution of the preservation edition and its Leipzig source project."""
from html import escape
from urllib.parse import quote

AFFILIATION = "Digital Humanities, Friedrich-Schiller-University Jena"
ORCID = "https://orcid.org/0000-0002-7904-3892"
SOURCE = "https://fdhl.info/dh-projekte/"
INSTITUTION = "Musikinstrumentenmuseum der Universität Leipzig"
PERSON_URL = "https://musixplora.modavis.org/version/1/id/"
# Spelling and ordering follow the Leipzig project directory, 19 December 2022.
# Only assign an individual identifier when the source person can be distinguished.
DIRECTORY_TEAM = (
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

# Additional contributors named in the Leipzig editorial register.
REGISTER_ADDITIONS = (
    ("Jack", "Adler-McKean", "a1230", "https://d-nb.info/gnd/1181909805"),
    ("Shafagh", "Aghaei", "", ""),
    ("Ryoto", "Akiyama", "a1204", ""),
    ("Martin", "Bagehorn", "", ""),
    ("Caroline", "Berg", "b3484", "https://orcid.org/0000-0003-2304-4383"),
    ("Nathalie", "Braß", "b3310", ""),
    ("Lea", "Burmeister", "", ""),
    ("Franziska", "Bühl", "b3505", ""),
    ("Adrian", "Chitralla", "c1057", ""),
    ("Xiaoyue", "Dai", "", ""),
    ("Niayesh", "Ebrahimi", "", ""),
    ("Fabian", "Everding", "e1086", ""),
    ("David", "Fuhry", "f1812", "https://orcid.org/0000-0002-9573-1169"),
    ("Fojan", "Gharibnejad", "g1997", ""),
    ("Ellimo", "Helmholz", "", ""),
    ("Josefine", "Huff", "", ""),
    ("Nepomuk", "Kindermann", "", ""),
    ("Carla", "Klein", "", ""),
    ("Katharina", "Krannich", "", ""),
    ("Peng", "Li", "", ""),
    ("Si", "Li", "", ""),
    ("Richard", "Limbert", "l1784", "https://d-nb.info/gnd/1193676525"),
    ("Celine", "Lippmann", "", ""),
    ("Christofer", "Meinecke", "", "https://orcid.org/0000-0002-5637-9975"),
    ("Marta", "Nahlik", "", ""),
    ("Mai Anne", "Nguyen", "", ""),
    ("Simon", "Niemöller", "", ""),
    ("Samuel", "Pietruska", "", ""),
    ("Vera", "Piontkowitz", "p1948", "https://orcid.org/0000-0003-3605-3609"),
    ("Stefanie J.", "Pohl", "", ""),
    ("Martin", "Reckziegel", "", ""),
    ("Alan", "Riedel", "", ""),
    ("Susan", "Rink", "", ""),
    ("Camilo", "Salazar Lozada", "s4713", "https://d-nb.info/gnd/1310765863"),
    ("Martin", "Schliephacke", "", ""),
    ("Patrick", "Schültzke", "", ""),
    ("Sergio", "Vanegas", "", ""),
    ("Toni", "Walter", "w3072", ""),
    ("Maj", "Zeising", "", ""),
    ("Yuanjun", "Zhao", "", ""),
)

SOURCE_PEOPLE = DIRECTORY_TEAM + REGISTER_ADDITIONS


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
                             "team_as_listed": [f"{given} {family}" for given, family, _, _ in DIRECTORY_TEAM],
                             "people": people,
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


def _crate_person_id(person):
    if url := person.get("identifier") or person.get("url"):
        return url
    # Retain fragments used for the two directory members without individual URLs.
    if person["name"] in ("Kim Grote", "Veronika Keller"):
        return "#source-person-" + person["family_name"].casefold()
    return "#source-person-" + quote(person["name"].casefold().replace(" ", "-"), safe="-")


def hdm_credits():
    """Graph additions for the root dataset, linked agents and their source dataset."""
    nodes = [{"@id": ORCID, "@type": "Person", "name": "Dominik Ukolov",
              "affiliation": {"@id": "#jena-digital-humanities"}},
             {"@id": "#jena-digital-humanities", "@type": "Organization", "name": AFFILIATION}]
    people = []
    source = responsibilities()["source_catalogue"]
    directory_people = []
    for person in source["people"]:
        ident = _crate_person_id(person)
        if person["name"] in source["team_as_listed"]:
            directory_people.append({"@id": ident})
        node = {"@id": ident, "@type": "Person", "name": person["name"]}
        if person.get("url") and person["url"] != ident:
            node["sameAs"] = {"@id": person["url"]}
            nodes.append({"@id": person["url"], "@type": "WebPage", "name": person["name"]})
        nodes.append(node)
        people.append({"@id": ident})
    nodes.extend([{"@id": "#leipzig-musixplora", "@type": "CreativeWork", "name": "musiXplora",
                   "editor": people[0], "contributor": people[1:], "url": {"@id": SOURCE},
                   "description": "Contributor names are drawn from the musiXplora editorial register "
                                  "and the Leipzig project directory."},
                  {"@id": SOURCE, "@type": "WebPage", "name": "musiXplora · Forum für Digital Humanities Leipzig",
                   "mentions": directory_people}])
    return {"creator": {"@id": ORCID}}, nodes, {"isBasedOn": {"@id": "#leipzig-musixplora"}}


def credits_html(lang):
    de = lang == "de"
    def link(url, label):
        return '<a href="' + escape(url, quote=True) + '">' + escape(label) + '</a>'

    roles = responsibilities()
    source = roles["source_catalogue"]
    def person_link(person):
        url = person.get("url") or person.get("identifier")
        return link(url, person["name"]) if url else escape(person["name"])

    editor, *others = source["people"]
    others.sort(key=lambda p: (p["family_name"].casefold(), p["given_name"].casefold()))
    listing = "".join("<li>" + person_link(person) + "</li>" for person in others)
    directory = link(SOURCE, "Leipziger Projektverzeichnis vom 19. Dezember 2022" if de
                     else "Leipzig project directory of 19 December 2022")
    provenance = ("Die Angaben zur Mitwirkung stammen aus dem Bearbeiterverzeichnis von musiXplora und dem "
                  if de else "Contributors are listed in the musiXplora editorial register or the ")
    return ('<section id="credits"><h2>' + ("Mitwirkende und Kontakt" if de else "Credits and contact")
            + '</h2><p><strong>' + ("Datenausgabe und Software" if de else "Data edition and software")
            + '</strong> · ' + link(ORCID, "Dominik Ukolov") + ", " + escape(AFFILIATION)
            + ' · ' + link(roles["project_contact"]["url"], "Kontakt" if de else "Contact")
            + '</p><p><strong>musiXplora</strong> · ' + escape(INSTITUTION) + '. '
            + ("Herausgeber" if de else "Editor") + ' · ' + person_link(editor) + '.</p>'
            + '<details><summary>' + ("Weitere Mitwirkende am Leipziger Forschungsprojekt" if de
                                     else "Other contributors to the Leipzig research project")
            + f' ({len(others)})</summary><ul>' + listing + '</ul></details>'
            + '<p>' + provenance + directory + '.</p></section>')
