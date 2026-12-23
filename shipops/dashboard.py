"""ShipOps dashboard: a small read-only API over the registry + a single-page front end (enterprise views and the
War Room). Runs next to the CLI; put it behind your sign-in proxy. Nothing here can change a VM.

  shipops dashboard [--port 8740] [--demo]
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

from . import image as imagemod
from . import pipeline as pipelinemod
from . import registry as registrymod
from . import session as sessionmod
from . import saver
from . import shortlink

STAGES = ["Idea", "VM up", "Building", "PR open", "Deployed", "Public"]
STATIC = Path(__file__).parent / "web" / "static"

# War Room building per project: keyword rules first, else a stable pick from the pool by name. Override with
# the building in project.yaml on the default branch or the existing registry choice.
BUILDING_RULES = [
    (("brisket", "bbq", "cook", "kitchen", "smoke"), "factory"),
    (("miles", "card", "finance", "money", "bank"), "vault"),
    (("gt7", "race", "copilot", "car"), "garage"),
    (("home", "assistant", "house"), "dome"),
    (("dash", "ops", "monitor"), "command"),
]
BUILDING_POOL = ["factory", "vault", "garage", "dome", "hangar", "lab", "depot", "tower"]


def building_kind(name: str, override: str | None = None) -> str:
    if override:
        return override
    low = name.lower()
    for words, kind in BUILDING_RULES:
        if any(w in low for w in words):
            return kind
    return BUILDING_POOL[int(hashlib.sha256(name.encode()).hexdigest(), 16) % len(BUILDING_POOL)]


def stage_and_percent(row: dict) -> tuple[str, int]:
    """Derived, never typed: Idea 0, VM up 10, Building 10-60 by the agent's checklist, PR open 70, Deployed 90,
    Public 100 (or 100 at its own end state when it will never deploy/publish)."""
    x = row.get("extra") or {}
    if x.get("public"):
        return "Public", 100
    if x.get("deployed"):
        end_here = x.get("code") in (None, "private") or x.get("runs_on") in ("vm-only",)
        return "Deployed", 100 if end_here and x.get("final") else 90
    if x.get("prs_open"):
        return "PR open", 70
    state = row.get("state", "idea")
    if state in ("idea", "imported") and row.get("vm_ext_id"):   # a VM exists: the old label is stale (repaired by the tick)
        state = "booting"
    if state in ("idea", "imported"):
        return "Idea", 0
    if state in ("creating", "created", "booting"):
        return "VM up", 10
    done, total = int(x.get("todo_done") or 0), int(x.get("todo_total") or 0)
    pct = 10 + int(50 * done / total) if total else 15
    return "Building", min(pct, 60)


WORKING_WINDOW = 1800          # a login lost within 30 min of the agent working counts as "in the middle of a job"


def working(x: dict, now: float | None = None) -> bool:
    """Pure: is the project's agent doing a job (a turn in progress, or busy in the last 30 minutes)?"""
    turns = int(x.get("agents") or 0) - int(x.get("agents_waiting") or 0)
    at = x.get("last_activity")
    recent = type(at) in (int, float) and 0 <= (time.time() if now is None else now) - at < WORKING_WINDOW
    return turns > 0 or recent


def login_alert(row: dict, now: float | None = None) -> bool:
    """Pure: warn about the Claude login only when it is lost in the middle of a job. Claude sessions log out all the
    time; an idle VM that is logged out is asked for the login when work starts there (change / Start session).
    OpenCode projects need no Claude login."""
    x = row.get("extra") or {}
    if x.get("login") not in ("needs_login", "wrong_auth") or row.get("harness") not in (None, "claude"):
        return False
    if x.get("provider") not in (None, "claude") or x.get("probe_ok") is False:
        return False
    if x.get("power") == "OFF" or row.get("state") == "cold":
        return False
    from . import tv
    now = time.time() if now is None else now
    return all(k not in x or tv.fresh(x[k], now) for k in ("login_at", "probe_at")) and working(x, now)


def project_view(row: dict) -> dict:
    from . import tv
    x = row.get("extra") or {}
    stage, pct = stage_and_percent(row)
    waiting = []
    alert = login_alert(row)
    if alert:
        waiting.append(f"Claude login lost on {row['name']} in the middle of a job")
    for k in x.get("secrets_needed") or []:
        waiting.append(f"secret {k} for {row['name']}")
    for pr in x.get("prs_waiting") or []:
        waiting.append(f"merge {pr}")
    return {
        "name": row["name"], "owner": row.get("owner"), "harness": row.get("harness"), "model": row.get("model"),
        "state": row.get("state"), "stage": stage, "percent": pct, "stage_index": STAGES.index(stage),
        "repo": row.get("repo"), "ip": row.get("ip"), "ssh_user": x.get("ssh_user") or "dev",   # VM login (not your Mac user)
        "cluster": row.get("cluster"), "size": row.get("size"),
        "idea": x.get("idea"), "runs_on": x.get("runs_on") or ("OpenCode host" if x.get("runs_on_host") else None), "drift": x.get("host_drift") or [], "llm": x.get("llm"), "access": x.get("access"),
        "busyness": x.get("busyness", "idle"), "load": x.get("load"), "mem_pct": x.get("mem_pct"),
        "agents": x.get("agents", 0), "agents_waiting": min(x.get("agents_waiting", 0), x.get("agents", 0)), "login": x.get("login"), "login_expires": x.get("login_expires"), "login_alert": alert, "login_idle": tv.login_idle(x, time.time()),
        "login_link": f"/l/{x['login_code']}" if shortlink.fresh(x) else None,   # never the full URL in the API
        "can_login": bool(row.get("vm_ext_id") and row.get("repo") and not x.get("adopted")
                          and x.get("login") not in ("ok", "renew_soon")),     # the page offers Log in (VM woken if off)
        "can_session": bool(row.get("vm_ext_id") and row.get("repo") and not x.get("adopted")),
        "session_url": x.get("session_url"), "links": x.get("links") or {}, "tokens": x.get("tokens"),
        "building": building_kind(row["name"], x.get("declared_building") or x.get("building")), "waiting": waiting,
        "needs_pending": x.get("needs_pending") or [],
        "commits_today": x.get("commits_today", 0), "ci": x.get("ci"), "pipeline": None,
        "parked": row.get("state") == "imported" and not x.get("deployed") and not row.get("vm_ext_id"),   # existing code, nothing runs, no VM
        "updated": row.get("updated"),
    }


CI_WORD = {"passed": "passing", "failed": "failing", "running": "running"}


def with_pipeline(view: dict, pipe: dict | None) -> dict:
    """Attach the compact pipeline; the checks stage also fills `ci` when nothing else set it (War Room events)."""
    view["pipeline"] = pipelinemod.summary(pipe)
    if pipe and not view.get("ci"):
        view["ci"] = CI_WORD.get((view["pipeline"]["stages"] or {}).get("ci"))
    return view


TONES = ("blue", "violet", "gold", "ok")       # app.css .tone-* ; an owner's tone is git.owners.<owner>.tone


def owner_style(settings, names: list[str]) -> dict[str, dict]:
    """Pure: label + tone per owner, from git.owners.<owner>.{label, tone}; defaults by order."""
    conf = (settings.get("git.owners") if settings else None) or {}
    order = list(conf) + [n for n in names if n not in conf]
    out = {}
    for i, n in enumerate(order):
        c = conf.get(n) or {}
        out[n] = {"label": c.get("label") or str(n).replace("-", " ").title(),
                  "tone": c.get("tone") if c.get("tone") in TONES else TONES[i % len(TONES)]}
    return out


def summary(projects: list[dict], images: list[dict]) -> dict:
    gate = imagemod.gate(images)
    latest = max(projects, key=lambda p: p.get("updated") or 0, default=None)
    owners = {}
    for p in projects:
        if p.get("owner") and p["owner"] not in owners:
            owners[p["owner"]] = {"name": p["owner"], "label": p.get("owner_label") or p["owner"], "tone": p.get("owner_tone") or "blue"}
    return {"owners": list(owners.values()),
        "projects": len(projects),
        "running": sum(1 for p in projects if p["state"] in ("active", "warm", "booting")),
        "live": sum(1 for p in projects if p["stage"] in ("Deployed", "Public")),
        "waiting": [w for p in projects for w in p["waiting"]],
        "latest": latest["name"] if latest else None,
        "golden_image": {"ok": gate.ok, "reason": gate.reason},
        "stages": STAGES,
    }


