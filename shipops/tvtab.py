"""ShipOps TV pictures by tab capture: Chromium copies the War Room tab as raw YUV, without JPEG or base64.

A helper tab on http://127.0.0.1:<port>/<random> (a secure context, whatever the kiosk's address is) calls
getDisplayMedia; a Chromium flag picks the War Room tab by its title. A worker copies each picture and posts it to
this process. The CDP screencast makes a JPEG of each picture and waits for a round trip, so a detailed 1080p scene
gets about half the pictures; here the cost does not depend on what is in the picture.

Each picture is posted as a Blob: Playwright's network inspector copies any other body as base64 (seconds per
second of video). Blobs wait for the garbage collector, 3 MB each, so the worker collects them itself (--expose-gc).

The scene draws 30 pictures a second, but the ticker under it moves on every screen refresh, so the capture gives each
drawing about twice. Which of the two comes when is chance: taking every second picture shows some drawings twice and
others never. So the page writes the number of each drawing into a small mark in the bottom left corner (MARK_JS). The
worker copies the first picture of each drawing, skips the others and paints the mark over. RawQueue then shows each
drawing once, a fixed time after it was taken, which also keeps the picture in step with the sound.

Once started, a capture is never stopped: Chromium 145 crashes (SIGSEGV in the browser process) when a tab capture
ends, by track.stop() or by closing either tab. renew() replaces only the worker, close() parks the capture.

Only this machine can reach the helper's port, only the random path answers, and a post must be exactly one picture.
"""
from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections import deque

TITLE = "SHIPOPS-TV-ON-AIR"                          # the War Room tab's title while it is on air
PIX_FMT = {"I420": "yuv420p", "NV12": "nv12"}      # VideoFrame.format -> ffmpeg; both are 1.5 bytes per pixel
QUEUE = 12                                           # pictures waiting for the encoder, at most; older ones are dropped
DELAY = 0.2                                          # s from taking a picture to showing it: evens out late ones
AHEAD = BEHIND = 0.045                                # s a picture may be shown earlier or later than that
IN_FLIGHT = 4                                        # posts side by side in the helper
NOTE_LIMIT = 4096                                    # bytes of a message from the helper

HELPER = """<!doctype html><title>ShipOps TV capture</title><script>
const WORK = `let busy = 0, next = 0, last = null, lastAt = 0, skipped = [], strip = new Uint8Array(0); const pool = [];
const note = (n) => postMessage(n);
async function drawing(v) {                                // the number in the mark; null: there is none
  const r = v.visibleRect, part = {rect: {x: r.x, y: r.y + r.height - 4, width: 128, height: 4}};
  const size = v.allocationSize(part);
  if (strip.length < size) strip = new Uint8Array(size);
  const [luma] = await v.copyTo(strip, part);
  let m = 0;
  for (let i = 0; i < 16; i++) if (strip[luma.offset + 2 * luma.stride + i * 8 + 4] > 126) m |= 1 << i;
  const n = m & 4095;
  return ((n ^ n >> 4 ^ n >> 8) & 15 ^ 10) === m >> 12 ? n : null;
}
function cover(b, planes, height) {                        // the mark, with the row above it
  const bytes = new Uint8Array(b);
  planes.forEach((p, i) => {
    const h = i ? height / 2 : height, rows = i ? 2 : 4, width = i && planes.length > 2 ? 64 : 128;
    const from = p.offset + (h - rows - 1) * p.stride;
    for (let y = h - rows; y < h; y++) bytes.copyWithin(p.offset + y * p.stride, from, from + width);
  });
}
async function send(v, url, about) {
  const id = next++;
  try {
    const height = v.visibleRect.height, size = v.allocationSize();
    const q = '?fmt=' + v.format + '&w=' + v.visibleRect.width + '&h=' + height + about;
    let b = pool.pop(); if (!b || b.byteLength !== size) b = new ArrayBuffer(size);
    const planes = await v.copyTo(b);
    v.close();
    cover(b, planes, height);
    await fetch(url + id + q, {method: 'POST', body: new Blob([b])});
    pool.push(b);
    if (id % 8 === 7 && self.gc) gc();
  } finally { v.close(); busy--; }
}
onmessage = async (e) => {
  if (!self.gc) note({warning: 'no gc(): memory will grow'});
  const reader = e.data.readable.getReader();
  try {
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      const at = value.timestamp, n = await drawing(value).catch(() => null);
      // The same drawing again. Now and then one goes through all the same, should the scene stand still.
      if ((n !== null && n === last && at - lastAt < 100000) || busy >= e.data.limit) {
        value.close();
        if (skipped.length < 60) skipped.push(at);
        continue;
      }
      last = n; lastAt = at; busy++;
      send(value, e.data.url, '&t=' + at + '&d=' + (n ?? '') + '&k=' + skipped.splice(0).join()).catch((x) => note({warning: String(x)}));
    }
    note({ended: 'the captured tab is gone'});
  } catch (x) { note({ended: String(x)}); }
};`;
const base = location.origin + location.pathname;
const tell = (n) => fetch(base + '/note', {method: 'POST', body: JSON.stringify(n)});
let track, worker;
function work(round, limit) {                              // a new worker lets go of all the old one's pictures
  worker?.terminate();
  const pictures = new MediaStreamTrackProcessor({track, maxBufferSize: 3});
  worker = new Worker(URL.createObjectURL(new Blob([WORK])));
  worker.onmessage = (e) => tell(e.data);
  worker.onerror = (e) => tell({ended: 'worker: ' + e.message});
  worker.postMessage({readable: pictures.readable, limit, url: base + '/p/' + round + '/'}, [pictures.readable]);
}
function begin(w, h, limit) {                              // returns at once: a picker that never answers must not hang us
  navigator.mediaDevices.getDisplayMedia({audio: false,
    video: {displaySurface: 'browser', width: w, height: h, frameRate: {ideal: 60, max: 60}}})   // the page sets the pace
    .then((stream) => { track = stream.getVideoTracks()[0]; track.contentHint = 'motion'; work(0, limit); })
    .catch((x) => tell({ended: String(x)}));
}
async function park() { worker?.terminate(); await track?.applyConstraints({frameRate: {max: 1}}); }
</script>"""


