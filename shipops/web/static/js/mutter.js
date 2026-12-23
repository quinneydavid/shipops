// The enemy talking to itself. On a quiet board the humans' radio now and then
// picks up a stray transmission from the machines' own ground. It is overheard
// character, never news: no line states a fact about the lab. The texts live
// in audio/voices.json, which is also the server's list of allowed lines.
const lines = mood => ["a", "b", "c", "d"].map(take => "mutter" + mood + take);
const pair = (keys, i) => keys.map((key, k) => k === i ? [key, key + "then"] : [key]);
// Seven moods of four. In each, the last one comes in two parts (not coffee).
export const SCRIPT = Object.fromEntries(["idle", "token", "scrap", "plan", "coffee", "night", "drone"]
  .map(mood => [mood, pair(lines(mood), mood === "coffee" ? -1 : 3)]));
export const RHYTHM = { first: 60000, least: 120000, most: 300000, night: 1.5, settle: 5000, story: 20000, pause: 1000 };

// Deal every line once before any returns. Each round holds one line of every
// mood, and a round never opens with the mood that closed the last one.
export function createDeck(random = Math.random) {
  let rounds = [], last = null;
  const shuffle = list => {
    for (let i = list.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1));
      [list[i], list[j]] = [list[j], list[i]];
    }
    return list;
  };
  return function deal() {
    if (!rounds.length) {
      const hands = Object.entries(SCRIPT).map(([mood, takes]) => [mood, shuffle(takes.slice())]);
      for (let i = 0; i < hands[0][1].length; i++) {
        const round = shuffle(hands.map(([mood, takes]) => ({ mood, keys: takes[i] })));
        if (round[0].mood === last) round.push(round.shift());
        last = round.at(-1).mood;
        rounds.push(...round);
      }
    }
    return rounds.shift();
  };
}

// audible: somebody can hear it. calm: a live feed and nothing going on that
// needs the screen. quiet: nobody is talking or waiting to.
export function createMutter({ readLine, say, audible, calm, quiet, night, squelch, random = Math.random }) {
  const deal = createDeck(random);
  let opened, due = 0, settled = 0, talk = null, lookUntil = 0, looking = false;
  const gap = () => (RHYTHM.least + random() * (RHYTHM.most - RHYTHM.least)) * (night() > .5 ? RHYTHM.night : 1);
  function close(mine) {
    if (talk !== mine) return;
    talk = null;
    due = performance.now() + gap();
    lookUntil = performance.now() + 2500;
  }
  async function speak(mine) {
    const part = mine.part++;
    mine.next = Infinity;
    const line = await readLine(mine.keys[part]);
    if (talk !== mine) return;
    // Anyone else who wants the air by now has it.
    if (!line || !audible() || !calm() || !quiet()) return close(mine);
    say(line[1], line[0], undefined, { rank: "mutter", wait: 0, overheard: true, began: squelch, end(item) {
      if (item.state === "done" && mine.part < mine.keys.length) mine.next = performance.now() + RHYTHM.pause;
      else close(mine);
    } });
  }
  return {
    // Once a second, on live frames only.
    tick(now = performance.now()) {
      opened ??= now;
      if (!audible()) { if (!talk) due = 0; return; }
      const still = calm() && quiet();
      if (talk) {
        if (now < talk.next) return;
        if (still) speak(talk); else close(talk);
        return;
      }
      if (!still) { settled = Math.max(settled, now + RHYTHM.settle); return; }
      if (now - opened < RHYTHM.first) return;
      due ||= now + gap();
      if (now < due || now < settled) return;
      looking = random() < .5;
      talk = { keys: deal().keys, part: 0, next: Infinity };
      speak(talk);
    },
    // A story is on its way. Leave it the air.
    interrupt(now = performance.now()) {
      settled = now + RHYTHM.story;
      if (talk && talk.next < Infinity) close(talk);
    },
    // Whether a free camera should look at the machines' ground.
    get look() { return looking && calm() && (!!talk || performance.now() < lookUntil); },
  };
}
