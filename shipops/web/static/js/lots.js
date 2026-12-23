// Each lot includes a 14 m server hall at map scale, crane sweep, silo,
// maintenance apron and rally spaces. Keep the full gate axis clear for traffic.
export const LOT = { width: 8, depth: 7.8, rear: 3.1, inset: 1.5, lane: 1.55 };

export function planLots(zone, gate, count, limit = 1.26) {
  const left = zone.x - zone.w / 2 + LOT.inset, right = zone.x + zone.w / 2 - LOT.inset;
  const depth = zone.d - 2 * LOT.inset;
  const sides = [[left, gate - LOT.lane], [gate + LOT.lane, right]];
  // A wider strip can hold more columns. Start with one row and stop when
  // adding rows would force smaller buildings than the best plan so far.
  let scale = 0, rows = 0;
  const widths = sides.map(([a,b]) => b-a);
  for (let r = 1; r <= count && depth / (r * LOT.depth) > scale; r++) {
    const cols = Math.ceil(count / r);
    for (let l = 0; l <= cols; l++) {
      const candidate = Math.min(limit, depth / (r * LOT.depth),
        l ? widths[0] / (l * LOT.width) : Infinity,
        l < cols ? widths[1] / ((cols-l) * LOT.width) : Infinity);
      if (candidate > scale) { scale = candidate; rows = r; }
    }
  }
  const lots = [];
  for (let row = 0; row < rows; row++) {
    for (const [start,end] of sides) {
      const cols = Math.floor((end-start) / (LOT.width * scale) + 1e-8);
      for (let col = 0; col < cols; col++) {
        const x = start + (col + .5) * (end-start) / cols;
        const z = zone.z - depth / 2 + (row + .5) * depth / rows + (LOT.rear - LOT.depth / 2) * scale;
        lots.push({ x, z, scale });
      }
    }
  }
  return lots;
}

// Preserve lot indices for surviving projects, including when the API reorders
// its response. Vacancies are reused before adding another row.
export function allocateLots(zone, gate, members, previous, minimum = 1, limit = 1.26) {
  const active = new Set(members);
  const holders = previous ? previous.holders.map(name => active.has(name) ? name : null) : [];
  const seated = new Set(holders);
  for (const name of members) if (!seated.has(name)) {
    const vacant = holders.indexOf(null);
    if (vacant < 0) holders.push(name);
    else holders[vacant] = name;
  }
  const lots = previous && previous.lots.length >= holders.length && members.length ? previous.lots :
    planLots(zone, gate, Math.max(minimum, holders.length), limit);
  return { lots, holders };
}
