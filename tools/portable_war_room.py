"""Package the War Room and public demo records as a single offline HTML file.

    python tools/portable_war_room.py /path/to/Token-Wars.html
"""
import base64
import json
import posixpath
import re
import sys
from pathlib import Path

from build_preview import JS, ROOT, STATIC, VENDOR, game_models

IMPORT = re.compile(r"""((?:from\s+|import\s*\(\s*)['"])([./][^'"]+)(['"])""")


def uri(data: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def build(dest: Path):
    sys.path.insert(0, str(ROOT))
    from shipops import dashboard, tv

    modules = {}
    files = [f"js/{name}.js" for name in JS] + ["vendor/" + f for f in VENDOR]
    for path in files:
        def resolve(match):
            spec = match[2]
            local = spec[8:] if spec.startswith("/static/") else posixpath.normpath(
                posixpath.join(posixpath.dirname(path), spec))
            if local not in files:
                raise ValueError(f"{path} imports missing module {local}")
            return match[1] + "war/" + local + match[3]

        source = IMPORT.sub(resolve, (STATIC / path).read_text())
        source = source.replace('loader.loadAsync(`/static/models/${f}`)', 'loader.loadAsync(window.warFiles[f])')
        source = source.replace('fetch("/static/audio/voices.json")', 'fetch(window.warFiles["voices.json"])')
        source = source.replace('fetch(`/static/audio/${f}`)', 'fetch(window.warFiles[f])')
        modules["war/" + path] = uri(source.encode(), "text/javascript")
    modules["three"] = modules["war/vendor/three.module.min.js"]
    assets = {path.name: uri(path.read_bytes(), "model/gltf-binary") for path in game_models()}
    for pattern, mime in (("audio/*.ogg", "audio/ogg"),
                          ("audio/voices.json", "application/json")):
        for path in sorted(STATIC.glob(pattern)):
            assets[path.name] = uri(path.read_bytes(), mime)
    projects = [tv.project(dashboard.project_view(r)) for r in dashboard.DEMO]
    template = (ROOT / "tools/showroom/portable.html.in").read_text()
    content = (template.replace("%%IMPORTS%%", json.dumps({"imports": modules}))
               .replace("%%PATROL%%", uri((STATIC / "tv/patrol.mp4").read_bytes(), "video/mp4"))
               .replace("%%ASSETS%%", json.dumps(assets))
               .replace("%%PROJECTS%%", json.dumps(projects).replace("<", r"\u003c")))
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")
    print(f"{dest} ({len(modules)} modules, {len(assets)} assets)")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
