// Download-only guided cameras. The guide never calls the feed, adds an
// event to the broadcast or edits the current project observations.
export function createFieldTour({sound, radio, say, shots, paint, finish}) {
  let step = -1, token = 0, timer;
  function stop() {
    if (step < 0) return;
    step = -1;
    token++;
    clearTimeout(timer);
    radio.stop("tour");
    finish();
  }
  async function go(index, direction = index < step ? -1 : 1) {
    if (!window.__shipopsPreview || !Number.isInteger(index)) return;
    clearTimeout(timer);
    if (index < 0 || index >= shots.length || !sound.on) return stop();
    const id = ++token;
    step = index;
    // The viewer moved on. Only the guide's own line, or a drill, ends here.
    radio.stop("drill");
    radio.stop("tour");
    const [key, location, camera] = shots[index];
    // A moving project can reclaim the relay plot.
    if (camera() === false) return go(index+direction, direction);
    paint(index, shots.length, location);
    const pair = await sound.readLine(key);
    if (id !== token) return;
    if (!pair || !sound.on) return stop();
    say(pair[1],pair[0],undefined,{rank:"news",group:"tour"});
    const deadline = performance.now()+14500;
    function advance() {
      if (token !== id) return;
      if (!sound.on || performance.now() >= deadline) return stop();
      if (radio.busy) timer = setTimeout(advance,100);
      else timer = setTimeout(() => { if (token === id) go(index+1); }, 350);
    }
    timer = setTimeout(advance, Math.max(2200, pair[1].length*45));
  }
  return { go, stop, get index(){ return step; }, get active(){ return step >= 0; } };
}
