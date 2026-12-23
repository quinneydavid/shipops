# War Room close-ups: the field camera

The TV channel (`#/war?broadcast=1`) sometimes cuts to a camera near the ground, for 5 to 9 seconds
(the engineer about 4: the shot ends when his work does).
A yellow tag `FIELD CAMERA` says where it is. The captions stay.
The counters leave the picture during a shot. The live badge and the clock move to the top right corner. The code is in
`shipops/web/static/js/closeups.js` (director), `sightlines.js` (what stands in the way) and
`fieldcam.js` (lens, sky, haze and rain).

## What it shows

| Shot | Only when |
| --- | --- |
| Truck or Bison on the road | a merge, delivery, image, export or supply reading sent it |
| Guards open fire | a machine stands at the gate and they are firing at it |
| Engineer at the floodlight | the cluster or storage reads healthy again after an outage |
| Export ship leaves | a published project's container is on board |
| Machines | a quota or login warning sent them, or an attack is on the march |
| Recovery crew cuts up or loads a wreck | the crew is at work on a machine that fell in an attack |
| Finished or failed build on its belt | a builder or runner counted one more finished job |
| Scout drone takes off or comes home | its GPU or local model reading changed |
| Quiet evening at the fire | a camp is out: evening, and the project's readings are calm |
| Front line (two views), river bridge | nothing happens. Still scenery, at most once in about 80 seconds |

Patrol cars have no reading behind them, so they are never the subject. They may drive through the picture.
A shot moves nothing in the scene and starts no event.

## What ends it

A lead story, an overloaded base, a held site, a pinned base, an old feed or any other camera story takes
the screen back in the same frame. After a story there is no close-up for 20 seconds. The map
camera goes on underneath, so the cut back is clean. A shot also ends when its subject is gone, leaves the
picture or stays hidden for 0.3 seconds, or when something comes close to the lens.

## Where it may stand

Every shot is planned before the cut. The director tries places around the subject and takes the first where

- the lens stands on dry ground beside the road, clear of walls and of everything that moves,
- it sees the subject from the first moment to the last, and a truck along its whole way,
- no post or wall stands right in front of the lens.

It knows the cranes and belts, drones, camps, wrecks and recovery trucks too, where they stand and while they
move. A new thing that moves needs a box in `movers()` and a name in `CROWD`, both in `closeups.js`.

If no place is good there is no shot. The search is spread over frames. The camera turns at most
0.42 radians a second and has a small handheld drift.

## Switches

- `closeups=0` in the address turns it off on the TV.
- The desktop map and the screensaver never start one. The button `Close-up` shows one by hand, and
  `closeups=1` turns the director on.
- A device that draws two shots in a row clearly slower than the map (under 70% of its own rate, or
  under 12 pictures a second) gets no more until the page loads again.

Signs, halos and rings are made for the map camera and are hidden during a shot. Contact shadows
(desktop) pause as well.

Check: `tools/check_closeup.mjs` (`--closeup`), in all three modes.
