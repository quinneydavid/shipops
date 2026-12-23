#!/usr/bin/env python3
"""Build a standalone War Room preview (static files, demo data baked in, no server needed).

    python tools/build_preview.py OUT_DIR

Paths are rewritten to be relative, /api/weather is replaced by fixed demo weather, and the .glb models are
converted to self-contained glTF JSON (for static hosts that do not serve .glb).
"""
import base64, json, re, shutil, struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "shipops" / "web" / "static"
JS = ["war3d", "crew", "world", "env", "lighting", "realism", "broadcast", "minimap", "fielddesk", "command", "frequency", "tour", "fieldcam", "closeups", "sightlines", "recap", "airtime", "mutter", "sound", "models", "fx", "life", "panel", "operations", "armoury", "territory", "front", "frontline", "swarm", "assaults", "scouts", "outage", "bases", "supply", "ruins", "icons", "buildings", "harvest", "convoys", "harbour", "workshops", "conveyor", "skywatch", "wire", "slim", "barracks", "queues", "squads", "footmen", "officers", "damage", "evening", "salvage", "lots", "bays"]
VENDOR = ["three.module.min.js", "three-addons/loaders/GLTFLoader.js", "three-addons/utils/BufferGeometryUtils.js",
          "three-addons/utils/SkeletonUtils.js", "three-addons/environments/RoomEnvironment.js", "three-addons/postprocessing/GTAOPass.js", "three-addons/shaders/GTAOShader.js", "three-addons/shaders/PoissonDenoiseShader.js", "three-addons/math/SimplexNoise.js", *[f"three-addons/postprocessing/{f}.js" for f in
          ("EffectComposer", "RenderPass", "UnrealBloomPass", "OutputPass", "Pass", "ShaderPass", "MaskPass")],
          *[f"three-addons/shaders/{f}.js" for f in ("CopyShader", "LuminosityHighPassShader", "OutputShader")]]
WEATHER = ('Promise.resolve({ enabled: true, kind: "partly", cloud: 40, precip: 0, wind: 10, wind_dir: 200, temp: 30, '
           'tz: "Europe/Amsterdam", sunrise: "2026-11-16T06:55", sunset: "2026-11-16T19:01" })')

PAGE = """<title>ShipOps War Room</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
/* single dark look: a full-screen broadcast view, like a live match */
:root { --ground: #07090a; --ink: #dce3cc; --edge: #5a6248; color-scheme: dark; }
html, body { height: 100%; }
body { background: var(--ground); color: var(--ink); overflow: hidden; font-family: system-ui, sans-serif; }
[hidden] { display: none !important; }
#war { position: fixed; inset: 0; background: var(--ground); }
#view button { font: 12px system-ui, sans-serif; color: var(--ink); background: #1b2018; border: 1px solid var(--edge); border-radius: 4px; padding: 3px 8px; cursor: pointer; }
#war button:focus-visible, #view button:focus-visible { outline: 2px solid #ffc857; outline-offset: 2px; }
#view { margin:6px 0; display:flex; gap:4px; }
#view button[aria-pressed="true"] { background: #ffc857; color: #1a1206; border-color: #ffc857; }
@media (max-width: 700px) { #view { top: calc(92px + env(safe-area-inset-top, 0px)); } }
#loading { position: fixed; inset: 0; display: grid; place-items: center; font: 600 15px system-ui, sans-serif; letter-spacing: .08em; color: var(--ink); pointer-events: none; }
</style>
<div id="war"></div>
<div id="view" hidden role="group" aria-label="Time and weather">
  <button id="v-live" aria-pressed="true">Live</button><button id="v-night" aria-pressed="false">Night</button><button id="v-storm" aria-pressed="false">Storm</button><button id="v-dawn" aria-pressed="false">Dusk</button>
</div>
<div id="loading">LOADING THE BATTLEFIELD...</div>
<script type="importmap">{"imports":{"three":"./vendor/three.module.min.js"}}</script>
<script type="module">
const projects = DATA;
window.__shipopsDemo = true; window.__shipopsPreview = true;
const mod = await import("./js/war3d.js");
const war = await mod.start(document.getElementById("war"));
document.getElementById("loading").hidden = true;
war.update(projects);
const views = { "v-live": null, "v-night": { hour: 22 }, "v-storm": { kind: "storm", hour: 15 }, "v-dawn": { hour: 18.9 } };
const bar = document.getElementById("view"); document.querySelector(".wr-preview").appendChild(bar); bar.hidden = false;
bar.addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return;
  for (const x of bar.querySelectorAll("button")) x.setAttribute("aria-pressed", String(x === b));
  war.setView(views[b.id]); });
setInterval(() => war.update(projects), 10000);
</script>
"""


def game_models():
    """Ship only models explicitly referenced by the game, never leftover exports."""
    names = set(re.findall(r'"([a-z0-9-]+\.glb)"', (STATIC / "js/models.js").read_text()))
    for name in sorted(names):
        yield STATIC / "models" / name


def glb_to_json(src: Path, dst: Path) -> None:
    b = src.read_bytes(); off = 12; doc = None; binc = b""
    while off < len(b):
        ln, ty = struct.unpack("<II", b[off:off + 8]); chunk = b[off + 8:off + 8 + ln]; off += 8 + ln
        if ty == 0x4E4F534A: doc = json.loads(chunk)
        elif ty == 0x004E4942: binc = chunk
    doc["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(binc).decode()
    dst.write_text(json.dumps(doc, separators=(",", ":")))


def main(out: Path) -> None:
    sys.path.insert(0, str(ROOT))
    from shipops import dashboard as d, tv
    if out.exists(): shutil.rmtree(out)
    (out / "js").mkdir(parents=True); (out / "models").mkdir()
    shutil.copytree(STATIC / "audio", out / "audio")
    for name in JS:
        s = (STATIC / "js" / f"{name}.js").read_text()
        s = s.replace('"/static/js/', '"./').replace('"/static/vendor/', '"../vendor/')
        s = s.replace("loader.loadAsync(`/static/models/${f}`)", "loader.loadAsync(new URL(`../models/${f}`, import.meta.url).href)")
        s = s.replace('fetch("/static/audio/voices.json")', 'fetch(new URL("../audio/voices.json", import.meta.url))')
        s = s.replace('fetch(`/static/audio/${f}`)', 'fetch(new URL(`../audio/${f}`, import.meta.url))')
        s = re.sub(r'"([a-z-]+)\.glb"', r'"\1.json"', s)
        s = s.replace('fetch("/api/weather").then((r) => r.json())', WEATHER)
        (out / "js" / f"{name}.js").write_text(s)
    for v in VENDOR:
        (out / "vendor" / v).parent.mkdir(parents=True, exist_ok=True); shutil.copy(STATIC / "vendor" / v, out / "vendor" / v)
    for g in game_models(): glb_to_json(g, out / "models" / f"{g.stem}.json")
    shutil.copy(STATIC / "models" / "CREDITS.md", out / "models" / "CREDITS.md")
    for page in (ROOT / "tools" / "showroom").glob("*.html"):     # model check pages (buildings.html, vehicles.html)
        shutil.copy(page, out / f"showroom-{page.stem}.html")
    data = json.dumps([tv.project(d.project_view(r)) for r in d.DEMO])
    (out / "index.html").write_text(PAGE.replace("DATA", data))
    print(out)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
