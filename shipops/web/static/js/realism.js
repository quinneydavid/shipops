// Realistic surfaces and outdoor light, without touching a model, a draw call or a triangle.
// Surfaces: one small texture array (concrete, paint, bare metal, cloth, rubber, stone, earth, grime) is laid over
// every named finish by box projection, in world units. Moving things carry it along; concrete stays put.
// Light: reflections and ambient light come from a sky written as a formula, with the sun, clouds, horizon and
// ground of this moment, instead of the picture of an indoor studio. It is continuous, so nothing is rebuilt.
// Both live in three's one physical shader and are steered by shared numbers. No extra shader programs, and
// turning them off or on never recompiles anything.
import * as THREE from "/static/vendor/three.module.min.js";

const LAYERS = ["concrete", "paint", "metal", "cloth", "rubber", "stone", "earth", "grime"];
// layer, tiles per map unit, bump, tone, roughness, large stains, dirt near the ground, 1 = fixed to the map
const FINISH = {
  concrete: [0, .50, 1.0, .85, .35, .75, .70, 1],
  pavement: [5, .50, .50, .42, .40, .60, 0, 1],
  asphalt: [5, .80, 1.0, .60, .30, .60, 0, 1],
  earth: [6, .42, .95, .62, .10, .30, 0, 1],
  rock: [5, .80, 1.1, .55, .20, .50, .30, 0],
  paint: [1, .95, .55, .75, .60, .80, .90, 0],
  metal: [2, .80, .50, .65, .50, .55, .60, 0],
  cloth: [3, 2.60, .80, .40, .10, .42, .35, 0],
  rubber: [4, 1.70, .60, .40, .25, .40, .75, 0],
  water: [-2, 1, 0, 0, 0, 0, 0, 0],                 // keeps the studio reflections: under the open sky it lost its depth and sparkle
};
// Every material name in the models has a line here. The check fails on a name that has none.
const NAMES = {
  concrete: `Reinforced concrete|Precast base|Precast|Concrete|Aggregate|Breach|Rubble|Retaining wall`,
  pavement: `Paving|Polished aggregate|Slab|Deck|Yard|Base slab`,
  asphalt: `Rolled aggregate`,
  earth: `Battlefield|Terrain`,
  rock: `Armour stone|Boulder`,
  paint: `Panel paint|Equipment|Baked field paint|Works paint|Armour plating|Field drab|Field olive|Raw metal|Barracks|
    Safety ochre|Upper armour|Painted truss|Site steel|Dock steel|Recovery points|Housing steel|Scorched frames|
    Signal corps|Enamel|Armour detail|Blue|Cloud|Limewash|Ceramic|Service yard|Red oxide|Fern|Deep olive|Frontline|
    Hull|Khaki|Girder flange|Rover detail|RoverPaint|Station|Field green|Signal yellow|Lifting yellow|
    LiftPowdercoat|Beige case|Sand|Tow points|Recovered fork carriage|Reclaimed ABS|Interlock paint|Sage|Stolen ochre|
    Road hardware|Site kit|Floodlight|Conveyor steel|Recon paint`,
  metal: `Parkerized steel|Chassis|Machined alloy|Bright zinc|Brushed alloy|Blackened iron|Nickel|Galvanised|
    Machined steel|Extrusion|Zinc|Forged steel|Gunmetal|Black oxide|Graphite|Oxide-black steel|Zinc fasteners|
    Bare copper|Busbar|Galvanized|Aluminium|Iron|Unpainted die casting|LiftGuide|Pressure vessel|Copper|
    Stamped aluminium|Winch steel|Galvanized steel|Busbar copper|Torch copper|Copper return|Lever steel|Scored metal`,
  cloth: `Service kit|Field pack|Waxed canvas|Webbing|Tie down webbing|Field kit|Binding`,
  water: `Water`,
  rubber: `Rubber|Wear ribs|All terrain rubber|Elastomer|EPDM|LiftGrip`,
  // Colours and lamps that mean something, glass, writing, plants and parts too small to show a finish.
  none: `Team|ContainerPaint|Platform|RoverTeam|Coalition|Coalition stripes|Coalition IFF|IFF|Bound IFF|Guidon|Selection paint|Survival orange|
    Hall light|Flood lamp|Checkpoint light|Bay lamp|Bulb|PadLight|Cell status|Vault signal|Rangefinder|Cortex light|Works lamp|
    Press signal|Work light|Beacon|Headlamp|Guard light|Weld|Interlock lamp|Supply status|Relay optics|
    Packaging signal|Taillamp|Machine lamp|Heap light|Strobe|Stop lamp|Reverse lamp|Hazard lamp|Fault lens|Attention|
    On air|Alarm|Obstacle|Foundry light|Starboard|Bay signal|Search lamp|Standard lens|Contest lamp|LiftSignal|Signal|
    Use|Street lens|RoverHead|Drone lamp|Remnant light pipe|Stripper light|Queue signal|Ember|Hot seam|RoverTail|
    Wall light|Extractor activity|River feed|Stencil|Markings|Traffic paint|Lane paint|Paint macos|Paint windows|
    Paint linux|Window|Laminated armour glass|Ballistic glass|Glazing|Laminated glass|Fir needles and bark|Sedge|
    Flight feathers|Soot|Scorch|Doorway|Conduit|Cable jacket|Cable|Fan blades|Board|12V insulation|
    Conveyor lamp|Conveyor shaft|Recon lamp|Port lamp|Starboard lamp|Tail lamp|Braided coolant hose|PCB|Solder mask|Gasket|Fan bearing|Cable tie`,
};
const treatment = new Map();
for (const [kind, names] of Object.entries(NAMES)) for (const name of names.split("|")) treatment.set(name.trim(), kind);
// "none" is a decision, undefined is a name nobody looked at. Both stay plain.
export const finishOf = name => treatment.get(name);

