"""Stream a complete plain-file English/German catalogue to a portable tar.gz."""
import argparse
import contextlib
import gzip
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import tempfile
from itertools import groupby
from urllib.parse import quote, unquote

from catalogue import ORIGIN, SECTIONS, decoded, opened, part
from legal_notices import footer as legal_links
from release_stream import compact, describe, records
from views import collection_label, dataset_metadata, history_notice, word, displayed, evidence_links, relation_list, external_link

PAGE = 100
DIRECTORY_PAGE = 500
LABELS = {
    "en":{"browse":"Browse all records","vocab":"Vocabulary","entry":"Catalogue record","data":"Structured data",
          "next":"Next page","prev":"Previous page","ref":"Referenced entry","original":"Original catalogue wording",
          "section":"Collection","back":"Return to the record","source":"Source reference","welcome":"The catalogue is preserved here as linked, static pages.",
          "evidence":"Source references","home":"Catalogue home","items":"Entries","file":"JSON file"},
    "de":{"browse":"Alle Einträge durchsuchen","vocab":"Vokabular","entry":"Katalogeintrag","data":"Strukturierte Daten",
          "next":"Nächste Seite","prev":"Vorherige Seite","ref":"Nur als Verweis überliefert","original":"Wortlaut der Quelle",
          "section":"Sammlung","back":"Zurück zum Eintrag","source":"Quellennachweis","welcome":"Der Katalog ist hier in Form verknüpfter statischer Seiten zugänglich.",
          "evidence":"Quellennachweise","home":"Katalogübersicht","items":"Einträge","file":"JSON-Datei"},
}


def key_for(identifier):
    """Direct lower-case IDs survive; all other IDs use case-sensitive UTF-8 hex."""
    if re.fullmatch(r"[a-z0-9_-]+",identifier) and identifier not in {"con","prn","aux","nul",*[f"com{i}" for i in range(1,10)],*[f"lpt{i}" for i in range(1,10)]}:
        return identifier
    return "~"+identifier.encode("utf-8").hex()


def concept_key(identifier):
    return hashlib.sha256(identifier.encode("utf-8")).hexdigest()


def install_archive(temp, target):
    """Publish a complete file once, including on filesystems without hard links."""
    lock = target.with_name("." + target.name + ".installing")
    lock.mkdir()
    try:
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        os.replace(temp, target)
    finally:
        lock.rmdir()


def esc(value):return html.escape(str(value),quote=True)


def a(url,text):return '<a href="'+esc(url)+'">'+esc(text)+'</a>'


def component_citation(label, identifier, version, record_path, local_path):
    """The archive can identify its source before a composite edition is assembled."""
    return {
        "title": label,
        "identifier": identifier,
        "source_version": version,
        "source_url": ORIGIN + "/version/" + part(version) + record_path,
        "archive_path": local_path,
    }


def archive_metadata(citation, source=None):
    return dataset_metadata(citation["title"], citation["source_url"], citation["source_version"],
                            ident=citation["identifier"], source=source)


def citation_html(lang, citation, version_label):
    de = lang == "de"
    title = "Zitierempfehlung" if de else "Cite this record"
    location = "Datei im Archiv" if de else "File in this archive"
    return (
        '<section id="' + lang + '-citation"><h2>' + title + '</h2><p>'
        + esc(citation["title"]) + ". openMusiXplora, " + esc(version_label)
        + " " + esc(citation["source_version"]) + ", ID " + esc(citation["identifier"])
        + ". " + a(citation["source_url"], citation["source_url"])
        + '</p><p><small>' + location + ' · <code>' + esc(citation["archive_path"])
        + '</code></small></p></section>'
    )


