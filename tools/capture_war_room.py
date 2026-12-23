"""Capture 1080p frames from an offline War Room build in Playwright Chromium.

With the TV extra and Chromium installed, run for example
python tools/capture_war_room.py Token-Wars.html captures --quality low --view crew --view signal

Use --live-time to let the browser play normally. The default advances the
renderer only on demand so a slow software GPU can finish each screenshot.
"""
import argparse
from pathlib import Path
from time import monotonic


SITES = {"bunker": "Shield bunker", "relay": "Relay post", "shelters": "Field shelters",
         "fuel": "Fuel depot", "supply": "Supply yard"}
# Keep the default set usable with portable builds from before the crew drill.
DEFAULT = {"core": (None, "Day"), "gate": ("Checkpoint", "Dusk"),
           "plant": ("Power station", "Dusk"), "harbour": ("Harbour", "Dusk"),
           "flight": ("Flight deck", "Day"), "hall": ("Project bases", "Day"),
           "hall-night": ("Project bases", "Night"), "motor-pool": ("Motor pool", "Day"),
           "workshops": ("Workshops", "Day"), "exchange": ("Load Bison", "Dusk"),
           **{name: ("Support sites", "Day") for name in SITES}, "magpie": ("Track Magpie", "Dusk")}
VIEWS = {**DEFAULT, "lift": ("Motor lift", "Day"), "crossing": ("Crossing", "Dusk"), "bank": ("Riverbank", "Day"),
         "crew": ("Service crew", "Day"), "signal": ("Critical", "Day"),
         "limit": ("Limit hit", "Day"), "reset": ("Reset", "Day"), "radio": ("Call in", "Day"),
         "spindle": ("Track Spindle", "Dusk"), "barracks": ("Barracks", "Day"),
         "runners": ("Runner lights", "Dusk"), "local": ("Local GPU", "Day"), "vault": ("Open vault", "Dusk")}
# Three.Clock starts with a zero-delta frame. Each further step advances the
# preview by 0.4 s via its existing drill speed and 50 ms renderer delta cap.
STEPS = {"crew": 2, "signal": 3, "limit": 4, "reset": 4, "radio": 4, "vault": 8}
CONTROLLED = """
(() => {
  const pending = new Map();
  let next = 0;
  window.requestAnimationFrame = cb => { pending.set(++next, cb); return next; };
  window.cancelAnimationFrame = id => pending.delete(id);
  window.__captureFrame = () => {
    const now = performance.now(), ids = Array.from(pending.keys());
    for (const id of ids) {
      const callback = pending.get(id);
      pending.delete(id);
      if (callback) callback(now);
    }
    return ids.length;
  };
})();
"""
# Locator actionability checks depend on animation frames. Invoke the real
# visible button's click handler without waiting for two more layout frames.
CLICK = """label => {
  const matches = [...document.querySelectorAll('button')].filter(b => b.textContent.trim() === label);
  if (!matches.length) return null;
  const page = matches[0].closest("[data-page]");
  if (page?.hidden) document.querySelector('[data-mode="' + page.dataset.page + '"]')?.click();
  const b = matches.find(b => !b.disabled && b.getClientRects().length && getComputedStyle(b).visibility !== 'hidden');
  if (!b) return {visible: false};
  b.click();
  return {visible: true, title: b.title};
}"""


def advance(page):
    page.wait_for_timeout(55)
    if not page.evaluate("window.__captureFrame()"):
        raise RuntimeError("The preview has no queued animation frame")


def click(page, label, live_time, timeout):
    deadline = monotonic() + timeout
    while True:
        result = page.evaluate(CLICK, label)
        if result is None:
            raise RuntimeError(f"Missing button {label!r}. Check the portable build version.")
        if result["visible"]:
            return result["title"]
        if not label.startswith("Track "):
            raise RuntimeError(f"Button {label!r} is unavailable in this demo")
        if monotonic() >= deadline:
            raise RuntimeError(f"Timed out waiting for {label!r}. No trackable contact appeared.")
        if live_time:
            page.wait_for_timeout(100)
        else:
            advance(page)