// --- the texture array: red and green = slope, blue = roughness, alpha = tone. 128 leaves a surface as it was ---
function lattice(n, seed) {
  const v = new Float32Array(n * n);
  let s = seed >>> 0;
  for (let i = 0; i < v.length; i++) v[i] = (s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296;
  return v;
}
// Noise that repeats exactly over the tile, with nx by ny cells.
function noise(size, nx, ny, seed) {
  const n = Math.max(nx, ny), v = lattice(n, seed), out = new Float32Array(size * size);
  for (let j = 0; j < size; j++) {
    const y = j / size * ny, y0 = Math.floor(y), fy = y - y0, wy = fy * fy * (3 - 2 * fy), a = y0 * n, b = (y0 + 1) % ny * n;
    for (let i = 0; i < size; i++) {
      const x = i / size * nx, x0 = Math.floor(x), fx = x - x0, wx = fx * fx * (3 - 2 * fx), x1 = (x0 + 1) % nx;
      const p = v[a + x0] + (v[a + x1] - v[a + x0]) * wx, q = v[b + x0] + (v[b + x1] - v[b + x0]) * wx;
      out[j * size + i] = p + (q - p) * wy;
    }
  }
  return out;
}
function cloud(size, cells, octaves, seed) {
  const out = new Float32Array(size * size);
  for (let o = 0, amp = .5; o < octaves; o++, amp *= .5) {
    const n = noise(size, Math.min(size, cells << o), Math.min(size, cells << o), seed + o * 17);
    for (let i = 0; i < out.length; i++) out[i] += amp * n[i];
  }
  return out;
}
const step = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

function paintLayer(kind, size) {
  const height = new Float32Array(size * size), rough = new Float32Array(size * size), tone = new Float32Array(size * size);
  const soft = cloud(size, 4, 4, 11), grit = noise(size, size / 2, size / 2, 23), fine = noise(size, size / 4, size / 4, 31);
  const spots = cloud(size, 18, 3, 47), k = size / 512;
  const each = fn => { for (let y = 0, i = 0; y < size; y++) for (let x = 0; x < size; x++, i++) fn(i, x / size, y / size); };
  if (kind === "concrete") {
    // Cast in boarded forms: a lift line, board joints, tie holes, pits and water marks that run down.
    const run = noise(size, 48, 3, 5), boards = lattice(8, 3);
    each((i, u, v) => {
      const b = v * 4, row = Math.floor(b), edge = Math.min(b - row, 1 - b + row) / 4 * 512;
      const joint = 1 - step(.8, 3.2, edge), c = u * 2, seam = Math.min(c % 1, 1 - c % 1) / 2 * 512;
      const upright = 1 - step(.6, 2.6, seam);
      const hole = 1 - step(3, 5, Math.hypot(((u * 2) % 1 - .25) * 256, ((v * 2) % 1 - .375) * 256));
      const pit = step(.66, .74, spots[i]);
      height[i] = -2.2 * joint - 1.6 * upright - 3 * hole - 1.8 * pit + .5 * grit[i] + 1.2 * soft[i];
      tone[i] = .10 * (boards[row] - .5) + .34 * (soft[i] - .47) - .30 * step(.56, .86, run[i]) * (.4 + v * .6)
        - .22 * joint - .16 * upright - .34 * hole - .16 * pit + .10 * (grit[i] - .5);
      rough[i] = .3 * (soft[i] - .47) + .1 * pit;
    });
  } else if (kind === "paint") {
    // Sprayed steel: orange peel, a few long scratches, chips down to dark primer, dust run.
    const run = noise(size, 64, 2, 9), chips = cloud(size, 24, 3, 61), patch = cloud(size, 3, 2, 67);
    each((i, u, v) => {
      const at = chips[i] + .30 * (patch[i] - .38), chip = step(.625, .645, at), lip = step(.60, .625, at) - chip;
      height[i] = -1.1 * chip + .5 * lip + .28 * fine[i] + .7 * soft[i];
      tone[i] = -.30 * chip + .12 * lip + .24 * (soft[i] - .47) - .18 * step(.62, .9, run[i]) + .05 * (grit[i] - .5);
      rough[i] = .5 * (soft[i] - .47) + .25 * step(.55, .9, run[i]) - .2 * chip;
    });
    scratches(height, tone, size, 34, 71, -.5, .22);
  } else if (kind === "metal") {
    // Rolled stock: grain along the length, handling marks, a dull oxide bloom.
    const grain = noise(size, 4, size / 2, 13), wide = noise(size, 3, 64, 19);
    each(i => {
      height[i] = .45 * grain[i] + .5 * wide[i] + .5 * soft[i];
      tone[i] = .20 * (grain[i] - .5) + .16 * (wide[i] - .5) + .34 * (soft[i] - .47) - .2 * step(.62, .72, spots[i]);
      rough[i] = .3 * (grain[i] - .5) + .7 * (soft[i] - .47) + .3 * step(.6, .72, spots[i]);
    });
    scratches(height, tone, size, 26, 77, -.4, .25);
  } else if (kind === "cloth") {
    // Plain weave, 64 threads to the tile, with folds and faded patches.
    each((i, u, v) => {
      const a = Math.sin(u * Math.PI * 128), b = Math.sin(v * Math.PI * 128);
      const over = Math.sin(u * Math.PI * 64) * Math.sin(v * Math.PI * 64) > 0 ? Math.abs(a) : Math.abs(b);
      height[i] = 1.1 * over + 3 * soft[i];
      tone[i] = .16 * (over - .64) + .5 * (soft[i] - .47);
      rough[i] = 0;
    });
  } else if (kind === "rubber") {
    each(i => {
      height[i] = .6 * grit[i] + 1.4 * soft[i];
      tone[i] = .7 * (soft[i] - .47) + .22 * (fine[i] - .5);
      rough[i] = .5 * (soft[i] - .47);
    });
  } else if (kind === "stone") {
    // Broken stone in a binder. Also the top of a slab, which shows its aggregate where it has worn.
    const cracks = cloud(size, 3, 5, 83), weak = cloud(size, 2, 2, 89);
    each(i => {
      const crack = (1 - step(.003, .009, Math.abs(cracks[i] - .47))) * step(.40, .50, weak[i]);
      height[i] = 1.2 * fine[i] + .6 * grit[i] + 1.3 * soft[i] - 1.4 * crack;
      tone[i] = .34 * (fine[i] - .5) + .16 * (grit[i] - .5) + .30 * (soft[i] - .47) - .24 * crack;
      rough[i] = .4 * (soft[i] - .47) + .2 * (fine[i] - .5);
    });
  } else if (kind === "earth") {
    const tufts = noise(size, 90, 90, 91);
    each(i => {
      height[i] = 2.6 * spots[i] + 1.5 * tufts[i] + .6 * fine[i];
      tone[i] = .5 * (tufts[i] - .5) + .5 * (spots[i] - .45) + .25 * (soft[i] - .47);
      rough[i] = 0;
    });
  } else {
    // Grime: sampled large and slow, so it breaks the repeat of the other layers and holds the puddles.
    each(i => { tone[i] = 1.5 * (soft[i] - .47) + .25 * (spots[i] - .44); rough[i] = .8 * (soft[i] - .47); height[i] = 0; });
  }
  const out = new Uint8Array(size * size * 4);
  const mean = a => { let s = 0; for (let i = 0; i < a.length; i++) s += a[i]; return s / a.length; };
  // A tile averages to "no change", so the finish fades to the plain colour in the distance.
  const mt = mean(tone), mr = mean(rough), byte = v => Math.max(0, Math.min(255, Math.round(128 + 127 * v)));
  for (let y = 0, i = 0; y < size; y++) for (let x = 0; x < size; x++, i++) {
    const l = height[y * size + (x + size - 1) % size], r = height[y * size + (x + 1) % size];
    const d = height[(y + size - 1) % size * size + x], u = height[(y + 1) % size * size + x];
    const nx = (l - r) * .5 * k, ny = (d - u) * .5 * k, q = 1 / Math.sqrt(1 + nx * nx + ny * ny);
    out[i * 4] = byte(nx * q); out[i * 4 + 1] = byte(ny * q); out[i * 4 + 2] = byte(rough[i] - mr); out[i * 4 + 3] = byte(tone[i] - mt);
  }
  return out;
}
function scratches(height, tone, size, count, seed, depth, light) {
  const r = lattice(16, seed);
  for (let n = 0, q = 0; n < count; n++) {
    let x = r[q++ % 256] * size, y = r[q++ % 256] * size;
    const a = r[q++ % 256] * Math.PI * 2, length = (.04 + .16 * r[q++ % 256] ** 2) * size, up = r[q++ % 256] > .4 ? 1 : -1;
    for (let i = 0; i < length; i++) {
      const at = (Math.floor(y + size) % size) * size + Math.floor(x + size) % size, fade = Math.sin(i / length * Math.PI);
      height[at] += depth * fade; tone[at] += up * light * fade;
      x += Math.cos(a); y += Math.sin(a);
      if (x < 0) x += size; if (y < 0) y += size; if (x >= size) x -= size; if (y >= size) y -= size;
    }
  }
}
function grainArray(size) {
  const data = new Uint8Array(size * size * 4 * LAYERS.length);
  LAYERS.forEach((kind, i) => data.set(paintLayer(kind, size), i * size * size * 4));
  const t = new THREE.DataArrayTexture(data, size, size, LAYERS.length);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter;
  t.generateMipmaps = true; t.anisotropy = size > 256 ? 4 : 1; t.needsUpdate = true;
  return t;
}

// A smoke ball with folds and a lit upper side, in place of a soft white disc.
function smokeTexture(size = 128) {
  const data = new Uint8Array(size * size * 4), lumps = cloud(size, 5, 3, 104), folds = cloud(size, 6, 3, 137);
  for (let y = 0, i = 0; y < size; y++) for (let x = 0; x < size; x++, i++) {
    const u = x / size * 2 - 1, v = y / size * 2 - 1, r = Math.hypot(u, v);
    const body = step(0, .42, 1 - r - .9 * (.62 - lumps[i]) * (.25 + r));
    const above = folds[((y + 9) % size) * size + x], light = .80 + .14 * v + .75 * (folds[i] - above);
    data[i * 4] = data[i * 4 + 1] = data[i * 4 + 2] = 255 * Math.min(1, Math.max(.3, light));
    data[i * 4 + 3] = 235 * body * step(1, .8, r);
  }
  const t = new THREE.DataTexture(data, size, size);
  t.colorSpace = THREE.SRGBColorSpace; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true; t.needsUpdate = true;
  return t;
}

// --- worn edges --------------------------------------------------------------------------------------------------------
// Paint goes first where two faces meet. Give each painted triangle the distance to its own outer edges, so the shader
// can wear them. Shapes and triangle counts stay the same; only corners that shared a vertex are split.
export function wearEdges(models) {
  const done = new Map();
  for (const model of new Set(Object.values(models))) model?.scene?.traverse(o => {
    if (!o.isMesh || !["paint", "concrete"].includes(finishOf(o.material.name))) return;
    if (!done.has(o.geometry)) done.set(o.geometry, edgeGeometry(o.geometry));
    o.geometry = done.get(o.geometry);
  });
  return done.size;
}
function edgeGeometry(source) {
  const g = source.index ? source.toNonIndexed() : source.clone(), p = g.attributes.position, n = p.count;
  g.name = source.name; g.userData = source.userData;
  source.computeBoundingBox();
  const { min, max } = source.boundingBox, unit = Math.max(max.x - min.x, max.y - min.y, max.z - min.z) / 131000 || 1;
  // Points at one place are one corner, whichever face they belong to.
  const corners = new Map(), id = new Int32Array(n), edges = new Map(), at = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const x = at[i * 3] = p.getX(i), y = at[i * 3 + 1] = p.getY(i), z = at[i * 3 + 2] = p.getZ(i);
    const key = (Math.round((x - min.x) / unit / 4) * 32768 + Math.round((y - min.y) / unit / 4)) * 32768 + Math.round((z - min.z) / unit / 4);
    let c = corners.get(key);
    if (c === undefined) corners.set(key, c = corners.size);
    id[i] = c;
  }
  const pairs = new Int32Array(n), faces = n / 3, normal = new Float32Array(n), area = new Float32Array(faces);
  for (let f = 0, i = 0; f < faces; f++, i += 9) {
    const ax = at[i + 3] - at[i], ay = at[i + 4] - at[i + 1], az = at[i + 5] - at[i + 2];
    const bx = at[i + 6] - at[i], by = at[i + 7] - at[i + 1], bz = at[i + 8] - at[i + 2];
    const x = ay * bz - az * by, y = az * bx - ax * bz, z = ax * by - ay * bx, l = area[f] = Math.hypot(x, y, z);
    normal[f * 3] = x / l || 0; normal[f * 3 + 1] = y / l || 0; normal[f * 3 + 2] = z / l || 0;
    for (let e = 0; e < 3; e++) {
      const a = id[f * 3 + (e + 1) % 3], b = id[f * 3 + (e + 2) % 3], key = a < b ? a * corners.size + b : b * corners.size + a;
      const other = edges.get(key);
      if (other === undefined) edges.set(key, f * 3 + e); else if (other >= 0) { edges.set(key, -1); pair(other, f * 3 + e); }
    }
  }
  function pair(s, t) { (pairs[s] = t + 1); (pairs[t] = s + 1); }
  const out = new Uint16Array(n * 4), far = THREE.DataUtils.toHalfFloat(9);
  for (let f = 0; f < faces; f++) for (let e = 0; e < 3; e++) {
    const mine = f * 3 + e, other = pairs[mine] - 1;
    let hard = false, high = 0;
    if (other >= 0) {
      const o = Math.floor(other / 3) * 3, q = f * 3;
      const bend = normal[q] * normal[o] + normal[q + 1] * normal[o + 1] + normal[q + 2] * normal[o + 2];
      // Outward corners only: the far point of the neighbour lies behind this face.
      const k = other * 3, m = mine * 3 + (e ? -3 : 3);
      const side = normal[q] * (at[k] - at[m]) + normal[q + 1] * (at[k + 1] - at[m + 1]) + normal[q + 2] * (at[k + 2] - at[m + 2]);
      hard = bend < .8 && side < 0;
    }
    if (hard) {
      const a = (f * 3 + (e + 1) % 3) * 3, b = (f * 3 + (e + 2) % 3) * 3;
      high = area[f] / (Math.hypot(at[a] - at[b], at[a + 1] - at[b + 1], at[a + 2] - at[b + 2]) || 1);
    }
    for (let v = 0; v < 3; v++) out[(f * 3 + v) * 4 + e] = hard ? (v === e ? THREE.DataUtils.toHalfFloat(high) : 0) : far;
  }
  // Counting code everywhere expects an index.
  g.setIndex(new THREE.BufferAttribute((n > 65535 ? Uint32Array : Uint16Array).from({ length: n }, (_, i) => i), 1));
  g.setAttribute("wearEdge", new THREE.Float16BufferAttribute(out, 4));
  return g;
}