# Black and white squares, 8 x 4 pixels: 12 bits of the drawing's number and 4 to check them. Written by the statement
# that counts the drawing, so it is always in the same picture. The worker reads and hides it.
MARK_JS = """() => { const tv = window.__shipopsTV; if (window.__shipopsUnmark) return true;
  if (!tv || !Number.isSafeInteger(tv.frames)) return false;
  const was = Object.getOwnPropertyDescriptor(tv, 'frames'), c = document.createElement('canvas'), x = c.getContext('2d');
  c.width = 128; c.height = 4;
  c.style.cssText = 'position:fixed;left:0;bottom:0;width:128px;height:4px;z-index:2147483647;pointer-events:none';
  const show = () => { const n = tv.frames & 4095, m = n | ((n ^ n >> 4 ^ n >> 8) & 15 ^ 10) << 12;
    for (let i = 0; i < 16; i++) { x.fillStyle = m >> i & 1 ? '#fff' : '#000'; x.fillRect(i * 8, 0, 8, 4); } };
  Object.defineProperty(tv, 'frames', {configurable: true, enumerable: true, get: was.get || (() => was.value),
    set: (v) => { if (was.set) was.set(v); else was.value = v; show(); }});
  window.__shipopsUnmark = () => { Object.defineProperty(tv, 'frames', was); c.remove(); delete window.__shipopsUnmark; };
  document.body.append(c); show(); return true; }"""


def chromium_flags(width: int, height: int) -> list[str]:
    """Pure: what tab capture needs from Chromium. Headless has an 800x600 screen unless told otherwise."""
    return [f"--auto-select-tab-capture-source-by-title={TITLE}", f"--window-size={width},{height}",
            f"--screen-info={{{width}x{height}}}", "--js-flags=--expose-gc"]


