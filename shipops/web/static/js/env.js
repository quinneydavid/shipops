// Day/night + live weather for the War Room. Sun follows real local time between sunrise and sunset; night brings
// stars, a moon, lamps and lit windows. Weather (from /api/weather) adds rain, thunderstorms with lightning, cloud
// cover, haze/fog and wind that bends the smoke.
import * as THREE from "/static/vendor/three.module.min.js";

const lerp = (a, b, t) => a + (b - a) * t;
const C = (h) => new THREE.Color(h);
const SKY = { night: C(0x18243f), dawn: C(0xe0956a), day: C(0x9fc4dc), dusk: C(0xd8706a), storm: C(0x4a525c) };
// Mist is a lifted, desaturated colour, never darker than the scene: fog that only darkens reads as murk.
const MIST = { day: C(0xd3dce6), night: C(0x56627f) };   // night mist is lamp-lit blue-grey, lighter than the dark ground
// The War Room camera is orthographic, ~69 units from the map (offset 40,40,40). Fog distances are relative to that,
// so the map in view stays readable and only the far edge fades.
const CAM_D = Math.hypot(40, 40, 40);

// --- height fog ---------------------------------------------------------------------------------------------------
// Ground fog as a real layer: dense at ground level, thinning with height (scale height ~2 units), so buildings,
// towers and tree tops rise out of it; plus the usual mild fade with distance. Done in the fog shader chunks, so it
// costs one exp() per pixel and works for every fogged material (meshes, instances, sprites, rain).
// With the fixed orthographic camera all view rays are parallel, so the fog in front of a point depends only on how
// high the point is. Patchiness is sampled where the view ray meets the ground: mist sits in front of things, it is
// not painted onto them.
//   FOG_A = [density at the ground (optical depth), base height, scale height, unused]
//   FOG_B = [drift x, drift z, patchiness 0..1, unused]   (shared by reference by every material, see below)
const FOG_A = new Float32Array([0, -0.3, 1.7, 0]), FOG_B = new Float32Array([0, 0, 1, 0]), FOG_FULL = 1.3;
THREE.ShaderChunk.fog_pars_vertex = `
#ifdef USE_FOG
  varying float vFogDepth;
  varying vec3 vFogWorld;
#endif`;
THREE.ShaderChunk.fog_vertex = `
#ifdef USE_FOG
  vFogDepth = - mvPosition.z;
  vFogWorld = ( mvPosition.xyz - viewMatrix[ 3 ].xyz ) * mat3( viewMatrix );   // back to world space (view rotation transposed)
#endif`;
THREE.ShaderChunk.fog_pars_fragment = `
#ifdef USE_FOG
  uniform vec3 fogColor;
  varying float vFogDepth;
  varying vec3 vFogWorld;
  uniform float fogNear;
  uniform float fogFar;
  uniform vec4 fogA;
  uniform vec4 fogB;
  float fogHash( vec2 p ) { return fract( sin( dot( p, vec2( 127.1, 311.7 ) ) ) * 43758.5453 ); }
  float fogNoise( vec2 p ) {
    vec2 i = floor( p ), f = fract( p ); f = f * f * ( 3.0 - 2.0 * f );
    return mix( mix( fogHash( i ), fogHash( i + vec2( 1.0, 0.0 ) ), f.x ), mix( fogHash( i + vec2( 0.0, 1.0 ) ), fogHash( i + vec2( 1.0, 1.0 ) ), f.x ), f.y );
  }
#endif`;
THREE.ShaderChunk.fog_fragment = `
#ifdef USE_FOG
  float fogFactor = smoothstep( fogNear, fogFar, vFogDepth );
  if ( fogA.x > 0.001 ) {
    float fogLayer = exp( - max( vFogWorld.y - fogA.y, 0.0 ) / fogA.z );
    float fogDens = fogA.x;
    if ( fogB.z > 0.0 ) {
      vec2 fq = ( vFogWorld.xz - vFogWorld.y ) * 0.05 + fogB.xy;
      float fn = fogNoise( fq ) * 0.62 + fogNoise( fq * 2.7 + 5.3 ) * 0.38;
      fogDens *= mix( 1.0, 0.12 + 1.9 * smoothstep( 0.22, 0.78, fn ), fogB.z );   // banks and clearings
    }
    fogFactor = 1.0 - ( 1.0 - fogFactor ) * exp( - fogDens * fogLayer );
  }
  gl_FragColor.rgb = mix( gl_FragColor.rgb, fogColor, fogFactor );
#endif`;
// typed arrays are passed by reference when three clones a material's uniforms, so every program reads these two
for (const lib of Object.values(THREE.ShaderLib)) if (lib.uniforms && lib.uniforms.fogColor) { lib.uniforms.fogA = { value: FOG_A }; lib.uniforms.fogB = { value: FOG_B }; }

