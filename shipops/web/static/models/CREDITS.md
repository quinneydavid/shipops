# 3D models

All GLBs in the War Room are original ShipOps assets generated with Blender.
Three.js provides the terrain, live overlays, effects and additional set dressing.

## H-28 Bison

Original ShipOps model and procedural materials by Astra. No external meshes,
textures or HDRIs. Rebuild with Blender 4.5 from the repository root.

```sh
blender -b -P tools/blender/bison.py -- --out shipops/web/static/models/bison.glb
blender -b -P tools/blender/bison.py -- --out shipops/web/static/models/bison-mid.glb --lod 1
blender -b -P tools/blender/bison.py -- --out shipops/web/static/models/bison-low.glb --lod 2
```

The files use metres, Y up and forward along positive Z. Each includes the
`work` action on the fork carriage and a separate cargo assembly. The Blender
materials `Hazard lamp`, `Reverse lamp` and `Stop lamp` let each truck signal
independently of its cargo. Each roller pivot carries its radius in metres.
The near and middle models use the `HalfPitch` and `FullPitch` shape keys
to cycle 36 or 24 steel shoes per bogie. The broadcast loads only the
low-detail file (1,920 triangles) with eight moving rollers and a simplified
belt. These prototypes use uncompressed geometry.

## GPU exchange

Original Blender geometry, procedural surfaces and lighting. No external assets.
Rebuild with Blender 4.5 in the repository root.

```sh
blender -b -P tools/blender/exchange.py -- --out shipops/web/static/models/exchange.glb
blender -b -P tools/blender/exchange.py -- --out shipops/web/static/models/exchange-mid.glb --lod 1
blender -b -P tools/blender/exchange.py -- --out shipops/web/static/models/exchange-low.glb --lod 2
```

The GLB uses metres and Y up. The loading bay opens along positive Z.
The broadcast loads only the low-detail asset. The meter uses a single reported
quota at a time. The transfer, bridge, cables and cartridge share a 240-frame timeline. The four fan pivots turn around
the vertical axis. The cartridges visually represent access to inference capacity.

## Spindle

An original six-legged field machine. The materials are procedural. The leg
actions use two alternating tripods with an analytical knee solver. No outside
meshes, textures, motion capture or lighting maps are used.

```sh
blender -b -P tools/blender/spindle.py -- --out shipops/web/static/models/spindle.glb
blender -b -P tools/blender/spindle.py -- --out shipops/web/static/models/spindle-mid.glb --lod 1
blender -b -P tools/blender/spindle.py -- --out shipops/web/static/models/spindle-low.glb --lod 2
```

The TV loads the low version only. The machine signal is synthesised by Web Audio.

## Courier

Original human-operated maintenance drone, with procedural materials, four
ducted rotors, a tool clamp and twin status lights above the clamp.
The blue identification lights stay independent of the crew signals.
The Blender `land` action retracts the clamp, levels the hull and stops
the fans. The four matching pads and their contact rails are generated
by `tools/blender/apron.py` as part of the service apron.
No external assets.

```sh
blender -b -P tools/blender/courier.py -- --out shipops/web/static/models/courier.glb
blender -b -P tools/blender/courier.py -- --out shipops/web/static/models/courier-mid.glb --lod 1
blender -b -P tools/blender/courier.py -- --out shipops/web/static/models/courier-low.glb --lod 2
```

## Magpie

Small raider carrying salvaged consumer hardware. Original meshes and materials.
The chassis uses the Spindle leg solver at 52% scale. Two steel rails support an
external radiator with coolant hoses running to the CPU. Six fans turn at every
detail level. The centre GPU fan spins opposite its neighbours. All hardware is
unbranded. The optional close-up uses procedural studio lighting.

```sh
blender -b -P tools/blender/magpie.py -- --out shipops/web/static/models/magpie.glb --still salvage.png
blender -b -P tools/blender/magpie.py -- --out shipops/web/static/models/magpie-mid.glb --lod 1
blender -b -P tools/blender/magpie.py -- --out shipops/web/static/models/magpie-low.glb --lod 2
```