// --- the shader ----------------------------------------------------------------------------------------------------
// Typed arrays are kept by reference when three clones the uniforms (see env.js), so all materials read these.
//   LOOK = [surfaces 0..1, sky 0 or 1, standing water 0..1, unused]
const LOOK = new Float32Array(4), SKY = new Float32Array(20);
const shared = tex => { tex.clone = () => tex; return tex; };   // one texture for every material, not one copy each
let grain = null, land = null;

const VERTEX_PARS = `
varying vec4 vFinishAt;
varying vec3 vFinishN;
varying vec3 vFinishW;
varying vec3 vFinishE;
attribute vec4 wearEdge;
uniform sampler2D landMap;
uniform vec4 finishB;
`;
const VERTEX = `
  mat4 finishM = modelMatrix;
  #ifdef USE_INSTANCING
    finishM = finishM * instanceMatrix;
  #endif
  vec3 finishS = vec3( length( finishM[ 0 ].xyz ), length( finishM[ 1 ].xyz ), length( finishM[ 2 ].xyz ) );
  vec3 finishP = ( finishM * vec4( transformed, 1.0 ) ).xyz;
  vFinishW = mat3( finishM ) * ( objectNormal / ( finishS * finishS ) );
  // A mesh without the attribute reads 0, 0, 0, 1.
  vFinishE = wearEdge.w > 0.5 ? vec3( 9.0 ) : wearEdge.xyz * pow( finishS.x * finishS.y * finishS.z, 0.3333 );
  bool finishFixed = finishB.w > 0.5;
  vFinishN = finishFixed ? vFinishW : normal / finishS;
  // Height above the ground under this point: dirt gathers low down, on whatever stands or drives there.
  vec2 landUv = ( finishP.xz + vec2( 64.0, 32.0 ) ) / vec2( 176.0, 64.0 );
  vFinishAt = vec4( finishFixed ? finishP : position * finishS, finishP.y - textureLod( landMap, landUv, 0.0 ).r );
`;
const FRAGMENT_PARS = `
uniform highp sampler2DArray grainMap;
uniform vec4 lookNow;
uniform vec4 finishA;
uniform vec4 finishB;
varying vec4 vFinishAt;
varying vec3 vFinishN;
varying vec3 vFinishW;
varying vec3 vFinishE;
`;
const FRAGMENT = `
  if ( finishA.x >= 0.0 && lookNow.x > 0.0 ) {
    vec3 fp = vFinishAt.xyz, fx = dFdx( fp ), fy = dFdy( fp ), fn = abs( vFinishN );
    float level = normalize( vFinishW ).y, layer = finishA.x;
    vec2 st, sx, sy;
    if ( fn.y > fn.x && fn.y > fn.z ) { st = fp.xz; sx = fx.xz; sy = fy.xz; if ( layer < 0.5 ) layer = 5.0; }   // no form boards on a floor
    else if ( fn.x > fn.z ) { st = fp.zy; sx = fx.zy; sy = fy.zy; }
    else { st = fp.xy; sx = fx.xy; sy = fy.xy; }
    st *= finishA.y; sx *= finishA.y; sy *= finishA.y;
    vec4 near = textureGrad( grainMap, vec3( st, layer ), sx, sy ) * 2.0 - 1.0;
    vec4 wide = textureGrad( grainMap, vec3( st.yx * 0.19 + 0.37, 7.0 ), sx.yx * 0.19, sy.yx * 0.19 ) * 2.0 - 1.0;
    float amount = lookNow.x, dirt = 0.0, pool = 0.0;
    if ( finishB.z > 0.0 ) dirt = finishB.z * amount * ( 1.0 - smoothstep( 0.5, 0.9, level ) ) * ( 1.0 - smoothstep( 0.0, max( 0.12, 0.55 + 0.6 * wide.a + 0.25 * near.a ), vFinishAt.w ) );
    if ( layer == 5.0 && finishB.w > 0.5 && level > 0.97 ) pool = lookNow.z * amount * smoothstep( 0.17, 0.25, - wide.a - 0.1 * near.a );
    diffuseColor.rgb *= max( 0.0, 1.0 + amount * ( near.a * finishA.w + wide.a * finishB.y ) );
    // Paint worn to the steel along an outer edge, concrete knocked pale. Narrower than a pixel, it fades out.
    float edge = min( vFinishE.x, min( vFinishE.y, vFinishE.z ) ), dot1 = max( length( fx ), length( fy ) );
    float width = 0.016 + 0.030 * smoothstep( -0.25, 0.5, wide.a + 0.8 * near.b );
    float worn = amount * ( 1.0 - smoothstep( width * 0.5, width + dot1, edge ) ) * min( 1.0, width / dot1 );
    if ( finishA.x > 0.5 ) {
      diffuseColor.rgb = mix( diffuseColor.rgb, max( vec3( 0.26, 0.255, 0.24 ), diffuseColor.rgb * 1.25 ), 0.62 * worn );
      metalnessFactor = mix( metalnessFactor, 0.6, 0.6 * worn );
      roughnessFactor = mix( roughnessFactor, 0.42, 0.5 * worn );
    } else diffuseColor.rgb *= 1.0 + 0.35 * worn;
    // Splashed dust, and the shade right at the foot. It also takes the shine off metal.
    diffuseColor.rgb = mix( diffuseColor.rgb, vec3( 0.165, 0.138, 0.102 ), dirt * 0.75 );
    diffuseColor.rgb *= 1.0 - 0.45 * amount * step( 0.01, finishB.z ) * step( level, 0.7 ) * ( 1.0 - smoothstep( 0.0, 0.10, abs( vFinishAt.w ) ) );
    metalnessFactor *= 1.0 - 0.7 * dirt;
    roughnessFactor = clamp( roughnessFactor + amount * finishB.x * ( near.b + 0.6 * wide.b ), 0.08, 1.0 );
    roughnessFactor = mix( roughnessFactor, 0.94, dirt * 0.8 );
    // Rain leaves a film on everything and stands in the low spots of a floor.
    roughnessFactor = mix( roughnessFactor, roughnessFactor * 0.62, lookNow.z * amount );
    // Seen from this height a puddle is mostly sky.
    diffuseColor.rgb = mix( diffuseColor.rgb, vec3( 0.24, 0.255, 0.27 ), pool * 0.9 );
    metalnessFactor = mix( metalnessFactor, 0.9, pool );
    roughnessFactor = mix( roughnessFactor, 0.06, pool );
    vec2 slope = near.xy * finishA.z * amount * ( 1.0 - pool );
    vec3 e0 = dFdx( - vViewPosition ), e1 = dFdy( - vViewPosition );
    vec3 p1 = cross( e1, normal ), p0 = cross( normal, e0 );
    vec3 ft = p1 * sx.x + p0 * sy.x, fb = p1 * sx.y + p0 * sy.y;
    float size2 = max( dot( ft, ft ), dot( fb, fb ) );
    if ( size2 > 1e-16 ) normal = normalize( normal + ( ft * slope.x + fb * slope.y ) * inversesqrt( size2 ) );
  }
`;
//   SKY = zenith rgb + cloud, horizon rgb + sun strength, ground rgb, sun direction, sun colour
const SKY_PARS = `
#if defined( USE_ENVMAP ) && defined( ENVMAP_TYPE_CUBE_UV )
uniform vec4 skyNow[ 5 ];
vec3 skyLight( vec3 d, float r ) {
  float sharp = 1.0 - r, up = d.y;
  vec3 dome = mix( skyNow[ 1 ].rgb, skyNow[ 0 ].rgb, smoothstep( -0.1, 0.9, up + 0.25 * r ) );
  vec2 c = d.xz / ( abs( up ) + 0.35 );
  float puff = sin( c.x * 2.3 + 1.7 * sin( c.y * 1.4 ) ) * sin( c.y * 2.9 + 1.3 * sin( c.x * 1.9 + 2.0 ) );
  dome *= 1.0 + skyNow[ 0 ].w * sharp * sharp * 2.4 * puff;
  float s = max( dot( d, skyNow[ 3 ].xyz ), 0.0 ), tight = mix( 90.0, 2.0, sqrt( r ) );
  dome += skyNow[ 4 ].rgb * skyNow[ 1 ].w * pow( s, tight ) * ( 0.12 + 0.03 * tight );
  // Woods and walls stand along the horizon, darker than the open ground.
  vec3 below = skyNow[ 2 ].rgb * mix( 1.0, 0.55, sharp * ( 1.0 - smoothstep( 0.0, 0.35, - up ) ) );
  float soft = 0.05 + 0.95 * r;
  return mix( below, dome, smoothstep( - soft, soft, up - 0.06 * sharp ) );
}
#endif
`;
const { ShaderChunk, ShaderLib } = THREE;
ShaderChunk.envmap_physical_pars_fragment = SKY_PARS + ShaderChunk.envmap_physical_pars_fragment
  .replace("vec4 envMapColor = textureCubeUV( envMap, envMapRotation * worldNormal, 1.0 );",
    "if ( lookNow.y > 0.5 && finishA.x > -1.5 ) return PI * skyLight( worldNormal, 1.0 ) * envMapIntensity;\n$&")
  .replace("vec4 envMapColor = textureCubeUV( envMap, envMapRotation * reflectVec, roughness );",
    "if ( lookNow.y > 0.5 && finishA.x > -1.5 ) return skyLight( reflectVec, roughness ) * envMapIntensity;\n$&");
