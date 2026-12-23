// Local lab time drives daylight. The sanitised health feed controls storms.
// Rain and mist are continuous effects. No synthetic lightning events.
import * as THREE from "/static/vendor/three.module.min.js";

const lerp = (a, b, t) => a + (b - a) * t;
const C = (h) => new THREE.Color(h);
const SKY = { night: C(0x0d1722), dawn: C(0xf1b979), day: C(0x9ec2d8), dusk: C(0xfaab63), storm: C(0x435665) };
// Mist is a lifted, desaturated colour, never darker than the scene: fog that only darkens reads as murk.
const MIST = { day: C(0xd7e2e6), night: C(0x425564) };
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
//   FOG_B = [drift x, drift z, patchiness 0..1, per unit of distance]   (shared by reference by every material, see below)
//   FOG_B[3] = 0 for the map camera. At ground level (fieldcam.js) the layer thickens with the distance looked through.
const FOG_A = new Float32Array([0, -0.3, 1.7, 0]), FOG_B = new Float32Array([0, 0, 1, 0]), FOG_FULL = 1.3;
export function groundHaze(perUnit) { FOG_B[3] = perUnit; }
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
    if ( fogB.w > 0.0 ) fogDens *= min( 3.0, vFogDepth * fogB.w );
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
      p[3*i] = Math.cos(a) * r * Math.cos(e);
      p[3*i+1] = 60 + Math.sin(e) * 120;
      p[3*i+2] = Math.sin(a) * r * Math.cos(e);
    }
    g.setAttribute("position", new THREE.BufferAttribute(p, 3)); return g; })(),
  new THREE.PointsMaterial({ color: 0xffffff, size: 1.6, sizeAttenuation: false, transparent: true, depthWrite: false, fog: false }));
  scene.add(stars);
  const moon = new THREE.Mesh(new THREE.SphereGeometry(4, 24, 16), new THREE.MeshBasicMaterial({ color: 0xf2efe0, fog: false }));
  moon.position.set(-90, 110, -120); scene.add(moon);

  const rainN = 5000, rainGeo = new THREE.BufferGeometry(), rp = new Float32Array(rainN * 3);
  for (let i = 0; i < rp.length; i += 3) {
    rp[i] = (Math.random() - .5) * 120;
    rp[i+1] = Math.random() * 40;
    rp[i+2] = (Math.random() - .5) * 100;
  }
  const drops = new THREE.BufferAttribute(rp, 3).setUsage(THREE.DynamicDrawUsage);
  rainGeo.setAttribute("position", drops);
  // Keep the simulation in its packed Float32 buffer. Calling the generic
  // attribute getters for every component boxed millions of values on TV.
  function fall(count, dx, dy, dz) {
    for (let i = 0; i < count*3; i += 3) {
      const y = rp[i+1] - dy;
      if (y < 0) {
        rp[i] = (Math.random() - .5) * 120;
        rp[i+1] = 40;
        rp[i+2] = (Math.random() - .5) * 100;
      } else {
        rp[i] += dx;
        rp[i+1] = y;
        rp[i+2] += dz;
      }
    }
    rainGeo.setDrawRange(0, count);
    drops.needsUpdate = true;
  }
  const rain = new THREE.Points(rainGeo, new THREE.PointsMaterial({ color: 0xd8e8f5, size: 0.45, transparent: true, opacity: 0.75, depthWrite: false }));
  rain.name = "Map rain"; rain.visible = false; scene.add(rain);
  FOG_B[2] = low ? 0 : 1;   // phones: an even layer, no noise lookups

  // Vary the existing PBR surfaces. Rain darkens porous concrete while
  // a film of water brings out the grazing reflection from the sky.
  const pavement = world.pavement.map(m => ({ m, dry: m.color.clone(), rough: m.roughness }));
  let water = 0;
  function wetPavement(target, dt) {
    if (water === target) return;
    water = THREE.MathUtils.damp(water, target, target > water ? 1.3 : .24, dt);
    if (Math.abs(water - target) < .001) water = target;
    for (let i = 0; i < pavement.length; i++) {
      const { m, dry, rough } = pavement[i];
      m.roughness = lerp(rough, .32, water);
      m.color.copy(dry).multiplyScalar(1 - .33 * water);
    }
  }

  const wind = new THREE.Vector3(), mist = new THREE.Color(), background = new THREE.Color();
  const sunlight = C(0xffe3ba), sunset = C(0xffa454), moonlight = C(0xc4d8ed);
  const daylight = C(0xc9e2ff), nightlight = C(0x93adc3);
  const earth = C(0x977b5f), nightEarth = C(0x384355);
  sun.shadow.normalBias = low ? .025 : .015;
  const state = { lampsOn: 0, night: 0, mist: 0, wet: false, water: 0 };
  let current, cachedPhase, minute;
  function refresh() {
    current = override?.kind ? { ...weather, kind: override.kind } : weather;
    const a = ((current.wind_dir ?? 270) + 180) * Math.PI / 180, speed = (current.wind ?? 5) / 15;
    wind.set(Math.sin(a) * speed, 0, Math.cos(a) * speed);
    cachedPhase = null;
  }
  refresh();
  function phase() {
    const stamp = Math.floor(Date.now() / 60000);
    if (cachedPhase && stamp === minute) return cachedPhase;
    minute = stamp;
    const now = override?.hour != null ? override.hour * 60 : localMinutes(weather.tz);
    const rise = minutes(weather.sunrise) ?? 7 * 60, set = minutes(weather.sunset) ?? 19 * 60 + 5;
    const dayFrac = (now - rise) / (set - rise);                  // 0 at sunrise, 1 at sunset
    const elev = Math.sin(Math.min(1, Math.max(0, dayFrac)) * Math.PI);  // 0..1..0 over the day
    const margin = Math.min(now - rise, set - now);
    const twilight = 1 - THREE.MathUtils.smoothstep(Math.abs(margin), 0, 70);
    const night = 1 - THREE.MathUtils.smoothstep(margin, -40, 25);
    cachedPhase = { now, dayFrac, elev, twilight, night, morning: now < 12 * 60 };
    return cachedPhase;
  }

  return {
    setWeather(w) { if (w && w.enabled !== false) { weather = { ...weather, ...w }; refresh(); } },
    setOverride(o) { override = o; refresh(); },
    get weather() { return current; },
    get phase() { return phase(); },
    wind() { return wind; },
    update(t, dt) {
      const ph = phase(), w = this.weather, kind = w.kind;
      const wet = kind === "rain" || kind === "storm" || kind === "drizzle", foggy = kind === "fog", cloud = Math.min(1, (w.cloud ?? 40) / 100);
      const overcast = wet ? 0.85 : foggy ? 0.7 : cloud * 0.6;
      // Rake warm light across the roofs from behind the default camera's
      // subject. Reuse the single shadow map for a cool rim at night.
      const az = lerp(1.36, -1.36, Math.min(1, Math.max(0, ph.dayFrac)));
      sun.position.set(lerp(Math.sin(az)*56, -45, ph.night), lerp(14 + ph.elev*44, 28, ph.night),
                       lerp(-Math.cos(az)*56, -34, ph.night));
      sun.intensity = lerp(.95 + 2.05 * ph.elev, .68, ph.night) * (1 - overcast * .76);
      sun.color.copy(sunlight).lerp(sunset, ph.twilight).lerp(moonlight, ph.night);
      hemi.intensity = lerp(1.18, .52, ph.night) * (1 + overcast * .12);
      hemi.color.copy(daylight).lerp(nightlight, ph.night);
      hemi.groundColor.copy(earth).lerp(nightEarth, ph.night);
      // sky + fog
      const haze = foggy ? 1 : wet ? 0.4 : ph.twilight * ph.morning * 0.3;   // a little dawn mist
      const mistC = mist.copy(MIST.day).lerp(ph.morning ? SKY.dawn : SKY.dusk, ph.twilight * 0.25).lerp(MIST.night, ph.night);
      const sky = background.copy(SKY.day).lerp(ph.morning ? SKY.dawn : SKY.dusk, ph.twilight).lerp(SKY.night, ph.night)
        .lerp(SKY.storm, (foggy ? 0 : overcast) * (1 - ph.night * 0.6)).lerp(mistC, foggy ? 0.6 : 0);
      scene.background.copy(sky);
      scene.fog.color.copy(sky).lerp(mistC, 0.35 + haze * 0.6);
      // Start atmospheric perspective just behind the focus plane. At the
      // previous +40 offset even the distant trees stayed sharp at normal zoom.
      scene.fog.near = CAM_D + lerp(5, -4, haze);
      scene.fog.far = CAM_D + lerp(96 - 15 * ph.night, 62, haze);
      // ground fog: optical depth at ground level (fog: the ground mostly disappears; rain: a thin veil; clear: none)
      const fogWant = (foggy ? lerp(FOG_FULL, 1.1, ph.night) : wet ? 0.25 : ph.twilight * ph.morning * 0.45) * (low ? 0.7 : 1);   // the even layer on phones reads denser
      FOG_A[0] = FOG_A[3] ? FOG_A[0] + (fogWant - FOG_A[0]) * Math.min(1, dt * 0.8) : fogWant; FOG_A[3] = 1;   // rolls in and out, except on the first frame
      { const wv = this.wind(); FOG_B[0] -= wv.x * dt * 0.05; FOG_B[1] -= wv.z * dt * 0.05; }
      stars.material.opacity = ph.night * (1 - overcast);
      stars.visible = stars.material.opacity > .01 && !wet && !foggy;
      moon.visible = ph.night > .3 && !foggy && !wet;
      // lamps and windows come on at night / in storms / in fog
      const lampsOn = Math.max(ph.night, wet ? .7 : 0, foggy ? .55 : 0, ph.twilight * .75);
      world.bulbM.emissiveIntensity = lampsOn * 2.4; if (world.windowM) world.windowM.emissiveIntensity = lampsOn * 0.8;
      for (let i = 0; i < world.pools.length; i++) world.pools[i].visible = lampsOn > .2;
      world.setMist?.(FOG_A[0] / FOG_FULL, lampsOn);   // halos around lamps in the mist
      for (let i = 0; i < world.clouds.length; i++) world.clouds[i].material.opacity = .4 + cloud * .6;
      // rain
      wetPavement(wet ? (kind === "drizzle" ? .45 : 1) : 0, dt);
      rain.visible = wet;
      if (wet) {
        const drizzle = kind === "drizzle";
        const count = Math.floor(rainN * (drizzle ? .35 : Math.min(1, .4 + (w.precip || 1) / 6)));
        fall(count, wind.x * 6 * dt, (drizzle ? 14 : 28) * dt, wind.z * 6 * dt);
      }
      state.lampsOn = lampsOn; state.night = ph.night; state.mist = FOG_A[0] / FOG_FULL; state.wet = wet; state.water = water;
      return state;
    },
  };
}