## Magpie recognition film

The silent three-second insert in `../tv/magpie.mp4` uses the original Magpie GLB,
its walk action and a procedural service road. No external material was used.
The active TV channel now uses the patrol film instead.

```sh
blender -b -P tools/blender/magpie_film.py -- --out shipops/web/static/tv/magpie.mp4 --width 896 --samples 2
```

## Field workshop

This original 4.2 × 4.6 m fabrication bay uses procedural geometry and materials.
The four-second `work` action moves the `Torch` pivot along the gantry. Its origin
is the nozzle tip. Each builder controls its own `Bay signal` strip. The two
lighter meshes batch opaque surfaces by assembly, using three draws per bay.

```sh
blender -b -P tools/blender/workshop.py -- --out shipops/web/static/models/workshop.glb
blender -b -P tools/blender/workshop.py -- --out shipops/web/static/models/workshop-mid.glb --lod 1
blender -b -P tools/blender/workshop.py -- --out shipops/web/static/models/workshop-low.glb --lod 2
```

## Field bridge

This original 9.4 m bridge has six modular steel bays, cast concrete supports and
a 2.5 m deck running along X. The road surface sits 0.15 m above the asset origin.
The generator builds each plate, bolt, tyre mark and reflector in Blender. No
external textures or meshes were used. TV loads one vertex-coloured mesh.

```sh
blender -b -P tools/blender/bridge.py -- --out shipops/web/static/models/bridge.glb
blender -b -P tools/blender/bridge.py -- --out shipops/web/static/models/bridge-mid.glb --lod 1
blender -b -P tools/blender/bridge.py -- --out shipops/web/static/models/bridge-low.glb --lod 2
node tools/check_bridge.mjs
```

## Compound and forest

The server hall, apron, watchtower, perimeter panels and fir are original
ShipOps geometry with procedural materials and vertex colours. No external
meshes, textures or lighting maps were used. The hall uses the `work` action
for cooling fans. Each instance has its own power and rack lighting.
The wall and tree files use identity transforms for GPU instancing.

```sh
for asset in hall apron watchtower perimeter fir; do
    blender -b -P "tools/blender/$asset.py" -- --out "shipops/web/static/models/$asset.glb"
    blender -b -P "tools/blender/$asset.py" -- --out "shipops/web/static/models/$asset-mid.glb" --lod 1
    blender -b -P "tools/blender/$asset.py" -- --out "shipops/web/static/models/$asset-low.glb" --lod 2
done
```

Models use metres at authoring scale. The tactical map scales each compound
to keep its service and vehicle areas inside its walls. These GLBs are
uncompressed. All GLBs in this group are under 2 MB.

### Motor pool

Original four-bay service yard, solar canopy, lift and wheel stops. The script
bakes the road markings, shade and wear into vertex colours. No external images.

```sh
blender -b -P tools/blender/motor_pool.py -- --out shipops/web/static/models/motor-pool.glb
blender -b -P tools/blender/motor_pool.py -- --out shipops/web/static/models/motor-pool-mid.glb --lod 1
blender -b -P tools/blender/motor_pool.py -- --out shipops/web/static/models/motor-pool-low.glb --lod 2
```

### R-28 Rover and C-28 Mule

Original Blender models with independent wheel pivots, a removable gun pod
and interchangeable canvas, crates and fuel modules. All materials are generated
by the scripts. The Mule uses a 0.30 tactical map scale and the Rover uses map units.

```sh
for asset in rover carrier; do
    blender -b -P "tools/blender/$asset.py" -- --out "shipops/web/static/models/$asset.glb"
    blender -b -P "tools/blender/$asset.py" -- --out "shipops/web/static/models/$asset-mid.glb" --lod 1
    blender -b -P "tools/blender/$asset.py" -- --out "shipops/web/static/models/$asset-low.glb" --lod 2
done
```

## Checkpoint