def evidence_help(lang):
    if lang == "de":
        return (
            "<h1>Quellennachweise lesen</h1><p>Ein Quellennachweis bezeichnet die Stelle im "
            "überlieferten Katalogexport, aus der eine Angabe stammt. So lässt sich etwa eine "
            "Namensform oder eine Beziehung auf die zugrunde liegende Katalogangabe zurückführen. "
            "Die historische Aussage bedarf gegebenenfalls weiterer Quellen.</p><dl>"
            "<dt>Sammlung und Zeilennummer</dt><dd>Die Sammlung beschreibt den Inhalt der "
            "Quelldatei. Die Zählung der Einträge beginnt bei null.</dd>"
            "<dt>Nachweiskennung</dt><dd>Die verlinkte JSON-Datei fasst mehrere Nachweise zusammen. "
            "Das Verweisziel enthält die Kennung des zugehörigen Eintrags in dieser Datei.</dd>"
            "<dt>Prüfsummen</dt><dd><code>source_sha256</code> kennzeichnet den Inhalt der vollständigen "
            "Quelldatei, <code>row_sha256</code> den des einzelnen Eintrags. Anhand dieser Werte lässt "
            "sich die Übereinstimmung mit einer erhaltenen Kopie prüfen.</dd></dl>"
            "<p>Nennen Sie beim Zitieren einer Angabe neben Titel, Originalkennung und Version des Katalogexports "
            "auch die Nachweiskennung. Für Verweise aus der Konkordanz ist deren eigene Versionskennung maßgeblich.</p>"
        )
    return (
        "<h1>Reading source references</h1><p>A source reference identifies the entry in the "
        "preserved catalogue export from which a statement was drawn. It lets you trace a name form "
        "or a relationship back to the catalogue. Assessing the historical claim may require further sources.</p><dl>"
        "<dt>Collection and source row</dt><dd>The collection describes the contents of the source file. "
        "Row numbering starts at zero.</dd><dt>Evidence ID</dt><dd>The linked JSON file groups several "
        "references together. The link target includes the evidence ID for the corresponding entry in that file.</dd>"
        "<dt>Checksums</dt><dd><code>source_sha256</code> identifies the contents of the whole source file "
        "and <code>row_sha256</code> those of the individual row. Compare these values with another copy to "
        "check that its contents match.</dd></dl><p>When citing a particular statement, include its evidence "
        "ID alongside the title, original identifier and catalogue export version. Links supplied by the "
        "external concordance have their own concordance version.</p>"
    )


def help_link(lang, root):
    title = "Quellennachweise lesen" if lang == "de" else "Reading source references"
    return a(root + "evidence.html#" + lang, title)


def evfile(key):
    token,sep,number=key.partition("-")
    if not sep or not re.fullmatch("[0-9a-f]+",token) or not number.isascii() or not number.isdigit():
        raise ValueError("Invalid evidence reference "+repr(key))
    return "e/"+token+"/"+number[:3]+".json"


def evidence_link(key):
    return "../../"+evfile(key)+"#/"+key


def item_link(identifier,lang):
    return "../"+key_for(identifier)+"/index.html#"+lang


def concept_link(identifier,lang):
    return "../../v/"+concept_key(identifier)+".html#"+lang


def section_file(kind,n,suffix):
    if n==1:return ("index.html" if suffix=="html" else "data.json")
    return kind+"-"+str(n)+"."+suffix


def link_page(kind,n,lang):
    if n==1:return "index.html#"+lang+"-"+kind
    return section_file(kind,n,"html")+"#"+lang


def link_data(kind,n):
    if n==1:return "data.json#/collections/"+kind
    return section_file(kind,n,"json")


APP_LINK = re.compile(r'href="/(de|en)/(id|vocab)/([^"]+)"')


SOURCE_ENTITY_LINK=re.compile(r'<a href="/(de|en)/id/([^"]+)">(.*?)</a>',re.S)


