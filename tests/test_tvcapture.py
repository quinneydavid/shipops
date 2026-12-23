"""ShipOps TV: how pictures leave the page (tab capture, else the screencast), the helper's server, memory, and the
count in the finished video. No browser, GPU or ffmpeg needed."""
import asyncio
import json
import os
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from shipops import tvrender, tvstream, tvtab

W, H = 64, 36
SIZE = W * H * 3 // 2


def opts(**kw):
    return tvstream.options({}, env={}, **kw)


# --- the setting and the arguments ---------------------------------------------------------------------------------
def test_capture_setting_reaches_the_renderer():
    assert opts().capture == "screencast" and (opts().width, opts().height) == (1280, 720)
    assert tvstream.options({}, env={"SHIPOPS_TV_CAPTURE": "auto"}).capture == "auto"
    cmd = tvstream.render_command(opts(capture="tab"))
    assert cmd[cmd.index("--capture") + 1] == "tab"
    with pytest.raises(ValueError, match="capture"):
        opts(capture="camera")
    assert tvrender.capture_methods("auto") == ["tab", "screencast"]
    assert tvrender.capture_methods("tab") == ["tab"] and tvrender.capture_methods("screencast") == ["screencast"]


def test_chromium_gets_the_channels_size_and_real_shared_memory():
    plain, tab = tvrender.chromium_args("vulkan"), tvrender.chromium_args("vulkan", tab=(1280, 720), shm=True)
    assert "--disable-dev-shm-usage" in plain and "--disable-dev-shm-usage" not in tab
    assert not any("capture-source" in a or "expose-gc" in a for a in plain)
    assert f"--auto-select-tab-capture-source-by-title={tvtab.TITLE}" in tab and "--js-flags=--expose-gc" in tab
    assert "--window-size=1280,720" in tab and "--screen-info={1280x720}" in tab
    # This flag picks a monitor, not a tab: "Could not start video source".
    assert not any("use-fake-ui" in a for a in tab)
    assert not tvrender.roomy_shm("/nonexistent") and not tvrender.roomy_shm("/", need=1 << 62)


def test_raw_pictures_are_neither_decoded_nor_scaled():
    a = tvrender.ffmpeg_args(opts(), Path("/w"), 5, "unix:/p", "yuv420p")
    s = " ".join(a)
    assert "-f rawvideo -pix_fmt yuv420p -video_size 1280x720 -framerate 30" in s and "mjpeg" not in s and "scale=" not in s
    assert "colorspace=bt709" in s and s.count("-probesize 32 -analyzeduration 0") == 2     # both inputs start at once
    assert "append_list" not in s
    assert "+append_list" in " ".join(tvrender.ffmpeg_args(opts(), Path("/w"), resume=True))
    nv12 = " ".join(tvrender.ffmpeg_args(opts(), Path("/w"), pix_fmt="nv12"))
    assert "format=nv12" in nv12
    assert "format=yuv420p" in " ".join(tvrender.ffmpeg_args(opts(encoder="libx264"), Path("/w"), pix_fmt="nv12"))


# --- the queue -----------------------------------------------------------------------------------------------------
class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def test_raw_queue_keeps_order_and_shows_each_picture_when_it_is_due():
    clock = Clock()
    q = tvtab.RawQueue(size=3, clock=clock)
    assert q.take() is None
    assert q.push(1, b"b", 7.04) and not q.pending                 # overtook picture 0: held
    assert q.push(0, b"a", 7.0) and [p for _, p in q.pending] == [b"a", b"b"]
    assert q.take() == b"a"                                         # the very first one at once: ffmpeg waits for it
    assert q.take(100 + tvtab.DELAY - .1) == b"a"                   # the next one is not due yet
    assert q.take(100 + tvtab.DELAY + .04) == b"b"
    assert q.take(101) == b"b" and (q.got, q.fresh, q.dropped) == (2, 2, 0)      # then the last one again
    assert not q.push(1, b"again") and not q.push(5000, b"far ahead")
    for n in range(2, 6):
        q.push(n, bytes([n]))
    assert len(q.pending) == 3 and q.dropped == 1