Original Blender geometry with a fixed scan portal, armoured sentry cabin,
floodlights and painted hazard bands on the piers. No external assets. The
road centre is the model origin. The half-scale installation leaves 2.12
map units across the approach and 2.19 or more overhead. The floodlights
follow the perimeter dusk circuit. No simulated approvals control traffic.

```sh
blender -b -P tools/blender/checkpoint.py -- --out shipops/web/static/models/checkpoint.glb
blender -b -P tools/blender/checkpoint.py -- --out shipops/web/static/models/checkpoint-mid.glb --lod 1
blender -b -P tools/blender/checkpoint.py -- --out shipops/web/static/models/checkpoint-low.glb --lod 2
```

### Engineer, guard and Sentinel

Original hard-hat engineer, outpost guard and D-28 industrial guard mech.
All three have articulated pivots and eight named actions. The output name
selects the engineer or the guard. No external textures, meshes or HDRIs.

```sh
for asset in engineer guard sentinel; do
    script=personnel
    if [ "$asset" = sentinel ]; then script=sentinel; fi
    blender -b -P "tools/blender/$script.py" -- --out "shipops/web/static/models/$asset.glb"
    blender -b -P "tools/blender/$script.py" -- --out "shipops/web/static/models/$asset-mid.glb" --lod 1
    blender -b -P "tools/blender/$script.py" -- --out "shipops/web/static/models/$asset-low.glb" --lod 2
done
```

### Staff officer, command table and battle damage

Original staff officer, folding command table, dispatch case and hall damage.
The officer shares the personnel script and adds set, watch and salute.
Soot and scorch marks fade through vertex alpha. No external art is used.

```sh
blender -b -P tools/blender/personnel.py -- --out shipops/web/static/models/officer.glb
blender -b -P tools/blender/personnel.py -- --out shipops/web/static/models/officer-mid.glb --lod 1
blender -b -P tools/blender/personnel.py -- --out shipops/web/static/models/officer-low.glb --lod 2
for asset in fieldtable damage; do
    blender -b -P "tools/blender/$asset.py" -- --out "shipops/web/static/models/$asset.glb"
    blender -b -P "tools/blender/$asset.py" -- --out "shipops/web/static/models/$asset-low.glb" --lod 2
done
```

### Floodlight mast

Original lattice mast, lamp frame and switchgear for the project compounds.
The game turns the lamp frame on its own pivot. No external art is used.

```sh
blender -b -P tools/blender/floodlight.py -- --out shipops/web/static/models/floodlight.glb
blender -b -P tools/blender/floodlight.py -- --out shipops/web/static/models/floodlight-low.glb --lod 1
```

### Armoured vehicles

Original tracked tank and eight-wheel personnel carrier. All geometry and finishes
are scripted. Turrets turn towards targets and each shot starts at the barrel tip.

```sh
for asset in tank apc; do
    blender -b -P tools/blender/armour.py -- --out "shipops/web/static/models/$asset.glb"
    blender -b -P tools/blender/armour.py -- --out "shipops/web/static/models/$asset-mid.glb" --lod 1
    blender -b -P tools/blender/armour.py -- --out "shipops/web/static/models/$asset-low.glb" --lod 2
done
```

### Kestrel and landing deck

Original utility helicopter with independent main and tail rotors, recessed
deck lighting and strobe. All surfaces are generated in Blender.

```sh
for asset in helicopter helipad; do
    blender -b -P tools/blender/flight.py -- --out "shipops/web/static/models/$asset.glb"
    blender -b -P tools/blender/flight.py -- --out "shipops/web/static/models/$asset-mid.glb" --lod 1
    blender -b -P tools/blender/flight.py -- --out "shipops/web/static/models/$asset-low.glb" --lod 2
done
```

### Recorded checkpoint patrol

The tuning clip in `../tv/patrol.mp4` uses the R-28, portal, road and surrounding
set rendered in Blender Cycles. The TV image adds sound and the recorded label.
The clip is three seconds at 30 frames per second, without live records.

