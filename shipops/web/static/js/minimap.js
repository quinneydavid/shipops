// North is -Z. Use the same scale on both axes, including the dirt tracks.
// The bottom strip is reserved for the key.
import { LOT } from "/static/js/lots.js";
import { baseOffline } from "/static/js/operations.js";
import { stoppage } from "/static/js/supply.js";

const W = 420, H = 300, KEY = 266;
let SCALE = 4.85, left0 = 226, top0 = 119;
const east = x => left0 + x*SCALE;
const south = z => top0 + z*SCALE;
// Fit every base, from the front line in the west to the last forward base.
export function chartFrame(zones) {
  const all = Object.values(zones), west = -67;
  const right = Math.max(41, ...all.map(q => q.x + q.w/2 + 2)), north = Math.min(...all.map(q => q.z - q.d/2)) - 5;
  const bottom = Math.max(30, ...all.map(q => q.z + q.d/2 + 5));
  const scale = Math.min(4.85, W/(right - west), KEY/(bottom - north));
  return { scale, left: (W - scale*(right - west))/2 - west*scale, top: (KEY - scale*(bottom - north))/2 - north*scale };
}
const ink = "#081719", stop = "#ff7662", quota = "#ffbb4f", pending = "#9ed8fa";

function terrain(c, world, zones) {
  const {roads, tracks, bridge, river, harbour} = world.chart;
  c.fillStyle = "#0e2022";
  c.fillRect(0,0,W,H);
  c.fillStyle = "#172f30";
  for (let x=0; x<W; x+=32) c.fillRect(x,0,1,H);
  for (let y=0; y<H; y+=32) c.fillRect(0,y,W,1);
  c.fillStyle = "#194c62";
  c.fillRect(east(river-3.25),0,6.5*SCALE,H);
  c.fillStyle = "#335055";
  c.fillRect(east(harbour.x0),south(harbour.z0),(harbour.x1-harbour.x0)*SCALE,(harbour.z1-harbour.z0)*SCALE);
  c.fillStyle = "#536563";
  for (const [x,z,w,d] of roads) c.fillRect(east(x-w/2),south(z-d/2),w*SCALE,d*SCALE);
  c.strokeStyle = "#998868";
  c.lineWidth = 6;
  for (const path of tracks) {
    c.beginPath();
    for (const [x,z] of path) c.lineTo(east(x),south(z));
    c.stroke();
  }
  const [[left,z],[right]] = bridge;
  c.fillStyle = "#899b9a";
  c.fillRect(east(left),south(z)-5,(right-left)*SCALE,10);
  c.fillStyle = ink;
  c.fillRect(east(left),south(z)-2,(right-left)*SCALE,4);
  c.font = "bold 17px system-ui";
  c.textAlign = "center";
  for (const [key,zone] of Object.entries(zones)) {
    const x = east(zone.x-zone.w/2), y = south(zone.z-zone.d/2);
    const w = zone.w*SCALE, d = zone.d*SCALE;
    c.fillStyle = "#23403f";
    c.fillRect(x,y,w,d);
    c.strokeStyle = "#557674";
    c.lineWidth = 2;
    c.strokeRect(x,y,w,d);
    const gate = world.gates[key];
    c.fillStyle = "#78928c";
    c.fillRect(east(gate.x)-4,south(gate.z)-(zone.z>0 ? 19 : 0),8,19);
    c.fillStyle = "#b6ceca";
    c.fillText(zone.forward ? "FWD " + zone.label.split(" ").pop() : key.toUpperCase(),east(zone.x),zone.z>0 ? y+d+19 : y-6);
  }
  for (const [key,p] of Object.entries(world.fields)) {
    const local = key === "local";
    c.fillStyle = local ? "#8cccff" : "#ffca79";
    c.fillRect(east(p.x)-6,south(p.z)-6,12,12);
    c.fillText(local ? "GPU" : "EX",east(p.x)-33,south(p.z)+6);
  }
}

function marker(c,x,y,colour) {
  c.beginPath();
  if (colour === stop) {
    c.moveTo(x-6,y-6); c.lineTo(x+6,y+6);
    c.moveTo(x-6,y+6); c.lineTo(x+6,y-6);
    c.strokeStyle = ink; c.lineWidth = 9; c.stroke();
    c.strokeStyle = stop; c.lineWidth = 5; c.stroke();
    return;
  }
  if (colour === quota) {
    c.moveTo(x,y-9); c.lineTo(x+9,y); c.lineTo(x,y+9); c.lineTo(x-9,y);
    c.closePath();
  } else c.arc(x,y,6,0,2*Math.PI);
  c.fillStyle = colour === pending ? ink : colour;
  c.fill();
  c.strokeStyle = colour === pending ? pending : ink;
  c.lineWidth = 3; c.stroke();
}

function project(c,n) {
  const p = n.p, x = east(n.g.position.x), y = south(n.g.position.z);
  const offline = baseOffline(p);
  const colour = offline ? "#778787" : stoppage(p) ? stop : n.crew.held ? pending :
    p.pressure === "low" || p.pressure === "critical" ? quota :
    p.owner_tone === "violet" ? "#beabff" : "#66ead1";
  // Smaller lots also need smaller marks. Keep the complete outline
  // inside the spacing from the same layout used by the buildings.
  const size = Math.min(1, n.g.scale.x*SCALE*Math.min(LOT.width,LOT.depth)/26);
  c.save();
  c.translate(x,y);
  c.scale(size,size);
  marker(c,0,0,colour);
  if (!offline && p.busyness === "overloaded") {
    c.strokeStyle = "#ff5945"; c.lineWidth = 3;
    c.strokeRect(-11,-11,22,22);
  }
  c.restore();
}

