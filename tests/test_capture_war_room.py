"""Exercise browser capture control flow without a GPU or a Playwright installation."""
import shutil
import subprocess
import sys
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from tools import capture_war_room as capture


class Page:
    def __init__(self):
        self.clicks = []
        self.scripts = []
        self.waits = []
        self.frames = 0
        self.closed = False
        self.buttons = {}

    def set_default_timeout(self, milliseconds):
        self.timeout = milliseconds

    def on(self, event, callback):
        assert event == "pageerror"
        self.report = callback

    def add_init_script(self, script):
        self.scripts.append(script)

    def goto(self, url, **kwargs):
        self.url = url

    def wait_for_function(self, _condition, *, polling):
        assert isinstance(polling, int)

    def wait_for_timeout(self, ms):
        self.waits.append(ms)

    def evaluate(self, script, arg=None):
        if ".wr-fold" in script:
            self.folded = True
            return
        if script == capture.CLICK:
            self.clicks.append(arg)
            return self.buttons[arg].pop(0) if arg in self.buttons else {"visible": True, "title": ""}
        if script == "window.__captureFrame()":
            self.frames += 1
            return 1
        if "window.__captureReady" in script:
            self.live_frames = arg
            return
        assert script in ("document.querySelector('#intro')?.hidden", "window.__warRoom.speed(8)")
        return True

    def screenshot(self, *, type):
        assert type == "png"
        return b"frame"

    def close(self):
        self.closed = True


@pytest.fixture
def browser(monkeypatch):
    pages = []

    def new_page(**kwargs):
        assert kwargs == {"viewport": {"width": 1920, "height": 1080}, "offline": True}
        page = Page()
        pages.append(page)
        return page

    instance = SimpleNamespace(new_page=new_page, close=lambda: None)
    manager = SimpleNamespace(chromium=SimpleNamespace(launch=lambda: instance))
    module = SimpleNamespace(sync_playwright=lambda: nullcontext(manager))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", module)
    return pages


def test_capture_rejects_nonportable_source(tmp_path):
    source = tmp_path / "dashboard.html"
    source.write_text("<title>Dashboard</title>")
    with pytest.raises(ValueError, match="offline HTML"):
        capture.capture(source, tmp_path / "photos")
    assert not (tmp_path / "photos").exists()


def test_repeated_views_get_fresh_offline_pages(browser, tmp_path, monkeypatch):
    source = tmp_path / "ShipOps build.html"
    source.write_text("window.__shipopsPreview=true;")
    output = tmp_path / "shots"
    monkeypatch.setattr(sys, "argv", ["capture", str(source), str(output), "--quality", "low",
                                    "--view", "crew", "--view", "signal", "--view", "limit", "--view", "reset"])
    capture.main()
    assert [(p.clicks, p.frames) for p in browser] == [
        (["Day", "Service crew"], 2), (["Day", "Critical"], 3),
        (["Day", "Limit hit"], 4), (["Day", "Reset"], 4)]
    for p in browser:
        assert p.url.startswith(source.as_uri() + "?quality=low#/war?drill=1")
        assert p.scripts == [capture.CONTROLLED]
        assert p.closed
    assert {p.stem for p in output.glob("*.png")} == {"crew", "signal", "limit", "reset"}


def test_advance_until_actual_contact():
    page = Page()
    page.buttons["Track Magpie"] = [{"visible": False}, {"visible": False}, {"visible": True, "title": ""}]
    capture.render(page, "magpie", False, 1, 30)
    assert page.clicks == ["Dusk", "Track Magpie", "Track Magpie", "Track Magpie"]
    assert page.frames == 3


def test_hidden_or_missing_control_is_not_a_screenshot():
    page = Page()
    page.buttons["Track Spindle"] = [{"visible": False}]
    with pytest.raises(RuntimeError, match="No trackable contact"):
        capture.render(page, "spindle", False, 1, 0)
    page.buttons["Service crew"] = [None]
    with pytest.raises(RuntimeError, match="Missing button 'Service crew'"):
        capture.render(page, "crew", False, 1, 1)
    assert not page.frames


def test_live_site_cycles_by_title_and_preserves_native_timer(browser, tmp_path):
    page = Page()
    page.buttons["Support sites"] = [{"visible": True, "title": title} for title in ("Supply yard", "Relay post")]
    capture.render(page, "relay", True, 5, 10)
    assert page.clicks == ["Day", "Support sites", "Support sites"]
    assert page.live_frames == 5
    assert page.frames == 0
    source = tmp_path / "preview.html"
    source.write_text("window.__shipopsPreview=true;")
    capture.capture(source, tmp_path, views=["gate"], live_time=True)
    assert not browser[0].scripts
    assert browser[0].live_frames == 8


def test_browser_error_reports_view_and_closes_page(browser, tmp_path, monkeypatch):
    source = tmp_path / "preview.html"
    source.write_text("window.__shipopsPreview=true;")
    monkeypatch.setattr(Page, "screenshot", lambda self, **kwargs: self.report("lost WebGL context"))
    with pytest.raises(RuntimeError, match="Capture 'gate'.*lost WebGL context"):
        capture.capture(source, tmp_path, views=["gate"])
    assert browser[0].closed
    assert not (tmp_path / "gate.png").exists()


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is optional")
def test_controlled_frames_defer_new_callbacks_and_honour_cancellation():
    script = "global.window = global;" + capture.CONTROLLED + """
    const assert = require('assert').strict;
    const seen = [];
    requestAnimationFrame(t => {
        seen.push(t);
        cancelAnimationFrame(cancelled);
        requestAnimationFrame(() => seen.push('second frame'));
    });
    const cancelled = requestAnimationFrame(() => assert.fail('cancelled callback ran'));
    requestAnimationFrame(t => assert.equal(t, seen[0]));
    __captureFrame();
    assert.equal(seen.length, 1);
    __captureFrame();
    assert.equal(seen[1], 'second frame');
    assert.equal(__captureFrame(), 0);
    """
    subprocess.run(["node", "-e", script], check=True, timeout=10)

def test_crossing_and_runner_views(browser, tmp_path):
    source = tmp_path / "preview.html"
    source.write_text("window.__shipopsPreview=true;")
    capture.capture(source, tmp_path / "pictures", views=["crossing", "bank", "runners"], fold=True)
    assert [p.clicks for p in browser] == [
        ["Dusk", "Crossing"], ["Day", "Riverbank"], ["Dusk", "Runner lights"]]
    assert all(p.folded and p.closed for p in browser)
