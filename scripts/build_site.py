# Claude-written. Assembles the static site in _site/ (used by CI and for local testing).
#   1. copies web/ as is
#   2. if engine/deathstrain/ exists, zips it into _site/engine.zip for the Pyodide worker
#   3. writes _site/build.json (engine present?, commit, build time) for the worker to read
# Standard library only. Usage:  python scripts/build_site.py  then  python -m http.server -d _site
import datetime
import json
import os
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB, ENGINE, OUT = ROOT / "web", ROOT / "engine" / "deathstrain", ROOT / "_site"


def stamp_versions(v: str) -> None:
    """Cache-busting for GitHub Pages (a browser may keep old files for minutes): every relative .js/.css reference in the
    built copy gets ?v=<build>, so a new deploy can never mix with cached old modules. Only touches _site, not web/."""
    ref = re.compile(r'(from\s+"|import\("|href="|src="|new URL\(")(\.{0,2}/?[\w./-]+\.(?:js|css))(")')
    for f in list(OUT.rglob("*.js")) + list(OUT.rglob("*.html")):
        text = f.read_text()
        f.write_text(ref.sub(lambda m: f"{m.group(1)}{m.group(2)}?v={v}{m.group(3)}", text))


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(WEB, OUT, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (OUT / ".nojekyll").touch()  # serve files as they are on GitHub Pages
    has_engine = ENGINE.is_dir() and any(ENGINE.rglob("*.py"))
    if has_engine:
        with zipfile.ZipFile(OUT / "engine.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(ENGINE.rglob("*.py")):
                z.write(f, f.relative_to(ENGINE.parent).as_posix())
            # loaders/ and data/ (not data/raw) so the worker can build WorldInputs like the tests do
            for f in sorted((ROOT / "loaders").rglob("*.py")):
                z.write(f, f.relative_to(ROOT).as_posix())
            for f in sorted((ROOT / "data").rglob("*.csv")):
                if "raw" not in f.relative_to(ROOT / "data").parts:
                    z.write(f, f.relative_to(ROOT).as_posix())
        print(f"engine.zip: {len(list(ENGINE.rglob('*.py')))} modules")
    else:
        print("engine/deathstrain not found: site built without the engine")
    build = {
        "engine": has_engine,
        "commit": os.environ.get("GITHUB_SHA", "local")[:7],
        "built": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    (OUT / "build.json").write_text(json.dumps(build, indent=2))
    stamp_versions(build["commit"] + build["built"][11:19].replace(":", ""))
    print(f"built {OUT}: {build}")


if __name__ == "__main__":
    main()
