"""Private, read-only geographical evidence audit of the administrative GPU shortlist."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import io
import json
from pathlib import Path
import tempfile
import zipfile

if __package__:
    from . import places
else:
    import places

BASE = "72150f0f2e4140f090a7518f0691fb330d3f1d79eeab946d9493da64ea682c58"
CORE = "fba89816c5a02c268b559d2b356c712b01e0fd890a11973b8f8e39989506c67e"
CATALOGUE = "07b7c33c996c10bc32e4c42086cd6fab2912acb5cc4c6a8b7a78214ae25ee927"
GEO_SHA = "8be9c75e183ad1b3f2c1e3664059584a6de642da1a0541704bf00f619910d4af"
MAX_CASES = 100


def lines(path):
    op = gzip.open if path.suffix == ".gz" else open
    with op(path, "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def geonames(edition, archive):
    # A unique original authority ID plus a named populated place. The Gazetteer
    # supplies a separate point and aliases; neither is itself a POD area ID.
    if sha(archive) != GEO_SHA:
        raise ValueError("Unexpected GeoNames cities500 file")
    links = defaultdict(set)
    single = {}
    for doc in lines(edition):
        p = doc["profile"]
        if p["type"] != "Place":
            continue
        identifiers = {v["value"] for v in doc["identifiers"] if v["scheme"] == "GEO"}
        for identifier in identifiers:
            links[identifier].add(p["id"])
        if len(identifiers) == 1:
            single[p["id"]] = next(iter(identifiers))
    result = {}
    with zipfile.ZipFile(archive) as z, z.open("cities500.txt") as f:
        for line in io.TextIOWrapper(f, encoding="utf-8"):
            row = line.rstrip("\n").split("\t")
            gid = row[0]
            if len(links.get(gid, ())) != 1 or row[6] != "P" or row[7] not in {"PPL","PPLA","PPLA2","PPLA3","PPLA4","PPLC"}:
                continue
            sid = next(iter(links[gid]))
            if single.get(sid) != gid:
                continue
            names = {places.fold(n) for n in [row[1],row[2],*row[3].split(",")] if len(n.strip()) >= 3}
            result[sid] = (gid,row[8],names,(float(row[4]),float(row[5])))
    return result


def compare(src,area,parents,geo=None):
    if src.country is None or area.country_codes != {src.country} or area.role not in src.roles():
        return None,"country-or-geographic-level"
    official = places.AGS_AREA.fullmatch(area.id)
    if official:
        if (len(src.path) >= 5 and len(src.path[-1]) == 3 and "".join(src.path[3:]) == official[1]
                and any(places.keys(n) & places.keys(area.name) for n in src.names)):
            return {"basis":"official-municipal-code","authority":f"https://www.statistikportal.de/de/gemeindeverzeichnis/{official[1]}",
                    "source_code":".".join(src.path),"venue":None,"parents":[]},"review"
        return None,"official-code-or-name-disagrees"
    # Check each administrative level independently. A higher-level match cannot
    # cancel a contradictory lower-level hierarchy.
    matched = []
    for role in ("region","county"):
        ps=[p for p in parents if role in p.roles()]
        target=area.comparable(role)
        if not ps or not target:
            continue
        ok=[p for p in ps if any(places.keys(n,role) & target for n in p.names)]
        if not ok:
            return None,"contrary-"+role
        matched.extend({"role":role,"id":p.id,"label":p.label,"url":p.evidence()} for p in ok)
    if not matched:
        return None,"no-independent-regional-or-district-corroboration"
    if not area.points:
        return None,"no-georeferenced-contained-venue-or-official-code"
    origin = src.coordinate if src.coordinate_evidence else None
    authority = None
    if geo:
        gid, cc, names, xy = geo
        if cc != src.country or not (names & {places.fold(n) for n in src.primary_names}):
            return None,"gazetteer-country-or-source-name-conflict"
        if origin and places.distance(origin,xy) > 2:
            return None,"source-and-authority-points-disagree"
        if places.fold(area.name) in names:
            origin = xy
            authority = "https://www.geonames.org/"+gid+"/"
    if not origin:
        return None,"no-independent-source-point-or-authority"
    km,pid,point = min((places.distance(origin,pos), pid, pos) for pos,pid in area.points.items())
    if km > 2:
        return None,"no-exact-contained-venue-within-two-km"
    # A distant close-sounding name next to a real organ cannot be promoted on
    # proximity alone. Lexical-only changes are retained for manual inspection.
    return {"basis":"authority-name-and-nearby-venue" if authority else "hierarchy-and-nearby-venue",
            "parents":matched,"venue":pid,"venue_coordinates":point,"source_or_authority_coordinates":origin,
            "source_coordinate_evidence":list(src.coordinate_evidence[:2]),"distance_km":round(km,4),
            "authority":authority},"review"


def audit(root,job,output,held,limit=MAX_CASES, fixture=None):
    gpu=root/"runs"/f"gpu-{job}" if fixture is None else fixture
    receipt=json.loads((gpu/"retrieval.json").read_bytes())
    if (str(receipt["job"])!=job or receipt["input_sha256"]!={"public_core":CORE,"catalogue":CATALOGUE}
            or receipt["candidate_spaces"].get("Place")!="administrative areas"):
        raise ValueError("Mismatched job, input or candidate space")
    baseline=root/"runs/edition-1-candidate-9432602/accepted.jsonl"
    if sha(baseline)!=BASE:
        raise ValueError("Mismatched edition candidate")
    current={}; current_owner=defaultdict(set)
    for r in lines(baseline):
        if r["source_type"]=="Place":
            current[r["source_id"]]=r
            if r["relation"]!="enclosing-area":
                current_owner[r["target_id"]].add(r["source_id"])
    old=root/"runs/places-v3"
    cpu={r["source_id"]:r for r in lines(old/"places-review.jsonl")}
    disposition={r["source_id"]:r["disposition"] for r in lines(old/"places-dispositions.jsonl")}
    held_pairs=defaultdict(set); held_owner=defaultdict(set)
    for r in lines(held):
        sid,tid=r["source_id"],r["target_id"]
        held_pairs[sid].add(tid);held_owner[tid].add(sid)
    for sid,packet in cpu.items():
        if current.get(sid,{}).get("relation")=="geographic-context":
            continue
        for c in packet["candidates"]:
            held_owner[c["target_id"]].add(sid)
    edition=root/"inputs/catalogue.jsonl.gz";pod=root/"inputs/pod.sqlite"
    srcs=places.sources(edition,root/"inputs/place-snapshot.json")
    bypath=defaultdict(list)
    for s in srcs.values():
        if s.path and s.status=="master":
            bypath[s.path].append(s.id)
    geo=geonames(edition,root/"inputs/gazetteer/cities500.zip")
    areas,_=places.targets(pod,set())
    homonyms=defaultdict(set)
    for a in areas.values():
        if len(a.country_codes)==1:
            homonyms[(next(iter(a.country_codes)),places.fold(a.name))].add(a.id)
    possible=defaultdict(list); votes=defaultdict(set); seen=set()
    outcome={}; paircounts=Counter(); source_base=Counter(); old_status=Counter()
    for packet in lines(gpu/"lexical-leads.jsonl.gz"):
        if packet["source_type"]=="Person":continue
        if packet["source_type"]!="Place" or any(not c["target_id"].startswith("locadmin:") for c in packet["candidates"]):
            raise ValueError("Venue or unexpected target in administrative lead file")
        sid=packet["source_id"];src=srcs[sid]
        if sid in seen:raise ValueError(f"Duplicate GPU source {sid}")
        seen.add(sid)
        here=current.get(sid,{})
        state=here.get("relation","unlinked");source_base[state]+=1
        old_status[disposition[sid]]+=1
        if state in {"geographic-context","identity"}:
            outcome[sid]="already-covered-direct";continue
        packet_status=Counter()
        def mark(reason):
            packet_status[reason]+=1;paircounts[reason]+=1
        old_targets={c["target_id"] for c in cpu.get(sid,{}).get("candidates",[])}
        parents=places.ancestor_records(src,srcs,bypath)
        for c in packet["candidates"]:
            tid=c["target_id"];a=areas.get(tid)
            if tid==here.get("target_id"):mark("already-covered-enclosing");continue
            if "*" in held_pairs[sid] or tid in held_pairs[sid]:mark("previously-held-pair");continue
            if tid in old_targets:mark("previously-reviewed-candidate");continue
            if cpu.get(sid,{}).get("candidate_count",0)>len(old_targets):mark("incomplete-previous-candidate-list");continue
            if current_owner[tid]-{sid}:mark("target-has-different-direct-owner");continue
            if held_owner[tid]-{sid}:mark("target-has-competing-held-source");continue
            if not a:mark("unverified-area-in-POD");continue
            facts,reason=compare(src,a,parents,geo.get(sid))
            if not facts:mark(reason);continue
            # Recheck equal-name competitors against the complete index, including
            # targets beyond the GPU top five. A missing opposing hierarchy cannot
            # establish exclusive scope; a different documented parent can.
            competitors=[]
            for other in homonyms[(src.country,places.fold(a.name))]-{tid}:
                alt=areas[other]
                if alt.role not in src.roles():continue
                _,why=compare(src,alt,parents,geo.get(sid))
                if why not in {"contrary-region","contrary-county","official-code-or-name-disagrees","no-exact-contained-venue-within-two-km"}:
                    competitors.append(other)
            if competitors or packet["truncated"]:
                mark("ambiguous-or-truncated-shortlist");continue
            row={"source_id":sid,"source_label":src.label,"source_url":src.evidence(),"source_roles":sorted(src.roles()),
                 "country":src.country,"source_status":state,"current_target":here.get("target_id"),"cpu_disposition":disposition[sid],
                 "target_id":tid,"target_label":a.name,"target_role":a.role,"navigator_url":a.url(),"pod_hierarchy":a.hierarchy,
                 "lexical_score":c["lexical_score"],"matched_name":c["matched_name"],"evidence":facts,"decision":"independent-review-required"}
            possible[sid].append(row);votes[tid].add(sid);mark("novel-evidence-packet")
        if not possible.get(sid):
            outcome[sid]="enclosing-only" if state=="enclosing-area" else ("no-novel-candidate" if packet_status else "empty-shortlist")
    if len(seen)!=receipt["Place"]["with_leads"]:
        raise ValueError("Incomplete GPU place lead file")
    candidates=[]
    for sid,options in possible.items():
        if len(options)!=1 or len(votes[options[0]["target_id"]])!=1:
            outcome[sid]="competing-novel-candidates";continue
        row=options[0];candidates.append(row)
        outcome[sid]="potential-upgrade" if row["source_status"]=="enclosing-area" else "potential-first-link"
    candidates.sort(key=lambda r:(r["evidence"]["basis"]!="official-municipal-code",not bool(r["evidence"].get("authority")),
                                  r["evidence"].get("distance_km",0),-r["lexical_score"],r["source_id"]))
    # Keep a disposition for every source place, including those omitted by GPU
    # eligibility or with no name above threshold. No accepted link is emitted.
    for sid,s in srcs.items():
        if sid in outcome:continue
        if sid in current:
            outcome[sid]="covered-without-gpu-lead-"+current[sid]["relation"]
        elif s.status!="master":outcome[sid]="reference-only"
        else:outcome[sid]="no-gpu-candidate"
    if len(outcome)!=len(srcs):raise ValueError("Incomplete source accounting")
    report={"baseline":BASE,"gpu_job":job,"fixture":bool(fixture),"mode":"private-evidence-review-only","no_automatic_links":True,
            "input_sha256":{"source":CATALOGUE,"pod":CORE,"geonames_cities500":GEO_SHA,"cpu_review":sha(old/"places-review.jsonl"),
                            "held_pairs":sha(held),"lexical_leads":sha(gpu/"lexical-leads.jsonl.gz")},
            "places":len(srcs),"gpu_place_sources_seen":len(seen),"prior_coverage_among_leads":dict(source_base),
            "cpu_dispositions_among_leads":dict(old_status),"source_outcomes":dict(Counter(outcome.values())),
            "pair_dispositions":dict(paircounts),"potential_cases":len(candidates),"maximum_review_cases":limit,
            "written_cases":min(limit,len(candidates))}
    output.parent.mkdir(exist_ok=True,parents=True)
    if output.exists():raise FileExistsError(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage=Path(tmp)/"stage";stage.mkdir()
        (stage/"review.jsonl").write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in candidates[:limit]))
        with gzip.open(stage/"dispositions.jsonl.gz","wt",encoding="utf-8") as f:
            for k,v in sorted(outcome.items()):
                f.write(json.dumps({"source_id":k,"outcome":v})+"\n")
        (stage/"receipt.json").write_text(json.dumps(report,indent=2)+"\n")
        stage.rename(output)
    print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","output","held"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--gpu-job",required=True)
    p.add_argument("--smoke-packets",type=Path,help="Private mock GPU receipt and small controlled lead file")
    args=p.parse_args()
    audit(args.root,args.gpu_job,args.output,args.held,fixture=args.smoke_packets)