```sh
blender -b -P tools/blender/patrol_film.py -- --out shipops/web/static/tv/patrol.mp4
```

### Project infrastructure

Original H-28 site kit, generated entirely in Blender. The crane lift is a
looping action. The War Room drives each scaffold lift, silo meter, folding
terminal and retractable signal mast from the project record. All three models
use the apron origin. The optional studio proof adds the hall and apron after
export. No external meshes, textures or HDRIs.

```sh
blender -b -P tools/blender/infrastructure.py -- --out shipops/web/static/models/infrastructure.glb
blender -b -P tools/blender/infrastructure.py -- --out shipops/web/static/models/infrastructure-mid.glb --lod 1
blender -b -P tools/blender/infrastructure.py -- --out shipops/web/static/models/infrastructure-low.glb --lod 2

### River terminal

Original ShipOps assets generated by `tools/blender/dockyard.py` in Blender 4.5.
The quay includes its fixed freight, office, fenders, rails and lights. The gantry
uses independent Trolley, Ropes and Spreader pivots. The moving project container
uses the same mounting points on the feeder, crane, apron and carrier. All
geometry and materials are procedural. No third-party textures or models.

Generate each of `quay`, `gantry`, `feeder`, `container` with the corresponding
basename. Use `--lod 0` for the full mesh, `--lod 1` with `-mid` and `--lod 2`
with `-low`. For example

```sh
blender -b -P tools/blender/dockyard.py -- --out shipops/web/static/models/gantry-low.glb --lod 2
node tools/check_harbour.mjs
```

### Retired outpost

Original shattered server hall and machine salvage relay generated by
`tools/blender/ruin.py`. The script builds the geometry and vertex colours
without external assets. The desktop and TV views instance the mid and low
meshes respectively. The full mesh is for close renders.

```sh
blender -b -P tools/blender/ruin.py -- --out shipops/web/static/models/ruin.glb
blender -b -P tools/blender/ruin.py -- --out shipops/web/static/models/ruin-mid.glb --lod 1
blender -b -P tools/blender/ruin.py -- --out shipops/web/static/models/ruin-low.glb --lod 2
```

## Blackstart

Original ShipOps power station, generator bank, salvaged desktop towers,
rail extractor and telehandler rebuilt as a board recovery arm. The yellow
panels belong to the donor machine. A surveillance camera sits between the
jaws. The head follows the exchange clock and holds its pose during a supply
stop. Modelled in metres by `tools/blender/blackstart.py`.
Run with `--lod 0`, `--lod 1` and `--lod 2` to build `blackstart.glb`,
`blackstart-mid.glb` and `blackstart-low.glb`. No external textures.
The remote harvester drives the sled and impellers. This is a second
view of the same exchange cycle. It adds no usage or power readings.

### Gate defence and repair

Original Blender turret and rail-mounted welding carriage with independently
driven pivots and lamps. The pedestal mounts on the scanner roof. The rail
straddles the adjacent perimeter panel. The optional studio render imports
the local checkpoint and perimeter models after export. No external assets.

```sh
blender -b -P tools/blender/defence.py -- --out shipops/web/static/models/defence.glb
blender -b -P tools/blender/defence.py -- --out shipops/web/static/models/defence-mid.glb --lod 1
blender -b -P tools/blender/defence.py -- --out shipops/web/static/models/defence-low.glb --lod 2

### Supply vault

Original industrial bunker, sliding drum and transfer cassette generated by
`tools/blender/vault.py` with procedural geometry and materials. No external
assets. The two action tracks run together once per reported vault delivery.
The desktop uses the mid mesh, TV uses the low mesh, and close renders use
the full mesh.

