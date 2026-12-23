import assert from "node:assert/strict";

// Record canvas geometry while the scene uses its real lots, camera and rigs.
export function monitorMap() {
  const calls = [], chart = [];
  let mini, draws = 0;
  function capture(canvas) {
    const overlay = canvas.className === "bc-mini";
    if (overlay) mini = canvas;
    const records = overlay ? calls : chart;
    return new Proxy({
      drawImage() { draws++; calls.length = 0; },
      fillRect(x,y,w,h) {
        if (!overlay && x===0 && y===0 && w===420 && h===300) chart.length = 0;
        records.push(["rect",x,y,w,h]);
      },
      translate(x,y) { records.push(["center",x,y]); },
      scale(x,y) { records.push(["scale",x,y]); },
      restore() { records.push(["end"]); },
      stroke() { records.push(["stroke",this.strokeStyle]); },
      fill() { records.push(["fill",this.fillStyle]); },
      moveTo(x,y) { records.push(["point",x,y]); },
      lineTo(x,y) { records.push(["point",x,y]); },
    },{get:(obj,key)=>obj[key] ?? (()=>{})});
  }
  function check(game,room,panel,tv,relay,advance) {
    const {harvesters, nodes, target, cam} = room;
    window.__shipopsPreview = false;
    let now = Date.now()+1000;
    Date.now = () => now;
    const tick = (ms=50) => { now+=ms; advance(ms); };
    const poll = (rows,events=[]) => {
      now++;
      game.update(rows,events);
      tick(relay ? 4000 : 50);
    };
    const base = {name:"Echo",stage:"Building",runs_on:"edge",provider:"claude",harness:"claude",
      state:"active",power:"ON",agents:2,agents_waiting:0,probe_at:now/1000};
    const other = {...base,name:"Forge",runs_on:"core"};
    const events = [{project:base.name,type:"harvest",id:"first",amount:8}];
    room.observe(4,-.1,-2,3.7,.38);
    poll([base,other],events);
    assert.ok(mini && !mini.hidden && draws,"missing live chart");
    const {scale,left:mapLeft,top:mapTop} = room.world.chart.frame;
    const mapX = x => mapLeft+scale*x, mapY = z => mapTop+scale*z;
    // Every base is on the chart, above the key.
    for (const q of Object.values(room.world.gates)) assert.ok(mapX(q.x)>0 && mapX(q.x)<420 && mapY(q.z)>0 && mapY(q.z)<266);
    const click = p => ({offsetX:mapX(p.x)*mini.clientWidth/420,offsetY:mapY(p.z)*mini.clientHeight/300});
    const marked = (name,colour) => {
      const p = nodes.get(name).g.position;
      const i = chart.findIndex(([type,x,y]) => type==="center" && x===mapX(p.x) && y===mapY(p.z));
      const end = chart.findIndex(([type],j)=> j>i && type==="end");
      assert.ok(i>=0 && end>i && chart.slice(i+1,end).some(row => row[1]===colour),name+" missing "+colour);
    };
    const arrows = () => calls.filter(([method,colour])=>method==="fill" && colour==="#fff4bc").length;
    const [left,right] = room.world.chart.bridge;
    assert.ok(chart.some(([type,x,y,w])=>type==="rect" && x===mapX(left[0]) &&
      y===mapY(left[1])-5 && w===(right[0]-left[0])*scale));
    assert.equal(arrows(),0,"truck shown below closed shutter");
    const count = draws;
    tick(50);
    assert.equal(draws,count,"redrew a stationary overlay on the next frame");
    for (const angle of [.39,-1.44,2.1]) {
      room.observe(-6,.2,3,angle+4,angle);
      tick(250);
      cam.updateMatrixWorld(true);
      const points = calls.filter(row=>row[0]==="point").slice(0,4);
      assert.equal(points.length,4);
      for (const [,x,y] of points) {
        const ndc = target.clone().set((x-mapLeft)/scale,target.y,(y-mapTop)/scale).project(cam);
        assert.ok(Math.abs(Math.abs(ndc.x)-1)<1e-6 && Math.abs(Math.abs(ndc.y)-1)<1e-6,
          "map corner diverged from the rendered camera");
      }
    }
    const rig = harvesters.trip(base.name);
    const env = {night:0,wet:false};
    for (let i=0;i<3000;i++) {
      harvesters.update(i*.05,.05);
      room.life.update(i*.05,.05,env,6);
      if (rig.leg==="out" && rig.m.g.position.x<4.5) break;
    }
    const limit = {...base,pressure:"empty",rate_limited:true,limit_valid_until:now/1000+5};
    const low = {...other,pressure:"low",quota_at:now/1000,
      quota:{five_hour:{used_percentage:84,resets_at:now/1000+6,level:"low"}}};
    poll([limit,low]);
    marked("Echo","#ff7662");
    marked("Forge","#ffbb4f");
    assert.equal(arrows(),1);
    const g = rig.m.g, pos = g.position;
    assert.ok(rig.blocked && Math.abs(pos.x-4.5)<.2);
    const [,tipX,tipY] = calls.filter(row=>row[0]==="point")[4];
    assert.ok(Math.abs(tipX-mapX(pos.x)-12*Math.sin(g.rotation.y))<1e-6);
    assert.ok(Math.abs(tipY-mapY(pos.z)-12*Math.cos(g.rotation.y))<1e-6);
    if (tv) assert.ok(!mini.onclick);
    else {
      mini.onclick(click(nodes.get("Forge").g.position));
      assert.match(panel.innerHTML,/<h2>Forge<\/h2>/);
      mini.onclick(click(pos));
      assert.ok(panel.hidden && target.x===pos.x && target.z===pos.z);
    }
    tick(5000);
    marked("Echo","#9ed8fa");
    assert.ok(nodes.get("Echo").crew.held);
    tick(1000);
    marked("Forge","#66ead1");
    poll([{...base,rate_limited:false},other]);
    marked("Echo","#66ead1");
    tick(50000);
    assert.ok(game.stale && mini.hidden);
    mini.onclick?.(click(nodes.get("Forge").g.position));
    assert.ok(panel.hidden);
    poll([other]);
    assert.ok(!mini.hidden && chart.filter(row=>row[0]==="center").length===1);
    const crowded = Array.from({length:64},(_,i)=>({...other,name:"Forge-"+i}));
    poll(crowded);
    const centers = chart.filter(r=>r[0]==="center"), scales = chart.filter(r=>r[0]==="scale");
    assert.equal(centers.length,crowded.length);
    for (let i=0;i<centers.length;i++) {
      for (let j=0;j<i;j++) {
        const dx = Math.abs(centers[i][1]-centers[j][1]), dy = Math.abs(centers[i][2]-centers[j][2]);
        assert.ok(Math.max(dx,dy)+1e-6 >= 13*(scales[i][1]+scales[j][1]),"project marks overlap");
      }
    }
    console.log("Minimap road, camera projection, visible truck, holds, selection and stale feed passed.");
  }
  return {capture,check};
}
