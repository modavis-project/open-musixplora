"""Bind optional separately built distributions to an existing release manifest."""
import argparse
import ctypes
from contextlib import contextmanager
import fcntl
import json
import hashlib
import io
import zipfile
import os
from pathlib import Path
import tarfile
import tempfile
import sys
from release_stream import digest


def static_header(path):
    """Read the release marker from the archive preamble without extracting files."""
    with tarfile.open(path, "r|gz") as tar:
        for index, item in enumerate(tar):
            if item.name == "release.json" and item.isfile() and item.size <= 4096:
                return json.load(tar.extractfile(item))
            if index >= 8:
                break
    raise ValueError("Missing release header in static archive")


@contextmanager
def single_writer(directory):
    fd = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def replace_bytes(path, contents):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as target:
        tmp = Path(target.name)
        try:
            target.write(contents)
            target.flush()
            os.fsync(target.fileno())
            os.chmod(tmp,0o644)
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)


def update_kit(downloads, supplement):
    from export_release import zip_entry
    kit=downloads/"static-mirror-kit.zip"
    newer=io.BytesIO()
    with zipfile.ZipFile(kit) as old, zipfile.ZipFile(newer,"w") as fresh:
        for item in old.namelist():
            if item not in ("STATIC_MIRROR.md","external-concordance.json"):
                with old.open(item) as member:zip_entry(fresh,item,member)
        with Path(__file__).with_name("STATIC_MIRROR.md").open("rb") as guide:
            zip_entry(fresh,"STATIC_MIRROR.md",guide)
        with supplement.open("rb") as data:
            zip_entry(fresh,"external-concordance.json",data)
    replace_bytes(kit,newer.getvalue())