```sh
blender -b -P tools/blender/vault.py -- --out shipops/web/static/models/vault.glb
blender -b -P tools/blender/vault.py -- --out shipops/web/static/models/vault-mid.glb --lod 1
blender -b -P tools/blender/vault.py -- --out shipops/web/static/models/vault-low.glb --lod 2

### Runner barracks

Original procedural field shelter and dispatch terminals created in Blender 4.5
with `tools/blender/barracks.py`. All finishes and geometry are generated
locally. The moving figures reuse the original engineer rig from
`tools/blender/personnel.py`. No external artwork or textures.

```sh
blender -b -P tools/blender/barracks.py -- --out shipops/web/static/models/barracks.glb --lod 0
blender -b -P tools/blender/barracks.py -- --out shipops/web/static/models/barracks-mid.glb --lod 1
blender -b -P tools/blender/barracks.py -- --out shipops/web/static/models/barracks-low.glb --lod 2
node tools/check_barracks.mjs
```

### Build queue yards

Original procedural paving, barriers, roller doors and lane boards created in
Blender 4.5 with `tools/blender/queue_yard.py`. The trucks reuse the original
carrier. No external artwork or textures.

```sh
blender -b -P tools/blender/queue_yard.py -- --out shipops/web/static/models/queue-yard.glb --lod 0
blender -b -P tools/blender/queue_yard.py -- --out shipops/web/static/models/queue-yard-low.glb --lod 2
```

### Conveyors and finished pieces

Original belt, crane, skip, goods lift and one finished piece per platform,
created in Blender 4.5 with `tools/blender/conveyor.py`. No external artwork,
logos or textures.

```sh
blender -b -P tools/blender/conveyor.py -- --out shipops/web/static/models/conveyor.glb --lod 0
blender -b -P tools/blender/conveyor.py -- --out shipops/web/static/models/conveyor-low.glb --lod 1
```

### Scout drones

Original ducted quadcopter and landing pad, created in Blender 4.5 with
`tools/blender/recon.py`. No external artwork or textures.

```sh
blender -b -P tools/blender/recon.py -- --out shipops/web/static/models/recon.glb --lod 0
blender -b -P tools/blender/recon.py -- --out shipops/web/static/models/recon-low.glb --lod 1
```

### Golden image armoury

Original drive carousel and hydraulic press, procedural geometry and
materials from `tools/blender/armoury.py`. Both action tracks share a
six-second loop. The press lifts before the carousel turns. No external assets.

```sh
blender -b -P tools/blender/armoury.py -- --out shipops/web/static/models/armoury.glb
blender -b -P tools/blender/armoury.py -- --out shipops/web/static/models/armoury-mid.glb --lod 1
blender -b -P tools/blender/armoury.py -- --out shipops/web/static/models/armoury-low.glb --lod 2

### Road lights and river swifts

Original procedural models built by `tools/blender/roadside.py` in Blender 4.5.
The mast and lens are instanced separately so the lens follows the shared
night lighting. Each swift has a forked tail and two independent shoulder
pivots. Both assets use vertex colour with no external sources.

Generate each of `streetlight` and `swift` using the matching output name.
Use `--lod 0` for full detail, `--lod 1` for `-mid` or `--lod 2` for `-low`.

