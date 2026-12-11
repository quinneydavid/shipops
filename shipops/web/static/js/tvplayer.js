// ShipOps TV in the dashboard: the same HLS stream as the TV channel, in a corner player over the War Room (keep
// watching the map) or full screen. hls.js (vendored, pinned) where Media Source Extensions exist; Safari/iOS play
// HLS natively. Closing the player stops all requests, so the stream server's idle timer can stop the renderer.
import { icon } from "/static/js/icons.js";

let box = null, video = null, hls = null, state = null;

function setState(text, kind = "") {
  state.textContent = text; state.className = `tvp-state ${kind}`;
}

async function attach(url) {
  const { default: Hls } = await import("/static/vendor/hls.light.min.mjs");
  if (!video) return;                                   // closed while loading
  if (!Hls.isSupported()) {                             // no MSE (older iPhones): native HLS
    if (video.canPlayType("application/vnd.apple.mpegurl")) video.src = url; else setState("Not supported in this browser", "bad");
    return;
  }
  hls = new Hls({ liveSyncDurationCount: 3, maxBufferLength: 20, backBufferLength: 10, enableWorker: true });
  let retries = 0;
  hls.on(Hls.Events.ERROR, (_e, d) => {
    if (!d.fatal) return;
    if (d.type === Hls.ErrorTypes.NETWORK_ERROR && retries++ < 10) { setState("Reconnecting", "warn"); setTimeout(() => hls?.startLoad(), 2000); }
    else if (d.type === Hls.ErrorTypes.MEDIA_ERROR) hls.recoverMediaError();
    else { setState("Stream unavailable", "bad"); close(); }
  });
  hls.on(Hls.Events.FRAG_LOADED, () => { retries = 0; });
  hls.loadSource(url); hls.attachMedia(video);
}

export function close() {
  if (hls) { hls.destroy(); hls = null; }
  if (video) { video.pause(); video.removeAttribute("src"); video.load(); }
  if (document.pictureInPictureElement === video) document.exitPictureInPicture().catch(() => {});
  box?.remove(); box = video = state = null;
  document.getElementById("tvbtn")?.setAttribute("aria-pressed", "false");
}

export function isOpen() { return !!box; }

export async function open(url) {
  if (box) return;
  box = document.createElement("section"); box.className = "tvp"; box.setAttribute("aria-label", "ShipOps TV");
  const pip = document.pictureInPictureEnabled ? `<button class="iconbtn" data-act="pip" aria-label="Picture in picture" title="Picture in picture">${icon("pip")}</button>` : "";
  box.innerHTML = `<header><span class="tvp-title">${icon("tv")} ShipOps TV</span><span class="tvp-state">Tuning in</span>
      <span class="tvp-acts">${pip}<button class="iconbtn" data-act="full" aria-label="Full screen" title="Full screen">${icon("expand")}</button>
      <button class="iconbtn" data-act="close" aria-label="Close ShipOps TV" title="Close">${icon("x")}</button></span></header>
    <video muted autoplay playsinline disablepictureinpicture></video>`;
  document.body.appendChild(box);
  video = box.querySelector("video"); state = box.querySelector(".tvp-state");
  if (pip) video.removeAttribute("disablepictureinpicture");
  video.addEventListener("playing", () => setState("Live", "ok"));
  video.addEventListener("waiting", () => setState("Buffering"));
  box.addEventListener("click", (e) => {
    const act = e.target.closest("[data-act]")?.dataset.act;
    if (act === "close") close();
    else if (act === "pip") (document.pictureInPictureElement ? document.exitPictureInPicture() : video.requestPictureInPicture()).catch(() => {});
    else if (act === "full") {
      if (document.fullscreenElement) document.exitFullscreen();
      else if (box.requestFullscreen) box.requestFullscreen().catch(() => {});
      else if (video.webkitEnterFullscreen) video.webkitEnterFullscreen();    // iPhone: video-only full screen
    }
  });
  box.addEventListener("dblclick", () => box.querySelector('[data-act="full"]').click());
  document.getElementById("tvbtn")?.setAttribute("aria-pressed", "true");
  await attach(url);
  video.play().catch(() => {});
}
