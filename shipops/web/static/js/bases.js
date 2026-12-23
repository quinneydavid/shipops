// Buildings keep one size. When a home base is full, projects move into a
// forward base beside the east road instead of shrinking everybody.
import { LOT, planLots } from "/static/js/lots.js";

export const BASE_SCALE = .58;
const HOME = ["core", "edge", "yard", "lab"];
const FORWARD = [["north1", 56, -1], ["south1", 56, 1], ["north2", 84, -1], ["south2", 84, 1]];
export const FORWARD_CAPACITY = 16;
const ROW = 5.6;   // from hall to hall: two rows of parked trucks and an aisle behind each one

export function homeFor(p) {
  if (p.stage === "Idea") return "yard";
  if (p.runs_on === "core" || p.runs_on === "edge") return p.runs_on;
  return ["lab-docker", "vm-only"].includes(p.runs_on) ? "lab" : "yard";
}
export function capacity(zone, gate) {
  let n = 1;
  while (n < 40 && planLots(zone, gate, n + 1)[0].scale >= BASE_SCALE - 1e-6) n++;
  return n;
}
// How many projects do not fit at home.
export function overflow(projects, room) {
  const count = Object.fromEntries(HOME.map(key => [key, 0]));
  for (const p of projects) count[homeFor(p)]++;
  return HOME.reduce((sum, key) => sum + Math.max(0, count[key] - room[key]), 0);
}
// Two spare plots, so one new project does not call for a new base.
export const forwardNeeded = extra => extra ? Math.min(FORWARD.length, Math.ceil((extra + 2) / FORWARD_CAPACITY)) : 0;

export function openForward(zones, extra) {
  const wanted = forwardNeeded(extra);
  for (const [i, [key, x, side]] of FORWARD.entries()) {
    if (i >= wanted) { delete zones[key]; continue; }
    // Four plots to a row. Dig only as many rows as this base has to seat.
    const seats = Math.min(FORWARD_CAPACITY, extra + 2 - i * FORWARD_CAPACITY);
    const d = 3.1 + Math.max(2, Math.ceil(seats / 4)) * ROW;
    zones[key] = { x, z: side < 0 ? -5.4 - d / 2 : 1.4 + d / 2, w: 26, d, h: 1, color: 0x6a6b5e, forward: true,
      label: "FORWARD BASE " + (i + 1) };
  }
  return wanted;
}

// Seats are kept between readings. A project only moves when its home changes.
export function createSeats(zones, room) {
  const seats = new Map();
  return function assign(projects) {
    const live = new Map(projects.map(p => [p.name, homeFor(p)])), used = {};
    for (const [name, seat] of seats) if (live.get(name) !== seat.home) seats.delete(name);
    for (const seat of seats.values()) used[seat.zone] = (used[seat.zone] || 0) + 1;
    for (const [name, home] of live) {
      if (seats.has(name)) continue;
      const spare = (used[home] || 0) < room[home] ? home :
        Object.keys(zones).find(key => zones[key].forward && (used[key] || 0) < FORWARD_CAPACITY);
      const zone = spare || home;
      used[zone] = (used[zone] || 0) + 1;
      seats.set(name, { home, zone });
    }
    return seats;
  };
}