def localise_links(markup,known):
    def resolve_entity(match):
        lang,tail,label=match.groups()
        ident=unquote(html.unescape(tail))
        if ident not in known:
            note="Unresolved target as recorded" if lang=="en" else "Zielangabe ohne nachgewiesenen Eintrag"
            return '<span title="'+note+'">'+label+'</span>'
        return '<a href="'+esc(item_link(ident,lang))+'">'+label+'</a>'
    markup=SOURCE_ENTITY_LINK.sub(resolve_entity,markup)
    def link_evidence(match):
        return 'href="'+esc(evidence_link(match.group(1)))+'"'
    markup=re.sub(r'href="/(?:api/v1|en|de)/evidence/([a-f0-9]+-[0-9]+)"',link_evidence,markup)
    """Use the same display rules as the API-backed site with portable links."""
    def relative_target(match):
        lang,kind,tail=match.groups()
        tail=html.unescape(tail)
        target=item_link(unquote(tail),lang) if kind=="id" else concept_link("/vocab/"+tail,lang)
        return 'href="'+esc(target)+'"'
    return APP_LINK.sub(relative_target,markup)


def row_html(lang,kind,row,known,categories=None):
    if kind=="relationships":
        content=relation_list(lang,[row],categories).removeprefix('<ul class="rows"><li>').removesuffix('</li></ul>')
        return localise_links(content,known)
    if kind=="evidence":
        label=collection_label(lang,row["collection"])+" · "+("Zeile " if lang=="de" else "Row ")+str(row["source_row"])
        return a(evidence_link(row["id"]),label)
    label,value=displayed(lang,row)
    return localise_links('<strong>'+label+'</strong> · '+value+evidence_links(lang,row,categories),known)


def related_links(lang, companion):
    source_labels={"zenodo-json":("Historical Zenodo JSON","Historischer JSON-Datensatz auf Zenodo"),
                   "modavis-actor":("MODAVIS entity","MODAVIS-Entität")}
    title="Related identifiers from other datasets" if lang=="en" else "Zugehörige Kennungen aus anderen Datenbeständen"
    rows=[]
    for item in companion["items"]:
        label=source_labels.get(item["scheme"],(item["scheme"],item["scheme"]))[lang=="de"]
        rows.append("<li>"+external_link(item["uri"],label)+" · "+esc(item["value"])+"</li>")
    return '<h2>'+title+'</h2><ul>'+''.join(rows)+'</ul><small>'+a("../../external-concordance.json",companion["version"])+'</small>'


def page(title,content,root="",metadata=""):
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            +metadata+'<title>'+esc(title)+' · openMusiXplora</title><link rel="stylesheet" href="'+root+'site.css"><body>'
            '<header class="wrap"><a href="'+root+'index.html">openMusiXplora</a> · <a href="#en" lang="en">English</a>'
            ' · <a href="#de" lang="de">Deutsch</a></header><main class="wrap">'+content+'</main>'
            '<footer><nav class="wrap" aria-label="Site information / Informationen zum Angebot">'
            +legal_links("en",prefix=ORIGIN)+legal_links("de",prefix=ORIGIN)+'</nav></footer></body></html>')


def translated_sections(builder):
    return "".join('<section lang="'+lang+'" id="'+lang+'">'+builder(lang,LABELS[lang])+'</section>' for lang in ('en','de'))


def relative(value,known):
    """Preserve canonical semantics and add locally navigable archive references."""
    if isinstance(value,list):return [relative(v,known) for v in value]
    if not isinstance(value,dict):return value
    out={k:relative(v,known) for k,v in value.items()}
    if isinstance(value.get("evidence"),list):
        out["local_evidence"]=[evidence_link(ref.rsplit("/",1)[-1]) for ref in value["evidence"] if isinstance(ref,str) and "/evidence/" in ref]
    if isinstance(value.get("id"),str):
        if value["id"].startswith("/vocab/"):
            out["local_json"]="../../v/"+concept_key(value["id"])+".json"
        elif value.get("href","").startswith("/api/v1/evidence/"):
            out["local_json"]=evidence_link(value["id"])
        elif value.get("type") and value.get("label"):
            if value["id"] in known:
                out["local_json"]="../"+key_for(value["id"])+"/data.json"
            else:
                out["target_status"]="unresolved_source_target"
    return out


