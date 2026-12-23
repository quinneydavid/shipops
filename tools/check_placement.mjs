// Triangle-level clearance checks in the loaded demo. This detects penetrations
// between groups, not coplanar faces or every possible movement between frames.
import assert from "node:assert/strict";
import { LOT } from "../shipops/web/static/js/lots.js";

export function checkPlacement(T, mounted, zones, {nodes, world, harvesters, workshops}) {
  const {Vector3:V, Box3:B, Triangle:Tr, Ray} = T;
  const f=v=>v.toArray().map(x=>x.toFixed(2)).join(',');
  const bbox=obj=> {const b=new B(); obj.traverseVisible(m=>{if(m.isMesh&&!m.material?.transparent) b.union(new B().setFromObject(m,true))});return b};
  mounted.updateMatrixWorld(true);
  // First non-coplanar penetration of each pair of objects, both edge directions.
  // Static opaque triangles only. The lift clearance envelope is a simple box.
  // A shared edge or one fully enclosed body may have no triangle crossings.
  const ray = new Ray(), d=new V(), p=new V();
  function cross(a,b) {
   if(!a.box.intersectsBox(b.box)) return false;
   for(let test=0;test<2;test++){
     let x=test?a:b,y=test?b:a;
     for (const [u,v] of [[x.a,x.b],[x.b,x.c],[x.c,x.a]]) {
      d.subVectors(v,u);
      const len=d.length();
      if(len<1e-7)continue;
      ray.set(u,d.normalize());
      if (ray.intersectTriangle(y.a,y.b,y.c,false,p)&&p.distanceTo(u)<len-.001&&p.distanceTo(u)>.001)return true;
     }
   }
   return false;
  }
  function faces(obj, name) {
   let out=[]; obj.traverseVisible(m=>{
    if(m.isSkinnedMesh||!m.isMesh||m.material?.transparent||m.isInstancedMesh)return;
    let g=m.geometry, pos=g.attributes.position;
    if(!pos)return;
    let v=(i)=>new V().fromBufferAttribute(pos,g.index?g.index.getX(i):i).applyMatrix4(m.matrixWorld);
    for(let i=0;i<(g.index||pos).count;i+=3) {
      let t=new Tr(v(i),v(i+1),v(i+2)); t.box=new B().setFromPoints([t.a,t.b,t.c]); t.m=m;out.push(t);
    }
   }); return {name, box:bbox(obj), out};
  }
  // Test the whole buildable strip, including vacant lots. Project the
  // loaded Blender asphalt and ramps onto the ground so a raised slab
  // cannot conceal a road passing underneath a future building.
  const roads = [];
  mounted.traverseVisible(m => {
    if (m.isMesh && (m.name === "Carriageway" || m.name === "Grade")) roads.push(faces(m,m.name));
  });
  assert.equal(roads.filter(r=>r.name==="Carriageway").length,1);
  assert.equal(roads.filter(r=>r.name==="Grade").length,Object.keys(zones).length);
  for (const [key,zone] of Object.entries(zones)) {
    const gate = world.gates[key].x;
    const x = zone.w/2-LOT.inset, z = zone.d/2-LOT.inset;
    for (const [left,right] of [[zone.x-x,gate-LOT.lane],[gate+LOT.lane,zone.x+x]]) {
      const strip = new B(new V(left,-10,zone.z-z),new V(right,10,zone.z+z));
      for (const road of roads) {
        assert.ok(road.out.length);
        assert.ok(!road.out.some(t=>strip.intersectsTriangle(t)),key+" building strip crosses "+road.name);
      }
    }
  }
  function check(a,b,y=-1e6) {
   let overlap=a.box.clone().intersect(b.box); overlap.min.y=Math.max(overlap.min.y,y+.032); if(overlap.isEmpty())return;
   let aa=a.out.filter(t=>overlap.intersectsBox(t.box)), bb=b.out.filter(t=>overlap.intersectsBox(t.box));
   for(let u of aa) for(let v of bb) if(cross(u,v)&&p.y>overlap.min.y-.02) {hits++;console.log("CROSS",a.name,b.name,f(p)); return true;}
  }

  // Instanced walls are skipped by faces(). Check each panel's actual
  // envelope against the towers and checkpoint body. The maintenance rail
  // mounts on the wall, so it is deliberately outside this comparison.
  function checkPerimeter(g, zone) {
    const towers = g.children.filter(o => o.getObjectByName("Watchtower"));
    const portal = g.getObjectByName("Checkpoint")?.children[0];
    const panels = g.children.filter(o => o.isInstancedMesh && o.count);
    assert.equal(towers.length, 4, zone + " missing watchtower");
    assert.ok(portal && panels.length, zone + " missing gate or wall");
    const obstacles = [...towers, portal].map(obj => faces(obj, obj === portal ? "checkpoint" : "watchtower"));
    const matrix = new T.Matrix4();
    for (const batch of panels) {
      const local = new B().setFromBufferAttribute(batch.geometry.attributes.position);
      for (let i=0; i<batch.count; i++) {
        batch.getMatrixAt(i, matrix);
        const wall = local.clone().applyMatrix4(matrix.premultiply(batch.matrixWorld)).expandByScalar(.02);
        for (const obj of obstacles) {
          if (!wall.intersectsBox(obj.box)) continue;
          assert.ok(!obj.out.some(t => wall.intersectsTriangle(t)),
            zone + " wall panel " + i + " too close to " + obj.name);
        }
      }
    }
  }
  let hits=0;
  const parts=[];
  for (const g of mounted.children) if(g.isGroup&&g.position.y===0&&!g.userData.project){
   const zone=Object.entries(zones).find(([,v])=>v.x===g.position.x&&v.z===g.position.z);
   if (!zone) continue;
   checkPerimeter(g, zone[0]);
   for(const [idx,obj] of g.children.entries())if(obj.visible) parts.push(faces(obj,zone[0]+':'+(obj.name||idx)+' '+f(obj.position)));
  }
  assert.ok(parts.length,'compound groups missing');
  // Parked vehicles share the paving but must clear the buildings, stores
  // and each other. Include spare kits hidden by the current project count.
  const sites = [];
  for (const group of [...world.motorPools, ...world.supportSites]) {
    const items = group.children.map((m,i) => faces(m,group.name+" "+i));
    for (let i=1; i<items.length; i++)
      for (let j=0; j<i; j++) check(items[i],items[j],items[i].box.min.y);
    if (!group.visible) continue;
    const key = group.userData.site.zone, zone = zones[key], gate = world.gates[key].x;
    const b = bbox(group);
    assert.ok(b.max.x < gate-LOT.lane || b.min.x > gate+LOT.lane, group.name + " blocks the lane");
    assert.ok(b.min.x > zone.x-zone.w/2+LOT.inset && b.max.x < zone.x+zone.w/2-LOT.inset &&
      b.min.z > zone.z-zone.d/2+LOT.inset && b.max.z < zone.z+zone.d/2-LOT.inset,
      group.name + " extends into the perimeter");
    assert.ok(sites.every(other => !other.intersectsBox(b)), group.name + " overlaps another service");
    sites.push(b);
  }
  for (let n of nodes.values()){
   if(n.g.parent==null||!n.g.visible)continue;
   // The allocator keeps lot rectangles disjoint even at high density.
   // The actual Blender meshes must also leave room inside each boundary.
   const {x,z,scale} = n.lot, bounds = bbox(n.g);
   const margin = Math.min(LOT.width/2 - Math.max(x-bounds.min.x, bounds.max.x-x)/scale,
     LOT.rear - (z-bounds.min.z)/scale, LOT.depth-LOT.rear - (bounds.max.z-z)/scale);
   assert.ok(margin >= .02, n.p.name + " extends into the lot clearance");
   assert.ok(sites.every(b => !b.intersectsBox(bounds)), n.p.name + " overlaps a service");
   const label=['main','paint','flag','site','label','workers','apron','stores'];
   for(const [idx,m] of n.g.children.entries())if(m.visible){
     const site = m === n.site.group;
     const items = site ? m.children.find(o => o.visible).children : [m];
     for (const item of items) if (item.visible) {
       const base = faces(item,n.p.name+'_'+(site ? item.name : label[idx] || idx));
       base.project=n.p.name;
       base.apron = label[idx] === "apron";
       base.site = site || label[idx] === "stores" || m === n.packager?.group;
       for(const existing of parts) {
         if (existing.project !== base.project) check(base,existing,n.g.position.y);
         // The instruments share the apron but must clear each other, the
         // server hall, workers, flag and scaffold within their own project.
         else if ((base.site || existing.site) && label[idx] !== "apron" && !existing.apron) check(base,existing);
       }
       parts.push(base);
     }
   }
  }
  for (const [k, g] of Object.entries(world.gates)) {
   // The lift alone stops just inside the wall. Test the full opening too,
   // from the bottom of the ramp up through the cabin and lintel.
   const portal = parts.find(part => part.name.startsWith(k + ':Checkpoint '));
   assert.ok(portal?.out.length, k + ' checkpoint missing');
   const z = zones[k], front = z.z + Math.sign(g.z-z.z)*z.d/2;
   const lane = new B(new V(g.x-1.04,-.12,front-2.4), new V(g.x+1.04,z.top+2.18,front+2.4));
   assert.ok(!portal.out.some(tri => lane.intersectsTriangle(tri)), k + ' ramp obstructed');
   assert.ok(portal.box.min.x < g.x && portal.box.max.x > g.x && portal.box.min.z < front && portal.box.max.z > front,
             k + ' checkpoint is off the gate line');
   const test=new T.Mesh(new T.BoxGeometry(1.08,1.17,2.5));
   test.position.set(g.x,world.heightAt(g.x,g.z)+.58,g.z);test.updateMatrixWorld();
   const motor=faces(test,'MOTOR:'+k);
   for(let existing of parts)check(motor,existing,test.position.y-.58);
  }
  for (const group of [harvesters,workshops]) if(group)
   for(const [key,bay] of Object.entries(group.bays)) {
    const base = faces(bay.g,'bay:'+key);
    for(const existing of parts) check(base,existing,bay.g.position.y);
    parts.push(base);
   }
  assert.equal(hits,0,"intersecting static meshes");
}

