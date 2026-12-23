// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --outage
import assert from "node:assert/strict";

// A cluster or storage outage: a column at the floodlight mast, its lamps shot
// out, a dark compound under a fixed sign, and light again only on a good reading.
export function checkOutage(T, game, room, module, scene, tv, relay, advance) {
  const {assaults, outage, raiders, nodes, world, cam, target, damage, units, harvesters} = room;
  const {POSTS, HITS} = module, {grids} = outage;
  const GRID = {cluster:["core","edge"],nas:["yard","lab"]}, WORD = {cluster:"Cluster down",nas:"Storage down"};
  let crowd = [];
  let now = Date.now()+1000, id = 0, health = {cluster:true,nas:true};
  Date.now = () => now;
  const tick = ms => { now += ms; advance(ms); };
  const well = {name:"Core",runs_on:"core",state:"active",power:"ON",stage:"Building",load:1,busyness:"light",login:"ok",provider:"claude"};
  const all = [well,{...well,name:"Edge",runs_on:"edge"},{...well,name:"Yard",runs_on:"none"},{...well,name:"Lab",runs_on:"vm-only"}];
  function send(events = [], state = health) {
    health = state;
    game.update([...all,...crowd].map(p => ({...p,probe_at:now/1000})),events.map(e => ({id:"outage-"+(++id),...e})),{health});
  }
  function poll(events, state) { send(events,state); tick(relay ? 4000 : 50); }
  function until(done, limit = 3000) {
    for (let i=0;i<limit;i++) {
      if (done()) return true;
      if (i%200 === 199) poll(); else tick(50);
    }
    return !!done();
  }
  const settle = n => until(() => false,n);
  const mesh = name => { const m = scene.children.find(o => o.name === name); assert.ok(m,"missing "+name); return m; };
  const lamps = mesh("Floodhead lamp"), pools = mesh("Floodlight pool"), frames = mesh("Floodhead body"), colour = new T.Color();
  const glow = (m, zone) => { let v = 0; outage.masts.forEach((q,i) => { if (q.zone === zone) { m.getColorAt(i,colour); v = Math.max(v,colour.r+colour.g+colour.b); } }); return v; };
  const bright = zone => pools.visible && glow(pools,zone) > .3 && glow(lamps,zone) > 1 && world.circuits[zone].emissiveIntensity > .1;
  const dark = zone => glow(pools,zone) === 0 && glow(lamps,zone) < .2 && world.circuits[zone].emissiveIntensity === 0;
  const signs = () => [...grids.values()].filter(g => g.sign?.visible).map(g => g.zone+": "+g.word).sort();
  const list = key => GRID[key].map(z => z+": "+WORD[key]).sort();
  const grid = zone => raiders.filter(r => r.n.zone === zone);
  game.setView({hour:22});

  // Nothing measured, nothing shown.
  poll([],{}); settle(60);
  assert.ok(["core","edge","yard","lab"].every(bright),"lamps out without a reading");
  assert.ok(!signs().length && !outage.focus);

  // A long outage when the page opens: dark at once, no attack, no camera.
  poll([],{cluster:false,nas:true}); tick(50);
  assert.ok(dark("core") && dark("edge") && bright("yard") && bright("lab"),"the wrong lamps are out");
  assert.deepEqual(signs(),list("cluster"));
  assert.ok(!outage.focus && !raiders.length);
  settle(400);
  assert.ok(!raiders.length && !outage.focus && dark("core"),"an old outage was replayed");
  // The reading expires. The sign goes, but nobody claims a repair.
  poll([],{nas:true}); settle(200);
  assert.ok(!signs().length && dark("core") && ![...grids.values()].some(g => g.man),"a missing reading lit the lamps");
  poll([],{cluster:true,nas:true});
  assert.ok(until(() => grids.get("core").man),"no engineer");
  assert.ok(dark("core"),"lit before the repair");
  assert.ok(outage.focus);
  assert.ok(until(() => bright("core") && bright("edge") && ![...grids.values()].some(g => g.man || g.door)),"still dark after the repair");
  assert.ok(!damage.figures.length,"the engineer stayed");
  assert.ok(until(() => !outage.focus,400),"the camera stayed");

  // Follow every tracer. An outage's machines hit nothing but the lamps.
  const lines = new Set(), lamp = new T.Vector3(), tip = new T.Vector3(), from = new T.Vector3();
  let shots = 0, steep = 0;
  const add = scene.add;
  scene.add = function(...items) {
    for (const o of items) if (o.isGroup && o.children[0]?.geometry?.type === "CylinderGeometry" && o.children[0].material.color.getHex() === 0xba7aff) lines.add(o);
    return add.apply(this,items);
  };
  function shooting() {
    for (const o of lines) {
      const near = raiders.reduce((a,b) => o.position.distanceTo(a.r.position) < o.position.distanceTo(b.r.position) ? a : b);
      lamp.copy(assaults.lamp(near.n.zone));
      o.getWorldDirection(tip);
      const reach = o.position.distanceTo(lamp);
      assert.ok(tip.multiplyScalar(reach).add(o.position).distanceTo(lamp) < .05,"a shot missed the lamp at "+near.n.zone);
      // It leaves the barrel, which points up at the lamps.
      near.gun.updateWorldMatrix(true,false);
      assert.ok(near.gun.localToWorld(from.set(0,0,1.05)).distanceTo(o.position) < .25,"the shot left the barrel elsewhere");
      steep = Math.min(steep,near.gun.rotation.x);
      shots++;
    }
    lines.clear();
  }

  // Solid scenery near one row of posts, sampled from the triangles.
  function solids(zone) {
    scene.updateMatrixWorld(true);
    const points = [], v = [0,1,2].map(() => new T.Vector3()), m = new T.Matrix4(), one = new T.Matrix4();
    const {top} = grids.get(zone), all = [POSTS[zone].turn,...POSTS[zone].at,[grids.get(zone).mast.at.x,grids.get(zone).mast.at.z]];
    const x0 = Math.min(...all.map(p => p[0]))-2, x1 = Math.max(...all.map(p => p[0]))+2, z0 = Math.min(...all.map(p => p[1]))-2, z1 = Math.max(...all.map(p => p[1]))+2;
    const moving = new Set([...raiders.map(r => r.r),...[...nodes.values()].map(n => n.mech?.c.root),...units.map(u => u.m)]);
    const skip = new Set(["Outage sparks","Repair crew","Floodlight pool","Floodlight glow","Tower doors","Machine wreck"]);   // a wreck makes way (salvage.js)
    (function visit(o) {
      if (!o.visible || moving.has(o) || skip.has(o.name)) return;
      if (o.isMesh && !o.isSkinnedMesh && !o.material.transparent && o.geometry.attributes.position) {
        const {position} = o.geometry.attributes, index = o.geometry.index;
        for (let k=0;k<(o.isInstancedMesh ? o.count : 1);k++) {
          m.copy(o.matrixWorld);
          if (o.isInstancedMesh) { o.getMatrixAt(k,one); m.multiply(one); }
          if (o.isInstancedMesh || o.geometry.boundingSphere) {
            o.geometry.boundingSphere || o.geometry.computeBoundingSphere();
            const s = o.geometry.boundingSphere.clone().applyMatrix4(m);
            if (s.center.x+s.radius < x0 || s.center.x-s.radius > x1 || s.center.z+s.radius < z0 || s.center.z-s.radius > z1) continue;
          }
          for (let i=0;i<(index || position).count;i+=3) {
            v.forEach((p,j) => p.fromBufferAttribute(position,index ? index.getX(i+j) : i+j).applyMatrix4(m));
            if (Math.max(...v.map(p => p.x)) < x0 || Math.min(...v.map(p => p.x)) > x1 || Math.max(...v.map(p => p.z)) < z0 || Math.min(...v.map(p => p.z)) > z1) continue;
            for (let a=0;a<=6;a++) for (let b=0;b<=6-a;b++) {
              const c = 6-a-b, at = f => (v[0][f]*a+v[1][f]*b+v[2][f]*c)/6;
              if (at("y") > top+.17 && at("y") < top+.95) points.push([at("x"),at("z")]);
            }
          }
        }
      }
      o.children.forEach(visit);
    })(scene);
    return points;
  }

  // Nothing solid within reach of the posts or on the way to them.
  function clearance(z) {
    const solid = solids(z), {turn, at} = POSTS[z];
    // Half the width of a Magpie, and of the Spindle in the middle of the row.
    at.forEach((post,i) => { const half = i === 1 ? .62 : .38; for (let k=0;k<=12;k++) {
      const [x,y] = [0,1].map(a => turn[a]+(post[a]-turn[a])*k/12);
      const d = solid.reduce((m,q) => Math.min(m,Math.hypot(q[0]-x,q[1]-y)),9);
      assert.ok(d > half,z+" machine "+d.toFixed(2)+" from something solid at "+[x,y]);
    } });
  }

  room.speed(1);
  for (const key of ["cluster","nas"]) {
    const down = {cluster:true,nas:true,[key]:false}, up = {cluster:true,nas:true}, zones = GRID[key], other = GRID[key === "nas" ? "cluster" : "nas"];
    send([{type:"health-failed",system:key}],down);
    if (relay) {
      for (let i=0;i<78;i++) tick(50);
      assert.ok(!signs().length && !outage.focus && zones.every(bright),"the outage showed before the voices");
    }
    tick(relay ? 100 : 50);
    assert.deepEqual(signs(),list(key),"wrong words");
    assert.ok(outage.focus,"the camera missed the news");
    const burst = new Set();
    let ready = 0, apart = 9, framed = false, high = 0, low = 9;
    for (let i=0;i<4000 && !(zones.every(z => grids.get(z).state === "out") && !raiders.length);i++) {
      i%200 === 199 ? poll() : tick(50);
      shooting();
      for (const z of zones) {
        const g = grids.get(z), here = grid(z).filter(r => !r.dying && !r.hit);   // one that is shot limps off through the others
        if (g.state === "failing") { high = Math.max(high,g.power); low = Math.min(low,g.power); assert.ok(g.hits < HITS); }
        // The picture catches up in the next frame.
        else if (burst.has(z)) assert.ok(dark(z),"lamps burning after they burst");
        else burst.add(z);
        ready = Math.max(ready,here.filter(r => r.arrived).length);
        here.forEach((a,j) => here.slice(j+1).forEach(b => { if (!a.march === !b.march && !a.rise && !b.rise) apart = Math.min(apart,a.r.position.distanceTo(b.r.position)); }));
      }
      // The mast head, the sign and all three posts share the picture, also when the
      // first machine puts the lamps out before the others are in place.
      if (!framed && outage.focus && zones.some(z => grid(z).some(r => r.arrived))) {
        for (let k=0;k<30;k++) { tick(50); shooting(); }
        // It may just have left a dark mast for the other one. Judge the picture when it is there.
        if (!outage.focus || outage.focus.at.distanceTo(target) > 1) continue;
        cam.updateMatrixWorld();
        const z = zones.find(q => assaults.lamp(q).distanceTo(target) < 5);
        assert.ok(z,"the camera looks elsewhere: "+target.toArray());
        const seen = [assaults.lamp(z),grids.get(z).sign.position,...POSTS[z].at.map(([x,y]) => new T.Vector3(x,grids.get(z).top,y))];
        for (const at of seen) { const p = at.clone().project(cam); assert.ok(Math.abs(p.x) < .92 && p.y < .86 && p.y > -.72,"out of the picture "+p.toArray()); }
        framed = true;
      }
      if (i === 700) assert.ok(other.every(bright),"the other grid lost its lamps");
    }
    assert.ok(framed,"no shot of the attack");
    assert.ok(ready >= 2,"the machines never stood together");
    assert.ok(apart > 1.13,"machines "+apart+" apart");
    assert.ok(high-low > .3,"the lamps never flickered");
    assert.ok(zones.every(dark) && !raiders.length);
    // The broken frame hangs. The one that is not hit keeps its place.
    for (const z of zones) assert.equal(grids.get(z).tilt,1);
    settle(300);
    assert.ok(zones.every(dark) && !raiders.length && !outage.focus,"the outage did not settle");

    zones.forEach(clearance);

    send([{type:"health-restored",system:key}],up);
    if (relay) { for (let i=0;i<78;i++) tick(50); assert.equal(signs().length,2); }
    tick(relay ? 100 : 50);
    assert.ok(!signs().length && zones.every(dark));
    const men = new Set();
    assert.ok(until(() => {
      for (const z of zones) {
        const g = grids.get(z);
        if (g.man) { men.add(z); assert.ok(g.state !== "mend" || dark(z),"lit before the work was done"); }
      }
      return zones.every(bright) && zones.every(z => !grids.get(z).man && !grids.get(z).tilt && grids.get(z).power === 1);
    }),"the lamps stayed dark");
    assert.equal(men.size,2);
    settle(200);
    assert.ok(!outage.focus && damage.figures.every(f => room.recovery.unit?.team?.men.includes(f)))   // the salvage crew may be at work;
  }
  assert.ok(shots > 60 && steep < -.5,"few aimed shots: "+shots+", "+steep);

  // The check recovers before a machine fires: nothing broke, nobody comes out.
  poll([{type:"health-failed",system:"cluster"}],{cluster:false,nas:true});
  settle(60);
  poll([],{cluster:true,nas:true}); tick(50);
  assert.ok(bright("core") && !grids.get("core").man && !grids.get("core").tilt);
  assert.ok(until(() => !raiders.length));
  // It fails again during the repair, and the engineer goes in.
  poll([],{cluster:false,nas:true});
  poll([],{cluster:true,nas:true});
  assert.ok(until(() => grids.get("core").man?.work > 2));
  poll([],{cluster:false,nas:true}); tick(50);
  assert.ok(dark("core") && damage.figures.length,"the engineer vanished");
  assert.ok(until(() => !damage.figures.length,200),"the engineer stayed out");
  assert.ok(dark("core"));
  // The machines withdraw in file when the reading goes missing mid-attack.
  poll([],{cluster:true,nas:true});
  assert.ok(until(() => bright("core") && bright("edge") && !damage.figures.length));
  poll([{type:"health-failed",system:"cluster"}],{cluster:false,nas:true});
  assert.ok(until(() => grid("core").filter(r => r.arrived).length > 1 && raiders.every(r => !r.dying)));
  poll([],{nas:true});
  let apart = 9;
  assert.ok(until(() => {
    const here = grid("core").filter(r => !r.sink && !r.dying);
    here.forEach((a,j) => here.slice(j+1).forEach(b => { apart = Math.min(apart,a.r.position.distanceTo(b.r.position)); }));
    return !raiders.length;
  }));
  assert.ok(apart > 1.13,"retreating machines "+apart+" apart");
  assert.ok(!signs().length);
  scene.add = add;
  // Full compounds leave the same strip free.
  crowd = all.flatMap(p => [1,2,3].map(i => ({...p,name:p.name+i})));
  poll([],{cluster:true,nas:true}); settle(300);
  Object.keys(POSTS).forEach(clearance);

  // Budget: everything this adds, in every compound at once.
  let triangles = 0, draws = 0;
  for (const name of ["Floodmast body","Floodhead body","Floodhead lamp","Switchgear body","Floodlight pool","Floodlight glow","Outage sparks","Tower doors"]) {
    const m = mesh(name); draws++;
    triangles += (m.geometry.index?.count ?? m.geometry.attributes.position.count)/3*m.count;
  }
  if (tv) assert.ok(triangles < 9000 && draws < 9,"over budget: "+triangles);
  assert.ok(frames.count === outage.masts.length);
  console.log(`Outages: ${shots} shots on the lamps, light follows the reading, ${Math.round(triangles)} triangles in ${draws} draws.`);
}