def render(page, view, live_time, frames, timeout):
    button, mode = VIEWS[view]
    if not live_time:
        page.evaluate("window.__warRoom.speed(8)")
    click(page, mode, live_time, timeout)
    if view in SITES:
        for _ in SITES:
            if click(page, button, live_time, timeout) == SITES[view]:
                break
        else:
            raise RuntimeError(f"Missing support site {SITES[view]!r}")
    elif button:
        click(page, button, live_time, timeout)
    if live_time:
        page.evaluate("""count => {
          window.__captureReady = false;
          function tick() {
            if (--count <= 0) window.__captureReady = true;
            else requestAnimationFrame(tick);
          }
          requestAnimationFrame(tick);
        }""", frames or 8)
        page.wait_for_function("window.__captureReady", polling=100)
    else:
        for _ in range(frames or STEPS.get(view, 1)):
            advance(page)


def capture(source: Path, output: Path, *, views=None, quality="high", live_time=False, frames=None, timeout=180,
            fold=False):
    if "window.__shipopsPreview=true;" not in source.read_text(encoding="utf-8"):
        raise ValueError("Expected the offline HTML from tools/portable_war_room.py")
    from playwright.sync_api import sync_playwright

    output.mkdir(parents=True, exist_ok=True)
    base = source.resolve().as_uri() + ("?quality=low" if quality == "low" else "")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:
            reason = next((s for s in str(exc).splitlines() if "FATAL:" in s or "Executable doesn't exist" in s),
                          str(exc).split("\n", 1)[0])
            raise RuntimeError(f"Could not start Playwright Chromium. {reason.strip()[:320]}") from exc
        try:
            for view in views or DEFAULT:
                # Isolate timers, practice controls, the camera and the WebGL context.
                page = browser.new_page(viewport={"width": 1920, "height": 1080}, offline=True)
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)[:240]))
                try:
                    page.set_default_timeout(timeout * 1000)
                    if not live_time:
                        page.add_init_script(CONTROLLED)
                    page.goto(base + "#/war?drill=1&at=-14,-11.75&zoom=8", wait_until="domcontentloaded")
                    page.wait_for_function("""() => (window.__warRoom?.nodes?.size > 0 &&
                      document.querySelector('#intro')?.hidden) ||
                      document.querySelector('#status')?.textContent.includes('could not start')""", polling=120)
                    if not page.evaluate("document.querySelector('#intro')?.hidden"):
                        raise RuntimeError("Map failed to start. Check Chromium WebGL 2 support.")
                    render(page, view, live_time, frames, timeout)
                    if fold:
                        page.evaluate("""document.querySelector('.wr-fold[aria-expanded="true"]')?.click()""")
                    page.wait_for_timeout(150)
                    data = page.screenshot(type="png")
                    if errors:
                        raise RuntimeError(errors[0])
                    path = output / f"{view}.png"
                    path.write_bytes(data)
                    print(path, flush=True)
                except Exception as exc:
                    detail = errors[0] if errors else str(exc)
                    raise RuntimeError(f"Capture {view!r} failed on {source.name}: {detail[:500]}") from exc
                finally:
                    page.close()
        finally:
            browser.close()


def positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("Expected a positive number")
    return n


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--view", dest="views", action="append", choices=VIEWS,
                        help="Capture this view. Repeat for multiple views.")
    parser.add_argument("--quality", choices=("high", "low"), default="high")
    parser.add_argument("--fold", action="store_true", help="Fold the camera controls before each screenshot.")
    parser.add_argument("--live-time", action="store_true", help="Use the normal browser animation loop.")
    parser.add_argument("--frames", type=positive, help="Override the number of frames after selecting each view.")
    parser.add_argument("--timeout", type=positive, default=180, help="Seconds per load, contact wait or screenshot.")
    try:
        capture(**vars(parser.parse_args()))
    except (OSError, RuntimeError, ValueError, ImportError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