function minutes(iso) { if (!iso) return null; const m = iso.match(/T(\d\d):(\d\d)/); return m ? +m[1] * 60 + +m[2] : null; }
function localMinutes(tz) {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: tz || "UTC", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(new Date());
  return +parts.find((p) => p.type === "hour").value * 60 + +parts.find((p) => p.type === "minute").value;
}

export function createEnvironment(scene, sun, hemi, world, { low = false } = {}) {
  let weather = { kind: "partly", cloud: 40, precip: 0, wind: 8, wind_dir: 270, sunrise: null, sunset: null, tz: "UTC", temp: null };
  let override = null; // ?weather=storm&hour=21 for testing / demos

  const stars = new THREE.Points((() => { const g = new THREE.BufferGeometry(), n = 900, p = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) { const a = Math.random() * Math.PI * 2, e = Math.random() * 0.9 + 0.1, r = 180;
      p.set([Math.cos(a) * r * Math.cos(e), 60 + Math.sin(e) * 120, Math.sin(a) * r * Math.cos(e)], i * 3); }
    g.setAttribute("position", new THREE.BufferAttribute(p, 3)); return g; })(),
  new THREE.PointsMaterial({ color: 0xffffff, size: 1.6, sizeAttenuation: false, transparent: true, depthWrite: false, fog: false }));
  scene.add(stars);
  const moon = new THREE.Mesh(new THREE.SphereGeometry(4, 24, 16), new THREE.MeshBasicMaterial({ color: 0xf2efe0, fog: false }));
  moon.position.set(-90, 110, -120); scene.add(moon);

  const rainN = 5000, rainGeo = new THREE.BufferGeometry(), rp = new Float32Array(rainN * 3);
  for (let i = 0; i < rainN; i++) rp.set([(Math.random() - 0.5) * 120, Math.random() * 40, (Math.random() - 0.5) * 100], i * 3);
  rainGeo.setAttribute("position", new THREE.BufferAttribute(rp, 3));
  const rain = new THREE.Points(rainGeo, new THREE.PointsMaterial({ color: 0xd8e8f5, size: 0.45, transparent: true, opacity: 0.75, depthWrite: false }));
  rain.visible = false; scene.add(rain);
  const flash = new THREE.AmbientLight(0xdfe8ff, 0); scene.add(flash);

  FOG_B[2] = low ? 0 : 1;   // phones: an even layer, no noise lookups
  let nextBolt = 3, boltT = 0;
  const flashEl = document.createElement("div");
  flashEl.style.cssText = "position:absolute;inset:0;background:#eef4ff;opacity:0;pointer-events:none;z-index:1;transition:opacity .08s";

  function phase() {
    const now = override?.hour != null ? override.hour * 60 : localMinutes(weather.tz);
    const rise = minutes(weather.sunrise) ?? 7 * 60, set = minutes(weather.sunset) ?? 19 * 60 + 5;
    const dayFrac = (now - rise) / (set - rise);                  // 0 at sunrise, 1 at sunset
    const elev = Math.sin(Math.min(1, Math.max(0, dayFrac)) * Math.PI);  // 0..1..0 over the day
    const twilight = Math.max(0, 1 - Math.min(Math.abs(now - rise), Math.abs(now - set)) / 50);
    const night = dayFrac < -0.03 || dayFrac > 1.03 ? 1 : dayFrac < 0 || dayFrac > 1 ? 0.6 : 0;
    return { now, dayFrac, elev, twilight, night, morning: now < 12 * 60 };
  }

  return {
    attach(el) { el.appendChild(flashEl); },
    setWeather(w) { if (w && w.enabled !== false) weather = { ...weather, ...w }; },
    setOverride(o) { override = o; },
    get weather() { return { ...weather, ...(override?.kind ? { kind: override.kind } : {}) }; },
    get phase() { return phase(); },
    wind() { const w = this.weather, a = ((w.wind_dir || 270) + 180) * Math.PI / 180, s = (w.wind || 5) / 15; return new THREE.Vector3(Math.sin(a) * s, 0, Math.cos(a) * s); },
    update(t, dt, emissives) {
      const ph = phase(), w = this.weather, kind = w.kind;
      const wet = kind === "rain" || kind === "storm" || kind === "drizzle", foggy = kind === "fog", cloud = Math.min(1, (w.cloud ?? 40) / 100);
      const overcast = wet ? 0.85 : foggy ? 0.7 : cloud * 0.6;
      // sun arc + colour
      const az = lerp(-1.2, 1.2, Math.min(1, Math.max(0, ph.dayFrac)));
      sun.position.set(Math.sin(az) * 60, 8 + ph.elev * 60, Math.cos(az) * 30 + 10);
      const dayLight = ph.night ? 0 : 0.25 + ph.elev * 0.75;
      sun.intensity = lerp(2.4 * dayLight, 1.1, ph.night) * (1 - overcast * 0.55);   // moonlight at night
      sun.color.copy(C(0xffe2b8)).lerp(C(0xff9a5a), ph.twilight * 0.8).lerp(C(0x8aa6ff), ph.night);
      hemi.intensity = lerp(0.95, 0.7, ph.night) * (1 - overcast * 0.25);
      hemi.color.copy(C(0xcfe3ff)).lerp(C(0x6a7fc0), ph.night);
      // sky + fog
      const haze = foggy ? 1 : wet ? 0.4 : ph.twilight * ph.morning * 0.3;   // a little dawn mist
      const mistC = MIST.day.clone().lerp(ph.morning ? SKY.dawn : SKY.dusk, ph.twilight * 0.25).lerp(MIST.night, ph.night);
      const sky = SKY.day.clone().lerp(ph.morning ? SKY.dawn : SKY.dusk, ph.twilight).lerp(SKY.night, ph.night)
        .lerp(SKY.storm, (foggy ? 0 : overcast) * (1 - ph.night * 0.6)).lerp(mistC, foggy ? 0.6 : 0);
      scene.background.copy(sky);
      scene.fog.color.copy(sky).lerp(mistC, 0.35 + haze * 0.6);
      scene.fog.near = CAM_D + lerp(40, 6, haze); scene.fog.far = CAM_D + lerp(140, 85, haze);   // the far side fades a little
      // ground fog: optical depth at ground level (fog: the ground mostly disappears; rain: a thin veil; clear: none)
      const fogWant = (foggy ? lerp(FOG_FULL, 1.1, ph.night) : wet ? 0.25 : ph.twilight * ph.morning * 0.45) * (low ? 0.7 : 1);   // the even layer on phones reads denser
      FOG_A[0] = FOG_A[3] ? FOG_A[0] + (fogWant - FOG_A[0]) * Math.min(1, dt * 0.8) : fogWant; FOG_A[3] = 1;   // rolls in and out, except on the first frame
      { const wv = this.wind(); FOG_B[0] -= wv.x * dt * 0.05; FOG_B[1] -= wv.z * dt * 0.05; }
      stars.material.opacity = ph.night * (1 - overcast); moon.visible = ph.night > 0.3 && !foggy;
      // lamps and windows come on at night / in storms / in fog
      const lampsOn = Math.max(ph.night, wet ? 0.6 : 0, foggy ? 0.55 : 0, ph.twilight * 0.5);
      world.bulbM.emissiveIntensity = lampsOn * 2.4; if (world.windowM) world.windowM.emissiveIntensity = lampsOn * 0.8; world.pools.forEach((p) => (p.visible = lampsOn > 0.2));
      world.setMist?.(FOG_A[0] / FOG_FULL, lampsOn);   // halos around lamps in the mist
      emissives.forEach((m) => (m.userData.base == null ? (m.userData.base = m.emissiveIntensity) : 0));
      world.clouds.forEach((c) => (c.material.opacity = 0.4 + cloud * 0.6));
      // rain
      rain.visible = wet;
      if (wet) { const pos = rainGeo.attributes.position, speed = kind === "drizzle" ? 14 : 28, wv = this.wind();
        const n = Math.min(rainN, Math.floor(rainN * (kind === "drizzle" ? 0.35 : Math.min(1, 0.4 + (w.precip || 1) / 6))));
        rainGeo.setDrawRange(0, n);
        for (let i = 0; i < n; i++) { let y = pos.getY(i) - speed * dt; let x = pos.getX(i) + wv.x * 6 * dt; let z = pos.getZ(i) + wv.z * 6 * dt;
          if (y < 0) { y = 40; x = (Math.random() - 0.5) * 120; z = (Math.random() - 0.5) * 100; } pos.setXYZ(i, x, y, z); }
        pos.needsUpdate = true; }
      // lightning
      if (kind === "storm") { nextBolt -= dt; if (nextBolt <= 0) { boltT = 0.35; nextBolt = 4 + Math.random() * 9; } }
      if (boltT > 0) { boltT -= dt; const f = boltT > 0.25 ? 1 : boltT > 0.15 ? 0.2 : boltT > 0.08 ? 0.8 : 0; flash.intensity = f * 3; flashEl.style.opacity = String(f * 0.35); }
      else { flash.intensity = 0; flashEl.style.opacity = "0"; }
      return { lampsOn, night: ph.night, mist: FOG_A[0] / FOG_FULL };
    },
  };
}
