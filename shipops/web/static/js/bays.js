// Where a project's vehicles stand on its lot, and how large they are drawn.
// Every road vehicle has one size in the whole scene, so a truck stays about
// twice the height of a soldier, parked or driving.
import * as THREE from "/static/vendor/three.module.min.js";
import { LOT } from "/static/js/lots.js";
import { BASE_SCALE } from "/static/js/bases.js";

export const ROAD_SCALE = .62;
const full = lot => lot.scale > BASE_SCALE - 1e-6;
export const vehicleScale = lot => full(lot) ? ROAD_SCALE : lot.scale * .42;

// Lot coordinates, with x pointing away from the gate. A base with one lot on
// this side of the gate parks in a line. Beside another lot, two rows of two
// leave room to turn in from the service aisle behind them. A long truck turns
// before it moves on, so its corners stay out of the next bay.
const LINE = { count: 4, front: 4, across: 4, x: 4.05, step: 2.7, z: 3.7, row: 0, aisle: 0, turn: true };
const PAIRS = { count: 4, front: 2, across: 2, x: 1.35, step: 2.7, z: 4.13, row: .93, aisle: 6.04, turn: true };
// Only a base with more projects than plots shrinks its lots. The page then
// reloads with a forward base, so this is a stopgap and keeps small vehicles.
const COMPACT = { count: 12, front: 6, across: 6, x: 2.9, step: 1.16, z: 3.42, row: .64, aisle: LOT.depth - LOT.rear - .2 };

export function bayPlan(lot, lots, gate) {
  if (!full(lot)) return COMPACT;
  return lots.some(o => o !== lot && o.z === lot.z && (o.x - gate) * (lot.x - gate) > 0) ? PAIRS : LINE;
}
export const bayAt = (plan, i, side) => new THREE.Vector3(
  side * (plan.x - (i % plan.across) * plan.step), .045, plan.z + Math.floor(i / plan.across) * plan.row);

// The crane handles full-size containers, so the truck under it is larger. It
// grows on the long harbour road, never at a base or at the crane itself.
export function haulScale(p, crane) {
  const far = (Math.hypot(p.x - crane.x, p.z - crane.z) - 5.6) / 10.4;
  return Math.pow(ROAD_SCALE, THREE.MathUtils.clamp(far, 0, 1));   // the same few per cent each second
}