def test_raw_queue_goes_on_without_a_lost_picture_and_stays_bounded():
    q = tvtab.RawQueue()
    for n in range(1, 200):                                          # picture 0 never comes
        q.push(n, bytes([n]))
        assert len(q.held) <= tvtab.IN_FLIGHT and len(q.pending) <= tvtab.QUEUE
    assert q.pending[-1][1] == bytes([199]) and q.got == 199


# --- the pace: a page, a capture with late and lost pictures, and the stream's 30 a second, on a pretend clock -------------
def play(seconds, drawn=lambda t, k: k % 2 == 0, lost=.0183, late=.008, page_clock=1.0, seed=1, start=.5):
    """Numbers of the drawings shown, and how old each was. 60 refreshes a second; drawn(t, refresh) says when the
    page draws; page_clock: how fast the page's screen runs compared with the stream."""
    rand, clock = random.Random(seed), Clock()
    clock.now = 0.0
    q = tvtab.RawQueue(clock=clock)
    events, drawing, last, number, arrives = [], 0, None, 0, 0.0
    for k in range(int(seconds * 60)):
        t = k / 60 * page_clock
        drawing += bool(drawn(t, k))
        if rand.random() < lost or drawing == last:                  # the capture missed it, or the worker skips it
            continue
        last, arrives = drawing, max(arrives, t + .005 + abs(rand.gauss(0, late)))
        events.append((arrives, 0, number, (drawing, t)))
        number += 1
    ticks = int((seconds * page_clock - start - .5) * 30)
    events += [(start + n / 30 + rand.random() * .003, 1, start + n / 30, None) for n in range(ticks)]
    shown, ages = [], []
    for at, kind, x, picture in sorted(events, key=lambda e: e[:2]):
        clock.now = at
        if kind == 0:
            q.push(x, picture, picture[1] + 5000)                      # the capture counts from another zero
            continue
        got = q.take(x)
        if got:
            shown.append(got[0])
            ages.append(x - got[1])
    assert shown == sorted(shown) and len(q.pending) <= tvtab.QUEUE  # never out of order
    return shown[30:], ages[30:]


def repeats(shown):
    return 1 - len(set(shown)) / len(shown)


@pytest.mark.parametrize("late", [0, .003, .008, .02, .04])
def test_late_and_lost_captures_cost_no_repeats(late):
    shown, ages = play(120, late=late)
    assert repeats(shown) < .005
    assert max(ages) - min(ages) < .13


def test_uneven_drawing_costs_no_repeats():
    shown, _ = play(120, drawn=lambda t, k: k % 4 in (0, 1), lost=0)      # one refresh apart, then three
    assert repeats(shown) < .005 and set(range(min(shown), max(shown))) <= set(shown)
    shown, _ = play(120, drawn=lambda t, k: k % 4 in (0, 1))              # a lost capture can now lose a drawing
    assert repeats(shown) < .03


def test_a_slow_page_shows_every_drawing_and_stays_in_step():
    shown, ages = play(60, drawn=lambda t, k: k % 4 == 0)                 # 15 drawings a second
    assert .48 < repeats(shown) < .52 and set(range(min(shown), max(shown))) <= set(shown)
    assert max(shown.count(n) for n in set(shown)) <= 4
    assert max(ages) < tvtab.DELAY + .12


def test_a_stall_is_as_long_as_it_was_and_the_time_is_right_again_after_it():
    shown, ages = play(60, drawn=lambda t, k: k % 2 == 0 and not 20 < t < 21.5, lost=0)
    assert 44 <= max(shown.count(n) for n in set(shown)) <= 48            # 1.5 s
    before, after = ages[:500], ages[-900:]
    assert abs(sum(before) / len(before) - sum(after) / len(after)) < .04 and repeats(shown[-900:]) < .005


@pytest.mark.parametrize("page_clock", [1, 1.0002, .9998, 1.001])
def test_picture_and_sound_do_not_drift_apart_in_an_hour(page_clock):
    """The sound is a fixed time behind the page, so the age of the pictures must stay the same."""
    shown, ages = play(3600, page_clock=page_clock, late=.003)
    assert repeats(shown) < .005
    assert min(ages) > tvtab.DELAY - tvtab.AHEAD - .02 and max(ages) < tvtab.DELAY + tvtab.BEHIND + .035
    minutes = [sum(ages[i:i + 1800]) / 1800 for i in range(0, len(ages) - 1800, 1800)]
    assert max(minutes) - min(minutes) < .06