// Exercise the same snapshot changes that take a new project from an
// idea into service. A new deployment should never create a second hall.
export function checkGrowth(T, game, room, step) {
  const {nodes,world} = room;
  const idea = {name:"Foundry",stage:"Idea",state:"idea",percent:0};
  const project = {...idea,stage:"Building",runs_on:"core",state:"active",power:"ON",percent:27};
  const show = (list, frames = 12) => {
    game.update(list);
    for (let i=0;i<frames;i++) step();
    assert.equal(nodes.size,list.length);
    const footprints = [];
    for (const p of list) {
      const n = nodes.get(p.name), gate = world.gates[n.zone].x;
      n.g.updateWorldMatrix(true,true);
      const b = new T.Box3().setFromObject(n.body,true);
      assert.ok(!b.isEmpty());
      assert.ok(b.min.x > gate+LOT.lane || b.max.x < gate-LOT.lane,p.name+" entered gate lane");
      assert.ok(footprints.every(f=>!b.intersectsBox(f)),p.name+" overlaps another hall");
      footprints.push(b);
    }
    return nodes.get(idea.name);
  };
  const yard = show([idea]);
  assert.equal(yard.zone,"yard");
  const base = show([{...project,percent:0}]);
  assert.equal(base.zone,"core");
  assert.ok(!yard.g.parent);
  // At the slab, open frame and completed shell, measure the actual
  // visible geometry. A hidden full-size template cannot stand in for it.
  const extent = () => {
    const box = new T.Box3();
    base.body.traverseVisible(m => {
      if (m.isMesh) box.union(new T.Box3().setFromObject(m, true));
    });
    return box.getSize(new T.Vector3());
  };
  const lot = base.lot, initial = extent();
  show([project], 110);
  const frame = extent();
  show([{...project,percent:60}], 130);
  const finished = extent();
  assert.ok(initial.y > 0 && initial.y < frame.y && frame.y < finished.y);
  assert.ok(Math.abs(initial.x - finished.x) < .01 && Math.abs(initial.z - finished.z) < .01);
  assert.equal(base.body.scale.x,base.body.scale.y);
  const live = {...project,stage:"live",percent:100,vcpu:32,memory_gib:64};
  room.react("deploy",project);
  assert.ok(show([live])===base,"deployment replaced the project");
  assert.equal(base.lot,lot);
  assert.equal(extent().y,finished.y);
  const full = Array.from({length:12},(_,i)=>i ? {...live,name:"Depot"+i} : live);
  show(full);
  const old = nodes.get(full[3].name).lot;
  const survivors = full.filter((_,i)=>i!==3).reverse();
  show(survivors);
  show([...survivors,{...live,name:"Newcomer"}]);
  assert.equal(nodes.get("Newcomer").lot,old,"a vacant plot went unused");
}
