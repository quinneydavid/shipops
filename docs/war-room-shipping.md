# What moves in the War Room

ShipOps observes an image, a deployment and a successful live check separately.
An image can arrive while an earlier version is still serving traffic.
The ship, crane and flatbed move the image. A deployment sends a separate
convoy. Carrying the container home does not establish that a rollout succeeded.

| Ship to quay | Quay to flatbed | Return to the project |
| --- | --- | --- |
| ![Gantry lifting the turquoise container off the ship](screenshots/shipping/quay.jpg) | ![Gantry setting the container on a waiting flatbed](screenshots/shipping/load.jpg) | ![The same flatbed in its reserved space](screenshots/shipping/home.jpg) |

These 1080p Chromium captures follow one synthetic image event in the offline
demo. The truck was on the road at first, so the gantry set the container
down on the quay before loading it. A truck already in position can take it
directly. Four jobs can be active. When the harbour is full, the oldest job
has waited over 180 simulation seconds or a required model is missing, the
scene tries to place a supply truck in a free bay. A full apron can suppress
that fallback.

## Exports

When a project is published, a flatbed leaves its base with a container in
the team colour. It joins the queue on the harbour road. An empty ship then
comes up the river for it. The gantry lifts the container off the truck and
onto that ship, the truck drives home empty by the exit loop, and the ship
turns and carries the container down the river off the map.

- One publish sends one truck, one container and one ship. The `export` event
  comes from the audit record of a publish that put something new on the
  public copy: the first commit, a merged update or a release tag. A refused
  publish, a dry run, or an update still waiting for its checks sends nothing.
- Opening the page never replays an earlier publish. The recap can mention it.
- The feed carries the event word and the project name. It never carries the
  public repository, its address or its tags.
- A full or jammed harbour sends nothing. There is no substitute vehicle.

Arrivals and exports share one berth, one crane, three set-down bays, one
truck queue and the limit of four jobs. These rules keep them moving:

- An export calls its ship only when its truck has joined the queue. The ships
  for every truck ahead of it are then already ahead of its own.
- A loaded export truck waits for its own ship only while nobody else needs
  the crane. Otherwise the gantry sets its container down in a bay, and the
  ship takes it from there. With four jobs at most, a bay is always free or
  about to be.
- An arriving container can wait in a bay for its truck, as before.
- If an export truck is lost on the way, another truck brings the container.
  An empty truck that would then block it leaves by the exit loop, and its
  project sends another one to the back of the queue.

In the offline demo, choose **Send export** or call `__warRoom.publish(name)`
with `?drill=1`.

## Sharing the motor lift

A local deployment stays inside its compound, but the carriers still cross the
Bison lift. If a pickup stops on a supply limit, the carriers wait in their
bays until the empty Bison returns below the shutter. If the local column
leaves first, it keeps the lane through unloading and reverse parking.
A flatbed can still leave for the harbour to clear the parking row. Local carriers reversing
into their bays and trucks taking the extra turns to an outer lot line up
in the service aisle before passing the engineers.

| Before | With the lift reserved |
| --- | --- |
| ![A carrier approaches the occupied lift](screenshots/clearance/lift-before.jpg) | ![All three carriers wait beside the crew](screenshots/clearance/lift-after.jpg) |

These offline TV captures show the same moment in a nine-project compound
during a simulated rate limit. The `recall-clearance` scene check follows
the vehicles through both orders of arrival, including the return to an
outer lot and a harbour pickup. It checks visible vehicle and crew bounds
at each sampled step.

## Image works

Under **Map → Production & support**, choose **Image works** to look over
the rear wall at a project with a release record. The first stop favours
active builds. Select the machine to see the release and live check on the
project panel. The control disappears when the feed goes stale or there
are no release records with a machine.

| Building | Built | Shutter closed |
| --- | --- | --- |
| ![Blue lamp and working gantry](screenshots/packager/after.jpg) | ![Green lamp and stationary head](screenshots/packager/built.jpg) | ![Closed shutter](screenshots/packager/idle.jpg) |

The [previous rear strip](screenshots/packager/before.jpg) and [TV view](screenshots/packager/tv.jpg)
use the same offline camera position. The fixture pairs a deployed project
with a newer release in progress.

The [release controller](../shipops/release.py) can build several images
for one release. One workpiece represents the whole build. The machine
uses the release state that already passes through the TV feed.

- `building` opens the shutter and moves the head along its rails.
- `built` stops the head and lights the green strip. A poll can skip this
  short state. The machine only shows it when observed.
- Other states and missing readings close the shutter. Cold, powered-off
  or parked sites keep their machinery dark. The release record remains
  visible even when a project's machinery is off.
- A stale TV holds the picture. On resumption the head continues from its
  previous position if the project is still building.

The gantry never dispatches freight. There is no verified match between
an individual workpiece and a registry tag in this feed.

## The field standard

The pennant beside the command terminal shows whether the service has a
live confirmation. The inspector lists **Live check** separately from
**Release**. A deployment or a public route alone leaves the flag down.

