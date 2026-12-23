// One microphone for the whole war. Every voice with words asks here first:
// the correspondents, the machines, the base computer, unit replies, the
// recap and the field tour. A line that has been heard is always finished.
// Rank decides who speaks next, never who gets cut. Only the viewer can stop
// a voice: sound off, the end of a drill or tour, or leaving the page.
const RANKS = ["alert", "news", "reply", "crew", "machine", "segment", "mutter"];
// Lines that may wait at each rank. The oldest one makes room.
const ROOM = { alert: 3, news: 2, reply: 1, crew: 2, machine: 1, segment: 1, mutter: 0 };
export const PAUSE = 400;      // a breath between two voices
export const STALE = 12000;    // a line that has waited this long has missed its moment
const LIMIT = 20000;           // a voice service that never answers

export function createAirtime({ onWordless } = {}) {
  const order = item => RANKS.indexOf(item.rank);
  const clock = () => performance.now();
  let live = null, queue = [], resume = 0, timer, pumping = false;

  function drop(item) {
    item.state = "dropped";
    item.end?.(item);
  }
  // Take a line off before its voice was heard, or at the viewer's word.
  function retire(item) {
    live = null;
    if (item.heard) item.cut?.();
    else if (item.pending) item.cancel?.();
    drop(item);
  }
  function finish(item) {
    if (live !== item) return;
    live = null;
    if (item.pending) item.cancel?.();   // never let a late answer talk over the next line
    if (item.heard) resume = Math.min(clock(), item.endsAt) + PAUSE;
    item.state = "done";
    item.end?.(item);
  }
  function start(item) {
    live = item;
    item.state = "live";
    item.startedAt = clock();
    item.endsAt = item.startedAt + (item.reading || 0);
    if (!item.caption) onWordless?.();
    item.start(item);
  }
  function pump() {
    if (pumping || (!live && !queue.length)) return;
    pumping = true;
    clearTimeout(timer);
    try {
      if (live && clock() >= live.endsAt) finish(live);
      for (const item of queue.slice()) {
        if (clock() < item.until && (!item.valid || item.valid())) continue;
        queue.splice(queue.indexOf(item), 1);
        drop(item);
      }
      if (!live && queue.length && clock() >= resume) {
        let next = queue[0];
        for (const item of queue) if (order(item) < order(next)) next = item;
        queue.splice(queue.indexOf(next), 1);
        start(next);
      }
    } finally { pumping = false; }
    const at = live ? live.endsAt : queue.length ? resume : Infinity;
    if (at < Infinity) timer = setTimeout(pump, Math.max(20, at - clock() + 5));
  }
  // A caption nobody hears and a voice still being prepared are not yet
  // speech. They give way to a more urgent line.
  function yields(item) {
    if (live.heard) return false;
    return order(item) < order(live) || (!live.pending && order(item) <= Math.max(1, order(live)));
  }
  // start(item) begins the voice and reports back: expect() while it is being
  // prepared, playing(seconds) once it is audible, failed() when only the
  // caption remains and finish() when it ends early.
  function request(item) {
    pump();
    item.state = "waiting";
    item.until = clock() + (item.wait ?? STALE);
    item.heard = item.pending = false;
    const mine = () => live === item;
    item.expect = () => { if (mine() && !item.heard) { item.pending = true; item.endsAt = clock() + LIMIT; } };
    item.playing = seconds => {
      if (!mine() || !(seconds > 0) || !Number.isFinite(seconds)) return;
      item.pending = false;
      item.heard = true;
      item.endsAt = clock() + seconds * 1000;
      item.onPlaying?.(seconds);
      pump();
    };
    item.failed = () => {
      if (!mine() || item.heard) return;
      item.pending = false;
      item.endsAt = Math.max(clock(), item.startedAt + (item.reading || 0));
      pump();
    };
    item.finish = () => { finish(item); pump(); };
    item.withdraw = () => withdraw(item);
    if (item.valid && !item.valid()) { drop(item); return item; }
    if (live && yields(item)) retire(live);
    if (item.wait === 0) {
      if (live || queue.length || clock() < resume) drop(item);
      else start(item);
      pump();
      return item;
    }
    queue.push(item);
    const same = queue.filter(other => other.rank === item.rank);
    if (same.length > ROOM[item.rank]) {
      queue.splice(queue.indexOf(same[0]), 1);
      drop(same[0]);
    }
    pump();
    return item;
  }
  // Its reading is gone. True when the voice is already talking and has to
  // finish; its caption then stays until the last word.
  function withdraw(item) {
    if (item === live) {
      if (item.heard) return true;
      retire(item);
    } else if (queue.includes(item)) {
      queue.splice(queue.indexOf(item), 1);
      drop(item);
    }
    pump();
    return false;
  }
  function clear(test = () => true) {
    const gone = queue.filter(test);
    queue = queue.filter(item => !gone.includes(item));
    for (const item of gone) drop(item);
    if (live && test(live)) { retire(live); resume = 0; }
    pump();
  }
  // The feed has stopped. Nothing new starts from it.
  function hold() {
    if (live && !live.heard) retire(live);
    const gone = queue;
    queue = [];
    for (const item of gone) drop(item);
  }
  return {
    request, clear, hold, tick: pump,
    get free() { return !live && !queue.length && clock() >= resume; },
    get busy() { return !!live || queue.length > 0; },
    get live() { return live; },
    get waiting() { return queue.length; },
  };
}