// Intersect the corners of the orthographic view with the horizontal
// plane through its target. Tilt stretches the footprint along the look axis.
function footprint(c,{cam,target}) {
  if (cam.isPerspectiveCamera) {
    // A close-up: where the lens stands and the way it looks.
    const x = east(cam.position.x), y = south(cam.position.z), a = Math.atan2(target.z-cam.position.z,target.x-cam.position.x);
    c.beginPath(); c.moveTo(x,y); c.arc(x,y,26,a-.5,a+.5); c.closePath();
    c.fillStyle = "#ffffff55"; c.fill();
    c.strokeStyle = "#ffffffcc"; c.lineWidth = 2; c.stroke();
    return;
  }
  const dx = cam.position.x-target.x, dz = cam.position.z-target.z;
  const height = cam.position.y-target.y, run = Math.hypot(dx,dz);
  if (height <= 0 || !run) return;
  const across = SCALE*cam.right/run;
  const along = SCALE*cam.top*Math.hypot(height,run)/(height*run);
  const x = east(target.x), y = south(target.z);
  c.beginPath();
  c.moveTo(x-dz*across-dx*along,y+dx*across-dz*along);
  c.lineTo(x+dz*across-dx*along,y-dx*across-dz*along);
  c.lineTo(x+dz*across+dx*along,y-dx*across+dz*along);
  c.lineTo(x-dz*across+dx*along,y+dx*across+dz*along);
  c.closePath();
  c.strokeStyle = "#ffffffcc"; c.lineWidth = 2; c.stroke();
}

function bison(c, pin) {
  const trip = pin.bay.rig?.trip;
  pin.trip = null;
  const g = trip?.m?.g;
  if (!g?.visible) return;
  const x = east(g.position.x), y = south(g.position.z);
  pin.x = x; pin.y = y;
  if (!trip.retiring) pin.trip = trip;
  const dx = Math.sin(g.rotation.y), dy = Math.cos(g.rotation.y);
  c.beginPath();
  c.moveTo(x+dx*12,y+dy*12);
  c.lineTo(x-dx*9+dy*9,y-dy*9-dx*9);
  c.lineTo(x-dx*5,y-dy*5);
  c.lineTo(x-dx*9-dy*9,y-dy*9+dx*9);
  c.closePath();
  c.strokeStyle = ink; c.lineWidth = 4; c.stroke();
  c.fillStyle = "#fff4bc"; c.fill();
}

export function createMinimap(el,{world,frontline,wire,zones,nodes,bays,eye,select}) {
  ({ scale: SCALE, left: left0, top: top0 } = world.chart.frame = chartFrame(zones));
  const mini = document.createElement("canvas"), chart = document.createElement("canvas");
  mini.width = chart.width = W;
  mini.height = chart.height = H;
  mini.className = "bc-mini";
  mini.setAttribute("role","img");
  mini.setAttribute("aria-label","Supply map showing project status, Bison positions and the camera view");
  mini.hidden = true;
  el.appendChild(mini);
  const c = mini.getContext("2d"), background = chart.getContext("2d");
  const pins = [{bay:bays.claude}, {bay:bays.local}];
  let next = 0;
  if (select) {
    function pick(e) {
      if (mini.hidden || !next) return;
      const x = e.offsetX*W/mini.clientWidth, y = e.offsetY*H/mini.clientHeight;
      if (y >= KEY) return;
      // Hit the arrow where it was drawn, even between samples. A reused
      // rig must never send the camera to its next customer.
      for (const pin of pins) {
        if (pin.trip && (pin.x-x)**2+(pin.y-y)**2 < 12**2) {
          const h = pin.trip;
          return h === pin.bay.rig?.trip && h.node && h.m?.g.visible ? h : null;
        }
      }
      let nearest, distance = 16*16;
      for (const n of nodes.values()) {
        const dx = east(n.g.position.x)-x, dy = south(n.g.position.z)-y;
        const d = dx*dx+dy*dy;
        if (d < distance) { nearest = n; distance = d; }
      }
      return nearest;
    }
    mini.onpointermove = e => {
      const hit = pick(e);
      mini.style.cursor = hit ? "pointer" : "";
      mini.title = hit ? (hit.bay ? "Follow Bison · " : "Inspect · ")+hit.p.name : "";
    };
    mini.onclick = e => {
      const hit = pick(e);
      if (hit) select(hit);
    };
  }
  // Rebuild the chart only when readings or lots change. Sample vehicle
  // positions at 5 Hz without scanning the project list on every frame.
  function sync() {
    terrain(background,world,zones);
    for (const n of nodes.values()) project(background,n);
    background.fillStyle = ink;
    background.fillRect(0,KEY,W,H-KEY);
    marker(background,22,283,stop); marker(background,140,283,quota); marker(background,282,283,pending);
    background.textAlign = "left";
    background.font = "600 18px system-ui";
    background.fillStyle = "#e0efee";
    background.fillText("Halted",40,289); background.fillText("Low",158,289); background.fillText("Pending",300,289);
    next = 0;
  }
  function draw(now) {
    if (now < next) return;
    next = now+200;
    c.drawImage(chart,0,0);
    c.save();
    c.beginPath(); c.rect(0,0,W,KEY); c.clip();
    footprint(c,eye);
    for (let i=0; i<pins.length; i++) bison(c,pins[i]);
    frontline?.chart(c,east,south);
    wire?.chart?.(c,east,south);
    c.restore();
    if (mini.hidden) mini.hidden = false;
  }
  function hold() {
    mini.hidden = true;
    mini.title = "";
    mini.style.cursor = "";
    c.clearRect(0,0,W,H);
  }
  return {sync,draw,hold};
}
