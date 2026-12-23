"""Deterministic TV diagnostics without Chromium, an encoder, or a live feed."""
import json
import shutil
import subprocess

import pytest

from shipops import tvrender


@pytest.mark.skipif(not shutil.which("node"), reason="JavaScript simulation requires Node")
def test_draw_counter_and_callbacks_share_one_interval():
    # Advance 60 browser callbacks in one second. No wall clock, DOM or GPU.
    script = """
    const sample = %s;
    let next, now, timeout;
    global.window = {};
    global.performance = {now: () => now};
    global.requestAnimationFrame = cb => { next = cb; };
    global.cancelAnimationFrame = () => {};
    global.setTimeout = cb => { timeout = cb; };
    global.clearTimeout = () => {};
    async function run(mode) {
      const tv = {frames: 1000};
      window.__shipopsTV = mode === 'missing' ? undefined : tv;
      now = 0;
      const done = sample(1000);
      if (mode === 'stalled') { now = 1500; timeout(); return done; }
      for (let i=1; i<=60; i++) {
        now = i*1000/60;
        if (mode === 'reset' && i === 30) tv.frames = 0;
        if (mode === 'replace' && i === 30) window.__shipopsTV = {frames: 5000};
        if (i %% 2 === 0 && mode !== 'frozen') tv.frames++;
        next();
      }
      return done;
    }
    (async () => {
      for (const mode of ['normal','frozen','missing','reset','replace','stalled'])
        console.log(JSON.stringify(await run(mode)));
    })();
    """ % tvrender.FPS_JS
    lines = subprocess.check_output(["node", "-e", script], text=True, timeout=5).splitlines()
    assert [json.loads(line) for line in lines] == [
        dict(raf_fps=60, draw_fps=30), dict(raf_fps=60, draw_fps=0),
        *[dict(raf_fps=60, draw_fps=None)]*3, dict(raf_fps=0, draw_fps=0),
    ]


def test_page_rate_compatibility():
    assert tvrender.page_rates({"draw_fps": 29.96, "raf_fps": 60}, "_idle") == {
        "draw_fps_idle": 29.96, "raf_fps_idle": 60, "page_fps_idle": 30}
    assert tvrender.page_rates({"draw_fps": None, "raf_fps": 60}) == {
        "draw_fps": None, "raf_fps": 60, "page_fps": 60}
    assert tvrender.page_rates({"draw_fps": 0, "raf_fps": 60})["page_fps"] == 0


@pytest.mark.parametrize("profile", ["native", "relay"])
def test_1080p30_budget(profile):
    legacy = dict(profile=profile, renderer="ANGLE (NVIDIA Tesla P4)", segments=1, segment_bytes=90000,
                  canvas_width=1920, canvas_height=1080, page_fps=30, fresh_fps=29, repeat_pct=4, direct=True)
    assert tvrender.verdict(legacy, 30)["ok"]
    assert tvrender.verdict(legacy, 30)["triangle_budget_ok"] is None
    report = {**legacy, "draw_fps": 28.5, "raf_fps": 60, "peak_triangles": 299999}
    ok = tvrender.verdict(report, 30)
    assert ok["ok"] and ok["triangle_budget_ok"] and ok["canvas_1080p"]
    assert ok["triangle_budget"] == 300000
    for rate in (0, 15, 28.49, None):
        slow = tvrender.verdict({**report, "draw_fps": rate}, 30)
        assert not slow["ok"] and not slow["fps_ok"]
    small = tvrender.verdict({**report, "canvas_height": 720}, 30)
    assert not small["ok"] and not small["canvas_1080p"]
    over = tvrender.verdict({**report, "peak_triangles": 300000}, 30)
    assert not over["ok"] and over["triangle_budget_ok"] is False and over["fps_ok"]
    film = {**report, "peak_triangles": 1_900_000, "film": True, "film_level": 2}
    assert tvrender.verdict(film, 30)["ok"]
    assert not tvrender.verdict({**film, "film_level": 1}, 30)["ok"]
    assert not tvrender.verdict({**film, "peak_triangles": tvrender.FILM_TRIANGLES}, 30)["ok"]
    standard = tvrender.verdict({**report, "profile": "standard", "canvas_width": 1280, "draw_fps": None}, 30)
    assert standard["ok"] and not standard["fps_ok"] and standard["problems"]
