// War Room effects: bloom post-processing, explosions (flash light, fireball, smoke, flying debris, scorch marks),
// tracer fire, tank shells on an arc, and celebration flares. Everything is pooled and short-lived.
import * as THREE from "/static/vendor/three.module.min.js";
import { EffectComposer } from "/static/vendor/three-addons/postprocessing/EffectComposer.js";
import { RenderPass } from "/static/vendor/three-addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "/static/vendor/three-addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "/static/vendor/three-addons/postprocessing/OutputPass.js";
import { ShaderPass } from "/static/vendor/three-addons/postprocessing/ShaderPass.js";

// camera finish after tone mapping: tilt-shift (sharp band through the focus, soft top and bottom = the miniature
// look of an isometric map), a gentle vignette and a light colour grade (warmer highlights, slightly cool shadows)
const FinishShader = {
  uniforms: { tDiffuse: { value: null }, resolution: { value: new THREE.Vector2(1, 1) }, blur: { value: 1.0 }, vignette: { value: 0.28 }, grade: { value: 1.0 } },
  vertexShader: "varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
  fragmentShader: `
    uniform sampler2D tDiffuse; uniform vec2 resolution; uniform float blur, vignette, grade; varying vec2 vUv;
    void main() {
      float band = smoothstep(0.22, 0.5, abs(vUv.y - 0.52)) * blur;             // 0 in the middle band, up to 1 at the edges
      vec2 px = band * 2.2 / resolution;
      vec4 c = texture2D(tDiffuse, vUv) * 0.2;
      c += texture2D(tDiffuse, vUv + vec2( px.x, 0.0)) * 0.1; c += texture2D(tDiffuse, vUv + vec2(-px.x, 0.0)) * 0.1;
      c += texture2D(tDiffuse, vUv + vec2(0.0,  px.y)) * 0.1; c += texture2D(tDiffuse, vUv + vec2(0.0, -px.y)) * 0.1;
      c += texture2D(tDiffuse, vUv + px * 1.4) * 0.1; c += texture2D(tDiffuse, vUv - px * 1.4) * 0.1;
      c += texture2D(tDiffuse, vUv + vec2(px.x, -px.y) * 1.4) * 0.1; c += texture2D(tDiffuse, vUv + vec2(-px.x, px.y) * 1.4) * 0.1;
      vec3 col = c.rgb;
      float l = dot(col, vec3(0.299, 0.587, 0.114));
      col = mix(col, col * vec3(1.03, 1.0, 0.95), smoothstep(0.4, 1.0, l) * grade);    // warm highlights
      col = mix(col, col * vec3(0.96, 0.99, 1.05), (1.0 - smoothstep(0.0, 0.4, l)) * grade); // cool shadows
      col = mix(vec3(l), col, 1.0 + 0.06 * grade);                                      // a touch more saturation
      vec2 d = vUv - 0.5; col *= 1.0 - vignette * smoothstep(0.35, 0.85, length(d * vec2(1.25, 1.0)));
      gl_FragColor = vec4(col, c.a);
    }`,
};

export async function createComposer(renderer, scene, cam, { low = false, samples = 0 } = {}) {
  const composer = new EffectComposer(renderer);
  // A TV has one pixel per point, so smooth the edges here: the canvas cannot do it for a picture made in passes.
  composer.renderTarget1.samples = composer.renderTarget2.samples = samples;
  const scenery = new RenderPass(scene, cam);
  composer.addPass(scenery);
  // ambient occlusion (contact shadows in corners and where buildings meet the ground): desktop only
  let ao = null;
  if (!low) {
    try {
      const { GTAOPass } = await import("/static/vendor/three-addons/postprocessing/GTAOPass.js");
      ao = new GTAOPass(scene, cam, 256, 256);
      ao.updateGtaoMaterial({ radius: 0.6, distanceExponent: 1.4, thickness: 1.2, scale: 1.0, samples: 12 });
      ao.updatePdMaterial({ lumaPhi: 10, depthPhi: 2, normalPhi: 3, radius: 6, rings: 2, samples: 12 });
      ao.blendIntensity = 0.8;
      // see-through things (smoke, glows, labels, rain, water, foam, cloud shadows) live on layer 1: the AO pass
      // renders with that layer switched off, otherwise they show up as solid dark blocks
      const aoRender = ao.render.bind(ao);
      ao.render = (...args) => { cam.layers.disable(1); try { aoRender(...args); } finally { cam.layers.enable(1); } };
      cam.layers.enable(1);
      composer.addPass(ao);
    } catch (e) { console.warn("ambient occlusion unavailable", e); }
  }
  const bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.55, 0.5, 0.82);
  // A glint on the river can be a hundred times brighter than white in a single pixel. Uncapped, its glow turns into
  // a pale square.
  const bright = bloom.materialHighPassFilter;
  bright.fragmentShader = bright.fragmentShader.replace("texture2D( tDiffuse, vUv )", "min( texture2D( tDiffuse, vUv ), vec4( 3.0 ) )");
  composer.addPass(bloom); composer.addPass(new OutputPass());
  const finish = new ShaderPass(FinishShader); composer.addPass(finish);
  return {
    composer, bloom, ao, finish,
    setSize(w, h) { const pr = Math.min(low ? 1 : 1.5, renderer.getPixelRatio()); composer.setPixelRatio(pr); composer.setSize(w, h);
      bloom.resolution.set(w / 2, h / 2); finish.uniforms.resolution.value.set(w * pr, h * pr); ao?.setSize(w * pr, h * pr); },
    // Preserve small grille and track details near the frame edge. At night
    // the machinery should keep its silhouette beside a bright work light.
    render(night, focus = 0.5) { bloom.strength = 0.36 + night * 0.22; finish.uniforms.blur.value = 0.12 + focus * 0.38; composer.render(); },
    // A close-up has its own lens. The contact shadows are worked out for the map camera, so they wait.
    renderFrom(lens, night) {
      const shade = ao?.enabled;
      scenery.camera = lens; if (ao) ao.enabled = false;
      try { this.render(night, 0); } finally { scenery.camera = cam; if (ao) ao.enabled = shade; }
    },
    dropAO() { if (ao) { ao.enabled = false; } },
  };
}