```sh
blender -b -P tools/blender/roadside.py -- --out shipops/web/static/models/streetlight-low.glb --lod 2
blender -b -P tools/blender/roadside.py -- --out shipops/web/static/models/swift-low.glb --lod 2
node tools/check_roadside.mjs


### Commit stores and inspection lanes

Original instanced dispatch cases, magazines and vehicle lifts, generated in
Blender without external assets. Each project displays up to twelve cases.
Its panel shows the full daily count when reported. A PR trip pairs the Mule
with an armed Rover for scout, an APC for standard, or a tank for artillery.
An unreported tier leaves the equipment bay empty and uses an unarmed liaison
Rover on the trip. The full mesh is for renders.

```sh
blender -b -P tools/blender/supply.py -- --out shipops/web/static/models/supply.glb
blender -b -P tools/blender/supply.py -- --out shipops/web/static/models/supply-mid.glb --lod 1
blender -b -P tools/blender/supply.py -- --out shipops/web/static/models/supply-low.glb --lod 2
node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --convoys
```

### Outpost service sites

Original meshes and materials generated by `tools/blender/fieldworks.py`. The five
sites use local pivots, linear vertex colour with ray-cast contact occlusion, and
a shared lamp circuit. The metal cylinders have a separate surface. No external
textures, models or HDRIs are required. The two exports stay below 1 MB each.

```sh
blender -b -P tools/blender/fieldworks.py -- --out shipops/web/static/models/fieldworks.glb
blender -b -P tools/blender/fieldworks.py -- --out shipops/web/static/models/fieldworks-low.glb --lod 2
node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --support
```

### Field radio relay

The edge outpost’s spare communications plot uses an original segmented parabolic dish,
independent azimuth and elevation drives, a radio shelter and a backup VHF
antenna. The Blender source bakes contact shadows into vertex colours. The
on-air lamps share one circuit, independent of the dusk lighting. The fixed
mast in the fieldworks kit remains available if the relay fails to load.
All geometry and finishes are procedural. No external art is required.

```sh
blender -b -P tools/blender/relay.py -- --out shipops/web/static/models/relay.glb
blender -b -P tools/blender/relay.py -- --out shipops/web/static/models/relay-low.glb --lod 2
node tools/check_relay.mjs
```

### Service crew

Original engineer gestures in `tools/blender/personnel.py` include radio,
signal and reset across all detail levels. The service interlock, its
spring-return lever and the status lenses are original Blender geometry.
The lever shares the operator's local frame. No external art is used.

```sh
blender -b -P tools/blender/interlock.py -- --out shipops/web/static/models/interlock.glb
blender -b -P tools/blender/interlock.py -- --out shipops/web/static/models/interlock-low.glb --lod 2
node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html tv --crew
```

### Exchange roads and checkpoint grades

`tools/blender/asphalt.py` generates the continuous pavement, drains,
edge markings and grade transitions. Its embedded 128 by 128 aggregate map
and vertex wear are generated from scratch. No external textures or HDRIs
are used. Rebuild with the following command.

```sh
blender -b -P tools/blender/asphalt.py -- --out shipops/web/static/models/asphalt.glb
```

### River crossing

`tools/blender/riprap.py` generates the stone banks, sedges, rescue ring and
depth staff with original geometry and vertex colours. No external assets.

```sh
blender -b -P tools/blender/riprap.py -- --out shipops/web/static/models/riprap.glb
blender -b -P tools/blender/riprap.py -- --out shipops/web/static/models/riprap-low.glb --lod 2
```

### Hauler motor lift

The apron uses original Blender geometry and vertex colours. Twelve steel
shutter panels cover a recessed hydraulic bed. The four inset signals share
the `LiftSignal` material. Scale the `Shutter` node on glTF Z from 1 to
0.001 to retract it into the rear cassette. No external art is required.

```sh
blender -b -P tools/blender/motor_lift.py -- --out shipops/web/static/models/motor-lift.glb
blender -b -P tools/blender/motor_lift.py -- --out shipops/web/static/models/motor-lift-low.glb --lod 2
```

### Apron selection

Original ShipOps corner brackets, drawn in Blender with vertex colours.
The desktop mesh adds paired ticks. Both versions follow the service
apron's off-centre footprint. The viewer displays the colours unlit for
night readability. No external meshes, textures or HDRIs.

```sh
blender -b -P tools/blender/selection.py -- --out shipops/web/static/models/selection.glb
blender -b -P tools/blender/selection.py -- --lod 2 --out shipops/web/static/models/selection-low.glb
```

## Coalition project buildings

Original models by the ShipOps War Room project. The command post, armoured
archive, vehicle hangar and sensor station share one Blender catalogue per
level of detail. All geometry and materials are generated by the script.
Ambient occlusion is baked into vertex colours with short rays in assembly
space. The radar and three cooling rotors have separate tracks in the
`work` action. No external textures, audio or models are used.

```sh
for lod in 0 1 2
do
    case "$lod" in
        0) suffix="" ;;
        1) suffix="-mid" ;;
        2) suffix="-low" ;;
    esac
    blender -b -P tools/blender/bastions.py -- --lod "$lod" --out "shipops/web/static/models/bastions$suffix.glb"
