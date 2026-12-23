# Checkpoint patrol

These are Blender renders. The [outpost](outpost.jpg) and [motor pool](fleet-pool.jpg)
use game geometry, sampled with simplified materials and lighting. The [patrol](patrol.jpg)
is a Cycles still from the recorded TV clip. Watch it while the native or relay profile
establishes a connection. The standalone MP4 is silent.

| Human assets | In the scene |
| --- | --- |
| [Rover](rover.jpg) and [Mule](carrier.jpg) | Patrol road and cargo bays |
| [Checkpoint](checkpoint.jpg) | Scanner and floodlights at the gate |
| [Field personnel](personnel.jpg) and [Sentinel](sentinel.jpg) | Engineers, guards and dockworker mechs |
| [Armour](armour.jpg) and [Flight deck](flight.jpg) | Combat vehicles and deployment helicopter |

The game draws Blender GLBs with Three.js. Procedural terrain, water, port equipment,
some structures, smaller props, effects and the HUD are still drawn in code. The
public demonstration uses fixture records and runs offline. The live room takes
only the sanitised TV feed. The recorded patrol carries no status information.

Run the following commands from the repository root. Browser screenshots require
Playwright Chromium and the TV dependencies. Use a new output directory for review.

```sh
python tools/portable_war_room.py Token-Wars.html
node --experimental-vm-modules tools/check_portable.mjs Token-Wars.html
node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --placement
node tools/check_bridge.mjs
python tools/capture_war_room.py Token-Wars.html capture
```