class RawQueue:
    """Pictures in the order they were taken. Each is shown once, DELAY after it was taken; the last one stays until
    the next is due. A picture may come a little early or late (AHEAD, BEHIND), so uneven spacing costs no repeat, and
    beyond that one repeat or one dropped picture brings the time back: the sound stays in step.
    Posts run side by side, so one can overtake another; it is held until its turn or until it is clear that the
    missing one is lost."""

    def __init__(self, size: int = QUEUE, clock=time.monotonic):
        self.pending: deque[tuple[float, bytes]] = deque()       # (when it was taken, the picture)
        self.size, self.clock = size, clock
        self.held: dict[int, tuple[float, bytes]] = {}
        self.next = 0
        self.last: bytes | None = None
        self.got = self.fresh = self.dropped = 0
        self.offset: float | None = None                          # our clock minus the capture's
        self.flowing = False                                      # the last take gave a new picture
        self.trace: dict | None = None                            # the check's times

    def when(self, stamp: float | None) -> float:
        """The capture's time on our clock. The quickest post so far shows the difference between the two; it may
        grow slowly, in case one clock runs slower."""
        now = self.clock()
        if stamp is None:
            return now
        seen = now - stamp
        if self.offset is None or abs(seen - self.offset) > 1:
            self.offset = seen
        self.offset = min(seen, self.offset + 1e-5)
        return stamp + self.offset

    def push(self, number: int, picture: bytes, stamp: float | None = None) -> bool:
        """False: not a number that can come now (a repeat, or far ahead). stamp: s, on the capture's own clock."""
        if not self.next <= number <= self.next + 1000 or number in self.held:
            return False
        self.held[number] = (self.when(stamp), picture)
        if len(self.held) > IN_FLIGHT:                   # everything after the lost one has arrived
            self.next = min(self.held)
        while self.next in self.held:
            if len(self.pending) == self.size:
                self.pending.popleft()
                self.dropped += 1
            self.pending.append(self.held.pop(self.next))
            self.next += 1
            self.got += 1
        return True

    def take(self, at: float | None = None) -> bytes | None:
        """The picture to show at this time: the next new one if it is due, else the last one again."""
        shown = (self.clock() if at is None else at) - DELAY          # what was taken now is due
        while len(self.pending) > 1 and self.pending[0][0] < shown - BEHIND:
            self.pending.popleft()
            self.dropped += 1
        # After a repeat, wait until the time is nearly right again: not on the edge of the next repeat.
        early = AHEAD if self.flowing else AHEAD / 2
        self.flowing = bool(self.pending) and (self.last is None or self.pending[0][0] <= shown + early)
        if self.flowing:
            self.last = self.pending.popleft()[1]
            self.fresh += 1
        return self.last

    def restart(self) -> None:
        """The next picture is number 0 again; what waits still counts."""
        self.held.clear()
        self.next = 0

    def settle(self) -> None:
        """The stream starts now. Nothing to do: take() drops what is too old."""


def drawing_facts(query: str) -> tuple[float | None, int | None, list[float]]:
    """Pure: (when the picture was taken, its drawing's number, when the skipped ones since the last were taken), in
    seconds on the capture's clock."""
    q = dict(p.partition("=")[::2] for p in query.split("&"))

    def number(text: str) -> int | None:
        return int(text) if text.isascii() and text.isdigit() and len(text) < 18 else None
    stamp, drawing = number(q.get("t", "")), number(q.get("d", ""))
    skipped = [n / 1e6 for n in map(number, q.get("k", "").split(",")) if n is not None]
    return None if stamp is None else stamp / 1e6, drawing, skipped


def picture_problem(query: str, size: int, width: int, height: int) -> str:
    """Pure: why this post is not a picture of the channel's size ('' = it is)."""
    q = dict(p.partition("=")[::2] for p in query.split("&"))
    if q.get("fmt") not in PIX_FMT:
        return f"pixel format {q.get('fmt', '?')[:12]}"
    if (q.get("w"), q.get("h")) != (str(width), str(height)):
        return f"size {q.get('w', '?')[:6]}x{q.get('h', '?')[:6]}, not {width}x{height}"
    if size != width * height * 3 // 2:
        return f"{size} bytes"
    return ""