done
```

The existing Hydro hall remains the compute building. See its generation
instructions above.

## Climbing construction frame

Original model by the ShipOps War Room project. The Blender script generates
the steel trusses, telescoping columns and two halves of the deck. Four named
pivots move with the project reading. Contact shading is baked into vertex
colours for each assembly. The model uses no external assets.

```sh
for lod in 0 1 2
do
    case "$lod" in
        0) suffix="" ;;
        1) suffix="-mid" ;;
        2) suffix="-low" ;;
    esac
    blender -b -P tools/blender/frame.py -- --lod "$lod" --out "shipops/web/static/models/frame$suffix.glb"
done
```

## Coalition field standard

Original model by the ShipOps War Room project, built in Blender 4.5.
The carriage holds the pennant and cleats. Blender shape keys bend the
fabric and its sewn markings together. The team colour, lamp and wind
weights are set per project. No outside assets or textures.

```sh
blender -b -P tools/blender/standard.py -- --lod 0 --out shipops/web/static/models/standard.glb
blender -b -P tools/blender/standard.py -- --lod 1 --out shipops/web/static/models/standard-low.glb
```

## Image works

Original field packaging machine by the ShipOps War Room project. Blender
4.5 builds the housing, corrugated workpiece, shutter and sliding tool head.
The `work` action drives the carriage. The site controls the shutter and
signal strip. The model uses vertex colours and no external assets.

```sh
blender -b -P tools/blender/packager.py -- --lod 0 --out shipops/web/static/models/packager.glb
blender -b -P tools/blender/packager.py -- --lod 1 --out shipops/web/static/models/packager-low.glb
```

## Machine territory

Original Foundry, Heap, Cortex and Stripper by the ShipOps War Room project,
built in Blender 4.5 without external assets. The scene drives the named arm,
press, ring and drums, and the four signal materials.

```sh
blender -b -P tools/blender/territory.py -- --lod 0 --out shipops/web/static/models/territory.glb
blender -b -P tools/blender/territory.py -- --lod 1 --out shipops/web/static/models/territory-low.glb
```

## Old front line

Original wrecks, craters, defences and ruined city by the ShipOps War Room
project, built in Blender 4.5 without external assets. All props share one
vertex-coloured material and are drawn as instances.

```sh
blender -b -P tools/blender/battlefield.py -- --lod 0 --out shipops/web/static/models/battlefield.glb
blender -b -P tools/blender/battlefield.py -- --lod 1 --out shipops/web/static/models/battlefield-low.glb
```

## Moving front line

Original sandbag works, searchlight mast, machine barricade, relay spire,
contested ground, drone and drone roost by the ShipOps War Room project, built
in Blender 4.5 without external assets. All parts are drawn as instances.

```sh
blender -b -P tools/blender/frontline.py -- --lod 0 --out shipops/web/static/models/frontline.glb
blender -b -P tools/blender/frontline.py -- --lod 1 --out shipops/web/static/models/frontline-low.glb
```

## Evening camp

Original field kitchen, brazier, card table, rifle bench and work lamp by the
ShipOps War Room project, built in Blender 4.5 without external assets. The
camps are drawn as instances. The flame and the lamps are lit by the scene.

```sh
blender -b -P tools/blender/camp.py -- --lod 0 --out shipops/web/static/models/camp.glb
blender -b -P tools/blender/camp.py -- --lod 1 --out shipops/web/static/models/camp-low.glb
```

## Recovery crane

Original crane, winch hook, side racks and cut scrap by the ShipOps War Room
project, built in Blender 4.5 without external assets. The scene puts them on
the flatbed carrier and turns, stretches and lowers the crane.

```sh
blender -b -P tools/blender/recovery.py -- --lod 0 --out shipops/web/static/models/recovery.glb
blender -b -P tools/blender/recovery.py -- --lod 1 --out shipops/web/static/models/recovery-low.glb
```