DEMO = [
    {"name": "gt8", "owner": "personal", "harness": "claude", "model": "opus", "state": "active", "cluster": "a",
     "size": "m", "repo": "example-org/gt8", "ip": "192.0.2.21", "updated": time.time() - 120,
     "extra": {"idea": "Tyre-wear warnings for the race copilot", "prs_open": 2, "prs_waiting": ["gitops#741"],
               "busyness": "busy", "load": 6.1, "mem_pct": 71, "agents": 6, "agents_waiting": 2, "login": "ok", "runs_on": "core",
               "tokens": 410000, "session_url": "https://claude.ai/code",
               "links": {"PR #742": "https://github.com/example-org/gt8/pull/742"}}},
    {"name": "shipops-dashboard", "owner": "personal", "harness": "claude", "model": "fable", "state": "active",
     "cluster": "a", "updated": time.time() - 600,
     "extra": {"idea": "This dashboard", "todo_done": 5, "todo_total": 9, "busyness": "light", "agents": 2, "agents_waiting": 1,
               "login": "ok", "runs_on": "core", "tokens": 260000}},
    {"name": "wheel-forge", "owner": "work", "harness": "opencode", "model": "glm-5.3", "state": "active",
     "cluster": "b", "updated": time.time() - 900,
     "extra": {"idea": "SDK build pipeline", "todo_done": 3, "todo_total": 12, "busyness": "overloaded",
               "load": 9.4, "agents": 4, "runs_on": "vm-only", "tokens": 190000}},
    {"name": "smokehouse", "owner": "personal", "harness": "claude", "model": "opus", "state": "warm",
     "updated": time.time() - 86400, "extra": {"idea": "Smoker control", "deployed": True, "runs_on": "edge",
                                                "busyness": "idle", "tokens": 980000}},
    {"name": "race-wall", "owner": "personal", "harness": "claude", "model": "opus", "state": "cold",
     "updated": time.time() - 3 * 86400, "extra": {"idea": "GT7 race engineer", "public": True, "runs_on": "core",
                                                    "tokens": 1900000}},
    {"name": "pantry-scan", "owner": "personal", "harness": "opencode", "model": "qwen3.8-27b", "state": "idea",
     "updated": time.time() - 3600, "extra": {"idea": "Barcode stock check", "login": "needs_login"}},
]


def demo_pipelines(now: float | None = None) -> dict[str, dict]:
    """Believable pipelines for the demo, built from fixture facts through the same pure functions."""
    now = now or time.time()
    iso = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - ago))
    sha = lambda n: hashlib.sha1(n.encode()).hexdigest()
    run = lambda name, start, end=None, concl="success": {
        "name": name, "status": "completed" if end is not None else "in_progress", "conclusion": concl if end is not None else None,
        "started_at": iso(start), "completed_at": iso(end) if end is not None else None}
    commit = lambda n, msg, ago: {"sha": sha(n), "commit": {"message": msg, "committer": {"date": iso(ago)}}}
    pr = lambda n, num, title, opened, merged=None: {
        "number": num, "title": title, "state": "closed" if merged is not None else "open",
        "html_url": f"https://github.com/example-org/{n}/pull/{num}", "created_at": iso(opened),
        "merged_at": iso(merged) if merged is not None else None, "head": {"sha": sha(n)},
        "merge_commit_sha": sha(n) if merged is not None else None}
    flux = lambda n, status, ago, reason="ReconciliationSucceeded", msg="": {
        "configured": True, "kind": "Kustomization", "name": n, "namespace": "flux-system", "object": {"status": {
            "lastAppliedRevision": f"main@sha1:{sha('gitops-' + n)}", "conditions": [{"type": "Ready", "status": status,
            "reason": reason, "message": msg, "lastTransitionTime": iso(ago)}]}}}
    img = lambda n, found: {"configured": True, "found": found, "image": f"apps/{n}", "tag": sha(n)[:7] if found else None}
    off = {"image": {"configured": False}, "gitops": {"configured": False}, "live": {}}
    facts = {
        "gt8": {"pulls": [pr("gt8", 742, "Tyre-wear warnings", 1500)], "main_sha": sha("gt8-main"),
                "commit": commit("gt8", "Tyre-wear warnings at 70 percent", 400),
                "check_runs": [run("build", 380, 250), run("secretscan", 380, 320), run("tests", 250), run("image scan", 250)],
                "image": img("gt8", False), "gitops": flux("gt8", "True", 86400), "live": {"url": "https://gt8.example.org", "status": 200, "ms": 38, "at": now}},
        "shipops-dashboard": {"pulls": [pr("shipops-dashboard", 4, "Pipeline view", 2400)], "main_sha": sha("sd-main"),
                              "commit": commit("shipops-dashboard", "Pipeline view on the project page", 900),
                              "check_runs": [run("build", 880, 700), run("tests", 880, 640), run("secretscan", 880, 820, "failure")], **off},
        "wheel-forge": {"pulls": [], "main_sha": sha("wheel-forge"), "commit": commit("wheel-forge", "Wheel builds for 3.13", 3000),
                        "check_runs": [run("build", 2950, 2500), run("tests", 2950, 2300)], **off},
        "smokehouse": {"pulls": [pr("smokehouse", 733, "Rub amounts from weight", 7200, 5400)], "main_sha": sha("smokehouse"),
                        "commit": commit("smokehouse", "Rub amounts from weight (#733)", 5400),
                        "check_runs": [run("build", 5380, 5100), run("tests", 5380, 5000), run("secretscan", 5380, 5300)],
                        "image": img("smokehouse", True), "gitops": flux("smokehouse", "True", 4300),
                        "live": {"url": "https://smokehouse.example.org", "status": 200, "ms": 52, "at": now}},
        "race-wall": {"pulls": [pr("race-wall", 734, "Needs a look card", 3600, 1200)], "main_sha": sha("race-wall"),
                        "commit": commit("race-wall", "Needs a look card (#734)", 1200),
                        "check_runs": [run("build", 1180, 900), run("tests", 1180, 860)],
                        "image": img("race-wall", True), "gitops": flux("race-wall", "False", 60, "Progressing", "applying revision"),
                        "live": {"url": "https://gt7.example.org", "status": 200, "ms": 41, "at": now}},
    }
    return {n: {**pipelinemod.build({"repo_url": f"https://github.com/example-org/{n}", **f}, now=now - 30),
                "repo_url": f"https://github.com/example-org/{n}"} for n, f in facts.items()}


WMO = [((0,), "clear"), ((1, 2), "partly"), ((3,), "cloudy"), ((45, 48), "fog"), ((51, 53, 55, 56, 57), "drizzle"),
       ((61, 63, 65, 66, 67, 80, 81, 82), "rain"), ((71, 73, 75, 77, 85, 86), "snow"), ((95, 96, 99), "storm")]
_weather_cache: dict = {}


def weather_kind(code: int) -> str:
    for codes, kind in WMO:
        if code in codes:
            return kind
    return "cloudy"


def normalize_weather(raw: dict) -> dict:
    """Open-Meteo forecast JSON -> what the War Room needs. Pure, unit-tested."""
    cur, daily = raw.get("current") or {}, raw.get("daily") or {}
    return {"temp": cur.get("temperature_2m"), "code": cur.get("weather_code"),
            "kind": weather_kind(int(cur.get("weather_code") or 3)), "cloud": cur.get("cloud_cover", 50),
            "precip": cur.get("precipitation", 0.0), "wind": cur.get("wind_speed_10m", 5.0),
            "wind_dir": cur.get("wind_direction_10m", 0), "is_day": bool(cur.get("is_day", 1)),
            "sunrise": (daily.get("sunrise") or [None])[0], "sunset": (daily.get("sunset") or [None])[0],
            "time": cur.get("time"), "tz": raw.get("timezone")}


def fetch_weather(lat: float, lon: float, tz: str, ttl: int = 600) -> dict:
    """Current weather for a CITY-level location (configure a city centre, never a home address). Cached."""
    import urllib.request
    key = (round(lat, 2), round(lon, 2))
    hit = _weather_cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%.2f&longitude=%.2f&current=temperature_2m,weather_code,"
           "cloud_cover,precipitation,wind_speed_10m,wind_direction_10m,is_day&daily=sunrise,sunset&forecast_days=1"
           "&timezone=%s" % (lat, lon, urllib.request.quote(tz, safe="")))
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "shipops"}), timeout=10) as r:  # noqa: S310
        out = normalize_weather(json.load(r))
    _weather_cache[key] = (time.time(), out)
    return out