class TabSource:
    """The War Room tab's pictures. start(), then take() at the stream's pace; `failed` says why it died."""
    name = "tab"
    sound_later = 0.2                                # s from the page's sound to its picture reaching ffmpeg (measured)

    def __init__(self, browser, page, width: int, height: int, log=lambda msg: None):
        self.browser, self.page, self.width, self.height, self.log = browser, page, width, height, log
        self.queue = RawQueue()
        self.pix_fmt: str | None = None
        self.failed = ""
        self.key = secrets.token_urlsafe(24)
        self.first = asyncio.Event()
        self.server = self.helper = None
        self.refused = self.round = 0
        self.marking: asyncio.Task | None = None
        self.clients: set[asyncio.StreamWriter] = set()

    def take(self, at: float | None = None) -> bytes | None:
        return self.queue.take(at)

    # the helper's server
    async def _serve(self) -> str:
        self.server = await asyncio.start_server(self._client, "127.0.0.1", 0, limit=1 << 20)
        self.host = f"127.0.0.1:{self.server.sockets[0].getsockname()[1]}"
        return f"http://{self.host}/{self.key}"

    def _answer(self, verb: str, path: str, body: bytes) -> tuple[int, bytes]:
        base, _, query = path.partition("?")
        if verb == "GET" and base == f"/{self.key}":
            return 200, HELPER.encode()
        if verb == "POST" and base == f"/{self.key}/note":
            try:
                note = json.loads(body)
            except ValueError:
                return 400, b""
            if isinstance(note, dict):
                self.log("tab capture: " + "; ".join(f"{k}: {str(v)[:200]}" for k, v in list(note.items())[:3]))
                if note.get("ended"):
                    self.fail(str(note["ended"])[:200])
            return 204, b""
        number = base.removeprefix(f"/{self.key}/p/{self.round}/")
        if verb == "POST" and number != base and number.isascii() and number.isdigit() and len(number) < 12:
            problem = picture_problem(query, len(body), self.width, self.height)
            fmt = "" if problem else PIX_FMT[query.split("fmt=", 1)[1].split("&", 1)[0]]
            if not problem and self.pix_fmt not in (None, fmt):
                problem = f"pixel format changed to {fmt}"
            if problem:
                self.refused += 1
                if self.refused == 1:
                    self.log(f"tab capture: picture refused ({problem})")
                return 422, b""
            self.pix_fmt = fmt
            stamp, drawing, skipped = drawing_facts(query)
            if not self.queue.push(int(number), body, stamp):
                return 409, b""
            trace = self.queue.trace
            if trace is not None and stamp is not None:
                trace.setdefault("captured", []).extend([*skipped, stamp])
                trace.setdefault("copied", []).append((stamp, drawing))
            self.first.set()
            return 204, b""
        return 404, b""

    def _limit(self, verb: str, path: str) -> int:
        """The most bytes this request may carry; decided before any of them is read."""
        if verb == "POST" and path.startswith(f"/{self.key}/p/"):
            return self.width * self.height * 3 // 2
        return NOTE_LIMIT if verb == "POST" and path == f"/{self.key}/note" else 0

    async def _client(self, reader, writer) -> None:
        self.clients.add(writer)
        try:
            while True:
                head = (await reader.readuntil(b"\r\n\r\n")).decode("latin1").split("\r\n")
                verb, path, _ = head[0].split(" ", 2)
                fields = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in head[1:])}
                size = int(fields.get("content-length") or 0)
                if fields.get("host") != self.host or "transfer-encoding" in fields or not 0 <= size <= self._limit(verb, path):
                    writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    await writer.drain()
                    return
                status, body = self._answer(verb, path, await reader.readexactly(size) if size else b"")
                kind = "Content-Type: text/html; charset=utf-8\r\n" if status == 200 else ""
                length = "" if status == 204 else f"Content-Length: {len(body)}\r\n"
                writer.write(f"HTTP/1.1 {status} {'OK' if status < 300 else 'No'}\r\n{kind}{length}\r\n".encode() + body)
                await writer.drain()
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError, ValueError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()

    # life
    def fail(self, why: str) -> None:
        self.failed = self.failed or why

    async def start(self) -> None:
        """Until the first picture is here; raises when it cannot be had. The caller sets the time limit."""
        url = await self._serve()
        await self.page.evaluate("(t) => { document.title = t; }", TITLE)
        if not await self.page.evaluate(MARK_JS):
            self.log("tab capture: this page does not count its drawings, so some may show twice")
        self.page.on("load", self._mark_again)
        context = await self.browser.new_context(viewport={"width": 320, "height": 200})
        helper = self.helper = await context.new_page()
        helper.on("crash", lambda *_: self.fail("the helper tab crashed"))
        await helper.goto(url)
        await helper.evaluate("([w, h, n]) => begin(w, h, n)", [self.width, self.height, IN_FLIGHT])
        await self._first()

    def _mark_again(self, *_) -> None:
        """The War Room reloads itself when it outgrows its map; the capture goes on."""
        async def mark() -> None:
            for _ in range(90):
                try:
                    if await self.page.evaluate(MARK_JS):
                        return
                except Exception:  # noqa: BLE001 - still loading, or gone
                    pass
                await asyncio.sleep(1)
        if self.marking is not None:
            self.marking.cancel()
        self.marking = asyncio.get_running_loop().create_task(mark())

    async def _first(self) -> None:
        while not self.first.is_set():
            if self.failed:
                raise RuntimeError(self.failed)
            await asyncio.sleep(0.05)

    async def renew(self) -> None:
        """A new worker on the running capture: Chromium frees the pictures the old one still held."""
        self.first.clear()
        self.round += 1
        self.queue.restart()
        await self.helper.evaluate("([r, n]) => work(r, n)", [self.round, IN_FLIGHT])
        await self._first()

    async def close(self) -> None:
        """No more pictures. The capture itself idles until the browser ends (see above)."""
        if self.marking is not None:
            self.marking.cancel()
        if self.page is not None:
            try:                                               # the next method cannot hide the mark
                self.page.remove_listener("load", self._mark_again)
                await asyncio.wait_for(self.page.evaluate("() => window.__shipopsUnmark?.()"), 5)
            except Exception:  # noqa: BLE001 - never marked, or gone
                pass
        if self.helper is not None:
            try:
                await asyncio.wait_for(self.helper.evaluate("() => park()"), 5)
            except Exception:  # noqa: BLE001 - the browser may be gone already
                pass
        if self.server is not None:
            self.server.close()
        for writer in list(self.clients):
            writer.close()