const physical = ShaderLib.physical;
physical.vertexShader = VERTEX_PARS + physical.vertexShader.replace("#include <fog_vertex>", "#include <fog_vertex>\n" + VERTEX);
physical.fragmentShader = FRAGMENT_PARS.trim() + "\n" + physical.fragmentShader
  .replace("#include <normal_fragment_maps>", "#include <normal_fragment_maps>\n" + FRAGMENT);
const PLAIN_A = new Float32Array([-1, 1, 0, 0]), PLAIN_B = new Float32Array(4);
Object.assign(physical.uniforms, { lookNow: { value: LOOK }, skyNow: { value: SKY },
  finishA: { value: PLAIN_A }, finishB: { value: PLAIN_B }, grainMap: { value: null }, landMap: { value: null } });
const finishes = Object.fromEntries(Object.entries(FINISH).map(([kind, f]) =>
  [kind, [new Float32Array(f.slice(0, 4)), new Float32Array(f.slice(4))]]));
// On the prototype, because three does not copy this hook to a clone, and this map clones paint, lamps and shells.
THREE.MeshStandardMaterial.prototype.onBeforeCompile = function (shader) {
  const f = finishes[finishOf(this.name)];
  if (f) { shader.uniforms.finishA.value = f[0]; shader.uniforms.finishB.value = f[1]; }
};