def attach(root, static=None, concordance_csv=None, concordance_json=None):
    downloads=root/"downloads"
    with single_writer(downloads):
        manifest_path=downloads/"manifest.json"
        manifest=json.loads(manifest_path.read_bytes())
        edition=manifest["release"]
        details=[]
        if static:
            marker=static_header(static)
            if marker.get("release")!=edition:
                raise ValueError("Static archive and manifest have different release identifiers")
            details.append((static,f"static-{edition}.tar.gz","HTML and JSON/tar+gzip",
                            "Complete independent static website. Extract it to a plain static host. Includes all original IDs, both languages, full collections with pagination, vocabulary and source evidence."))
        if static:
            os.chmod(static,0o644)
        for file, name, fmt in ((concordance_csv,"external-concordance.csv.gz","CSV/gzip"),
                                (concordance_json,"external-concordance.json","JSON")):
            if file:
                details.append((file,name,fmt,"Supplementary authority concordance. Origin and method are documented separately from the original catalogue assertions."))
        entries={row["name"]:row for row in manifest["files"]}
        for file,name,fmt,scope in details:
            path=downloads/name
            if path.exists():
                if not os.path.samefile(path,file) and digest(path)!=digest(file):
                    raise FileExistsError("A different file already exists at "+str(path))
            else:
                # All release staging files share one filesystem. Hard linking keeps
                # a large ready-rendered mirror from occupying storage twice.
                os.link(file,path)
            entries[name]={"name":name,"bytes":path.stat().st_size,"sha256":digest(path),"format":fmt,"description":scope}
        if concordance_json:
            companion=json.loads(concordance_json.read_bytes())
            component=companion["version"]
            if not isinstance(companion["sources"],dict) or not isinstance(companion["records"],dict):
                raise ValueError("Invalid supplementary concordance metadata")
            for name in ("external-concordance.json","external-concordance.csv.gz"):
                if name in entries:entries[name]["component_version"]=component
            update_kit(downloads,concordance_json)
            readme=downloads/"README.txt"
            marker="\nAdditional distributions\n"
            base=readme.read_text(encoding="utf-8").split(marker)[0]
            extra=(marker+"The static tar.gz contains the entire ready-rendered bilingual catalogue website. Extract it on a plain static host. The static-mirror kit can reproduce this archive.\n"
                   +"external-concordance.json and external-concordance.csv.gz form the separately versioned companion "+component+". They describe links from original musiXplora IDs to previously deposited record JSON and to MODAVIS entity references. The source DOI, version and specific reuse terms accompany each source in the JSON. These links are independent of the original catalogue assertions. The static-mirror kit includes the companion JSON for offline use.\n")
            replace_bytes(readme,(base+extra).encode("utf-8"))
            for name in ("README.txt","static-mirror-kit.zip"):
                path=downloads/name
                entries[name].update(bytes=path.stat().st_size,sha256=digest(path))
        manifest["files"]=[entries[n] for n in sorted(entries)]
        payload=(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n").encode()
        lines=[f'{x["sha256"]}  {x["name"]}' for x in manifest["files"]]
        lines.append(hashlib.sha256(payload).hexdigest()+"  manifest.json")
        replace_bytes(downloads/"SHA256SUMS",("\n".join(lines)+"\n").encode("ascii"))
        replace_bytes(manifest_path,payload)
    print(json.dumps({"release":edition,"files":len(manifest["files"]),"download_bytes":sum(x["bytes"] for x in manifest["files"])}))


def swap_directories(left,right):
    """Atomically exchange two local directories on macOS or Linux."""
    libc=ctypes.CDLL(None,use_errno=True)
    if sys.platform=="darwin":
        function=libc.renamex_np
        result=function(os.fsencode(left),os.fsencode(right),ctypes.c_uint(2))
    elif sys.platform.startswith("linux") and hasattr(libc,"renameat2"):
        result=libc.renameat2(-100,os.fsencode(left),-100,os.fsencode(right),ctypes.c_uint(2))
    else:
        raise RuntimeError("Atomic directory exchange requires macOS or Linux with renameat2")
    if result:
        reason=ctypes.get_errno();raise OSError(reason,os.strerror(reason))


def finalize_rendered(root,static,graph,renderer):
    """Stage all changed representations together without rewriting other dumps."""
    from export_release import STATIC_FILES,zip_entry
    current=root/"downloads"
    with single_writer(root),tempfile.TemporaryDirectory(dir=root,prefix=".checked-downloads-") as temp:
        pending=Path(temp)
        for path in current.iterdir():
            if path.is_symlink() or not path.is_file():raise ValueError("Unexpected download "+path.name)
            os.link(path,pending/path.name)
        manifest=json.loads((pending/"manifest.json").read_bytes())
        edition=manifest["release"];head=static_header(static)
        companion=json.loads((pending/"external-concordance.json").read_bytes())
        if head.get("release")!=edition or head.get("external_concordance",{}).get("version")!=companion["version"]:
            raise ValueError("Static mirror and supplementary concordance do not match the edition")
        static_name="static-"+edition+".tar.gz"
        for name,path in ((static_name,static),("relationships.nt.gz",graph)):
            (pending/name).unlink();os.chmod(path,0o644);os.link(path,pending/name)
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,"w") as kit:
            for name in (*STATIC_FILES,"STATIC_MIRROR.md","external-concordance.json"):
                with (renderer/name).open("rb") as f:zip_entry(kit,name,f)
        replace_bytes(pending/"static-mirror-kit.zip",raw.getvalue())
        readme=pending/"README.txt"
        text=readme.read_text().split("\nRendered archive details\n")[0]
        text+="\nRendered archive details\nThe static website includes the external concordance as a separately identified supplement, with per-record links where available. Source-oriented relationships retain the role of the other endpoint when catalogued. Original target strings lacking a separate catalogue identity remain unresolved in both the website and the RDF graph. Original IDs 5419020 and 5429020 describe scans of music roll 4039020 whose image files are unavailable in this edition.\n"
        replace_bytes(readme,text.encode("utf-8"))
        for row in manifest["files"]:
            if row["name"] in (static_name,"relationships.nt.gz","static-mirror-kit.zip","README.txt"):
                path=pending/row["name"];row.update(bytes=path.stat().st_size,sha256=digest(path))
        payload=(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n").encode()
        lines=[f'{f["sha256"]}  {f["name"]}' for f in manifest["files"]]
        lines.append(hashlib.sha256(payload).hexdigest()+"  manifest.json")
        replace_bytes(pending/"SHA256SUMS",("\n".join(lines)+"\n").encode())
        replace_bytes(pending/"manifest.json",payload)
        os.chmod(pending,0o755)
        swap_directories(current,pending)
    print(json.dumps({"release":edition,"manifest_sha256":hashlib.sha256(payload).hexdigest(),"file_count":len(manifest["files"])}),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("root",type=Path)
    p.add_argument("--static",type=Path);p.add_argument("--concordance-csv",type=Path);p.add_argument("--concordance-json",type=Path)
    p.add_argument("--final-graph",type=Path);p.add_argument("--renderer",type=Path)
    a=p.parse_args()
    if a.final_graph or a.renderer:
        if not (a.static and a.final_graph and a.renderer):p.error("Provide --static, --final-graph and --renderer together")
        finalize_rendered(a.root,a.static,a.final_graph,a.renderer);p.exit()
    if not any((a.static,a.concordance_csv,a.concordance_json)):p.error("Supply at least one distribution")
    attach(a.root,a.static,a.concordance_csv,a.concordance_json)