def test_ffmpeg_holds_the_sound_back():
    """Never by silence written ahead of the pictures: from 0.1 s on, ffmpeg then takes no raw picture for ten seconds."""
    a = tvrender.ffmpeg_args(opts(), Path("/w"), 5, "unix:/p", "yuv420p", sound_later=tvtab.TabSource.sound_later)
    assert a[a.index("-af") + 1] == "adelay=200:all=1"
    assert "-af" not in tvrender.ffmpeg_args(opts(), Path("/w"), None, sound_later=.2)     # a silent track


def test_no_sound_is_written_ahead_of_the_pictures(tmp_path, monkeypatch):
    written, real = [], tvrender.write_all
    monkeypatch.setattr(tvrender, "write_all", lambda fd, data: written.append(len(data)) or real(fd, data))

    async def go():
        source = Source("tab", pix_fmt="yuv420p")
        source.sound_later = tvtab.TabSource.sound_later
        source.queue.push(0, bytes(SIZE))
        stop, stats = asyncio.Event(), {}
        o = tvstream.TvOptions(encoder="libx264", ffmpeg=fake_ffmpeg(tmp_path), width=W, height=H)
        asyncio.get_running_loop().call_later(.3, stop.set)
        await tvrender.Feed(source, Page(), o, tmp_path, stop, stats, tvrender.Mixer(), None, lambda: None).run()
    asyncio.run(go())
    assert written and set(written) == {SIZE}


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg with libx264")
def test_real_ffmpeg_takes_pictures_from_the_start_and_after_a_restart(tmp_path):
    async def go():
        w, h, slowest = 320, 180, []
        for resume in (False, True, True):
            source, stop, stats = Source("tab", pix_fmt="yuv420p"), asyncio.Event(), {}
            source.sound_later = tvtab.TabSource.sound_later

            async def pictures():
                loop = asyncio.get_running_loop()
                began, n = loop.time(), 0
                while not stop.is_set():
                    source.queue.push(n, bytes([n % 200]) * (w * h * 3 // 2))
                    n += 1
                    await asyncio.sleep(max(0, began + n / 30 - loop.time()))
            feeding = asyncio.create_task(pictures())
            await asyncio.sleep(.1)
            o = tvstream.TvOptions(encoder="libx264", width=w, height=h)
            asyncio.get_running_loop().call_later(5, stop.set)
            await tvrender.Feed(source, Page(), o, tmp_path, stop, stats, tvrender.Mixer(), None, lambda: None).run(resume)
            await feeding
            slowest.append(stats["slowest_write_ms"])
        return slowest
    assert max(asyncio.run(go())) < 2000


def test_check_fails_on_a_long_still():
    report = dict(renderer="ANGLE (NVIDIA Tesla P4)", segments=3, segment_bytes=900000, profile="standard", draw_fps=30)
    assert tvrender.verdict({**report, "longest_still_ms": 167}, 30)["ok"]
    v = tvrender.verdict({**report, "longest_still_ms": 9533}, 30)
    assert not v["ok"] and "the picture stood still for 9.5 s" in v["problems"]


def test_the_captures_clock_may_run_slower_or_jump():
    clock = Clock()
    q = tvtab.RawQueue(clock=clock)
    for n in range(30 * 3600):                                           # 200 ppm: 0.7 s in an hour
        clock.now = n / 30
        assert abs(q.when(clock.now * (1 - 2e-4) + 9) - clock.now) < .01
    assert abs(q.when(5.0) - clock.now) < .01                            # another zero


# --- the mark ------------------------------------------------------------------------------------------------------
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs Node")


@needs_node
def test_mark_is_read_and_hidden_by_the_worker_and_taken_away():
    """The page's mark, drawn into a pretend picture, through the worker's own code."""
    script = """
    const W = 160, H = 24, luma = new Uint8Array(W * H).fill(77);
    let shown = true;
    const x = {fillRect(l, t, w, h) { for (let r = 0; r < h; r++) for (let c = 0; c < w; c++) luma[(H - 4 + t + r) * W + l + c] = x.fillStyle === '#fff' ? 235 : 16; }};
    global.document = {createElement: () => ({style: {}, getContext: () => x, remove() { shown = false; }}), body: {append() {}}};
    const tv = {frames: 5}; global.window = {__shipopsTV: tv};
    const mark = %s, helper = %s;
    global.postMessage = () => {};
    const work = helper.split('const WORK = `')[1].split('`;')[0].split('onmessage =')[0];
    const {drawing, cover} = new Function(work + '; return {drawing, cover};')();
    const picture = {visibleRect: {x: 0, y: 0, width: W, height: H}, allocationSize: () => 128 * 4,
      async copyTo(to, {rect}) { for (let r = 0; r < rect.height; r++) to.set(luma.subarray((rect.y + r) * W + rect.x, (rect.y + r) * W + rect.x + rect.width), r * 128); return [{offset: 0, stride: 128}]; }};
    (async () => {
      const out = {before: await drawing(picture), marked: mark(), again: mark(), read: []};
      for (const n of [5, 6, 7, 4095, 4096, 70000]) { tv.frames = n; out.read.push([await drawing(picture), tv.frames]); }
      const all = new Uint8Array(W * H * 3 / 2).fill(99); all.set(luma);
      for (const uv of [2, 1]) {
        const b = all.slice(), planes = [{offset: 0, stride: W}];
        for (let i = 0; i < uv; i++) planes.push({offset: W * H + i * W * H / 4, stride: uv === 2 ? W / 2 : W});
        cover(b.buffer, planes, H);
        out['clean' + uv] = b.subarray(0, W * H).every((v) => v === 77) && b.subarray(W * H).every((v) => v === 99);
      }
      window.__shipopsUnmark(); tv.frames++;
      out.gone = [shown, tv.frames, 'get' in Object.getOwnPropertyDescriptor(tv, 'frames')];
      window.__shipopsTV = undefined; out.nothing = mark();
      console.log(JSON.stringify(out));
    })();
    """ % (tvtab.MARK_JS, json.dumps(tvtab.HELPER))
    out = json.loads(subprocess.check_output(["node", "-e", script], text=True, timeout=10))
    assert out == {"before": None, "marked": True, "again": True,
                   "read": [[5, 5], [6, 6], [7, 7], [4095, 4095], [0, 4096], [70000 % 4096, 70000]],
                   "clean2": True, "clean1": True, "gone": [False, 70001, False], "nothing": False}


@needs_node
def test_worker_copies_each_drawing_once():
    script = """
    const work = %s.split('const WORK = `')[1].split('`;')[0];
    const posts = [], closed = [];
    // number of the drawing, time in ms; null: no mark. The last ones: the scene stands still.
    const pictures = [[1, 0], [1, 17], [2, 33], [3, 50], [3, 67], [null, 83], [null, 100], [4, 117], [4, 200], [4, 218]];
    global.self = {gc() {}}; global.gc = () => {}; global.postMessage = () => {};
    global.fetch = async (url) => { posts.push(url); };
    let i = 0;
    const frame = ([n, ms]) => ({format: 'I420', timestamp: ms * 1000, visibleRect: {x: 0, y: 0, width: 160, height: 24},
      allocationSize: () => 5760, close() { closed.push(ms); },
      async copyTo(to, part) { if (part) { const m = n === null ? 0 : n | ((n ^ n >> 4 ^ n >> 8) & 15 ^ 10) << 12;
        for (let b = 0; b < 16; b++) to.fill(m >> b & 1 ? 235 : 16, 256 + b * 8, 264 + b * 8); }
        return [{offset: 0, stride: 128}]; }});
    const reader = {async read() { await new Promise((r) => setTimeout(r, 2)); return i < pictures.length ? {value: frame(pictures[i++])} : {done: true}; }};
    (0, eval)(work);
    onmessage({data: {readable: {getReader: () => reader}, limit: 4, url: ''}}).then(() => setTimeout(() =>
      console.log(JSON.stringify([posts, new Set(closed).size])), 20));
    """ % json.dumps(tvtab.HELPER)
    posts, closed = json.loads(subprocess.check_output(["node", "-e", script], text=True, timeout=10))
    facts = [tvtab.drawing_facts(p.partition("?")[2]) for p in posts]
    assert [(round(at * 1000), n) for at, n, _ in facts] == [
        (0, 1), (33, 2), (50, 3), (83, None), (100, None), (117, 4), (218, 4)]
    assert [[round(at * 1000) for at in skipped] for *_, skipped in facts] == [[], [17], [], [67], [], [], [200]]
    assert closed == 10 and [p.split("?")[0] for p in posts] == [str(n) for n in range(7)]
    assert tvtab.drawing_facts("fmt=I420&t=x&d=-1&k=1,,z") == (None, None, [1e-06])


# --- the helper's server -------------------------------------------------------------------------------------------
def test_only_a_picture_of_the_channels_size_is_taken():
    ok = f"fmt=I420&w={W}&h={H}"
    assert tvtab.picture_problem(ok, SIZE, W, H) == ""
    assert "size" in tvtab.picture_problem(f"fmt=I420&w=800&h={H}", SIZE, W, H)
    assert "format" in tvtab.picture_problem(f"fmt=RGBA&w={W}&h={H}", SIZE, W, H)
    assert "bytes" in tvtab.picture_problem(ok, SIZE - 1, W, H)
    assert "format" in tvtab.picture_problem("", SIZE, W, H)


def test_renewed_helper_starts_counting_again():
    async def go():
        s = tvtab.TabSource(None, None, W, H)

        class Helper:
            async def evaluate(self, script, args):
                assert args[0] == s.round == 1
                assert s._answer("POST", f"/{s.key}/p/0/7{picture}", bytes(SIZE))[0] == 404      # a late one of the old
                assert s._answer("POST", f"/{s.key}/p/1/0{picture}", b"\1" * SIZE)[0] == 204
        picture = f"?fmt=I420&w={W}&h={H}"
        s.helper = Helper()
        for n in range(3):
            assert s._answer("POST", f"/{s.key}/p/0/{n}{picture}", bytes(SIZE))[0] == 204
        await asyncio.wait_for(s.renew(), 5)
        assert s.queue.got == 4 and s.queue.pending[-1][1] == b"\1" * SIZE and not s.failed
    asyncio.run(go())


async def ask(source, head: str, body: bytes = b"", host: str | None = None) -> tuple[int, bytes]:
    address, port = source.server.sockets[0].getsockname()
    assert address == "127.0.0.1"
    reader, writer = await asyncio.open_connection(address, port)
    writer.write(f"{head} HTTP/1.1\r\nHost: {host or source.host}\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
    try:
        first = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        page = b"" if b"Content-Length" not in first else await reader.readexactly(
            int(first.split(b"Content-Length: ")[1].split(b"\r\n")[0]))
    finally:
        writer.close()
    return int(first.split()[1]), page


def test_helper_server_answers_only_what_it_expects():
    async def go():
        logs = []
        s = tvtab.TabSource(None, None, W, H, logs.append)
        url = await s._serve()
        key, picture = f"/{s.key}", f"?fmt=I420&w={W}&h={H}"
        assert url.endswith(key) and len(s.key) >= 32
        status, page = await ask(s, f"GET {key}")
        assert status == 200 and b"getDisplayMedia" in page
        assert (await ask(s, "GET /"))[0] == 404
        assert (await ask(s, f"GET {key}", host="evil.example"))[0] == 403          # DNS rebinding
        assert (await ask(s, f"POST /guess/p/0/0{picture}", bytes(SIZE)))[0] == 403
        assert (await ask(s, f"POST {key}/p/0/0{picture}", bytes(SIZE + 1)))[0] == 403  # refused before it is read
        assert (await ask(s, f"POST {key}/note", bytes(tvtab.NOTE_LIMIT + 1)))[0] == 403
        assert (await ask(s, f"POST {key}/p/0/x{picture}", bytes(SIZE)))[0] == 404
        assert (await ask(s, f"POST {key}/p/0/0?fmt=I420&w=1&h=1", bytes(SIZE)))[0] == 422
        assert not s.first.is_set() and s.take() is None and s.refused == 1
        assert (await ask(s, f"POST {key}/p/0/0{picture}", bytes(SIZE)))[0] == 204
        assert s.first.is_set() and s.take() == bytes(SIZE) and s.pix_fmt == "yuv420p"
        assert (await ask(s, f"POST {key}/p/0/0{picture}", bytes(SIZE)))[0] == 409
        assert (await ask(s, f"POST {key}/note", b'{"warning": "slow"}'))[0] == 204 and not s.failed
        assert (await ask(s, f"POST {key}/note", b'{"ended": "gone"}'))[0] == 204 and s.failed == "gone"
        await s.close()
    asyncio.run(go())


# --- which method, and falling back ----------------------------------------------------------------------------------
class Source:
    def __init__(self, name, start=None, pix_fmt=None):
        self.name, self.pix_fmt, self.how, self.failed, self.closed = name, pix_fmt, start, "", False
        self.sound_later, self.queue, self.renewals = 0, tvtab.RawQueue(), 0

    async def start(self):
        if self.how == "never":
            await asyncio.sleep(60)
        if self.how:
            raise RuntimeError(self.how)

    async def renew(self):
        self.renewals += 1
        self.queue.restart()
        self.queue.push(0, bytes(SIZE))

    async def close(self):
        self.closed = True

    def take(self, at=None):
        return self.queue.take(at)


class Page:
    def __init__(self):
        self.told = {}

    def on(self, event, do):
        self.told[event] = do


def test_tab_capture_is_first_and_the_screencast_steps_in(monkeypatch):
    monkeypatch.setitem(tvrender.START_LIMIT, "tab", 0.05)

    async def go(how, capture="auto"):
        made, stats = [], {}

        def make(method, page, o):
            made.append(Source(method, how if method == "tab" else None))
            return made[-1]
        methods = tvrender.capture_methods(capture)
        return await tvrender.start_source(methods, Page(), opts(), stats, make), made, methods, stats

    source, made, methods, stats = asyncio.run(go(None))
    assert source.name == stats["capture"] == "tab" and len(made) == 1 and "capture_reason" not in stats
    for how, why in (("never", "no picture within"), ("NotAllowedError", "NotAllowedError")):
        source, made, methods, stats = asyncio.run(go(how))
        assert source.name == stats["capture"] == "screencast" and made[0].closed and methods == ["screencast"]
        assert why in stats["capture_reason"]
    source, made, methods, stats = asyncio.run(go("never", "screencast"))
    assert source.name == "screencast" and len(made) == 1
    with pytest.raises(RuntimeError, match="no pictures from the page"):   # asked for tab alone: say so, no fallback
        asyncio.run(go("NotAllowedError", "tab"))


@pytest.mark.parametrize("capture,ends,want,methods", [
    ("auto", ["source", "stopped"], 0, ["tab", "screencast"]),
    ("tab", ["source"], 1, ["tab"]),
    ("auto", ["memory"], 1, ["tab"]),
    ("auto", ["source", "source"], 1, ["tab", "screencast"]),
])
def test_a_capture_that_dies_hands_over_on_the_same_playlist(tmp_path, capture, ends, want, methods):
    runs, left = [], list(ends)

    class Run:
        def __init__(self, source, *_):
            self.source, self.end, self.why = source, "", "died: gone"

        async def run(self, resume):
            runs.append((self.source.name, resume))
            self.end = left.pop(0)
            return 0

    stats = {}
    code = asyncio.run(tvrender.capture(Page(), opts(capture=capture, workdir=str(tmp_path)), tmp_path / "live", asyncio.Event(), stats,
                                        make=lambda m, p, o: Source(m), feed=Run))
    assert code == want and [name for name, _ in runs] == methods
    assert [resume for _, resume in runs] == [False, True][:len(runs)]
    if "source" in ends:
        assert "died: gone" in stats["capture_reason"]
    assert (tmp_path / tvrender.TAB_DIED).exists() == ("memory" in ends)


def test_a_browser_crash_during_tab_capture_is_not_repeated(tmp_path):
    made = []

    class Run:
        end = why = ""

        def __init__(self, source, page, *_):
            self.page = page

        async def run(self, resume):
            self.page.told["close"]()                                  # Chromium died
            return 0

    def start(capture="auto"):
        o, stats, stop = opts(capture=capture, workdir=str(tmp_path)), {}, asyncio.Event()
        made.clear()
        code = asyncio.run(tvrender.capture(Page(), o, tmp_path / "live", stop, stats,
                                            make=lambda m, p, o: made.append(m) or Source(m), feed=Run))
        return code, list(made), stats.get("capture_reason", ""), stop.is_set()

    assert start("screencast") == (1, ["screencast"], "", True) and not (tmp_path / tvrender.TAB_DIED).exists()
    assert start() == (1, ["tab"], "", True)                           # a failure: serve starts a new renderer
    code, methods, reason, _ = start()
    assert methods == ["screencast"] and "ended the last renderer" in reason
    os.utime(tmp_path / tvrender.TAB_DIED, (0, 0))                       # long ago: try again
    assert start()[1] == ["tab"]


# --- one feed: a stand-in for ffmpeg that only reads --------------------------------------------------------------------
def fake_ffmpeg(tmp_path) -> str:
    f = tmp_path / "ffmpeg"
    f.write_text("#!/bin/sh\nexec cat > /dev/null\n")
    f.chmod(0o755)
    return str(f)


def run_feed(tmp_path, monkeypatch, source, during, memory=lambda: None):
    async def go():
        o = tvstream.TvOptions(encoder="libx264", ffmpeg=fake_ffmpeg(tmp_path), width=W, height=H)
        stop, stats = asyncio.Event(), {}
        feed = tvrender.Feed(source, Page(), o, tmp_path, stop, stats, None, None, memory)
        real = feed.watch
        monkeypatch.setattr(feed, "watch", lambda: real(0.02))
        task = asyncio.create_task(feed.run())
        await during(feed, stop)
        code = await asyncio.wait_for(task, 10)
        return feed, stats, code
    return asyncio.run(go())


def test_feed_paces_pictures_and_counts_them(tmp_path, monkeypatch):
    source = Source("tab", pix_fmt="yuv420p")
    source.queue.push(0, bytes(SIZE))

    async def during(feed, stop):
        for n in range(1, 16):
            await asyncio.sleep(1 / 30)
            source.queue.push(n, bytes(SIZE))
        await asyncio.sleep(0.2 + tvtab.DELAY)
        stop.set()
    feed, stats, code = run_feed(tmp_path, monkeypatch, source, during)
    assert code == 0 and feed.end == "stopped" and source.closed
    assert 12 <= stats["fresh"] <= 16 and stats["frames_in"] == 16 and stats["frames_out"] >= stats["fresh"]


def test_feed_ends_when_the_capture_dies(tmp_path, monkeypatch):
    source = Source("tab", pix_fmt="yuv420p")
    source.queue.push(0, bytes(SIZE))

    async def during(feed, stop):
        await asyncio.sleep(0.1)
        source.failed = "the captured tab is gone"
    feed, stats, code = run_feed(tmp_path, monkeypatch, source, during)
    assert (feed.end, feed.why) == ("source", "died: the captured tab is gone")


def test_memory_renews_the_capture_first_and_then_ends_the_renderer(tmp_path, monkeypatch):
    source = Source("tab", pix_fmt="yuv420p")
    source.queue.push(0, bytes(SIZE))
    used = {"now": 1 << 30}

    async def during(feed, stop):
        await asyncio.sleep(0.1)
        assert not feed.end and not source.renewals
        used["now"] = 2400 << 20
        for _ in range(100):
            await asyncio.sleep(0.02)
            if feed.end:
                return
    feed, stats, code = run_feed(tmp_path, monkeypatch, source, during, lambda: (used["now"], 3 << 30))
    assert source.closed and source.renewals == stats["renewed"] == 1      # still too much right after: a new renderer
    assert feed.end == "memory" and "2400 MiB of 3072 MiB" in feed.why and stats["memory_peak_mb"] == 2400
    assert stats["frames_in"] == 2


def test_memory_limit_and_reading(tmp_path):
    act = tvrender.memory_action
    assert act(None, "tab", 1e9) == "" and act((2200 << 20, 3 << 30), "tab", 1e9) == ""
    assert act((2400 << 20, 3 << 30), "tab", 1e9) == "renew" and act((2400 << 20, 3 << 30), "tab", 5) == "exit"
    assert act((2400 << 20, 3 << 30), "screencast", 1e9) == "exit"
    (tmp_path / "memory.max").write_text("3221225472\n")
    (tmp_path / "memory.current").write_text("1000\n")
    (tmp_path / "memory.stat").write_text("anon 5\ninactive_file 300\nactive_file 100\n")
    assert tvrender.memory_now(tmp_path) == (600, 3 << 30)
    (tmp_path / "memory.max").write_text("max\n")
    assert tvrender.memory_now(tmp_path) is None and tvrender.memory_now(tmp_path / "none") is None


# --- the check counts in the finished video ------------------------------------------------------------------------------
def strip(n: int) -> bytes:
    return b"".join((b"\xeb" if n >> i & 1 else b"\x10") * 16 for i in range(20)) * 2


def test_finished_video_says_how_many_pictures_are_new():
    numbers = [5, 6, 6, 7, 1000, 1000, 1000, 1001, 1002, 1003]
    assert tvrender.strip_numbers(b"".join(map(strip, numbers)) + b"cut") == numbers
    r = tvrender.video_rates(numbers, 30)
    assert (r["fresh_fps"], r["repeat_pct"], r["longest_still_ms"], r["out_of_order"]) == (21, 30, 67, 0)
    assert (r["drawings_unused"], r["drawings_twice"]) == (992, 2)
    assert tvrender.video_rates([1, 3, 2], 30)["out_of_order"] == 1 and tvrender.video_rates([], 30) == {}


def test_a_picture_that_hardly_changes_is_not_a_repeat():
    """The count reads the drawing's number, not the picture: a still scene drawn 30 times a second is 30 new ones."""
    assert tvrender.video_rates(list(range(900)), 30)["repeat_pct"] == 0
    if shutil.which("node"):
        script = """const x = {fillRect() {}}; let numbers = [];
        global.document = {createElement: () => ({style: {}, getContext: () => x}), body: {append() {}}};
        const tv = {frames: 9}; global.window = {__shipopsTV: tv};
        x.fillRect = (at) => { if (!at) numbers.push(0); if (x.fillStyle === '#fff') numbers[numbers.length - 1] |= 1 << at / 16; };
        const ok = (%s)(); for (let i = 0; i < 3; i++) tv.frames++;
        console.log(JSON.stringify([ok, numbers, window.__shipopsDrawn.length]));""" % tvrender.STRIP_JS
        assert json.loads(subprocess.check_output(["node", "-e", script], text=True, timeout=10)) == [True, [9, 10, 11, 12], 4]


def test_check_says_where_drawings_get_lost():
    assert tvrender.spacing([1.0]) is None
    assert tvrender.spacing([0, .03, .06, .1, .2]) == {"median": 40, "p95": 100, "longest": 100}
    trace = {"captured": [.05, 0, .02], "copied": [(.05, 2), (0, 4094), (.02, None)], "fed": [0, .033]}
    r = tvrender.trace_report(trace, [0, .033, .066])
    assert r["captured_ms"]["longest"] == 30 and r["drawn_ms"]["median"] == r["fed_ms"]["median"] == 33
    assert (r["drawings_missed"], r["marks_unread"]) == (3, 1)               # 4095, 0 and 1
    screencast = tvrender.trace_report({"captured": [0, .02]}, [])
    assert screencast["drawn_ms"] is None and "marks_unread" not in screencast


def test_native_check_needs_the_count_from_the_video():
    report = dict(renderer="ANGLE (NVIDIA Tesla P4)", segments=3, segment_bytes=900000, profile="native", draw_fps=30,
                  fed_fps=30, direct=True, canvas_width=1920, canvas_height=1080)
    v = tvrender.verdict(report, 30)
    assert not v["ok"] and any("could not be counted" in p for p in v["problems"])
    assert tvrender.verdict({**report, "fresh_fps": 28.5, "repeat_pct": 5}, 30)["ok"]


def test_kept_segments_survive_ffmpeg_and_stay_bounded(tmp_path, monkeypatch):
    live, kept = tmp_path / "live", tmp_path / "kept"
    live.mkdir()
    monkeypatch.setattr(tvrender, "KEEP_SEGMENTS", 3)
    tvrender.keep_segments(live, kept)                                   # no playlist yet
    for n in range(5):
        name = f"seg_{n:05d}.ts"
        (live / name).write_bytes(b"x")
        (live / tvstream.LIVE_PLAYLIST).write_text(f"#EXTM3U\n#EXTINF:2.0,\n{name}\n")
        tvrender.keep_segments(live, kept)
        os.unlink(live / name)
    assert sorted(p.name for p in kept.iterdir()) == ["seg_00002.ts", "seg_00003.ts", "seg_00004.ts"]