def tv_player(settings_raw: dict | None, env: dict) -> dict:
    """Pure: the dashboard's TV button config. On when tv.stream_url (shipops.yaml) or SHIPOPS_TV_STREAM_URL is set
    and tv.enabled is not false. Only a same-origin path (/tv/stream.m3u8 behind the same proxy) or an https URL."""
    tvs = (settings_raw or {}).get("tv") or {}
    url = env.get("SHIPOPS_TV_STREAM_URL") or tvs.get("stream_url") or ""
    ok = isinstance(url, str) and ((url.startswith("/") and not url.startswith("//")) or url.startswith("https://"))
    on = bool(ok and tvs.get("enabled", True) is not False)
    return {"enabled": on, "stream_url": url if on else None, "guide_url": "/tv/guide.xml"}


def build_app(registry_path: str | None = None, demo: bool = False, pipeline_collect=None, saver_mode: bool = False,
              shared: dict | None = None):
    """The dashboard. saver_mode=True: the read-only screensaver listener (shipops/saver.py): a valid screensaver key
    on every request, GET only, the War Room's paths only, nothing that changes anything."""
    from starlette.applications import Starlette
    from starlette.responses import FileResponse, JSONResponse
    from starlette.routing import Mount, Route
    from starlette.staticfiles import StaticFiles

    def rows() -> tuple[list[dict], list[dict], list[dict]]:
        if demo:
            pipes = demo_pipelines()
            views = [with_pipeline(project_view(r), pipes.get(r["name"])) for r in DEMO]
            style = owner_style(None, [v.get("owner") for v in views])
            for v in views:
                v.update(owner_label=style[v["owner"]]["label"], owner_tone=style[v["owner"]]["tone"])
            return views, [], []
        reg = registrymod.Registry(registry_path)
        live = [r for r in reg.all() if r["state"] != "retired"]
        s = _pipeline_settings()[0]
        views = [with_pipeline(project_view(r), pipelines.get(r)) for r in live]
        from . import requests as reqmod
        open_req: dict[str, list] = {}
        for rq in reg.requests(states=reqmod.OPEN, limit=500):
            open_req.setdefault(rq["project"], []).append(reqmod.view(rq))
        for v in views:
            v["requests"] = open_req.get(v["name"], [])
        style = owner_style(s, [v.get("owner") for v in views])
        for v in views:
            v.update(owner_label=style.get(v.get("owner"), {}).get("label"), owner_tone=style.get(v.get("owner"), {}).get("tone"))
        return views, reg.images(), reg.audit_log(limit=80)

    # --- live pipeline: collected in the background, at most once per poll interval per project -----------------
    settings_box: dict = {}
    settings_lock = threading.Lock()

    def _pipeline_settings():
        """Publish settings and their GitHub client factory together for the page and feed workers.

        Settings are also saved outside this process (`shipops settings set`, through the gate), so the files are
        looked at each time and read again when they changed. A file caught half written keeps the last good settings."""
        from . import config as cfg, gate
        with settings_lock:
            have, seen = settings_box.get("value"), cfg.stamp()
            if have and settings_box["stamp"] == seen:
                return have
            try:
                s = cfg.load()
            except Exception:  # noqa: BLE001
                return have or (None, None)
            gh = None
            if s and s.get("git.app_id") and s.get("git.app_private_key") and s.get("git.org"):
                gh_box: dict = {}
                gh = lambda: gh_box.setdefault("c", gate._github(s))  # noqa: E731
            settings_box.update(value=(s, gh), stamp=seen)
            return s, gh

    def _collect(row: dict, prev: dict | None) -> dict:
        s, gh = _pipeline_settings()
        return pipelinemod.collect(row, s, gh, prev)

    def _poll_seconds() -> float:
        """pipeline.poll_seconds, never below the 60 s floor (GitHub API budget, registry and cluster load)."""
        s = _pipeline_settings()[0]
        try:
            return max(pipelinemod.POLL_SECONDS, float((s.get("pipeline.poll_seconds") if s else None) or 0))
        except (TypeError, ValueError):
            return pipelinemod.POLL_SECONDS

    shared = {} if shared is None else shared          # serve(): both listeners poll the pipeline sources once
    if "pipelines" not in shared:
        shared["pipelines"] = pipelinemod.PipelineCache(pipeline_collect or _collect,
                                                        ttl=pipelinemod.POLL_SECONDS if pipeline_collect or demo else _poll_seconds())
    pipelines = shared["pipelines"]

    async def api_pipeline(request):
        """One project's full pipeline (stages, times, links). Read-only; never waits on the sources."""
        name = request.path_params["name"]
        if demo:
            if not any(r["name"] == name for r in DEMO):
                return JSONResponse({"error": "not found"}, status_code=404)
            return JSONResponse({"name": name, "pipeline": demo_pipelines().get(name)})
        row = registrymod.Registry(registry_path).get(name)
        if not row:
            return JSONResponse({"error": "not found"}, status_code=404)
        pipe = pipelines.get(row)
        return JSONResponse({"name": name, "pipeline": pipe, "loading": pipe is None})

    async def setup_github_app(request):
        """One-time: create ShipOps' own GitHub App from a manifest (githubapp.py). Holds no secret."""
        from . import config as cfg, githubapp
        from starlette.responses import HTMLResponse
        try:
            s = cfg.load()
        except Exception:  # noqa: BLE001
            s = None
        org, url = (s.get("git.org") if s else None), (s.get("dashboard.public_url") if s else None)
        if not org or not url:
            return HTMLResponse("<p>Set git.org and dashboard.public_url first.</p>", status_code=400)
        from . import repos
        acc = repos.accounts(s)
        first = s.get("git.app_owner") or org
        owners = [(first, acc.get(first, {}).get("kind", "org"))] + [(a, v.get("kind", "org")) for a, v in acc.items() if a != first]
        state = _secrets.token_urlsafe(16)
        app_states[state] = __import__("time").time()
        return HTMLResponse(githubapp.start_page(org, s.get("git.app_display_name") or f"ShipOps {first}", url, state=state, owners=owners))

    async def setup_github_app_done(request):
        """GitHub sends the owner back here after Create: ShipOps exchanges the one-time code itself (only for a state
        this dashboard issued), stores the key, and shows the Install buttons. No terminal step."""
        import asyncio
        import contextlib
        import html as _html
        import io
        from . import config as cfg, githubapp, githubsetup
        from starlette.responses import HTMLResponse
        code, state = request.query_params.get("code") or "", request.query_params.get("state") or ""
        nocache = {"Cache-Control": "no-store"}
        if not code or state not in app_states:
            return HTMLResponse(githubapp.page("Start again", '<p>This link did not come from this ShipOps. Start again from '
                                               '<a href="/setup/github-app">the setup page</a>.</p>'), status_code=400, headers=nocache)
        app_states.pop(state, None)
        s = cfg.load()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = await asyncio.to_thread(githubsetup.app, s, code)
        if rc != 0:
            return HTMLResponse(githubapp.page("Not finished", f'<p class="err">{_html.escape(out.getvalue()[-600:])}</p>'
                                               '<p><a href="/setup/github-app">Start again</a></p>'), status_code=500, headers=nocache)
        gh_box.clear()
        s = cfg.load()
        st = await asyncio.to_thread(github_status, s)
        return HTMLResponse(githubapp.status_page("App created", st, s.get("git.app_name"),
                            "The App's key is stored. Now install it on each account and organization ShipOps should use."), headers=nocache)

    async def setup_github_app_installed(request):
        """GitHub sends the owner back here after installing (setup_url): check every install, switch repo creation to
        the App once git.org has it, show what is left."""
        import asyncio
        import contextlib
        import io
        from . import config as cfg, githubapp, githubsetup
        from starlette.responses import HTMLResponse
        s = cfg.load()
        out = io.StringIO()
        kept = None
        code = request.query_params.get("code")
        if code:                                     # the person authorized the App (install of a personal account, or Authorize)
            try:
                kept = await asyncio.to_thread(githubsetup.authorized, s, code)
            except Exception:  # noqa: BLE001 - shown as "not authorized" below; the install itself still counts
                kept = None
            s = cfg.load()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            await asyncio.to_thread(githubsetup.check, s)
        gh_box.clear()
        s = cfg.load()
        st = await asyncio.to_thread(github_status, s)
        left = [a["account"] for a in st.get("accounts") or [] if not a.get("installed")]
        note = (f"{kept} authorized ShipOps: repos there are created without a token. " if kept else "") + \
               ("Installed everywhere. " if not left else f"Still to install: {', '.join(left)}. ") + \
               ("ShipOps creates repos with its App." if s.get("git.repo_helper.host") == "app" else "")
        return HTMLResponse(githubapp.status_page("ShipOps GitHub App", st, s.get("git.app_name"), note), headers={"Cache-Control": "no-store"})

    async def index(request):
        return FileResponse(STATIC / "index.html")

    async def api_builds(request):
        """The Builds page: releases under way, recent ones (step times, why one failed), VM golden images."""
        import time as _t
        from . import builds as bmod
        if demo:
            return JSONResponse({"demo": True, **bmod.demo(_t.time())})
        reg = registrymod.Registry(registry_path)
        return JSONResponse({"demo": False, **bmod.view([r for r in reg.all() if r["state"] != "retired"], reg.images(), _t.time())})

    _runner_stats = shared.setdefault("runner_stats", {})

    arc_lock = shared.setdefault("arc_lock", threading.Lock())

    def arc_stats(settings, out):
        from . import ghsource, runners
        if not any(p["provider"] == "arc" for p in out["pools"]):
            return
        # The Runners page and both feed listeners share a single refresh.
        with arc_lock:
            now = time.time()
            if now - _runner_stats.get("at", 0) > 60:
                try:
                    arc = ghsource.arc_report(settings, history=_runner_stats.setdefault("history", {}))
                except Exception:  # optional source
                    arc = {}
                _runner_stats.update(at=now, arc=arc)
            runners.add_arc(out, _runner_stats.get("arc") or {})

    async def api_runners(request):
        """The Runners page: pools, live VMs, job sources, shared builders and their recent log."""
        import asyncio

        from . import cli as climod, runners as rmod
        if demo:
            return JSONResponse({"demo": True, "pools": [], "vms": [], "sources": [], "builders": [], "log": []})
        s = _pipeline_settings()[0]
        out = rmod.view(s, registrymod.Registry(registry_path))
        want = [v for v in out["vms"] if v.get("ext_id")]
        if want:
            now = time.time()
            if now - _runner_stats.get("t", 0) > 30:            # one Prism round per 30 s, whoever is looking

                def fetch() -> dict:
                    client, got = climod.prism(s), {}
                    for v in want:
                        try:
                            got[v["ext_id"]] = client.vm_stats(v["ext_id"])
                        except Exception:  # noqa: BLE001 - one VM without stats must not blank the page
                            got[v["ext_id"]] = {}
                    return got
                try:
                    _runner_stats.update(t=now, stats=await asyncio.to_thread(fetch))
                except Exception:  # noqa: BLE001
                    _runner_stats.update(t=now, stats={})
            rmod.add_live(out, _runner_stats.get("stats") or {})
        await asyncio.to_thread(arc_stats, s, out)
        if out["builders"]:
            now = time.time()
            if now - _runner_stats.get("bt", 0) > 60:          # the builders' own use, over SSH, once a minute
                try:
                    _runner_stats.update(bt=now, hosts=await asyncio.to_thread(rmod.builder_stats, s))
                except Exception:  # noqa: BLE001
                    _runner_stats.update(bt=now, hosts={})
            for b in out["builders"]:
                b["host"] = (_runner_stats.get("hosts") or {}).get(b["name"])
        return JSONResponse({"demo": False, **out})

    async def api_runner_log(request):
        """The last lines of one builder job's log (kept by ShipOps)."""
        from . import buildq
        if demo:
            return JSONResponse({"text": ""})
        j = registrymod.Registry(registry_path).job_get(int(request.path_params["jid"]))
        if not j:
            return JSONResponse({"error": "no such job"}, status_code=404)
        return JSONResponse({"state": j["state"], "text": buildq.read_log(j["id"], tail=200)})

    async def api_projects(request):
        projects, images, _ = rows()
        out = {"demo": demo, "summary": summary(projects, images), "projects": projects, "csrf": csrf}
        if saver_mode:
            return JSONResponse(saver.sanitize_projects(out))
        if not demo:
            try:
                from . import requests as reqmod
                out["operator"] = reqmod.operator_of(_pipeline_settings()[0], registrymod.Registry(registry_path))
            except Exception:  # noqa: BLE001 - the page still loads
                pass     # failing doctor checks surface on Home ("Needs you"); the cache refreshes itself
            snap = doctor_cache.snapshot()
            out["system"] = [{"name": c["name"], "detail": c["detail"], "fix": c["fix"]}
                             for c in (snap.get("checks") or []) if not c["ok"]]
        return JSONResponse(out)

    async def api_project(request):
        name = request.path_params["name"]
        projects, _, events = rows()
        p = next((x for x in projects if x["name"] == name), None)
        if not p:
            return JSONResponse({"error": "not found"}, status_code=404)
        p["events"] = [e for e in events if e.get("project") == name][:40]
        return JSONResponse(p)

    async def api_events(request):
        _, _, events = rows()
        out = []
        for e in events:
            detail = json.loads(e.get("detail") or "{}")
            detail.pop("request", None)          # requests can contain the owner's words; titles only on screens
            out.append({"ts": e["ts"], "actor": e["actor"], "action": e["action"], "project": e.get("project"),
                        "detail": {k: v for k, v in detail.items() if k in ("cluster", "size", "image", "repo",
                                                                               "number", "version", "state")}})
        return JSONResponse({"events": out})

    async def api_weather(request):
        import os
        loc = os.environ.get("SHIPOPS_WEATHER", "")          # "lat,lon,Area/Timezone" (city centre)
        if not loc:
            return JSONResponse({"enabled": False})
        try:
            lat, lon, tz = loc.split(",")
            return JSONResponse({"enabled": True, **fetch_weather(float(lat), float(lon), tz)})
        except Exception as exc:  # noqa: BLE001 - weather is decoration; never break the page
            return JSONResponse({"enabled": False, "error": type(exc).__name__})

    caster_box: dict = {}

    def caster():
        from . import config as cfg, tv
        if "c" not in caster_box:
            try:
                caster_box["c"] = tv.Caster(None if demo else cfg.load())
            except Exception:  # noqa: BLE001 - no settings: commentary off
                caster_box["c"] = tv.Caster(None)
        return caster_box["c"]

    async def api_tv_colour(request):
        """Vera's colour line for an event (local model, checked), or null. Read-only; rate-limited in the caster."""
        import asyncio
        from . import tv
        q = request.query_params
        event, name = q.get("type", ""), q.get("project", "")
        projects, _, _ = rows()
        p = next((x for x in projects if x["name"] == name), None)
        line = await asyncio.to_thread(caster().colour, event, p, projects, event) if p and event in tv.EVENT_TYPES else None
        return JSONResponse({"speaker": "Vera", "line": line})

    # Both listeners share a speech quota and cache. Sync routes run in Starlette's
    # worker pool, including settings, secret resolution and speech gateway calls.
    voice_lock = shared.setdefault("voice_lock", threading.Lock())
    speech = shared.setdefault("tv_voice", {}) if not demo else {}

    def tv_settings():
        from . import config as cfg
        try:
            return None if demo else cfg.load()
        except Exception:  # An unconfigured dashboard can still use the stream URL from the environment.
            return None

    def voice(load_settings=tv_settings):
        from . import tv
        with voice_lock:
            if "engine" not in speech:
                speech.update(engine=tv.Voice(None), refresh=0)
            engine = speech["engine"]
            if demo or speech.get("loading") or time.monotonic() < speech["refresh"]:
                return engine
            speech["loading"] = True

        # One worker refreshes both listeners. Other requests can keep
        # using the previous voice while settings or credentials load.
        try:
            engine.refresh(load_settings())
        finally:
            with voice_lock:
                speech.update(refresh=time.monotonic() + tv.VOICE_REFRESH_SECONDS, loading=False)
        return engine

    def api_tv_voice(request):
        """A caster line or a silent response. Live listeners can retry after a configuration change."""
        from starlette.responses import Response
        q = request.query_params
        wav = voice().speak(q.get("who", "ROOK"), q.get("text", "")[:300])
        headers = {"Cache-Control": "private, no-store"}
        if not wav:
            headers["X-Shipops-Voice"] = "off" if demo else "none"
            return Response(status_code=204, headers=headers)
        return Response(wav, media_type="audio/wav", headers=headers)

    async def screensaver_install(request):
        """The War Room screensaver installer, this dashboard's address filled in (behind the same sign-in)."""
        from starlette.responses import PlainTextResponse, Response
        from . import screensaver
        try:
            pub = (_pipeline_settings()[0] or {}).get("dashboard.public_url")
        except Exception:  # noqa: BLE001 - no settings: use the request's address
            pub = None
        url = screensaver.base_url(pub, request.headers, request.url.scheme, request.headers.get("host", ""))
        if not url:
            return PlainTextResponse("cannot tell this dashboard's address: set dashboard.public_url", status_code=400)
        try:
            saver_url = (_pipeline_settings()[0] or {}).get("dashboard.screensaver_url")
        except Exception:  # noqa: BLE001
            saver_url = None
        key = None
        if saver_url and screensaver.URL_RE.match(str(saver_url).rstrip("/")) and not demo:
            url, key = str(saver_url).rstrip("/"), saver.new_key()     # a key per download: no sign-in on the laptop
            reg = registrymod.Registry(registry_path)
            name = saver.key_name(request.query_params.get("name"), request.headers.get("user-agent"))
            kid = reg.saver_key_add(name, saver.key_hash(key))
            reg.audit(f"dashboard:{_who(request)}", "screensaver-key", None, id=kid, name=name)
        return Response(screensaver.bundle(url, key), media_type="text/x-shellscript", headers={
            "Content-Disposition": 'attachment; filename="shipops-screensaver-install.sh"', "Cache-Control": "no-store"})

    async def tv_guide(request):
        import os
        from . import tv
        from starlette.responses import Response
        projects, _, _ = rows()
        tz = (os.environ.get("SHIPOPS_WEATHER", "").split(",") + ["", "", "UTC"])[2] or "UTC"
        icon = str(request.base_url).rstrip("/") + "/static/tv/logo.png"      # as the reader reached us (in-cluster)
        return Response(tv.guide_xml(projects, tz=tz, icon=icon), media_type="application/xml")

    from . import tvfeed, tvjournal, tvsources
    sources = shared.setdefault("tv_sources", tvsources.Sources())
    journal = shared.setdefault("tv_journal", tvfeed.Journal())

    feed_lock = shared.setdefault("tv_feed_lock", threading.Lock())
    defence_cache = shared.setdefault("tv_defence", {})

    def api_tv_feed(request):
        # Starlette runs a synchronous endpoint in its worker pool. Keep SQLite
        # on one thread and serialize the whole read through cursor publication
        # so a slower snapshot can never overwrite a newer one on either listener.
        with feed_lock:
            reg = None if demo else registrymod.Registry(registry_path)
            try:
                return tv_response(request, reg)
            except tvjournal.Behind:
                # Do not give an older board a new cursor. The client keeps
                # its last good frame and retries on the next poll.
                return JSONResponse({}, status_code=503, headers={"Cache-Control": "no-store"})
            finally:
                if reg is not None:
                    reg.db.close()

    def tv_response(request, reg):
        import os
        from . import requests as reqmod, runners, tv
        settings = None if demo else _pipeline_settings()[0]
        runner_data = {}
        if settings:
            try:
                runner_data = runners.view(settings, reg)
                arc_stats(settings, runner_data)
            except Exception:  # Unavailable pools must not retire units.
                runner_data = None
        now = time.time()
        records = DEMO if demo else reg.all()
        views, private, retired = [], {}, []
        style = owner_style(settings, [r.get("owner") for r in records])
        dispatches = {}
        supply = {}
        scans, blocks, unmatched = {}, {}, None
        if reg:
            from . import tvdefence
            scans, blocks, unmatched = tvdefence.observations(records, now, cache=defence_cache,
                                                               settings=settings, sources=sources)
            path = os.environ.get("SHIPOPS_TV_SUPPLY_FILE", settings.get("tv.supply_file") if settings else None)
            if path:
                supply = tvfeed.supply_observations(path)
            elif path is None:
                supply = sources.supply(settings, records, now)
            for rq in reg.requests(states=reqmod.OPEN, limit=500):
                dispatches.setdefault(rq["project"], []).append(rq)
        for row in records:
            name = row["name"]
            if not tv.slug(name):
                continue
            if row["state"] == "retired":
                retired.append(name)
                continue
            v = with_pipeline(project_view(row), None if demo else pipelines.get(row))
            v.update(owner_tone=style[v["owner"]]["tone"], requests=dispatches.get(name, []))
            views.append(tvfeed.observe(row, v, settings, now, supply.get(name),
                                        waf=blocks.get(name), scan=scans.get(name)))
            if v.get("pipeline"):
                private[name] = v["pipeline"]
        tz = (os.environ.get("SHIPOPS_WEATHER", "").split(",") + ["", "", "UTC"])[2] or "UTC"
        checks = [] if demo else doctor_cache.snapshot().get("checks") or []
        # A cached provisioning check or a missing report cannot establish a storage outage.
        # Read only the explicitly configured local monitor output, never the share itself.
        checks = [check for check in checks if check.get("name") != "nas"]
        nas_at = None
        if not demo:
            path = os.environ.get("SHIPOPS_TV_NAS_HEALTH_FILE", settings.get("tv.nas_health_file") if settings else None)
            named = path is not None                    # an empty path turns storage readings off
            reading = tvfeed.nas_observation(path, time.time()) if path else None if named else sources.nas(settings, time.time())
            if reading:
                nas_at, nas = reading
                if nas is not None:
                    checks.append({"name": "nas", "ok": nas})
        gpu = None
        if not demo:
            path = os.environ.get("SHIPOPS_TV_GPU_FILE", settings.get("tv.gpu_file") if settings else None)
            gpu = tvfeed.gpu_observation(path, now) if path else sources.gpu(settings, now) if path is None else None
        env = tv.environment(checks, tz, unmatched=unmatched, now=now, gpu=gpu,
                             events=None if demo else sources.security(settings))
        infra = None if runner_data is None else tv.infrastructure(
            reg.images() if reg else [], runner_data, reg.runner_queue() if reg else [],
            reg.runner_cancelled() if reg else [])
        pool_platforms = {p["name"]: p["platform"] for p in (runner_data or {}).get("pools", [])
                          if p.get("name") and p.get("platform") in ("macos", "windows", "linux")}
        feed = tvjournal.publish(journal, now, request.query_params.get("since"),
                                 views, private, reg, env, infra, retired, pool_platforms, nas_at=nas_at,
                                 quota_thresholds=tvfeed.thresholds(settings))
        return JSONResponse({**feed, "demo": demo}, headers={"Cache-Control": "no-store"})

    def api_tv(request):
        """Is ShipOps TV configured? Drives the War Room's TV button. Read-only, no secrets."""
        import os
        # The player follows each settings edit immediately. Reuse this
        # request's read if it also wins the shared speech refresh.
        settings = tv_settings()
        engine = voice(lambda: settings)
        if saver_mode:
            player = {"enabled": False, "stream_url": None, "guide_url": None}
        else:
            raw = {"tv": {"enabled": settings.get("tv.enabled"),
                          "stream_url": settings.get("tv.stream_url")}} if settings else None
            player = tv_player(raw, os.environ)
        return JSONResponse({**player, "voice": engine.status()}, headers={"Cache-Control": "no-store"})

    async def health(request):
        return JSONResponse({"ok": True})

    async def metrics(request):
        """Open requests for Prometheus (alert: a request nobody took), counts only, no request text."""
        from starlette.responses import PlainTextResponse
        from . import requests as reqmod
        if demo or not registry_path:
            return PlainTextResponse(reqmod.metrics_text([], time.time()))
        rows = registrymod.Registry(registry_path).requests(states=("open", "taken", "waiting-owner"), limit=1000)
        return PlainTextResponse(reqmod.metrics_text(rows, time.time()), media_type="text/plain; version=0.0.4")

    from . import settings_view

    def _doctor_runner():
        from . import cli, config as cfg, doctor
        settings = cfg.load()
        return doctor.run_all(settings, registrymod.Registry(registry_path or settings.get("state.registry_path")),
                              cli.prism, live=True)

    doctor_cache = shared.setdefault("doctor_cache", settings_view.DoctorCache(_doctor_runner))

    gh_box: dict = {}
    import secrets as _secrets
    csrf = _secrets.token_urlsafe(32)
    app_states: dict[str, float] = {}           # setup page states this process issued (the code exchange only accepts these)          # per process: the page gets it with GET /api/settings, sends it back on save

    def editable_github(settings) -> dict:
        """The GitHub section as the Settings form edits it (lists, defaults first)."""
        from . import repos
        own = repos.owners(settings)
        conf = settings.get("git.owners") or {}
        return {"accounts": [{"name": n, "kind": a.get("kind", "org"), "access": a.get("access", "app")} for n, a in repos.accounts(settings).items()],
                "owners": [{"name": n, "label": (conf.get(n) or {}).get("label") or "", "tone": (conf.get(n) or {}).get("tone") or "",
                            "private": v["private"], "public": v["public"],
                            "private_default": (v["private"] or [None])[0], "public_default": (v["public"] or [None])[0]}
                           for n, v in own.items()],
                "default_owner": settings.get("git.default_owner") or next(iter(own), None)}

    async def api_settings_github_token(request):
        """Store a pasted fine-grained token (write-only: checked, stored in secrets.store, never sent back)."""
        import asyncio
        from . import config as cfg, githubsetup
        if demo:
            return JSONResponse({"error": "demo mode: nothing is saved"}, status_code=400)
        origin, host = request.headers.get("origin") or "", request.headers.get("host") or ""
        if request.headers.get("x-shipops-token") != csrf or not origin or origin.split("://", 1)[-1] != host:
            return JSONResponse({"error": "refused: reload the page and try again"}, status_code=403)
        try:
            body = await request.json()
            account, value = str(body.get("account") or ""), str(body.get("token") or "")
        except Exception:  # noqa: BLE001
            return JSONResponse({"error": "bad request"}, status_code=400)
        s = cfg.load()
        try:
            ok, msg = await asyncio.to_thread(githubsetup.store_token, s, account, value)
        except Exception as exc:  # noqa: BLE001
            ok, msg = False, f"could not store it: {type(exc).__name__}"
        del value
        if ok:
            who = request.headers.get(s.get("dashboard.user_header") or "x-forwarded-user") or "dashboard"
            registrymod.Registry(registry_path).audit(f"settings:{who}", "github-token", None, account=account)
            gh_box.clear()
        return JSONResponse({"ok": ok, "message": msg}, status_code=200 if ok else 400)

    async def api_settings_section(request):
        """Save one schema-driven section (publishing, AI models, TV, VM sizes, ...) from the Settings page."""
        from . import config as cfg, settings_edit
        if demo:
            return JSONResponse({"error": "demo mode: nothing is saved"}, status_code=400)
        origin, host = request.headers.get("origin") or "", request.headers.get("host") or ""
        if request.headers.get("x-shipops-token") != csrf or not origin or origin.split("://", 1)[-1] != host:
            return JSONResponse({"error": "refused: reload the page and try again"}, status_code=403)
        name = request.path_params["name"]
        try:
            body = await request.json()
            s = cfg.load()
            body = body if isinstance(body, dict) else {}
            if body.get("__new_secrets__"):              # write-only: stored, replaced by the reference, never echoed
                body = await __import__("asyncio").to_thread(settings_edit.store_pasted, name, body, s)
            frag = settings_edit.section(name, body, s.raw)
            settings_edit.save(s, frag)
        except settings_edit.EditError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": f"{type(exc).__name__}: {str(exc)[:160]}"}, status_code=500)
        s = cfg.load()
        who = request.headers.get(s.get("dashboard.user_header") or "x-forwarded-user") or "dashboard"
        registrymod.Registry(registry_path).audit(f"settings:{who}", f"settings-{name}", None, keys=sorted(frag["_replace"]))
        return JSONResponse({"ok": True, "section": settings_edit.section_view(name, s.raw)})

    def _post_ok(request) -> bool:
        origin, host = request.headers.get("origin") or "", request.headers.get("host") or ""
        return request.headers.get("x-shipops-token") == csrf and bool(origin) and origin.split("://", 1)[-1] == host

    ov_box: dict = {}

    async def api_overview(request):
        """The project's overview (open PRs + CI, release, live version, needs, requests), cached 60 s."""
        import asyncio
        name = request.path_params["name"]
        if demo:
            return JSONResponse({"overview": None})
        hit = ov_box.get(name)
        if hit and time.time() - hit[0] < 60:
            return JSONResponse({"overview": hit[1]})
        s, ghf = _pipeline_settings()
        reg = registrymod.Registry(registry_path)
        p = reg.get(name)
        if not p or not s or not ghf:
            return JSONResponse({"overview": None, "error": "not available"}, status_code=404 if not p else 200)

        def work():
            from . import observe as obs, overview as ovmod, scope as scopemod
            gh = ghf()
            owner = (p.get("repo") or "/").split("/")[0]
            proj_gh = gh.for_owner(owner) if owner and owner != gh.org and hasattr(gh, "for_owner") else gh

            def live():
                sc = scopemod.load(s, reg, p, gh)
                return obs.collect(sc, s, "summary") if sc.namespaces else {"ok": False, "error": "nothing deployed"}
            return ovmod.collect(s, reg, p, proj_gh, gh, observe_fn=live if s.get("observe.clusters") else None)
        try:
            ov = await asyncio.to_thread(work)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"overview": None, "error": str(exc)[:160]})
        ov_box[name] = (time.time(), ov)
        return JSONResponse({"overview": ov})

    async def api_request_state(request):
        """The owner marks a request done or rejected on the page; the project VM is told."""
        from . import config as cfg, context as ctxmod, requests as reqmod
        if demo or not _post_ok(request):
            return JSONResponse({"error": "refused: reload the page and try again"}, status_code=403)
        body = await request.json()
        reg = registrymod.Registry(registry_path)
        s0 = _pipeline_settings()[0]
        who = request.headers.get((s0.get("dashboard.user_header") if s0 else None) or "x-forwarded-user") or "dashboard"
        try:
            s = cfg.load()
            r = reqmod.finish(reg, int(request.path_params["rid"]), str(body.get("state")), str(body.get("note") or ""), f"dashboard:{who}",
                              notify=lambda proj, text: ctxmod.notify(s, reg, proj, text))
        except (reqmod.RequestError, ValueError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        ov_box.pop(r["project"], None)
        return JSONResponse({"ok": True, "state": r["state"]})

    async def api_ssh_config(request):
        """A ready ssh config block for the owner's laptop: the VM user, the VM's name and its host key."""
        from starlette.responses import PlainTextResponse
        from . import sshconfig
        name = request.path_params["name"]
        reg = registrymod.Registry(registry_path)
        p = reg.get(name)
        if demo or not p or not p.get("ip"):
            return PlainTextResponse("no VM for this project\n", status_code=404)
        s = _pipeline_settings()[0]
        text = sshconfig.snippet(name, p, s, sshconfig.host_keys(name, p.get("ip")))
        return PlainTextResponse(text, headers={"Content-Disposition": f'attachment; filename="shipops-{name}.sshconfig"',
                                                "Cache-Control": "no-store"})

    async def api_project_login(request):
        """Start the agent's Claude login from the page: wake the VM if it is off, start `claude auth login`, hand back
        the short link (the full sign-in URL never goes to the browser's API)."""
        import asyncio
        from . import cli as climod, config as cfg
        if demo or not _post_ok(request):
            return JSONResponse({"error": "refused: reload the page and try again"}, status_code=403)
        name = request.path_params["name"]
        reg = registrymod.Registry(registry_path)
        p = reg.get(name)
        if not p or not p.get("vm_ext_id") or p["extra"].get("adopted"):
            return JSONResponse({"error": "no ShipOps VM for this project"}, status_code=404)
        s = cfg.load()

        def work() -> str:
            reg = registrymod.Registry(registry_path)      # SQLite: its own connection in this worker thread
            client = climod.prism(s)
            vm, _ = client.get_vm(p["vm_ext_id"])
            if vm.get("powerState") != "ON":
                client.power(p["vm_ext_id"], "power-on")
                climod.wait_ssh(name)
                climod.wait_ready(client, p["vm_ext_id"], name)
                reg.update(name, extra={"last_activity": time.time()})
            h = sessionmod.login_health(name)
            if h.state in ("ok", "renew_soon"):
                reg.update(name, extra=h.observation())
                return ""
            sessionmod.ensure_repo(name, name, p.get("repo"))
            url = sessionmod.start_login(name, name)
            fields = shortlink.remember(url)
            reg.update(name, extra={**fields, **h.observation()})
            return f"/l/{fields['login_code']}"
        try:
            link = await asyncio.to_thread(work)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": str(exc)[:300]}, status_code=500)
        reg.audit("dashboard", "login-start", name)
        return JSONResponse({"link": link, "already": not link})

    async def api_project_login_code(request):
        """The code claude.com shows after signing in: typed into the waiting login on the VM."""
        import asyncio
        if demo or not _post_ok(request):
            return JSONResponse({"error": "refused: reload the page and try again"}, status_code=403)
        name = request.path_params["name"]
        reg = registrymod.Registry(registry_path)
        if not reg.get(name):
            return JSONResponse({"error": "not found"}, status_code=404)
        code = str((await request.json()).get("code") or "")
        try:
            h = await asyncio.to_thread(sessionmod.finish_login, name, name, code)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": str(exc)[:300]}, status_code=400)
        ok = h.state in ("ok", "renew_soon")
        reg.update(name, extra={**h.observation(), **(shortlink.FORGET if ok else {})})
        reg.audit("dashboard", "login-finish", name, state=h.state)
        return JSONResponse({"ok": ok, "state": h.state, "detail": h.detail}, status_code=200 if ok else 400)

    async def api_project_session(request):
        """Open the project's agent session from the page: wake the VM, check the login, start (or find) the Remote
        Control session - resuming the latest conversation - and hand back its link (opens in the Claude app)."""
        import asyncio
        import re as _re
        import subprocess
        import sys
        if demo or not _post_ok(request):
            return JSONResponse({"error": "refused: reload the page and try again"}, status_code=403)
        name = request.path_params["name"]
        p = registrymod.Registry(registry_path).get(name)
        if not p or not p.get("vm_ext_id"):
            return JSONResponse({"error": "no VM for this project"}, status_code=404)

        def work() -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, "-m", "shipops.cli", "change", name, "--yes"], capture_output=True,
                                  text=True, timeout=1200)
        try:
            r = await asyncio.to_thread(work)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": str(exc)[:300]}, status_code=500)
        out = r.stdout or ""
        m = _re.search(r"^SESSION (https://\S+)", out, _re.M)
        if m:
            return JSONResponse({"link": m.group(1)})
        if "NEEDS_LOGIN" in out:
            return JSONResponse({"needs_login": True, "error": "log in to Claude first"}, status_code=409)
        if _re.search(r"^SESSION ", out, _re.M):
            return JSONResponse({"error": f"session started; open the Claude app and pick {name}"}, status_code=202)
        return JSONResponse({"error": ((r.stderr or out).strip().splitlines() or ["failed"])[-1][:300]}, status_code=500)

    async def api_project_approve(request):
        """The owner approves a project's waiting infrastructure steps (those that stop the VM briefly): run them now."""
        import asyncio
        from . import apply as applymod, config as cfg, gate as gatemod, needs as needsmod, cli as climod
        if demo:
            return JSONResponse({"error": "demo mode"}, status_code=400)
        origin, host = request.headers.get("origin") or "", request.headers.get("host") or ""
        if request.headers.get("x-shipops-token") != csrf or not origin or origin.split("://", 1)[-1] != host:
            return JSONResponse({"error": "refused: reload the page and try again"}, status_code=403)
        name = request.path_params["name"]
        reg = registrymod.Registry(registry_path)
        p = reg.get(name)
        if not p or not p.get("repo"):
            return JSONResponse({"error": "not found"}, status_code=404)
        s = cfg.load()

        def work() -> list[str]:
            owner, repo = p["repo"].split("/", 1)
            gh = gatemod._github(s)
            wanted = needsmod.resolve(needsmod.from_repo(gh.for_owner(owner), repo, "main"), s, p["name"])
            client = climod.prism(s) if p.get("vm_ext_id") else None
            steps = applymod.plan_steps(s, reg, p, wanted, client=client, gh_factory=lambda: gatemod._github(s))
            lines: list[str] = []
            applymod.run(steps, yes=True, allow_downtime=True, out=lines.append, reg=reg, project=name)
            return lines
        who = request.headers.get(s.get("dashboard.user_header") or "x-forwarded-user") or "dashboard"
        reg.audit(f"settings:{who}", "needs-approve", name)
        try:
            lines = await asyncio.to_thread(work)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": f"{type(exc).__name__}: {str(exc)[:200]}"}, status_code=500)
        return JSONResponse({"ok": True, "log": lines})

    async def api_settings_github(request):
        """Save the GitHub section from the Settings page. Same-origin + per-process token; validated; never a secret."""
        from . import config as cfg, settings_edit
        if demo:
            return JSONResponse({"error": "demo mode: nothing is saved"}, status_code=400)
        origin, host = request.headers.get("origin") or "", request.headers.get("host") or ""
        if request.headers.get("x-shipops-token") != csrf or not origin or origin.split("://", 1)[-1] != host:
            return JSONResponse({"error": "refused: reload the page and try again"}, status_code=403)
        try:
            body = await request.json()
            fragment = settings_edit.github(body if isinstance(body, dict) else {})
            s = cfg.load()
            f = settings_edit.save(s, fragment)
        except settings_edit.EditError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": f"{type(exc).__name__}: {str(exc)[:160]}"}, status_code=500)
        s = cfg.load()
        who = request.headers.get(s.get("dashboard.user_header") or "x-forwarded-user") or "dashboard"
        registrymod.Registry(registry_path).audit(f"settings:{who}", "settings-github", None,
                                                 owners=sorted(fragment["git"]["owners"]), accounts=sorted(fragment["git"]["accounts"]))
        gh_box.clear()
        return JSONResponse({"ok": True, "file": str(f), "github": editable_github(s)})

    def github_status(settings) -> dict:
        """repos.status, at most every 5 minutes (one App call lists every install)."""
        import time as _t
        from . import gate, repos
        if gh_box.get("at", 0) > _t.time() - 300:
            return gh_box["v"]
        factory = (lambda: gate._github(settings)) if settings.get("git.app_id") and settings.get("git.app_private_key") else None
        try:
            v = repos.status(settings, factory)
        except Exception as exc:  # noqa: BLE001
            v = {"app": False, "app_error": str(exc)[:160], "accounts": []}
        v["app_slug"] = v.get("app_slug") or settings.get("git.app_name")
        gh_box.update(at=_t.time(), v=v)
        return v

    async def api_settings(request):
        """Settings tab: effective settings (masked), timers, golden images, version, cached doctor. Read-only."""
        import asyncio
        if demo:
            return JSONResponse({"demo": True, "settings": {}, "timers": [], "images": [], "doctor": {"checks": []}})
        from . import config as cfg, settings_edit
        try:
            settings = cfg.load()
            raw, path = settings_view.masked(settings.raw), settings.path
        except Exception as exc:  # noqa: BLE001
            raw, path, settings = {"error": str(exc)[:200]}, None, None
        _, images, _ = rows()
        timers = await asyncio.to_thread(settings_view.timers, settings)
        edit = (settings.get("dashboard.config_edit_url") if settings else None)
        github = await asyncio.to_thread(github_status, settings) if settings else None
        if github is not None:
            github = {**github, "edit": editable_github(settings), "tones": list(TONES)}
        return JSONResponse({"settings": raw, "path": path, "edit_url": edit, "timers": timers,
                             "images": [{k: i.get(k) for k in ("name", "state", "created", "critical", "high", "smoke_ok")}
                                        for i in sorted(images, key=lambda i: i.get("created") or 0, reverse=True)[:6]],
                             "version": settings_view.version(), "github": github, "csrf": csrf,
                             "sections": [settings_edit.section_view(n, settings.raw) for n in settings_edit.SCHEMA] if settings else [],
                             "doctor": doctor_cache.snapshot(refresh=request.query_params.get("recheck") == "1")})

    def _who(request) -> str:
        s0 = _pipeline_settings()[0]
        return request.headers.get((s0.get("dashboard.user_header") if s0 else None) or "x-forwarded-user") or "dashboard"

    async def api_saver_keys(request):
        """Screensaver keys (names and dates only; the keys themselves are never stored) and whether they are on."""
        s0 = _pipeline_settings()[0]
        keys = [] if demo else registrymod.Registry(registry_path).saver_keys()
        return JSONResponse({"enabled": bool(s0 and s0.get("dashboard.screensaver_url")), "keys": keys,
                             "csrf": csrf})

    async def api_saver_key_revoke(request):
        if demo or not _post_ok(request):
            return JSONResponse({"error": "refused: reload the page and try again"}, status_code=403)
        kid = int(request.path_params["kid"])
        reg = registrymod.Registry(registry_path)
        if not reg.saver_key_revoke(kid):
            return JSONResponse({"error": "no such key, or revoked already"}, status_code=404)
        reg.audit(f"dashboard:{_who(request)}", "screensaver-key-revoke", None, id=kid)
        return JSONResponse({"ok": True})

    async def login_redirect(request):
        """/l/<code>: the short sign-in link. Redirects to the stored Claude sign-in URL while it is fresh (30 min)
        and the project still needs a login; otherwise says how to get a new one. Changes nothing."""
        from starlette.responses import HTMLResponse, RedirectResponse
        code = request.path_params["code"]
        raw = [] if demo else registrymod.Registry(registry_path).all()
        url = shortlink.resolve(raw, code)
        if url:
            return RedirectResponse(url, status_code=302, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        return HTMLResponse("<!doctype html><meta name=viewport content='width=device-width'><title>Sign-In Link Expired</title>"
                            "<body style='font:16px system-ui;margin:24px;max-width:36em'><h1 style='font-size:20px'>"
                            "Sign-In Link Expired</h1><p>Sign-in links expire after one use, after 30 minutes, or when "
                            "the project is already signed in. Request a new link from the project agent, or run "
                            "<code>shipops login &lt;name&gt;</code>.</p>",
                            status_code=410, headers={"Cache-Control": "no-store"})

    import ipaddress
    import os
    from starlette.middleware import Middleware
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import PlainTextResponse
    allowed = [ipaddress.ip_network(c.strip()) for c in os.environ.get("SHIPOPS_ALLOW_CIDRS", "").split(",") if c.strip()]

    class SourceAllowlist(BaseHTTPMiddleware):
        """Optional: only answer the reverse proxy's network (the sign-in happens at the proxy)."""
        async def dispatch(self, request, call_next):
            if allowed and request.url.path != "/healthz":
                ip = ipaddress.ip_address(request.client.host if request.client else "0.0.0.0")
                if not ip.is_loopback and not any(ip in n for n in allowed):
                    return PlainTextResponse("forbidden", status_code=403)
            return await call_next(request)

    class FreshCode(BaseHTTPMiddleware):
        """The page and its own scripts/styles are re-checked on every load (ETag: a cheap 304 when unchanged), so an
        update shows up on the next reload, also on a phone's home-screen copy. Models + vendor libraries stay cached."""
        async def dispatch(self, request, call_next):
            resp = await call_next(request)
            path = request.url.path
            if path in ("/", "/war") or path.startswith(("/static/js/", "/static/app.css")):
                resp.headers["Cache-Control"] = "no-cache"
            elif path.startswith(("/static/vendor/", "/static/models/", "/static/sprites/")):
                resp.headers["Cache-Control"] = "public, max-age=86400"
            return resp

    checker = saver.Checker(lambda: registrymod.Registry(registry_path), ttl=30.0)

    class SaverGate(BaseHTTPMiddleware):
        """The screensaver listener: GET/HEAD, the War Room's paths, a valid key (?k= once, then the cookie)."""
        async def dispatch(self, request, call_next):
            from starlette.responses import RedirectResponse
            path = request.url.path
            if request.method not in ("GET", "HEAD"):
                return PlainTextResponse("read-only", status_code=405)
            if not saver.allowed_path(path):
                return PlainTextResponse("not here", status_code=404)
            if path in saver.OPEN:
                return await call_next(request)
            qkey = request.query_params.get("k")
            if qkey and checker.check(qkey) is not None:
                resp = RedirectResponse(saver.strip_key(path, request.url.query), status_code=303,
                                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
                resp.set_cookie(saver.COOKIE, qkey, max_age=saver.COOKIE_MAX_AGE, httponly=True, samesite="strict",
                                secure=request.headers.get("x-forwarded-proto", request.url.scheme) == "https")
                return resp
            if demo or checker.check(request.cookies.get(saver.COOKIE)) is not None:
                resp = await call_next(request)
                resp.headers["Referrer-Policy"] = "no-referrer"
                return resp
            return PlainTextResponse("This screensaver key is not valid (revoked?). Download the installer again "
                                     "from the dashboard's Settings page.", status_code=401,
                                     headers={"Cache-Control": "no-store"})

    if saver_mode:
        return Starlette(middleware=[Middleware(SourceAllowlist), Middleware(SaverGate), Middleware(FreshCode)], routes=[
            Route("/", index), Route("/war", index), Route("/api/projects", api_projects),
            Route("/api/weather", api_weather), Route("/api/tv/feed", api_tv_feed), Route("/api/tv", api_tv), Route("/api/tv/colour", api_tv_colour),
            Route("/api/tv/voice", api_tv_voice), Route("/healthz", health),
            Mount("/static", StaticFiles(directory=str(STATIC)), name="static"),
        ])

    return Starlette(middleware=[Middleware(SourceAllowlist), Middleware(FreshCode)], routes=[
        Route("/", index), Route("/war", index), Route("/api/projects", api_projects), Route("/api/builds", api_builds),
        Route("/api/runners", api_runners), Route("/api/runners/log/{jid:int}", api_runner_log),
        Route("/api/projects/{name}", api_project), Route("/api/pipeline/{name}", api_pipeline),
        Route("/api/overview/{name}", api_overview), Route("/api/projects/{name}/ssh-config", api_ssh_config),
        Route("/api/requests/{rid:int}", api_request_state, methods=["POST"]),
        Route("/api/events", api_events), Route("/api/weather", api_weather),
        Route("/api/tv/feed", api_tv_feed), Route("/api/tv", api_tv), Route("/api/tv/colour", api_tv_colour), Route("/api/tv/voice", api_tv_voice), Route("/tv/guide.xml", tv_guide), Route("/screensaver/install.sh", screensaver_install),
        Route("/setup/github-app", setup_github_app), Route("/setup/github-app/done", setup_github_app_done),
        Route("/setup/github-app/installed", setup_github_app_installed),
        Route("/healthz", health), Route("/metrics", metrics), Route("/l/{code}", login_redirect), Route("/api/settings", api_settings),
        Route("/api/settings/github", api_settings_github, methods=["POST"]),
        Route("/api/projects/{name}/approve", api_project_approve, methods=["POST"]),
        Route("/api/projects/{name}/login", api_project_login, methods=["POST"]),
        Route("/api/projects/{name}/session", api_project_session, methods=["POST"]),
        Route("/api/projects/{name}/login/code", api_project_login_code, methods=["POST"]),
        Route("/api/settings/github/token", api_settings_github_token, methods=["POST"]),
        Route("/api/settings/section/{name}", api_settings_section, methods=["POST"]),
        Route("/api/screensaver/keys", api_saver_keys),
        Route("/api/screensaver/keys/{kid:int}/revoke", api_saver_key_revoke, methods=["POST"]),
        Mount("/static", StaticFiles(directory=str(STATIC)), name="static"),
    ])


def serve(registry_path: str | None, port: int, demo: bool, host: str = "127.0.0.1", saver_port: int | None = None) -> None:
    """The dashboard on `port`; with saver_port also the read-only screensaver listener (same process)."""
    import asyncio
    import uvicorn
    if not saver_port:
        uvicorn.run(build_app(registry_path, demo), host=host, port=port, log_level="warning")
        return
    shared: dict = {}
    servers = [uvicorn.Server(uvicorn.Config(build_app(registry_path, demo, saver_mode=mode, shared=shared), host=host, port=p,
                                             log_level="warning")) for p, mode in ((port, False), (saver_port, True))]

    async def both():
        await asyncio.gather(*(s.serve() for s in servers))
    asyncio.run(both())
