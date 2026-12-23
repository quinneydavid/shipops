// What is said on the radio and when it may be asked for. Airtime decides
// whose turn it is. The machines speak from a position at a base, or mutter
// from their own ground (mutter.js). What one says at a base fits the reason
// it came and what is measured there. It is never an event, alert or order.
function remarks(why, p) {
  const about = [...{ load: ["contact"], ci: ["failed"], tokens: [], login: ["intercept", "refused"], grid: ["intercept"] }[why]];
  if (p.rate_limited === true || p.pressure === "empty") about.push("empty");
  else if (p.pressure === "critical") about.push("critical");
  if (p.needs_count > 0) about.push("approval");
  return about;
}
const drills = new Map([
  ["signal", ["signal","critical"]], ["stop", ["stop","empty"]],
  ["reset", ["reset","refill"]], ["radio", ["radio","approval"]],
  ["check", ["rook","vera","intercept"]], ["intercept", ["intercept"]],
]);
const REPLY = 12000;   // the field context belongs to the report before it

export function createRadio({ air, sound, say, active, project, onAir, offAir }) {
  const turns = new Map();
  let story = 0, drillId = 0, lastIntercept = -Infinity, expected = 0, visiting = null, visits = 0;
  // how: rank, wait, valid, group, show(item) and end(item).
  function transmit(text, who, source, how = {}) {
    const rank = how.rank || (who === "MACHINE" ? "machine" : "news");
    if (rank !== "reply" && rank !== "mutter") { story++; expected = 0; }
    return air.request({
      ...how, rank, caption: true, who, text,
      // Silent screens carry captions for as long as they take to read.
      reading: Math.max(2700, text.length * 64),
      valid: () => {
        if (how.valid && !how.valid()) return false;
        const p = source && project(source.name);
        return !source || !!(p && source.valid(p));
      },
      start(item) {
        if (who === "MACHINE" && rank !== "mutter") lastIntercept = performance.now();
        how.show?.(item);
        how.began?.();
        onAir?.(who, item.reading / 1000);
        if (!window.shipopsTvSay) {
          if (sound.speak(text, who, item) === true) item.expect();
          return;
        }
        item.expect();
        Promise.resolve(window.shipopsTvSay(text, who))
          .then(seconds => seconds > 0 ? item.playing(seconds) : item.failed(), item.failed);
      },
      onPlaying: seconds => onAir?.(who, seconds),
      // HOLD drops a voice still being prepared. STOP silences the mixer.
      cancel: () => window.shipopsTvSay ? tell("HOLD") : sound.dropSpeech?.(),
      cut: () => window.shipopsTvSay ? tell("STOP") : sound.cutSpeech(),
      end(item) {
        if (item.startedAt !== undefined) offAir?.();
        how.end?.(item);
      },
    });
  }
  const tell = word => { window.shipopsTvSay("", word)?.catch?.(() => {}); };
  function stop(group) {
    if (group !== "tour") drillId++;
    if (!group) { story++; visiting = null; expected = 0; }
    air.clear(item => !group || item.group === group);
  }
  function hold() {
    story++;
    visiting = null;
    expected = 0;
    air.hold();
  }
  // Take turns through a line's variants: critical, criticalb, criticalc.
  async function variant(key) {
    const turn = turns.get(key) || 0;
    turns.set(key, (turn + 1) % 3);
    return (turn && await sound.readLine(key + " bc"[turn])) || await sound.readLine(key);
  }
  function report(e, line, isReport, source, said) {
    if (!e.project || isReport || window.__shipopsPreview) return;
    const id = story, asked = performance.now();
    const deadline = () => (said?.startedAt ?? asked) + REPLY;
    // Vera's checked field context is only relevant while Rook's report stands.
    const valid = () => id === story && said?.state !== "dropped" && performance.now() < deadline() &&
      active() && !!project(e.project);
    expected = asked + REPLY;
    fetch(`/api/tv/colour?type=${encodeURIComponent(e.type)}&project=${encodeURIComponent(e.project)}`)
      .then(r => r.json()).catch(() => null).then(j => {
        if (id !== story) return;
        expected = 0;
        if (j?.line && valid()) say(j.line, "VERA", source, { rank: "reply", valid });
      });
  }
  // A machine has reached a base. It waits for whoever is talking, and says
  // nothing once it has left, fallen or lost its reason to be there.
  async function arrive({ name, why, there }) {
    const asked = performance.now();
    if (asked - lastIntercept < 60000 || visiting?.there()) return;
    const at = () => active() && !!project(name) && there();
    if (!at()) return;
    const about = remarks(why, project(name)), key = about[visits++ % about.length];
    const visit = visiting = { there: at };
    const pair = await variant(key);
    if (visiting !== visit) return;
    const wait = asked + 12000 - performance.now();
    if (!pair || wait <= 0 || !at()) { visiting = null; return; }
    say(pair[1], pair[0], undefined, { rank: "machine", wait, valid: at,
      end: () => { if (visiting === visit) visiting = null; } });
  }
  function drill(action) {
    if (!window.__shipopsPreview) return;
    stop("drill");
    const keys = drills.get(action), id = drillId;
    async function next(i) {
      const pair = i < keys.length && await variant(keys[i]);
      if (!pair || id !== drillId || !sound.on) return;
      say(pair[1], pair[0], undefined, { rank: "news", group: "drill", valid: () => sound.on,
        end: item => { if (item.state === "done") next(i + 1); } });
    }
    if (sound.on && keys) next(0);
  }
  return {
    // A segment of several lines waits for the end of each one.
    get busy() { return air.busy; },
    // Nobody is talking, waiting or about to answer a report.
    get quiet() { return air.free && !visiting && performance.now() >= expected; },
    transmit, report, arrive, stop, drill, hold,
  };
}