// --- the running look ----------------------------------------------------------------------------------------------
export function createRealism({ scene, sun, hemi, world, low = false, level = 1 }) {
  if (!grain) {
    grain = physical.uniforms.grainMap.value = shared(grainArray(low ? 256 : 384));
    const w = 352, h = 128, data = new Uint16Array(w * h);
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++)
      data[j * w + i] = THREE.DataUtils.toHalfFloat(world.heightAt((i + .5) / 2 - 64, (j + .5) / 2 - 32));
    land = physical.uniforms.landMap.value = shared(new THREE.DataTexture(data, w, h, THREE.RedFormat, THREE.HalfFloatType));
    land.needsUpdate = true;
  }
  const horizon = new THREE.Color(), zenith = new THREE.Color(), earth = new THREE.Color(), white = new THREE.Color(), toSun = new THREE.Vector3(), deep = new THREE.Color(.50, .57, .68);
  let steps = 2, frames = 0, time = 0, slow = 0;
  const look = {
    grain, land, smoke: level ? smokeTexture() : null, uniforms: { look: LOOK, sky: SKY, finishes },
    get bytes() { return Math.round(grain.image.data.length * 4 / 3) + land.image.data.byteLength + (look.smoke ? 87381 : 0); },
    get level() { return level; },
    // 1 = all, 0 = the plain colours and studio light of before.
    set(value) { level = value ? 1 : 0; steps = level ? 2 : 0; apply(1); },
    // One step down on a slow device: first the surfaces, then the sky. Never back up by itself.
    stepDown() { steps = Math.max(0, steps - 1); apply(1); },
    get steps() { return steps; },
    update(state, zoom, rdt) {
      watch(rdt);
      apply(zoom);
      LOOK[2] = state.water ?? 0;
      // The hue comes from the sky, the strength from lighting.js, which already dims the reflections at night.
      horizon.copy(scene.background).lerp(scene.fog.color, .4);
      balance(horizon, 2.45 + .6 * state.night, .6);
      zenith.copy(horizon).multiply(deep).lerp(horizon, .55 * state.night);
      SKY[0] = zenith.r; SKY[1] = zenith.g; SKY[2] = zenith.b; SKY[3] = state.wet ? .12 : .28;
      SKY[4] = horizon.r; SKY[5] = horizon.g; SKY[6] = horizon.b; SKY[7] = sun.intensity;
      balance(earth.copy(hemi.groundColor), .75, 0);
      SKY[8] = earth.r; SKY[9] = earth.g; SKY[10] = earth.b;
      toSun.copy(sun.position).sub(sun.target.position).normalize();
      SKY[12] = toSun.x; SKY[13] = toSun.y; SKY[14] = toSun.z;
      SKY[16] = sun.color.r; SKY[17] = sun.color.g; SKY[18] = sun.color.b;
    },
  };
  function balance(c, target, grey) {
    const l = .2126 * c.r + .7152 * c.g + .0722 * c.b;
    c.multiplyScalar(target / Math.max(l, .001));
    c.lerp(white.setScalar(target), grey);
  }
  function apply(zoom) {
    // Fine marks turn to noise when a base is a few centimetres wide on screen. Keep the large stains.
    LOOK[0] = steps > 1 ? 1 - .45 * THREE.MathUtils.smoothstep(zoom, 9, 26) : 0;
    LOOK[1] = steps > 0 ? 1 : 0;
  }
  // The existing step-down has settled after twelve seconds. Watch what is left, on the TV too.
  function watch(rdt) {
    if (!steps || !(rdt > 0)) return;
    frames++; time += rdt;
    if (time < 6) return;
    slow = frames / time < Math.min(22, .8 * (window.__shipopsTVFPS || 60)) ? slow + 1 : 0;   // a stream may ask for fewer
    frames = time = 0;
    if (slow > 2) { slow = 0; look.stepDown(); }
  }
  apply(17);
  return look;
}
