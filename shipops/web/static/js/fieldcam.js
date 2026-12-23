// The camera of a war correspondent: a perspective lens near the ground, with the
// sky, haze and rain that such a view needs. The map camera is orthographic and
// looks down, so everything here is switched on for one drawing and put back
// before anything else can see it (begin and end).
import * as THREE from "/static/vendor/three.module.min.js";
import { groundHaze } from "/static/js/env.js";

export const FAR = 92;            // nothing beyond is drawn: the haze has closed by then
const HAZE = { clear: [7, 86], wet: [3, 58], fog: [0, 27] };
const DROPS = 420, BOX = [9, 6, 9];

const SKY_VERTEX = `
varying vec3 vDir;
void main() {
  vDir = position;
  vec4 p = projectionMatrix * vec4( mat3( viewMatrix ) * position, 1.0 );
  gl_Position = vec4( p.xy, p.w * 0.99999, p.w );
}`;
const SKY_FRAGMENT = `
uniform vec3 haze, zenith, sunColour, sunDir, wood;
uniform vec4 mood;   // night, cloud, moon, drift
varying vec3 vDir;
float h2( vec2 p ) { return fract( sin( dot( p, vec2( 127.1, 311.7 ) ) ) * 43758.5453 ); }
float n2( vec2 p ) {
  vec2 i = floor( p ), f = fract( p ); f = f * f * ( 3.0 - 2.0 * f );
  return mix( mix( h2( i ), h2( i + vec2( 1.0, 0.0 ) ), f.x ), mix( h2( i + vec2( 0.0, 1.0 ) ), h2( i + vec2( 1.0, 1.0 ) ), f.x ), f.y );
}
float ridge( float a, float seed ) {
  // Repeats around the full circle, so there is no seam behind the camera.
  vec2 c = vec2( cos( a ), sin( a ) );
  float hill = n2( c * 2.6 + seed ) * 0.6 + n2( c * 7.0 + seed ) * 0.4;
  float trees = n2( vec2( a * 150.0, seed ) ) * 0.6 + n2( vec2( a * 420.0, seed ) ) * 0.4;
  return hill * 0.055 + trees * 0.007;
}
void main() {
  vec3 d = normalize( vDir );
  float up = max( d.y, 0.0 ), a = atan( d.z, d.x );
  vec3 col = mix( haze, zenith, pow( smoothstep( 0.0, 0.75, up ), 0.55 ) );
  float s = max( dot( d, sunDir ), 0.0 );
  if ( up > 0.004 ) {
    vec2 q = d.xz / ( up + 0.16 ) * 1.35 + mood.w;
    float c = n2( q ) * 0.5 + n2( q * 2.1 + 3.1 ) * 0.27 + n2( q * 4.7 + 7.7 ) * 0.15 + n2( q * 9.9 ) * 0.08;
    float lit = n2( q + sunDir.xz * 0.35 ) * 0.5 + n2( ( q + sunDir.xz * 0.35 ) * 2.1 + 3.1 ) * 0.27;
    float body = smoothstep( 0.62 - 0.42 * mood.y, 0.86 - 0.30 * mood.y, c ) * smoothstep( 0.0, 0.16, up );
    vec3 cloud = mix( haze * 0.62, haze * 1.12 + sunColour * 0.10, clamp( 0.5 + ( c - lit - 0.115 ) * 3.0, 0.0, 1.0 ) );
    if ( mood.x > 0.0 ) {
      vec2 g = vec2( a * 60.0, asin( clamp( d.y, -1.0, 1.0 ) ) * 75.0 ), cell = floor( g );
      float star = step( 0.955, h2( cell ) ) * smoothstep( 0.20, 0.02, length( fract( g ) - 0.5 ) );
      col += star * mood.x * ( 1.0 - mood.y ) * 0.55 * smoothstep( 0.05, 0.35, up );
      col += vec3( 0.86, 0.86, 0.80 ) * mood.z * smoothstep( 0.99935, 0.99955, s ) * ( 0.75 + 0.35 * n2( d.xy * 90.0 ) );
    }
    col = mix( col, cloud, body * ( 0.55 + 0.4 * mood.y ) );
  }
  float open = 1.0 - 0.85 * mood.y;
  col += sunColour * open * ( pow( s, 7.0 ) * 0.14 + pow( s, 90.0 ) * 0.35 + ( 1.0 - mood.x ) * smoothstep( 0.9994, 0.9998, s ) * 3.0 );
  // Two wooded ridges beyond the edge of the map, deep in the haze.
  col = mix( col, mix( haze, wood, 0.16 ), 1.0 - smoothstep( 0.0, 0.0016, d.y - ridge( a, 3.7 ) - 0.012 ) );
  col = mix( col, mix( haze, wood, 0.32 ), 1.0 - smoothstep( 0.0, 0.0016, d.y - ridge( a, 9.1 ) * 0.62 ) );
  col = mix( haze, col, smoothstep( -0.012, 0.018, d.y ) );
  gl_FragColor = vec4( col, 1.0 );
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

const RAIN_VERTEX = `
attribute float tail;
uniform vec3 box, fall;
uniform float time;
varying float vFade;
void main() {
  vec3 p = mod( position * box + fall * time - cameraPosition, box ) - box * 0.5;
  vFade = smoothstep( 0.35, 0.9, length( p ) ) * ( 1.0 - 0.75 * tail );
  gl_Position = projectionMatrix * viewMatrix * vec4( p + cameraPosition - fall * tail * 0.022, 1.0 );
}`;
const RAIN_FRAGMENT = `
uniform vec3 tone;
varying float vFade;
void main() { gl_FragColor = vec4( tone, 0.30 * vFade );
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;

export function createFieldCamera(scene, { sun }) {
  const lens = new THREE.PerspectiveCamera(36, 16 / 9, .05, FAR);
  lens.layers.enable(1);
  const colour = () => ({ value: new THREE.Color() });
  const sky = new THREE.Mesh(new THREE.SphereGeometry(1, 24, 12), new THREE.ShaderMaterial({ name: "Field sky", side: THREE.BackSide, depthWrite: false,
    uniforms: { haze: colour(), zenith: colour(), sunColour: colour(), wood: colour(), sunDir: { value: new THREE.Vector3(0, 1, 0) }, mood: { value: new THREE.Vector4() } },
    vertexShader: SKY_VERTEX, fragmentShader: SKY_FRAGMENT }));
  sky.renderOrder = 900;          // after the solid things, so only open sky is painted
  const seeds = new Float32Array(DROPS * 6), tails = new Float32Array(DROPS * 2);
  let s = 41;
  const next = () => (s = (s * 16807) % 2147483647) / 2147483647;     // its own numbers: the scene's sequence stays as it was
  for (let i = 0; i < DROPS; i++) {
    for (let k = 0; k < 3; k++) seeds[i * 6 + k] = seeds[i * 6 + 3 + k] = next();
    tails[i * 2 + 1] = 1;
  }
  const streaks = new THREE.BufferGeometry();
  streaks.setAttribute("position", new THREE.BufferAttribute(seeds, 3));
  streaks.setAttribute("tail", new THREE.BufferAttribute(tails, 1));
  const rain = new THREE.LineSegments(streaks, new THREE.ShaderMaterial({ name: "Field rain", transparent: true, depthWrite: false,
    uniforms: { box: { value: new THREE.Vector3(...BOX) }, fall: { value: new THREE.Vector3(0, -9, 0) }, time: { value: 0 }, tone: colour() },
    vertexShader: RAIN_VERTEX, fragmentShader: RAIN_FRAGMENT }));
  for (const [mesh, name] of [[sky, "Field sky"], [rain, "Field rain"]]) {
    mesh.name = name; mesh.visible = false; mesh.frustumCulled = false; mesh.raycast = () => {};
    scene.add(mesh);
  }

  // Name signs, rings under people, halos turned to the map camera and its rain
  // are drawn for a viewer in the air. From the ground they are left out.
  const signs = [], hidden = [];
  const overlay = o => (o.isSprite && o.material.depthTest === false) || o.geometry?.type === "RingGeometry" ||
    o.name === "Floodlight glow" || o.name === "Lamp halo" || o.name === "Map rain" || o.name === "CI badge";
  function gather() {
    signs.length = 0;
    scene.traverse(o => { if (overlay(o)) signs.push(o); });
  }
  let clock = 0, near = 0, far = 0, open = false;
  const deep = new THREE.Color(.34, .50, .74), grey = new THREE.Color(.72, .78, .86);
  function begin(state, wind, dt) {
    if (open) return;
    open = true;
    clock = (clock + dt) % 600;
    const fog = scene.fog, u = sky.material.uniforms, foggy = state.mist > .5, [a, b] = HAZE[foggy ? "fog" : state.wet ? "wet" : "clear"];
    near = fog.near; far = fog.far;
    fog.near = a; fog.far = b;
    groundHaze(foggy ? .10 : .03);
    u.haze.value.copy(fog.color);
    u.zenith.value.copy(fog.color).multiply(state.wet || foggy ? grey : deep);
    u.sunDir.value.copy(sun.position).sub(sun.target.position).normalize();
    u.sunColour.value.copy(sun.color).multiplyScalar(state.wet || foggy ? .15 : .35 + .65 * (1 - state.night));
    u.wood.value.setRGB(.045, .06, .045).multiplyScalar(1 - .7 * state.night);
    u.mood.value.set(state.night, state.wet || foggy ? 1 : .35, state.wet || foggy ? 0 : state.night, clock * .004);
    rain.visible = state.wet;
    rain.material.uniforms.time.value = clock;
    rain.material.uniforms.fall.value.set(wind.x * 1.6, -9, wind.z * 1.6);
    rain.material.uniforms.tone.value.copy(fog.color).multiplyScalar(1.5).addScalar(.12);
    sky.visible = true;
    for (let i = 0; i < signs.length; i++) if (signs[i].visible) { signs[i].visible = false; hidden.push(signs[i]); }
  }
  function end() {
    if (!open) return;
    open = false;
    scene.fog.near = near; scene.fog.far = far;
    groundHaze(0);
    sky.visible = rain.visible = false;
    for (let i = 0; i < hidden.length; i++) hidden[i].visible = true;
    hidden.length = 0;
  }
  // Build the shaders before the first cut, for the target the picture is drawn to.
  function warm(renderer, target = null) {
    if (!renderer.compile) return;
    const old = renderer.getRenderTarget();
    sky.visible = rain.visible = true;
    renderer.setRenderTarget(target);
    renderer.compile(scene, lens);
    renderer.setRenderTarget(old);
    sky.visible = rain.visible = false;
  }
  function fit(aspect) {
    if (Math.abs(lens.aspect - aspect) < 1e-4) return;
    lens.aspect = aspect; lens.updateProjectionMatrix();
  }
  return { lens, sky, rain, begin, end, gather, warm, fit, get open() { return open; } };
}
