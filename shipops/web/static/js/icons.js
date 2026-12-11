// Line icons for ShipOps (drawn for this project, 16x16 grid, 1.5px strokes, colour from the text).
const P = {
  logo: '<path d="M8 1.75v8.5M8 2.5l4.5 6.25H8M3 11.25h10l-1.5 2.5h-7z"/>',
  home: '<path d="M2.5 7.25 8 2.75l5.5 4.5M4 6.25v7h8v-7M6.5 13.25v-3.5h3v3.5"/>',
  list: '<path d="M5.5 4h8M5.5 8h8M5.5 12h8M2.5 4h.5M2.5 8h.5M2.5 12h.5"/>',
  play: '<circle cx="8" cy="8" r="6"/><path d="M6.75 5.75v4.5L10.25 8z"/>',
  map: '<path d="M1.75 3.75 5.5 2.25l5 1.75 3.75-1.5v9.75l-3.75 1.5-5-1.75-3.75 1.5zM5.5 2.25V12M10.5 4v9.75"/>',
  clock: '<circle cx="8" cy="8" r="6"/><path d="M8 4.75V8l2.25 1.5"/>',
  key: '<circle cx="5.25" cy="10.75" r="2.75"/><path d="m7.25 8.75 5.5-5.5M10.75 5.25l1.75 1.75M9.25 6.75 10.5 8"/>',
  alert: '<path d="M8 2.25 14.25 13H1.75zM8 6.25v3M8 11.25v.25"/>',
  pulse: '<path d="M1.75 8.5h2.75l1.5-4 3 8 1.75-4.5h3.5"/>',
  sun: '<circle cx="8" cy="8" r="2.75"/><path d="M8 1.5v1.25M8 13.25v1.25M1.5 8h1.25M13.25 8h1.25M3.4 3.4l.9.9M11.7 11.7l.9.9M3.4 12.6l.9-.9M11.7 4.3l.9-.9"/>',
  moon: '<path d="M13 9.75A5.5 5.5 0 0 1 6.25 3a5.5 5.5 0 1 0 6.75 6.75z"/>',
  x: '<path d="m4 4 8 8M12 4l-8 8"/>',
  rocket: '<path d="M9.75 2.25c2.25 0 4 1.75 4 4L9 11 5 7zM5 7 2.75 7.5l-1 2 2.5-.25M9 11l-.5 2.25-2 1 .25-2.5M4.5 11.5 3 13"/>',
  check: '<circle cx="8" cy="8" r="6"/><path d="m5.5 8.25 1.75 1.75 3.25-3.5"/>',
  pr: '<circle cx="4.25" cy="3.75" r="1.5"/><circle cx="4.25" cy="12.25" r="1.5"/><circle cx="11.75" cy="12.25" r="1.5"/><path d="M4.25 5.25v5.5M11.75 10.75V6.5a2 2 0 0 0-2-2H7.5M9 3l-1.5 1.5L9 6"/>',
  shield: '<path d="M8 1.75 13.25 3.5v4c0 3.25-2.25 5.5-5.25 6.75C5 13 2.75 10.75 2.75 7.5v-4z"/><path d="m5.75 8 1.5 1.5 3-3"/>',
  build: '<path d="M2 13.25h12M3.5 13.25V7.5L8 4.5l4.5 3v5.75M6.5 13.25v-3h3v3M8 4.5V1.75h2.25"/>',
  up: '<path d="M8 13V3.5M4 7.25 8 3.25l4 4"/>',
  cloud: '<path d="M4.5 12.25a3 3 0 0 1-.25-6A4 4 0 0 1 12 6.5a2.9 2.9 0 0 1 .25 5.75z"/>',
  rain: '<path d="M4.5 9.75a3 3 0 0 1-.25-6A4 4 0 0 1 12 4a2.9 2.9 0 0 1 .25 5.75zM5.5 11.5l-.75 2M8.5 11.5l-.75 2M11.5 11.5l-.75 2"/>',
  storm: '<path d="M4.5 9.25a3 3 0 0 1-.25-6A4 4 0 0 1 12 3.5a2.9 2.9 0 0 1 .25 5.75M8.75 8 7 11h2.5l-1.75 3"/>',
  fog: '<path d="M2.5 6h11M1.75 9h12.5M3.5 12h9"/>',
  mic: '<rect x="5.75" y="1.75" width="4.5" height="7.5" rx="2.25"/><path d="M3.5 7.5a4.5 4.5 0 0 0 9 0M8 12v2.25M5.75 14.25h4.5"/>',
  gear: '<circle cx="8" cy="8" r="2.25"/><path d="M8 1.75v1.5M8 12.75v1.5M1.75 8h1.5M12.75 8h1.5M3.58 3.58l1.06 1.06M11.36 11.36l1.06 1.06M3.58 12.42l1.06-1.06M11.36 4.64l1.06-1.06"/>',
  tv: '<rect x="1.75" y="3.75" width="12.5" height="8.5" rx="1.25"/><path d="M5.25 14.25h5.5M5.75 1.5 8 3.75l2.25-2.25"/>',
  expand: '<path d="M2.25 6V2.25H6M10 2.25h3.75V6M13.75 10v3.75H10M6 13.75H2.25V10"/>',
  pip: '<rect x="1.75" y="2.75" width="12.5" height="10.5" rx="1.25"/><rect x="8.25" y="8" width="4" height="3.25" rx=".5"/>',
  dot: '<circle cx="8" cy="8" r="3" fill="currentColor"/>',
  // pipeline: step states and step kinds
  xcircle: '<circle cx="8" cy="8" r="6"/><path d="m5.75 5.75 4.5 4.5M10.25 5.75l-4.5 4.5"/>',
  spin: '<circle cx="8" cy="8" r="6" opacity=".3"/><path d="M8 2a6 6 0 0 1 6 6"/>',
  pending: '<circle cx="8" cy="8" r="6"/><circle cx="8" cy="8" r="1.25" fill="currentColor" stroke="none"/>',
  skip: '<circle cx="8" cy="8" r="6"/><path d="m3.75 12.25 8.5-8.5"/>',
  commit: '<circle cx="8" cy="8" r="2.5"/><path d="M1.75 8h3.75M10.5 8h3.75"/>',
  checklist: '<path d="m2.25 4 1 1 2-2M2.25 9.5l1 1 2-2M7.75 4.25h6M7.75 9.75h6M7.75 13.25h6"/>',
  box: '<path d="M8 1.75 13.75 4.5v7L8 14.25 2.25 11.5v-7zM2.25 4.5 8 7.25l5.75-2.75M8 7.25v7"/>',
  globe: '<circle cx="8" cy="8" r="6"/><path d="M2 8h12M8 2c1.6 1.75 2.4 3.75 2.4 6S9.6 12.25 8 14c-1.6-1.75-2.4-3.75-2.4-6S6.4 3.75 8 2z"/>',
};
export function icon(name, size = 16, label = "") {
  const a = label ? `role="img" aria-label="${label}"` : 'aria-hidden="true"';
  return `<svg class="i" width="${size}" height="${size}" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" ${a}>${P[name] || P.dot}</svg>`;
}
