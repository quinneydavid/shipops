// Commit stores and inspection trips. All motion takes place on service
// strips beside the main road. A trip never grants or implies a merge.
import * as THREE from "/static/vendor/three.module.min.js";
import { VEHICLES, lightsOff, PAINT } from "/static/js/models.js";
import { ROAD_SCALE } from "/static/js/bays.js";

const CAPACITY = 12;
// The bay between the crane and the flag is short, so the longer hulls stand in
// it a little smaller than on the road. Lot coordinates.
const BERTH = { "jeep-gun": 1.05, apc: .95, tank: .84 }, DECK = [1.5, 1.24];
const step = (a,b,d) => a + Math.max(-d,Math.min(d,b-a));
const smooth = THREE.MathUtils.smoothstep;
const count = n => Number.isSafeInteger(n) && n >= 0;
const chassis = tier => tier === "scout" ? "jeep-gun" : tier === "standard" ? "apc" :
  tier === "artillery" ? "tank" : null;

function vehicle(kind, models, team, size = ROAD_SCALE) {
  const key = kind === "truck" ? "carrier" : kind.startsWith("jeep") ? "rover" : kind;
  if (!models[key]) return null;
  const rig = VEHICLES[kind](team, {models, color:kind === "truck" ? PAINT.sandD : PAINT.olive});
  rig.root.scale.setScalar(size);
  return rig;
}

// Each case is a known commit. Four vertical magazines lift the cases from
// below the apron. The panel keeps the unabridged total above deck capacity.
export function createStores(models, team) {
  const group = new THREE.Group(), asset = models.supply?.scene;
  if (!asset) return null;
  const box = asset.getObjectByName("Case");
  const cases = new THREE.InstancedMesh(box.geometry,box.material,CAPACITY);
  cases.count = 0;
  cases.castShadow = cases.receiveShadow = true;
  const magazine = asset.getObjectByName("Magazine").clone();
  magazine.position.set(3.11,.045,-.009);
  magazine.add(cases);
  const bay = new THREE.Group(), deck = asset.getObjectByName("Bay").clone();
  bay.position.set(-3.09,.045,-.05);
  deck.position.set(0,0,0);
  deck.scale.set(DECK[0],1,DECK[1]);
  bay.add(deck);
  group.add(bay, magazine);
  const matrix = new THREE.Matrix4();
  let target = 0, shown = 0, deltas = 0, raised = 0, current = null, next = null;
  const store = {group, cases, dispatched:false, kind:null,
    sync(p, added) {
      // A count and its delta often arrive in the same observation.
      // The absolute reading wins. Never double count the same commits.
      if (count(p.commits_today)) {
        deltas = 0;
        target = Math.min(CAPACITY,p.commits_today);
      } else {
        deltas = Math.min(CAPACITY,deltas+(added || 0));
        target = deltas;
      }
      const kind = chassis(p.tier);
      if (kind === store.kind) return;
      store.kind = kind;
      next = kind ? vehicle(kind,models,team,BERTH[kind]) : null;
      if (next) {
        lightsOff(next.root);
        if (kind === "tank") next.root.position.z = -.23;   // the gun reaches past the hull
      }
    },
    update(dt) {
      if (shown !== target) {
        shown = step(shown,target,dt*6);
        let n = 0;
        for (let i = 0; i < 4; i++) {
          let height = 0;
          for (let j=i;j<CAPACITY;j+=4) height += smooth(shown-j,0,1);
          for (let j=0;j<height;j++) {
            matrix.makeTranslation(i%2 ? .23 : -.23,.036+.282*(height-j-1),i<2 ? -.232 : .232);
            cases.setMatrixAt(n++,matrix);
          }
        }
        cases.count = n;
        cases.instanceMatrix.needsUpdate = true;
        cases.computeBoundingSphere();
      }
      // A parked tier vehicle is stowed before it joins its convoy.
      const up = current && current === next && !store.dispatched;
      raised = step(raised,up ? 1 : 0,dt*1.5);
      if (!raised && current !== next) {
        if (current) bay.remove(current.root);
        current = next;
        if (current) bay.add(current.root);
      }
      if (current) {
        current.root.visible = raised > 0;
        current.root.position.y = .036 - .87*(1-smooth(raised,0,1));
      }
    },
    dispose() { cases.dispose(); },
  };
  return store;
}