def write_record(add,profile,sections,index_number,page_size,known,companion=None,categories=None):
    identifier=profile["id"];directory="id/"+key_for(identifier)+"/";document=relative(profile,known)
    citation = component_citation(profile["label"], identifier, profile["dataset_version"],
                                  "/id/" + part(identifier), directory + "index.html")
    document["citation"] = citation
    document["links"]={"self":"data.json","html":"index.html","release":"../../release.json",
                       **{k:link_data(k,1) for k in SECTIONS}}
    known_scan=identifier in ("5419020","5429020")
    if known_scan:
        document["media_availability"]={"status":"metadata_only","file_in_release":False}
    if companion:
        document["external_concordance"]=companion
        document["links"]["concordance"]="../../external-concordance.json"
    def collection(kind,items,n):
        start=(n-1)*page_size
        return {"entity_id":identifier,"dataset_version":profile["dataset_version"],"collection":kind,"offset":start,"count":len(items),
                "items":[relative(x,known) for x in items[start:start+page_size]],"previous":link_data(kind,n-1) if n>1 else None,
                "next":link_data(kind,n+1) if start+page_size<len(items) else None}
    add(directory+"data.json",compact({"profile":document,"collections":{k:collection(k,v,1) for k,v in sections.items()}}))
    def section(lang,l,kind,items,n):
        start=(n-1)*page_size
        out='<h3 id="'+lang+'-'+kind+'">'+esc(word(lang,kind))+' ('+str(len(items))+')</h3>'
        if kind == "evidence":
            out += "<p>" + help_link(lang, "../../") + "</p>"
        if items:
            out+='<ol start="'+str(start+1)+'">'+''.join('<li>'+row_html(lang,kind,r,known,categories)+'</li>' for r in items[start:start+page_size])+'</ol>'
        controls=[a(link_data(kind,n),l["file"])]
        if n>1:controls.append(a(link_page(kind,n-1,lang),l["prev"]))
        if start+page_size<len(items):controls.append(a(link_page(kind,n+1,lang),l["next"]))
        return out+'<nav>'+' · '.join(controls)+'</nav>'
    def home(lang,l):
        summary=('<h1>'+esc(profile["label"])+'</h1><p>'+esc(word(lang,profile["type"]))+' · '+esc(identifier)+'</p>'+
                 ('<p>'+l["ref"]+'</p>' if profile["record_status"]=="reference_only" else '')+
                 '<nav>'+a("../../browse/"+str(index_number)+".html#"+lang,l["browse"])+' · '+a("data.json",l["data"])+' · '
                 +a("#"+lang+"-citation","Zitierempfehlung" if lang=="de" else "Cite this record")+' · '+help_link(lang,"../../")+'</nav>')
        if profile.get("catalogue_history"):
            # Previous editions can live on a different host. Resolve those references online.
            historical = history_notice(lang, profile)
            historical = re.sub(r'href="(/[^"]*)"', lambda m: 'href="' + ORIGIN + m[1] + '"', historical)
            summary += historical
        summary += citation_html(lang, citation, "Katalogexport" if lang == "de" else "catalogue export")
        if known_scan:
            notice="The catalogue describes this scan. The image file is unavailable in this edition." if lang=="en" else "Der Katalog verzeichnet diesen Scan. Die Bilddatei ist in dieser Datenausgabe nicht enthalten."
            summary+="<p>"+notice+"</p>"
        if companion:summary+=related_links(lang,companion)
        return summary+"".join(section(lang,l,k,rows,1) for k,rows in sections.items())
    add(directory+"index.html",page(profile["label"],translated_sections(home),"../../",archive_metadata(citation)))
    for kind,items in sections.items():
        for n in range(2,1+(len(items)+page_size-1)//page_size):
            add(directory+section_file(kind,n,"json"),compact(collection(kind,items,n)))
            def body(lang,l):
                return '<h1>'+esc(profile["label"])+'</h1><nav>'+a("index.html#"+lang,l["back"])+'</nav>'+section(lang,l,kind,items,n)
            add(directory+section_file(kind,n,"html"),page(profile["label"],translated_sections(body),"../../",archive_metadata(citation)))


def write_terms(add,db,release):
    listing=[]
    for (blob,) in db.execute("select body from vocabulary order by id"):
        t=decoded(blob);key=concept_key(t["id"]);listing.append((key,t["labels"]))
        citation = component_citation(t["labels"].get("en") or t["labels"]["de"], t["id"], release,
                                      t["id"], "v/"+key+".html")
        add("v/"+key+".json",compact({**t,"citation":citation}))
        def body(lang,l):
            name=t["labels"].get(lang) or t["labels"]["de"]
            return ('<h1>'+esc(name)+'</h1><p>'+esc(t["scheme"])+' · '+esc(t.get("code") or '')+'</p>'
                    +''.join('<p lang="'+k+'">'+esc(v)+'</p>' for k,v in t["labels"].items())
                    +a(key+".json",l["data"])+' · '+a("index.html#"+lang,l["vocab"])
                    +citation_html(lang,{**citation,"title":name},"Katalogexport" if lang=="de" else "catalogue export"))
        add("v/"+key+".html",page(t["labels"]["de"],translated_sections(body),"../",archive_metadata(citation)))
    def index(lang,l):
        return '<h1>'+l["vocab"]+'</h1><ul>'+''.join('<li>'+a(key+".html#"+lang,labels.get(lang) or labels["de"])+'</li>' for key,labels in listing)+'</ul>'
    add("v/index.html",page("Vocabulary",translated_sections(index),"../"))


def write_evidence(add,db):
    dicts={k:(c,s) for k,c,s in db.execute("select token,category,source_sha256 from evidence_catalogue")}
    for path,rows in groupby(db.execute("select id,row_sha256 from evidence_records order by id"),lambda r:evfile(r[0])):
        out={}
        for identifier,checksum in rows:
            token,n=identifier.split("-");collection,source=dicts[token]
            out[identifier]={"collection":collection,"source_row":int(n),"source_sha256":source,"row_sha256":checksum}
        add(path,compact(out))


def render(db_path,target,page_size=PAGE,concordance_path=None):
    if page_size<1 or page_size>500:raise ValueError("Choose a page size from 1 to 500")
    if target.exists():raise FileExistsError(target)
    if concordance_path is None:
        standalone=Path(__file__).with_name("external-concordance.json")
        bundled=Path(__file__).with_name("web")/"concordance.json"
        concordance_path=standalone if standalone.is_file() else bundled
    # An alternate catalogue may use different source IDs. Pass its own supplement
    # explicitly, or omit the file entirely in a stand-alone kit.
    concordance_bytes=concordance_path.read_bytes() if concordance_path.is_file() else None
    companion=json.loads(concordance_bytes) if concordance_bytes else {"records":{}}
    with opened(db_path) as db, tempfile.NamedTemporaryFile(dir=target.parent,prefix=".static-",suffix=".building",delete=False) as tmp:
        temp=Path(tmp.name)
        try:
            meta=describe(db);release=meta["release"]
            known={r[0] for r in db.execute("select id from entities")}
            if pin:=meta.get("vocabulary_hash"):
                h=hashlib.sha256();base=Path(__file__).resolve().parent
                for name in ("vocabulary.py","vocabulary-data.json"):h.update((base/name).read_bytes())
                if h.hexdigest()!=pin:raise ValueError("The generator vocabulary belongs to another release. Use the matching kit.")
            with gzip.GzipFile(filename="",mode="wb",compresslevel=1,mtime=0,fileobj=tmp) as gz, tarfile.open(mode="w|",fileobj=gz,format=tarfile.USTAR_FORMAT,bufsize=1024*1024) as archive:
                def add(name,data):
                    if isinstance(data,str):data=data.encode("utf-8")
                    info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o644;info.mtime=0
                    archive.addfile(info,io.BytesIO(data))
                add("site.css",(Path(__file__).with_name("web")/"site.css").read_bytes())
                lookup={"release":release,"format":"openMusiXplora static archive","page_size":page_size,
                        "entities":int(db.execute("select count(*) from entities").fetchone()[0])}
                if concordance_bytes:
                    lookup["external_concordance"]={"version":companion["version"],"sha256":hashlib.sha256(concordance_bytes).hexdigest(),"counts":companion["counts"]}
                    add("external-concordance.json",concordance_bytes)
                add("release.json",compact(lookup))
                add("evidence.html", page("Source references · Quellennachweise",
                                          translated_sections(lambda lang,l: evidence_help(lang))))
                add("lookup.js", """const params=new URLSearchParams(location.search);
const id=params.get('id');
if(id){
  const ordinary=/^[a-z0-9_-]+$/.test(id) && !/^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])$/.test(id);
  const key=ordinary?id:'~'+Array.from(new TextEncoder().encode(id),byte=>byte.toString(16).padStart(2,'0')).join('');
  location.replace('id/'+key+'/index.html'+(location.hash==='#de'?'#de':'#en'));
}
""")
                lookup_page=translated_sections(lambda lang,l:'<h1>'+l['entry']+'</h1><form action="lookup.html#'+lang+'"><label>musiXplora ID <input name="id" required autocomplete="off"></label><button>'+('Open record' if lang=='en' else 'Eintrag öffnen')+'</button></form><p>'+a("id-map.tsv","ID → URL")+' · '+a("browse/1.html#"+lang,l['browse'])+'</p>')
                add("lookup.html",page("musiXplora ID",lookup_page+'<script src="lookup.js"></script>'))
                add("index.html",page("openMusiXplora",translated_sections(lambda lang,l:'<h1>openMusiXplora</h1><p>'+
                    l["welcome"]+'</p><p>'+esc(release)+' · '+str(lookup["entities"])+'</p><nav>'+
                    a("browse/1.html#"+lang,l["browse"])+' · '+a("lookup.html#"+lang,"musiXplora ID")+' · '+a("v/index.html#"+lang,l["vocab"])+' · '+a("id-map.tsv","ID → URL")+' · '+help_link(lang,"")+'</nav>')))
                categories = dict(db.execute("select token,category from evidence_catalogue"))
                mapping=io.StringIO();mapping.write("original_id\tstatic_path\n");special=[]
                for n,group in groupby(enumerate(records(db,release)),lambda pair:pair[0]//DIRECTORY_PAGE+1):
                    entries=[]
                    for _,(profile,sections) in group:
                        ident=profile["id"];k=key_for(ident);entries.append((k,ident,profile["label"]))
                        mapping.write(ident+"\tid/"+k+"/index.html\n")
                        if k!=ident:special.append([ident,"/id/"+part(ident),"/id/"+k+"/"])
                        linked=companion["records"].get(ident)
                        supplement={"version":companion["version"],"items":linked} if linked else None
                        write_record(add,profile,sections,n,page_size,known,supplement,categories)
                    def browse(lang,l):
                        p='<nav>'+a("../index.html#"+lang,l["home"])
                        if n>1:p+=' · '+a(str(n-1)+".html#"+lang,l["prev"])
                        if n*DIRECTORY_PAGE<lookup["entities"]:p+=' · '+a(str(n+1)+".html#"+lang,l["next"])
                        return '<h1>'+l["browse"]+' · '+str(n)+'</h1>'+p+'</nav><ul>'+''.join('<li>'+a("../id/"+k+"/index.html#"+lang,title)+' · '+esc(i)+'</li>' for k,i,title in entries)+'</ul>'
                    add("browse/"+str(n)+".html",page("Catalogue",translated_sections(browse),"../"))
                    if n%50==0:print(f"Static pages for {n*DIRECTORY_PAGE:,} records",flush=True)
                add("id-map.tsv",mapping.getvalue())
                add("exceptional-routes.json",compact([{"id":i,"incoming":inc,"target":to} for i,inc,to in special]))
                write_terms(add,db,release);write_evidence(add,db)
            tmp.flush();os.fsync(tmp.fileno());install_archive(temp,target)
        except BaseException:
            temp.unlink(missing_ok=True); raise
    print(f"{target}: {target.stat().st_size:,} bytes",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("database",type=Path);parser.add_argument("archive",type=Path)
    parser.add_argument("--page-size",type=int,default=PAGE);parser.add_argument("--concordance",type=Path);args=parser.parse_args();render(args.database,args.archive,args.page_size,args.concordance)
