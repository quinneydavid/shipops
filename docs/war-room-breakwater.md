# Breakwater visual checks

Open the portable preview, select **Support sites** and cycle through the
bunker, relay, shelters, fuel depot and supply yard. Click a building or
parked vehicle to see the zone roster. Selecting a project opens its feed
record. The buildings occupy empty plots. They have no fabricated inventory
or activity counters. Three lots are planned even in lightly occupied zones.
Projects take priority and an occupied plot closes the roster.

[Relay and plant room](screenshots/breakwater/signal.jpg) ·
[Supply yard and truck lane](screenshots/breakwater/boom.jpg) ·
[Magpie radiator assembly](screenshots/breakwater/salvage.jpg)

## Following a machine

The first desktop pass showed several machines occupying the same approach.
One contact now holds each approach until it clears, including withdrawal.
Other gates can operate concurrently. A machine represents an overloaded
project. Its hardware is fiction and conveys no claim about the cause.
The camera follows the approach from outside, lifting at the gate.
Selecting a contact on desktop attaches its detailed body at the same
stride phase. TV keeps the smaller rig.

| Earlier approach | Single occupied lane |
| --- | --- |
| ![Overlapping bodies](screenshots/breakwater/approach.jpg) | ![One Magpie entering the ramp](screenshots/breakwater/ramp.jpg) |

These are Blender Cycles images made with the public demo. The camera and
mesh poses come from the map. The radiator image is a studio close-up.
Browser compositing, HUD and shader effects need separate Chromium checks.
Generate the portable demo and run both quality levels from the repository root.

```sh
python tools/portable_war_room.py Token-Wars.html
for mode in tv desktop; do
  node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html "$mode" --support
  node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html "$mode" --approaches
done
python tools/capture_war_room.py Token-Wars.html captures
```

See [TV measurements](war-room-draw-rate.md) for the hardware check
and [NAS input](war-room-nas-health.md) for optional storage monitoring.