// The 3.1-wide gate road has a central 1.5-wide hauler lift. Use a .648
// inspection lane inside one shoulder. The column stops short of the
// scanner foundations, backs out and lowers, leaving the through road free.
function inspectionLane(scene, zone, gate, models) {
  const dir = Math.sign(gate.z-zone.z);
  const lift = models.supply.scene.getObjectByName("Lift").clone();
  lift.position.set(gate.x+1.096,zone.top+.014,zone.z-dir*(zone.d/2-2.12));
  scene.add(lift);
  const group = new THREE.Group();
  group.rotation.y = dir > 0 ? 0 : Math.PI;
  group.visible = false;
  scene.add(group);
  const lamp = new THREE.MeshStandardMaterial({color:0x202529,emissive:0x000000});
  const signal = new THREE.Mesh(new THREE.BoxGeometry(.27,.038,.06),lamp);
  signal.position.set(0,.70,-.9);
  group.add(signal);
  const travel = zone.d-4.63;
  const drive = travel/1.66;
  const queue = [];
  let elapsed = 0, previous = 0;
  const lane = {group, signal, lift, queue, current:null, approaching:false,
    enqueue(n, team) {
      // The feed identifies projects, not individual requests. Coalesce
      // bursts into a single pending trip per project behind the current one.
      if (queue.some(q => q.n === n)) return;
      const kind = chassis(n.p.tier);
      const escort = vehicle(kind || "jeep",models,team);
      const carrier = vehicle("truck",models,team);
      if (!escort || !carrier) return;
      escort.root.position.z = .72;
      carrier.root.position.z = -.70;
      queue.push({n, kind, escort, carrier, status:null});
    },
    result(n, status) {
      if (lane.current?.n === n) lane.current.status = status;
      for (const q of queue) if (q.n === n) q.status = status;
    },
    remove(n) {
      for (let i=queue.length-1;i>=0;i--) if (queue[i].n === n) queue.splice(i,1);
      if (lane.current?.n === n) finish();
    },
    update(dt) {
      if (!lane.current) {
        if (!queue.length) return;
        const q = lane.current = queue.shift();
        group.add(q.escort.root,q.carrier.root);
        group.userData.project = q.n.p.name;
        q.n.stores.dispatched = true;
        elapsed = previous = 0;
      }
      const q = lane.current;
      elapsed += dt;
      // A timed inspection is visual choreography only. Green follows
      // explicit CI success. Only an observed merge gets a blue indication.
      const turn = 1.72 + drive + 4;
      const end = turn + drive + 1;
      if (elapsed >= end) { finish(); return; }
      const height = smooth(elapsed,.72,1.72) * smooth(end-elapsed,0,1);
      const distance = travel * smooth(elapsed,1.72,1.72+drive) * (1-smooth(elapsed,turn,turn+drive));
      const speed = dt > 0 ? (distance-previous)/dt : 0;
      previous = distance;
      group.visible = height > 0;
      lane.approaching = distance > 1 && elapsed < turn;
      group.position.set(lift.position.x,lift.position.y+.036-.033*smooth(distance,0,2.8)-.89*(1-height),lift.position.z+dir*distance);
      q.escort.update(dt,speed);
      q.carrier.update(dt,speed);
      signal.visible = !!q.status;
      if (q.status) {
        lamp.emissive.setHex(q.status === "merge" ? 0x28cfff : q.status === "ci-pass" ? 0x44ef68 : 0xff361c);
        lamp.emissiveIntensity = 2;
      }
    },
  };
  function finish() {
    const q = lane.current;
    group.remove(q.escort.root,q.carrier.root);
    group.visible = false;
    group.userData.project = null;
    q.n.stores.dispatched = false;
    lane.current = null;
    lane.approaching = false;
  }
  return lane;
}

export function createConvoys(scene, world, zones, models, team) {
  const lanes = {}, picks = [];
  if (models.supply && models.carrier) {
    for (const [key,zone] of Object.entries(zones)) {
      lanes[key] = inspectionLane(scene,zone,world.gates[key],models);
      picks.push(lanes[key].group);
    }
  }
  const list = Object.values(lanes);
  return {lanes,picks,focus:null,
    sync(nodes, events) {
      const added = new Map();
      for (const e of events) {
        const n = nodes.get(e.project);
        if (!n?.stores) continue;
        const lane = lanes[n.zone];
        if (e.type === "commit" && count(e.amount) && e.amount > 0)
          added.set(n,(added.get(n)||0)+e.amount);
        if (e.type === "pr" && (e.amount === undefined || count(e.amount) && e.amount > 0))
          lane?.enqueue(n,team(n.p));
        if (e.type === "ci-pass" || e.type === "ci-fail" || e.type === "merge" ||
            e.type === "gate-refused" || e.type === "scan-blocked") lane?.result(n,e.type);
      }
      for (const n of nodes.values()) n.stores?.sync(n.p, added.get(n));
    },
    remove(n) {
      lanes[n.zone]?.remove(n);
      n.stores?.dispose();
    },
    update(dt) {
      this.focus = null;
      for (let i=0; i<list.length; i++) {
        const lane = list[i];
        lane.update(dt);
        if (!this.focus && lane.approaching) this.focus = lane.group;
      }
    },
  };
}
