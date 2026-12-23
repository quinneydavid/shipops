// node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --assaults
import assert from "node:assert/strict";

// An outage, a blocked scan, a low quota and an expiring login each send
// machines for a new event only, and each lets go when its reading does.
export function checkAssaults(T, game, room, module, scene, relay, advance) {
  const {assaults, raiders, nodes, world, harvesters, target} = room;
  const {WAVE, GATHER, ADVANCE, FORWARD, FALLBACK, LOOKOUTS} = module;
  let now = Date.now()+1000, id = 0;
  Date.now = () => now;
  room.speed(4);
  const tick = ms => { now += ms; advance(ms); };
  const well = {name:"Core",runs_on:"core",state:"active",power:"ON",stage:"Building",load:1,busyness:"light",login:"ok",provider:"claude"};
  const all = [well,{...well,name:"Edge",runs_on:"edge"},{...well,name:"Yard",runs_on:"none"},{...well,name:"Lab",runs_on:"vm-only"}];
  let list = all, health = {cluster:true,nas:true,gate:true,vault:true};
  function poll(next = list, events = [], state = health) {
    list = next; health = state;
    game.update(list.map(p => ({...p,probe_at:now/1000})),events.map(e => ({id:"assault-"+(++id),...e})),{health});
    tick(relay ? 4000 : 50);
  }
  function until(done, limit = 3000) {
    for (let i=0;i<limit;i++) {
      if (done()) return true;
      if (i%200 === 199) poll(); else tick(50);
    }
    return !!done();
  }
  const settle = n => until(() => false,n);
  const patch = (name, change) => all.map(p => p.name === name ? {...p,...change} : p);
  const party = key => assaults.machines.filter(m => m.party === assaults.parties[key]);
  const quiet = () => !raiders.length && !assaults.count && !assaults.sneak;
  const box = o => { o.updateWorldMatrix(true,true); return new T.Box3().setFromObject(o,true); };
  const near = (at, [x,z], d = .1) => Math.hypot(at.x-x,at.z-z) < d;

  // Everything already wrong when the page opens. State shows, nobody marches.
  const bad = all.map(p => ({...p,pressure:"critical",login:"renew_soon"}));
  poll(bad,[],{cluster:false,nas:false});
  settle(500);
  assert.ok(quiet(),"an old reading sent machines");
  assert.ok(assaults.emergency && assaults.halos.every(h => h.visible),"a current emergency showed no alarm");
  assert.ok(assaults.guards.every(g => near(g.at,FALLBACK[g.i])),"guards replayed their retreat");
  poll(all,[],{cluster:true,nas:true});
  assert.ok(until(() => assaults.guards.every(g => !g.moving && near(g.at,FORWARD[g.i]))),"guards never returned");
  assert.ok(until(() => [...nodes.values()].every(n => !n.mech)),"defenders stayed on alert");
  assert.ok(assaults.halos.every(h => !h.visible));

  // One outage: the bases on that grid, a finite wave, aimed at the floodlight.
  const cut = {cluster:false,nas:true};
  poll(all,[{type:"health-failed",system:"cluster"}],cut);
  const seen = new Set(), zones = new Set();
  const count = () => { for (const r of raiders) { seen.add(r); zones.add(r.n.zone); } return seen.size === 2*WAVE && !raiders.length; };
  assert.ok(until(count,9000),"the assault did not finish: "+seen.size);
  assert.deepEqual([...zones].sort(),["core","edge"]);
  for (const r of seen) assert.ok(r.why === "grid" && r.arrived,"wrong attackers");
  assert.ok(!assaults.emergency && assaults.halos.filter(h => h.visible).length === 4);
  settle(500);
  assert.ok(!raiders.length,"an outage kept sending machines");
  for (const zone of ["core","edge","yard","lab"]) {
    const at = assaults.lamp(zone);
    assert.ok(Math.hypot(at.x-world.gates[zone].x,at.z-world.gates[zone].z) < 13,"lamp out of reach at "+zone);
  }

  // Two systems at once: alarm everywhere and a Sentinel out at every base.
  poll(all,[{type:"health-failed",system:"nas"}],{cluster:false,nas:false});
  assert.ok(assaults.emergency && assaults.halos.every(h => h.visible));
  assert.ok(until(() => [...nodes.values()].every(n => n.mech)),"defenders ignored the emergency");
  assert.ok(until(() => raiders.length > 0));
  poll(all,[{type:"health-restored",system:"nas"},{type:"health-restored",system:"cluster"}],{cluster:true,nas:true});
  assert.ok(raiders.every(r => r.withdrawing || r.dying),"machines fought on after the recovery");
  assert.ok(until(() => !raiders.length && [...nodes.values()].every(n => !n.mech)));
  // A check that goes missing is not an outage either.
  poll(all,[{type:"health-failed",system:"cluster"}],cut);
  assert.ok(until(() => raiders.length > 0));
  poll(all,[],{});
  assert.ok(raiders.every(r => r.withdrawing || r.dying));
  assert.ok(until(() => !raiders.length));
  settle(300);
  assert.ok(quiet());

  // The infiltrator is alone, low, and falls outside the gate.
  health = {cluster:true,nas:true};
  poll(all,[{type:"scan-blocked",project:"Core"}]);
  assert.ok(until(() => assaults.sneak?.c),"nobody tried the gate");
  const sneak = assaults.sneak, at = sneak.c.root.position, gate = world.gates.core, line = -4.75;
  assert.ok(sneak.c.root.scale.y < .7 && raiders.length === 0);
  let deepest = 9;
  assert.ok(until(() => { deepest = Math.min(deepest,at.z-line); return sneak.caught; },400),"never caught");
  assert.ok(until(() => !assaults.sneak,400),"the wreck stayed");
  assert.ok(deepest > .6 && Math.abs(at.x-gate.x) < 1,"it got through the gate: "+deepest);
  settle(200);
  assert.ok(quiet());
  poll(all,[{type:"scan-blocked",project:"Core"},{type:"scan-blocked",project:"Edge"}]);
  assert.ok(until(() => assaults.sneak?.c));
  poll(patch("Core",{power:"OFF"}));
  assert.ok(!assaults.sneak || assaults.sneak.caught,"it stalked a base that is off");
  assert.ok(until(quiet));

  // Low tokens: machines gather by the exchange and nobody fires.
  const low = patch("Core",{pressure:"low"}), dry = patch("Core",{pressure:"critical"});
  poll(low,[{type:"tokens-low",project:"Core"}]);
  assert.ok(until(() => party("tokens").length === 3 && party("tokens").every(m => m.state === "post")),"nobody gathered");
  for (const m of party("tokens")) assert.ok(near(m.r.position,GATHER[m.i]));
  assert.ok(assaults.guards.every(g => near(g.at,FORWARD[g.i])) && !raiders.length);

  function clearances(points, half) {
    scene.updateMatrixWorld(true);
    const {bays, plant} = harvesters;
    for (const [x,z] of points) {
      const y = world.heightAt(x,z);
      assert.ok(Math.abs(world.heightAt(x+.4,z)-y) < .2 && Math.abs(world.heightAt(x,z+.4)-y) < .2,"uneven post "+[x,z]);
      const b = new T.Box3(new T.Vector3(x-half,y+.05,z-half),new T.Vector3(x+half,y+.6,z+half));
      for (const o of [bays.claude.g,bays.local.g,plant.g,room.supply.vault.g]) assert.ok(!box(o).intersectsBox(b),"post inside a building "+[x,z]);
      for (const [cx,cz,w,d] of world.chart.roads) assert.ok(Math.abs(x-cx) > w/2+half || Math.abs(z-cz) > d/2+half,"post on a road "+[x,z]);
      for (const path of world.chart.tracks) for (let i=1;i<path.length;i++) {
        const [ax,az] = path[i-1], [bx,bz] = path[i], dx = bx-ax, dz = bz-az;
        const t = Math.max(0,Math.min(1,((x-ax)*dx+(z-az)*dz)/(dx*dx+dz*dz)));
        assert.ok(Math.hypot(x-ax-dx*t,z-az-dz*t) > 1.2+half,"post on the Bison track "+[x,z]);
      }
    }
  }
  clearances([...GATHER,...ADVANCE],.42);
  clearances([...FORWARD,...FALLBACK],.2);
  clearances(LOOKOUTS,.8);

  // Critical: the soldiers pull back and the machines take their line.
  poll(dry,[{type:"tokens-critical",project:"Core"}]);
  assert.ok(until(() => assaults.guards.every(g => !g.moving && near(g.at,FALLBACK[g.i])) &&
    party("tokens").every(m => m.state === "post" && near(m.r.position,ADVANCE[m.i]))),"nobody pulled back");
  assert.ok(party("tokens").length === 3);
  assert.ok(until(() => raiders.some(r => r.why === "tokens")),"the token raid went missing");
  poll(all,[{type:"quota-reset",project:"Core"}]);
  assert.ok(party("tokens").every(m => m.state === "leave" || m.state === "sink"));
  assert.ok(until(() => quiet() && assaults.guards.every(g => near(g.at,FORWARD[g.i]))),"the gathering outlived the shortage");
  // An unknown quota ends it too. A local model has no tokens to take.
  poll(low,[{type:"tokens-low",project:"Core"}]);
  assert.ok(until(() => party("tokens").length));
  poll(all);
  assert.ok(until(quiet));
  poll(patch("Core",{pressure:"low",provider:"local"}),[{type:"tokens-low",project:"Core"}]);
  settle(200);
  assert.ok(quiet());

  // Expiring logins: a scout each by the vault, two at most.
  const ending = p => ({...p,login:"renew_soon"}), soon = p => ({type:"login-expiring",project:p.name});
  poll([ending(all[0]),...all.slice(1)],[soon(all[0])]);
  assert.ok(until(() => party("renewal").length === 1 && party("renewal")[0].state === "post"),"no scout");
  settle(200);
  assert.equal(party("renewal").length,1);
  poll(all.map(ending),all.slice(1).map(soon));
  assert.ok(until(() => party("renewal").length === 2 && party("renewal").every(m => m.state === "post")));
  settle(200);
  assert.ok(party("renewal").length === 2 && !raiders.length);
  // The login check itself expires.
  poll(all.map(p => { const {login,...rest} = p; return rest; }));
  assert.ok(until(quiet),"scouts outlived the reading");
  settle(200);

  // A stalled feed freezes the picture and calls off what was still to come.
  globalThis.__shipopsPreview = false;
  poll(all,[{type:"scan-blocked",project:"Core"}]);
  poll(all,[{type:"health-failed",system:"cluster"}],cut);
  for (let i=0;i<20;i++) tick(5000);
  assert.ok(game.stale && !assaults.sneak);
  poll(all,[],cut);
  for (let i=0;i<60;i++) tick(50);
  assert.ok(Object.values(assaults.left).every(n => !n),"a stalled feed kept its orders");
  assert.ok(target);
  console.log("Grid assaults, the infiltrator, token gatherings and login scouts follow new events and current readings.");
}
