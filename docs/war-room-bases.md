# Project bases

Select **Project bases** to cycle through sites. Select a building to see
its project and the design in the inspector. The designs are visual identities.
A project that looks like a vault does not own the shared approval vault.
The maintenance tractor in the hangar stays parked in its service bay.

| Before | After |
| --- | --- |
| ![Four identical compute halls in the core compound](screenshots/bastions/before.jpg) | ![Four different buildings on the same four foundations](screenshots/bastions/after.jpg) |

The [TV view](screenshots/bastions/tv.jpg) shows the same four example projects
using the lowest detail models. All screenshots are from the offline game.

| Existing building field | Base design | Recognition cue |
| --- | --- | --- |
| `command`, `tower` | [Command post](screenshots/bastions/command.jpg) | A rotating rectangular radar above a raised observation deck |
| `vault` | [Armoured archive](screenshots/bastions/vault.jpg) | A recessed round blast door, roof armour and a large extractor |
| `garage`, `hangar`, `depot` | [Vehicle hangar](screenshots/bastions/garage.jpg) | A curved roof over a striped vehicle bay |
| `dome`, `lab` | [Sensor station](screenshots/bastions/dome.jpg) | A white faceted dome next to two cooling tanks |
| `factory` or missing field | [Compute hall](screenshots/clearance/live.jpg) | Parallel banks of fans and cooling pipes |

The renderer reads only the existing sanitised `building` field. The dashboard
uses the registry choice where available. Otherwise it uses keyword rules
and a stable choice based on the project name. No project text is sent to a
classifier. A design change refits the structure on its existing lot. A change
between two kinds with the same design leaves the mechanism running.

All five designs use the same 14 m by 10 m foundation before map scaling.
VM sizing and construction use the existing [placement rules](war-room-feed.md#compound-placement-and-verification).
Cold, parked and powered-off sites stop their machinery and darken their lights.
The new catalogue contains four roots arranged side by side for inspection.
The game loads one catalogue on TV and two on desktop. Each project clones
only its own root and plays only the corresponding track. Geometry is shared.

## Offline checks

```sh
pytest --basetemp=.pytest-tmp tests/test_bison.py
python tools/portable_war_room.py dist/war-room.html
for mode in desktop tv relay
do
    node --experimental-vm-modules tools/check_scene.mjs dist/war-room.html "$mode" --bastions
done
```

The scene check exercises all nine kinds and an absent kind, full-size
foundations, rotating parts, the construction scaffold, independent lights,
a power cut, a model change and reordered records. It samples geometry
in the loaded scene. See the [Blender source and credits](../shipops/web/static/models/CREDITS.md#coalition-project-buildings).

## Building size and growth

Every project building is drawn at one size (`BASE_SCALE` in `bases.js`), whatever the number of
projects. Workshops, barracks, towers and road traffic are in proportion to it.

A home base has a fixed number of plots. When it is full, the next projects move into a forward base
beside the east road. A forward base seats up to 16 and is only as deep as it needs to be. There is
room for four, about 85 projects in all. Only beyond that do buildings get smaller.

The ground is shaped when the page opens. If new projects need another base, the page reloads once.
A project keeps its plot between readings. `node tools/check_scene.mjs PAGE tv --growth` tests this
with 25, 45 and 80 projects.
