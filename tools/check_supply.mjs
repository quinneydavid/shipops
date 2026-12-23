// Run in check_scene's Three.js context with the actual GLB and mixer.
import assert from "node:assert/strict";

export function checkSupply(three, game, room, projects, tv) {
  const { supply, nodes, harvesters } = room;
  const g = supply.vault.g;
  const { Box3 } = three;
  const drum = g.getObjectByName("Drum"), carriage = g.getObjectByName("Carriage");
  assert.ok(drum && carriage);
  const bounds = new Box3().setFromObject(g);
  assert.ok(!bounds.intersectsBox(new Box3().setFromObject(harvesters.bays.local.g)));
  assert.ok(bounds.min.z > 21 && bounds.min.x > -23 && bounds.max.x < -16);
  const project = projects[0].name;
  const delivery = {id:"vault.1", type:"vault-open", project};
  const node = nodes.get(project);
  const tick = (dt, selected) => supply.update(dt, performance.now(), nodes, selected);
  const feed = (events, login, vault) => game.update(projects.map(p => p.name === project ?
    {...p,login} : p), events, {health:{vault}});
  feed([], "ok", true);
  tick(1);
  assert.equal(supply.active, false);
  assert.equal(supply.line.visible, false);
  feed([delivery], "ok", true);
  for (let i = 0; i < 90; i++) {
    tick(1/30);
    // Never try to move the cassette through the steel door.
    if (carriage.position.z > .93) assert.ok(drum.position.x < -2.7);
  }
  assert.ok(supply.active && drum.position.x < -3 && carriage.position.z > 2.5);
  feed([delivery], "ok", true);
  for (let i = 0; i < 100; i++) tick(1/30);
  assert.equal(supply.active, false);
  assert.ok(Math.abs(drum.position.x) < .001 && carriage.position.z < 0);
  feed([delivery], "unknown", false);
  tick(1, node);
  assert.equal(supply.active, false);
  assert.equal(supply.vault.status, "Check failed");
  assert.equal(supply.line.visible, false);
  function checkLink(type, login, hex) {
    feed([{id:type, type, project}], login, true);
    tick(.1);
    assert.equal(supply.notice, node);
    assert.ok(supply.line.visible);
    assert.equal(supply.line.material.color.getHex(), hex);
    return supply.line.geometry.drawRange.count;
  }
  const full = checkLink("login-expiring", "renew_soon", 0xffb121);
  assert.ok(checkLink("login", "wrong_auth", 0xff3725) < full);
  assert.equal(checkLink("login-restored", "ok", 0x48ffcc), full);
  supply.update(.1, performance.now()+8000, nodes, null);
  assert.equal(supply.line.visible, false);
  feed([], "unreachable", false);
  tick(1, node);
  assert.equal(supply.line.visible, false);
  feed([], "needs_login", true);
  tick(.1, node);
  assert.equal(supply.line.material.color.getHex(), 0xff3725);
  feed([{...delivery, id:"vault.2"}], "needs_login", true);
  tick(3);
  assert.ok(supply.active);
  supply.update(.1, performance.now()+46000, nodes, node);
  assert.ok(!supply.active && !supply.line.visible);
  assert.ok(Math.abs(drum.position.x) < .001 && carriage.position.z < 0);
  if (!tv) {
    room.openPanel(supply.vault);
    assert.ok(room.target.equals(supply.vault.center));
  }
  game.update(projects);
}

// Drive the delayed TV through the same polls as the desktop. A lost
// login is independent of the quota, API limit, vault and local GPU.
export function checkLoginHold(game, room, projects, panel, controls, advance) {
  let now = Math.ceil(Date.now()/1000)+1;
  Date.now = () => now*1000;
  const order = controls.find(c => c.textContent.startsWith("Needs you"));
  const spoken = [];
  room.sound.speak = text => spoken.push(text);
  const p = {...projects[0],provider:"claude",harness:"claude",agents:2,agents_waiting:0,
    needs_count:0,prs_waiting:0,dispatches:[],pressure:"normal",quota_at:now,
    quota:{five_hour:{used_percentage:35,resets_at:now+500}}};
  const local = {...projects[1],provider:"local",local_available:true,agents:2,agents_waiting:0,
    needs_count:0,prs_waiting:0,dispatches:[]};
  const poll = (patch, type) => {
    game.update([{...p,...patch},local],type ? [{project:p.name,type,id:String(now)}] : []);
    now += 4;
    advance(4000);
  };
  poll({login:"renew_soon"});
  const n = room.nodes.get(p.name);
  const drone = n.workers.children[0], station = n.workers.children[1].userData.panel;
  room.openPanel(n);
  assert.ok(order.hidden && n.crew.mode === "work");
  poll({login:"needs_login",login_valid_until:now+6});
  // Advance the crew and its Blender animation mixer together.
  for (let i=0;i<60;i++) advance(1000/30);
  assert.equal(n.crew.mode,"stop");
  assert.ok(drone.position.y < -.21 && station.colour === 0xff2110);
  assert.equal(room.nodes.get(local.name).crew.mode,"work");
  assert.equal(room.harvesters.bays.claude.amount,.65);
  assert.match(panel.innerHTML,/Reconnect the subscription/);
  assert.match(panel.innerHTML,/Agent sessions<\/dt><dd>2/);
  assert.match(panel.innerHTML,/Sign in required/);
  assert.match(panel.innerHTML,/Pending setup steps<\/dt><dd>0/);
  assert.doesNotMatch(panel.innerHTML,/Agents working|needs_login/);
  assert.ok(!order.hidden && order.textContent === "Needs you · 1");
  now += 3;
  advance(3000);
  assert.equal(n.crew.mode,"unknown");
  assert.ok(!n.link && order.hidden && station.colour === 0);
  assert.doesNotMatch(panel.innerHTML,/Reconnect the subscription/);
  poll({login:undefined,rate_limited:false},"vault-open");
  assert.equal(n.crew.mode,"unknown");
  poll({login:"wrong_auth",prs_waiting:1,rate_limited:true});
  assert.match(panel.innerHTML,/Wrong sign-in method/);
  assert.match(n.decision,/approval/);
  assert.equal(order.textContent,"Needs you · 1");
  poll({login:"ok",rate_limited:true},"login-restored");
  assert.equal(n.crew.mode,"stop");
  assert.ok(order.hidden);
  assert.ok(spoken.some(line=>/login restored/i.test(line)));
  assert.ok(!spoken.some(line=>/traffic can resume/i.test(line)));
  poll({login:"needs_login",rate_limited:false},"limit-cleared");
  assert.equal(n.crew.mode,"stop");
  poll({login:"renew_soon"});
  assert.equal(n.crew.mode,"work");
  assert.ok(order.hidden && !room.harvesters.active);
  console.log("Login cut, independent limit, expiry, owner action and reconnection passed.");
}