| Failed check | Passing check during the hoist | Confirmed |
| --- | --- | --- |
| ![Amber beacon, flag lowered](screenshots/standard/failed.jpg) | ![Carriage halfway up the mast](screenshots/standard/hoist.jpg) | ![Green beacon and flag raised](screenshots/standard/after.jpg) |

These desktop captures use one offline example. Compare the [previous mast](screenshots/standard/before.jpg),
[desktop detail](screenshots/standard/raised.jpg) and [TV detail](screenshots/standard/tv.jpg).

- A passed pipeline check raises the standard. If the check is skipped or
  unavailable, a live release or explicit live stage can confirm service.
- A failed check overrides an earlier live release. The lamp turns amber,
  the flag descends and an active success announcement ends. A pending or
  running check keeps the standard down with the lamp dark. Powered-off
  sites have no lamp glow.
- A new matching live event triggers a hoist. A repeat of the same event ID
  cannot restart it. An already confirmed snapshot sets the height quietly.
  A release confirmation can arrive through the audit feed without a release
  field. Later snapshots need their own evidence to keep the flag raised.
- The mast displays the latest feed reading. A passing check can include a
  sign-in response and does not identify the version behind a route.

## Reading the feed

The first passed tag or revision becomes a private baseline. Later changes
with a passed stage emit an event. A pending or failed check, missing marker,
or repeat alone cannot dispatch a vehicle. A collector can miss intermediate
versions between checks. The TV gets neither tag nor revision. The browser
ignores duplicate event IDs within its replay history.

The table covers the event vocabulary in [tv.py](../shipops/tv.py).
Some events are reports. Sustained motion also needs a current snapshot.
A permitted event name by itself does not imply that a collector produces it.

| Feed events | What the viewer sees |
| --- | --- |
| `image` | New successful registry tag after baseline. Ship, crane and flatbed, subject to the harbour limits above. |
| `deploy` | Changed successful deployment revision. A carrier convoy and helicopter response. |
| `export` | A publish that went out. Flatbed, crane and a ship leaving, subject to the harbour limits above. |
| `live`, `release-live` | The project flag rises on verification. |
| `release`, `release-deployed`, `release-state` | Tag and deployment reports, the image gantry and the current release in the inspector. The controller can record deployment without verifying live service. A release state alone does not start a shipment. |
| `commit`, `pr`, `merge` | Up to twelve supply cases, a gate inspection trip and a result signal on a matching trip. The reported model tier selects the escort. |
| `ci-pass`, `ci-fail`, `gate-refused`, `scan-blocked` | Clearance, wall damage and repair, or a defensive response. A pass never authorises a merge. |
| `new`, `stage`, `resize`, `power`, `retired` | Projects occupy lots. Stage and capacity control height and size. Power affects lights and fans. Retired names appear on the ruins terrace. |
| `agents`, `attack`, `repelled` | Session readings drive crews. Overload brings machine contact. When the reading lapses, contact withdraws. |
| `harvest`, `tokens-low`, `tokens-critical`, `tokens-empty`, `quota-reset`, `limit-cleared` | Measured spend drives pickups. Quota and limit readings control warnings, holds and crew resets. |
| `local-model`, `local-unavailable`, `local-restored`, `budget` | Local availability controls the refinery and crew. Budget exhaustion gets a report and inspector values. It is distinct from an observed rate limit. |
| `login`, `login-expiring`, `login-restored`, `vault-open` | Supply link colour and a vault cycle for a recorded delivery. |
| `needs`, `approval`, `dispatch`, `filed` | Operations records, pending decisions and crew signals where supported by a waiting session. |
| `runner-start`, `runner-end`, `ci-job-start`, `ci-job-end` | Barracks reflect identified VMs. Trucks behind them are the queue. Launcher evidence records short jobs. Counts alone cannot identify individual executions. |
| `builder-start`, `builder-end`, `golden-start`, `golden-ready`, `golden-failed` | Builder workshops and the golden image press use current activity. Reports mark transitions. |
| `health-failed`, `health-restored`, `weather` | Current NAS and cluster checks drive storms and lighting. A new failure also starts an [assault on the floodlights](war-room-defence.md#outages-infiltrators-and-gathering-machines). The weather event name alone does not establish an outage. |

## Where coverage ends

- Preparing an app signing key, applying infrastructure
  and submitting a render have no dedicated scenes. An associated refusal,
  request or approval can appear separately. There is no specific animation
  for rolling back or for a support bot responding to an incident.
- The dashboard's nine project kinds now select [five Blender designs](war-room-bases.md).
  The building design is a visual classification and cannot confirm a shipment.

## Replay checks

Run from the repository root with Python dependencies and Node installed.

```sh
pytest --basetemp=.pytest-tmp tests/test_tvfeed.py
python tools/portable_war_room.py dist/War-Room.html
node tools/check_harbour.mjs
for mode in desktop tv relay; do
  for check in shipping export delivery clearance recall-clearance apron standard packager; do
    node --experimental-vm-modules tools/check_scene.mjs dist/War-Room.html "$mode" "--$check"
  done
done
```

The server tests check marker privacy and separate release states. The scene
test passes sanitised example events through the game's update method and
checks one shipment, cargo attachment, parking, one convoy and the live flag.
These checks use offline data.
