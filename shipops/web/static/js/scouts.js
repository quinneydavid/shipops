// A Claude login that is lost. The machines send one scout for each new loss,
// and the gate sees it off. After that only a lit board at the base says so,
// for as long as the reading does.
// A loss is new when this page saw a working login before it. A page that opens
// on a lost login, or a feed that comes back with one, shows the board alone.
import * as THREE from "/static/vendor/three.module.min.js";
import { loginCut, probeDeadline } from "/static/js/fielddesk.js";
import { baseOffline } from "/static/js/operations.js";

export const PATIENCE = 120;       // seconds a scout waits for a free gate before it stays home
export const SCOUT = { creep: 1.2, stay: 14, hp: 12 };   // pace on the ramp, longest time under fire, armour
// On the ground behind the hall and the silo, in lot units. The board looks over both.
const POST = [2.5, -2.6], RISE = 2.36, W = 2, H = .96, LIMIT = 96;

function boardFace() {
  const c = document.createElement("canvas"), x = c.getContext("2d");
  c.width = 512; c.height = 246;
  x.fillStyle = "#c9190b"; x.fillRect(0, 0, 512, 246);
  x.strokeStyle = "#ffe9d2"; x.lineWidth = 9; x.strokeRect(14, 14, 484, 218);
  x.fillStyle = "#fff6ea"; x.textAlign = "center"; x.textBaseline = "middle";
  x.font = "bold 98px system-ui, sans-serif";
  x.fillText("LOGIN", 256, 76, 440); x.fillText("NEEDED", 256, 172, 440);
  const map = new THREE.CanvasTexture(c);
  map.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 4;
  return map;
}

export function createScouts(scene, { low }) {
  const last = new Map();          // project -> was its last confirmed login lost
  let nodes = new Map();

  // --- the boards: one mesh for all faces and one for all posts ---
  const rim = new THREE.MeshStandardMaterial({ color: 0x24282a, roughness: .7, metalness: .4 });
  const lit = new THREE.MeshBasicMaterial({ map: boardFace(), toneMapped: false });
  const boards = new THREE.InstancedMesh(new THREE.BoxGeometry(W, H, .09).translate(0, H / 2, 0), [rim, rim, rim, rim, lit, lit], LIMIT);
  const posts = new THREE.InstancedMesh(new THREE.BoxGeometry(.075, 1, .075).translate(0, .5, 0), rim, LIMIT);
  boards.name = "Login board"; posts.name = "Login board post";
  for (const mesh of [boards, posts]) {
    mesh.count = 0; mesh.visible = false; mesh.frustumCulled = false; mesh.castShadow = !low;
    mesh.raycast = () => {};
    scene.add(mesh);
  }
  const signs = [], pose = new THREE.Object3D();
  let size = 1, expires = Infinity;
  function draw() {
    signs.forEach(({ n }, i) => {
      const s = n.g.scale.x, k = s / .58;
      pose.position.set(POST[0], 0, POST[1]).multiplyScalar(s).add(n.g.position);
      pose.rotation.set(0, Math.PI / 4, 0);   // towards the usual camera, readable from behind as well
      pose.scale.set(k, RISE * s + .1, k); pose.updateMatrix();
      posts.setMatrixAt(i, pose.matrix);
      pose.position.y += RISE * s;
      pose.scale.setScalar(k * size); pose.updateMatrix();
      boards.setMatrixAt(i, pose.matrix);
    });
    for (const mesh of [boards, posts]) {
      mesh.count = signs.length;
      mesh.visible = signs.length > 0;
      mesh.instanceMatrix.needsUpdate = true;
    }
  }
  function post(at) {
    signs.length = 0;
    expires = Infinity;
    for (const n of nodes.values()) {
      const until = Math.min(n.p.login_valid_until ?? Infinity, probeDeadline(n.p.probe_at));
      if (!loginCut(n.p) || at >= until || signs.length === LIMIT) continue;
      signs.push({ n });
      expires = Math.min(expires, until);
    }
    draw();
  }

  // Runs on polls and whenever a displayed reading expires.
  function review(bases) {
    nodes = bases;
    for (const name of last.keys()) if (!nodes.has(name)) last.delete(name);
    for (const [name, n] of nodes) {
      const cut = loginCut(n.p), away = baseOffline(n.p);
      if (cut) {
        if (last.get(name) === false && !away) n.scout = PATIENCE;
        last.set(name, true);
      } else if (n.p.login === "ok" || n.p.login === "renew_soon") last.set(name, false);
      if (!cut || away) n.scout = 0;
    }
    post(Date.now() / 1000);
  }
  function update(dt, zoom) {
    for (const n of nodes.values()) if (n.scout > 0) n.scout = Math.max(0, n.scout - dt);
    // A little larger in the wide shots, but never as wide as a lot.
    const k = THREE.MathUtils.clamp(zoom / 9, .8, 1.6);
    if (Math.abs(k - size) > .01) { size = k; if (signs.length) draw(); }
  }
  return {
    review, update, signs, boards, posts,
    // The feed has stalled: nobody sets out, and what comes back later is no news.
    hold() { last.clear(); for (const n of nodes.values()) n.scout = 0; },
    // The picture is frozen, but a board may not outlive its reading.
    expire(at) { if (at >= expires) post(at); },
  };
}

// What the field desk calls when a scout is seen at the gate.
export const alarm = label => "Contact at the gate, " + label.toLowerCase().replace(/\b[a-z]/g, c => c.toUpperCase()) + ". Guards, open fire.";