const glowTex = (() => { const c = document.createElement("canvas"); c.width = c.height = 64; const x = c.getContext("2d");
  const g = x.createRadialGradient(32, 32, 0, 32, 32, 32); g.addColorStop(0, "rgba(255,255,255,1)"); g.addColorStop(0.25, "rgba(255,240,200,.85)"); g.addColorStop(1, "rgba(255,200,120,0)");
  x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); })();
const scorchTex = (() => { const c = document.createElement("canvas"); c.width = c.height = 64; const x = c.getContext("2d");
  const g = x.createRadialGradient(32, 32, 2, 32, 32, 30); g.addColorStop(0, "rgba(10,8,6,.85)"); g.addColorStop(0.6, "rgba(20,16,12,.45)"); g.addColorStop(1, "rgba(20,16,12,0)");
  x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c); })();

export function createFX(scene, puff, lean = false) {
  const items = [];                     // {obj, life, max, update(it, dt)}
  const lights = Array.from({ length: lean ? 2 : 4 }, () => { const l = new THREE.PointLight(0xffa040, 0, 9, 1.6); scene.add(l); return { l, t: 0 }; });
  const debrisGeo = new THREE.BoxGeometry(0.09, 0.09, 0.09), debrisMat = new THREE.MeshStandardMaterial({ color: 0x2a2622, roughness: 0.9 });
  const scorchGeo = new THREE.PlaneGeometry(1, 1);
  // Keep only a bounded idle cache. A burst may exceed it without dropping
  // any active effects. Sprites share Three's quad with every other sprite.
  const sparks = [], lines = [], poolSize = lean ? 32 : 64;
  let tracerGeo;
  function add(obj, max, update) {
    scene.add(obj);
    items.push({ obj, life: max, max, update });
  }
  function glow(color, size) {
    const s = sparks.pop() || new THREE.Sprite(new THREE.SpriteMaterial({
      map: glowTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, fog: false
    }));
    s.material.color.set(color);
    s.material.opacity = 1;
    s.scale.setScalar(size);
    return s;
  }
  function release(obj) {
    scene.remove(obj);
    if (obj.isSprite) {
      if (sparks.length < poolSize) sparks.push(obj);
      else obj.material.dispose();
    } else if (obj.isGroup) {
      if (lines.length < poolSize) lines.push(obj);
      else obj.children[0].material.dispose();
    } else if (obj.geometry === scorchGeo) obj.material.dispose();
  }
  function flash(at, strength, color = 0xffa040) {
    let slot = lights[0];
    for (let i = 1; i < lights.length; i++) if (lights[i].t <= slot.t) slot = lights[i];
    slot.l.position.copy(at).y += .8;
    slot.l.color.setHex(color);
    slot.t = .35;
    slot.peak = strength;
  }
  let onExplode = null;
  function explode(at, size = 1) {
    onExplode?.(at, size);
    flash(at, 30 * size);
    const ball = glow(0xffb050, 0.4 * size); ball.position.copy(at).y += .4 * size;
    add(ball, 0.5, (it) => { const k = 1 - it.life / it.max; ball.scale.setScalar((0.5 + k * 2.6) * size); ball.material.opacity = 1 - k; ball.material.color.setHSL(0.09 - k * 0.07, 1, 0.6 - k * 0.3); });
    const core = glow(0xffffff, 0.9 * size); core.position.copy(ball.position); add(core, 0.15, (it) => (core.material.opacity = it.life / it.max));
    for (let i = 0; i < Math.round(8 * size); i++) {
      const d = new THREE.Mesh(debrisGeo, debrisMat); d.position.copy(at).y += .3; d.castShadow = true;
      const v = new THREE.Vector3((Math.random() - 0.5) * 5, 3 + Math.random() * 4, (Math.random() - 0.5) * 5).multiplyScalar(0.6 + size * 0.4), floor = at.y;
      const spin = new THREE.Vector3(Math.random() * 10, Math.random() * 10, 0);
      add(d, 1.4, (it, dt) => { v.y -= 14 * dt; d.position.addScaledVector(v, dt); d.rotation.x += spin.x * dt; d.rotation.y += spin.y * dt;
        if (d.position.y < floor + 0.05) { d.position.y = floor + 0.05; v.multiplyScalar(0.35); v.y = Math.abs(v.y) * 0.4; } });
    }
    for (let i = 0; i < 3; i++) setTimeout(() => puff(at.clone().add(new THREE.Vector3((Math.random() - 0.5) * 0.6, 0.5 + i * 0.3, (Math.random() - 0.5) * 0.6)), 0x3a3430, 1 + size, 0.9), 120 + i * 140);
    const sc = new THREE.Mesh(scorchGeo, new THREE.MeshBasicMaterial({ map: scorchTex, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 }));
    sc.rotation.x = -Math.PI / 2; sc.position.copy(at).setY(at.y + 0.03); sc.scale.setScalar(1.4 * size);
    add(sc, 14, (it) => (sc.material.opacity = Math.min(1, it.life / 4)));
  }
  function tracer(from, to, color = 0xffe08a) {
    const len = from.distanceTo(to);
    let g = lines.pop();
    if (!g) {
      tracerGeo ??= new THREE.CylinderGeometry(.018, .018, 1, 4);
      const mesh = new THREE.Mesh(tracerGeo, new THREE.MeshBasicMaterial({
        transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, fog: false
      }));
      mesh.rotation.x = Math.PI / 2;
      g = new THREE.Group();
      g.add(mesh);
    }
    const line = g.children[0], seg = Math.min(.7, len * .4);
    line.material.color.set(color);
    line.position.z = 0;
    line.scale.y = seg;
    g.position.copy(from);
    g.lookAt(to);
    const muzzle = glow(color, .35);
    muzzle.position.copy(from);
    add(muzzle, .06);
    add(g, Math.max(.05, len / 30), it => {
      line.position.z = (1 - it.life / it.max) * (len - seg) + seg / 2;
    });
    setTimeout(() => {
      const impact = glow(color, .25);
      impact.position.copy(to);
      add(impact, .08);
    }, (len / 30) * 1000);
  }
  function shell(from, to, onHit) {
    const s = glow(0xffd27a, 0.3), mid = from.clone().lerp(to, 0.5); mid.y += from.distanceTo(to) * 0.25;
    s.position.copy(from); flash(from, 12, 0xffd27a);
    const arc = new THREE.Vector3();
    add(s, 0.55, (it) => {
      const k = 1 - it.life / it.max;
      arc.lerpVectors(mid, to, k);
      s.position.lerpVectors(from, mid, k).lerp(arc, k);
      if (Math.random() < 0.6) puff(s.position, 0xc8c0b0, 0.25, 0.1); if (it.life <= 0.02 && !it.done) { it.done = true; explode(to, 0.7); onHit && onHit(); } });
  }
  function flare(at, color = 0x7fe35c) {
    const f = glow(color, 0.5); f.position.copy(at); const v = new THREE.Vector3((Math.random() - 0.5) * 1.5, 7, (Math.random() - 0.5) * 1.5);
    add(f, 1.1, (it, dt) => { v.y -= 6 * dt; f.position.addScaledVector(v, dt); if (it.life < 0.15 && !it.done) { it.done = true; flash(f.position, 18, color);
      for (let i = 0; i < 14; i++) { const p = glow(color, 0.25), pv = new THREE.Vector3(Math.random() - 0.5, Math.random() - 0.3, Math.random() - 0.5).normalize().multiplyScalar(3); p.position.copy(f.position);
        add(p, 0.9, (jt, dt2) => { pv.y -= 4 * dt2; p.position.addScaledVector(pv, dt2); p.material.opacity = jt.life / jt.max; }); } } });
  }
  function update(dt) {
    for (let i = 0; i < lights.length; i++) {
      const s = lights[i];
      s.t = Math.max(0, s.t - dt);
      s.l.intensity = s.t > 0 ? (s.peak || 20) * (s.t / .35) ** 2 : 0;
    }
    let firstExpired = -1;
    for (let i = items.length - 1; i >= 0; i--) {
      const it = items[i];
      it.life -= dt;
      it.update?.(it, dt);
      if (it.life <= 0) {
        release(it.obj);
        items[i] = null;
        firstExpired = i;
      }
    }
    // Compact once per burst, retaining particles just spawned by a flare.
    if (firstExpired !== -1) {
      let write = firstExpired;
      for (let i = firstExpired + 1; i < items.length; i++) {
        if (items[i]) items[write++] = items[i];
      }
      items.length = write;
    }
  }
  return { explode, tracer, shell, flare, flash, update, set onExplode(f) { onExplode = f; } };
}
