"""Install a verified Navigator supplement into a new copy of an edition-specific Pages site."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
import navigator_links as nl
from build_static_site import download
from portable_documentation import export_static as export_handbook
from ops.reconciliation.portable_snapshot import revise_snapshot


def link_or_copy(source, target):
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)


def apply(site, candidate, new_site):
    site, new_site = site.resolve(), new_site.resolve()
    if new_site.exists() or new_site.is_relative_to(site):
        raise ValueError("Choose a new site directory outside the reviewed Pages tree")
    config = json.loads((site / "version/1/site.json").read_bytes())
    version_path = site / "version/1"
    if (config["edition"]["id"] != nl.EDITION or config["edition"]["number"] != 1
            or config["indexSha256"] != nl.INDEX or nl.sha((version_path / "index.json").read_bytes()) != nl.INDEX):
        raise ValueError("Portable edition or index fingerprint mismatch")
    folder = candidate / "server" / nl.EDITION
    info, rows = nl.read(folder,nl.EDITION)
    with tempfile.TemporaryDirectory(prefix=".pages-navigator-",dir=new_site.parent) as temp:
        dest=Path(temp)/"Pages"
        for path in site.rglob("*"):
            if path.is_symlink():
                raise ValueError("Refusing a symbolic link in the source Pages tree")
        shutil.copytree(site,dest,copy_function=link_or_copy)
        version = dest/"version/1"
        with tempfile.TemporaryDirectory(dir=temp) as delta:
            binding = nl.export_binding(Path(delta),nl.EDITION,nl.INDEX,(info,rows),source=folder)
            relative = binding["directory"]
            src, target = Path(delta)/relative, version/relative
            if target.is_dir():
                if {p.name:nl.sha(p.read_bytes()) for p in src.iterdir()} != {p.name:nl.sha(p.read_bytes()) for p in target.iterdir()}:
                    raise ValueError("Existing versioned crosswalk differs")
            else:
                target.parent.mkdir(parents=True,exist_ok=True)
                src.rename(target)
        # Replacing each directory entry preserves the base file behind any hard link.
        for name in ("navigator-links.mjs","record-site.mjs"):
            tmp = Path(temp)/name
            shutil.copyfile(ROOT/"static-site"/name,tmp)
            os.replace(tmp,version/name)
        href=relative+binding["file"]
        config["navigatorLinks"]=binding
        config["downloads"]=[r for r in config["downloads"] if not r["href"].startswith("navigator-links/")]
        config["downloads"].append(download(version/href,href,("MODAVIS Navigator assignments (JSON)","Zuordnungen zum MODAVIS Navigator (JSON)")))
        tmp=Path(temp)/"site.json"
        tmp.write_bytes(nl.encoded(config))
        os.replace(tmp,version/"site.json")
        if (version / "edition-description.json").is_file():
            handbook = version / "documentation"
            if handbook.exists():
                shutil.rmtree(handbook)
            export_handbook(version, preview=bool(config.get("preview")))
        revise_snapshot(version, config, binding, rows)
        dest.rename(new_site)
    return {"edition":nl.EDITION, "version":info["version"], "file":info["file"], "linked_records":len(rows)}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site",type=Path)
    parser.add_argument("candidate",type=Path)
    parser.add_argument("new_site",type=Path)
    args=parser.parse_args()
    print(json.dumps(apply(args.site,args.candidate,args.new_site),indent=2))
