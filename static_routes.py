"""Generate project-relative entry points for a plain HTTP static catalogue."""

import argparse
import json
import os
import re
import shutil
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

FORMAT = "openMusiXplora-static-editions/1"
SOURCE = Path(__file__).with_name("static-site")
# An archive project is an origin-relative directory, never a URL or an arbitrary file.
PROJECT_PATH = re.compile(r"/(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*")
GATEWAYS = ("index.html", "record.html", "resolve.html", "404.html")
SHELL = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>openMusiXplora Portable</title><style>
body{font:1rem/1.55 system-ui,sans-serif;color:#192c28;background:#f7f7f2;margin:8vh max(5vw,1rem)}
main{max-width:40rem}a{color:#134f42}h1{font:2.4rem Georgia,serif}
</style></head><body><main><h1>openMusiXplora Portable</h1>
<p id="status" role="status">Opening the catalogue… <span lang="de">Katalog wird geöffnet …</span></p>
<p><a id="catalogue" __LINK__>Catalogue · <span lang="de">Katalog</span></a></p>
<noscript><p>Enable JavaScript to resolve an original identifier. <span lang="de">Für die Auflösung einer Originalkennung ist JavaScript erforderlich.</span></p></noscript>
</main><script type="module">
const original = new URL(location.href);
let base = new URL("./", original);
const status = document.getElementById("status"), link = document.getElementById("catalogue");
async function openCatalogue() {
  // A Pages error document is served at the requested URL, including its original path.
  // Locate the nearest catalogue without assuming the origin root or a project name.
  while (true) {
    let register;
    try {
      const r = await fetch(new URL("editions.json", base));
      if (r.ok) register = await r.json();
    } catch {}
    if (register?.format === "__FORMAT__" && Array.isArray(register.editions)) {
      link.href = new URL("index.html", base).href;
      link.hidden = false;
      const { resolveStatic } = await import(new URL("routes.mjs", base).href);
      location.replace(resolveStatic(original, base, register).href);
      return;
    }
    const parent = new URL("../", base);
    if (!__WALK__ || parent.href === base.href) break;
    base = parent;
  }
  throw Error();
}
openCatalogue().catch(() => {
  status.textContent = "This address or edition is unavailable. · Diese Adresse oder Datenausgabe ist nicht verfügbar.";
});
</script></body></html>
"""


def generate(root, edition, *, current=None):
    """Write gateways for local editions and registered archive projects on the same origin."""
    rows = [edition] if isinstance(edition, dict) else list(edition)
    if not rows:
        raise ValueError("Missing edition")
    known = []
    for row in rows:
        number, ident, issued = row["number"], row["id"], row["issued"]
        if type(number) is not int or not 1 <= number <= (1 << 53) - 1:
            raise ValueError("Invalid edition number")
        if not re.fullmatch(r"ed-[0-9a-f]{20}", ident) or date.fromisoformat(issued).isoformat() != issued:
            raise ValueError("Invalid edition descriptor")
        if any(previous["number"] == number or previous["id"] == ident for previous in known):
            raise ValueError("Duplicate edition")
        entry = {"number": number, "id": ident, "issued": issued}
        if "projectPath" in row:
            archive = row["projectPath"]
            if not isinstance(archive, str) or not PROJECT_PATH.fullmatch(archive):
                raise ValueError("Expected an absolute same-origin project directory ending in /")
            entry["projectPath"] = archive
        known.append(entry)
    known.sort(key=lambda row: row["number"])
    if current is None:
        current = known[-1]["number"]
    if type(current) is not int or current not in {row["number"] for row in known}:
        raise ValueError("Current edition is absent")
    if any(row["number"] == current and "projectPath" in row for row in known):
        raise ValueError("The current edition must be served from this project")
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    register = {"format": FORMAT, "current": current, "editions": known}
    # Each file is replaced whole. Readers can see the new register only after the
    # corresponding gateway module and entry pages have been installed.
    with TemporaryDirectory(prefix=".static-routes-", dir=root) as staging:
        stage = Path(staging)
        shutil.copyfile(SOURCE / "routes.mjs", stage / "routes.mjs")
        shell = SHELL.replace("__FORMAT__", FORMAT)
        for name in GATEWAYS:
            missing = name == "404.html"
            page = shell.replace("__WALK__", "true" if missing else "false")
            fallback = "record.html" if name in ("record.html", "resolve.html") else "index.html"
            link = "hidden" if missing else f'href="./version/{current}/{fallback}"'
            (stage / name).write_text(page.replace("__LINK__", link), encoding="utf-8")
        (stage / "editions.json").write_text(json.dumps(register, indent=2) + "\n", encoding="utf-8")
        for name in ("routes.mjs", *GATEWAYS, "editions.json"):
            os.replace(stage / name, root / name)
    return register


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("register", type=Path, help="Operator JSON containing current and editions")
    parser.add_argument("root", type=Path, help="Static site root containing the current version/ directory")
    args = parser.parse_args()
    try:
        config = json.loads(args.register.read_bytes())
        if (not isinstance(config, dict) or set(config) - {"current", "editions", "format"}
                or config.get("format", FORMAT) != FORMAT or type(config.get("current")) is not int
                or not isinstance(config.get("editions"), list)):
            raise ValueError("Invalid operator edition register")
        for row in config["editions"]:
            if not isinstance(row, dict) or set(row) - {"number", "id", "issued", "projectPath"}:
                raise ValueError("Unrecognized operator edition fields")
        generate(args.root, config["editions"], current=config["current"])
    except (OSError, TypeError, ValueError, KeyError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
