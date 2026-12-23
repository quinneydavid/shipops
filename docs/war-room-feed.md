# War Room feed

The interactive map, broadcast and screensaver poll `GET /api/tv/feed` every 15 seconds. Use
`#/war?broadcast=1` for the lighter renderer. The dashboard still has its own authenticated
project views. The screensaver's legacy project route also uses the TV projection.
See [Perimeter and maintenance](war-room-defence.md) for optional edge and CVE summaries.

## What crosses the boundary

`shipops/tv.py` reconstructs display records from numeric readings, public project and owner slugs,
model labels and enumerated states. Every owner uses the same rules, including work projects.
Remove any legacy `tv.discreet_owners` setting. Choose public-safe project and owner names and model aliases.
Keep operational addresses and private identifiers in their dedicated private fields.

`shipops/tvfeed.py` compares samples. The first poll establishes a baseline. Pass the returned
`cursor` as `?since=` on the next poll. Treat event IDs as opaque. Both listeners share a 256-event
journal beside the registry. A returning client can resume across a process restart within
45 seconds. A fresh viewer, invalid cursor, cache loss or longer gap starts quietly. Registry audit entries supply one-shot events such as merges, refusals,
positive scan findings, publishes that went out, vault deliveries and golden image builds. Image tags and deployment
revisions stay on the server. A first pipeline sample establishes a baseline too.

A viewer returning within those 45 seconds sees the current board with its
replayed events. A login, rate limit or local GPU report drops out of replay
when its check disappears or changes. A quota warning follows the same
severity, limiting window and reset time. A rate limit and a depleted window
can both show an empty field, but an alert for one cannot describe the other.
A refill remains eligible while the same allocations stay visible and usable,
even as usage rises. If a window disappears and returns, its old announcement
stays silent. Withdrawal preserves cursor positions and unrelated events.

The disposable SQLite cache appends `.tv-cache` to the registry filename. It holds
comparison fields, digests of revision markers, audit position and a bounded event window.
Older events expire during polling. Clients supply their own cursor. A late worker returns
503 and cannot replace the newer board. If the wall clock steps back by up to 45 seconds,
the feed keeps serving updates. Replay timestamps stay at the last published time until
the clock catches up. Reading freshness still uses the actual observation time.
If the cache cannot be written or opened, each process keeps its own journal in
memory. It applies the same 45-second replay window. After a longer gap, the
first total sets a new baseline and cannot dispatch a pickup or clear a missing
supply check. The next measured increase can. The in-memory journal is lost on
restart. Public demos use these same timing rules without either database.

While the 3D scene loads, the browser keeps polling from the last cursor it
has consumed. An empty response advances the cursor immediately. Once the models
are ready, the scene receives the latest board and its events once. This lets the
journal expire or withdraw a pickup before the first frame.

Only one feed request runs at a time in each viewer. If the next 15-second tick
arrives while a request is pending, the viewer lets it finish. At the first tick
after 45 seconds it cancels the stalled request and retries from the same cursor.
A response that takes 45 seconds or more cannot advance the cursor or restore the
live indicator, even if the browser was asleep when it arrived.

The browser orders successful polls by request number. A poll can update the board
without changing its journal cursor. The browser measures the 45-second heartbeat
from receipt using its monotonic clock, so clock corrections cannot hide a new stop
or renew a cached response. The delayed TV view retains its four-second lead.
The on-screen observation time and individual reading deadlines still use wall time.

The feed includes active projects, retired names, a lab time zone, health checks, pools,
builders and golden images where available. Project inspection shows numeric dispatch IDs,
state and creation times. Pending needs and PR approvals are counts. Model tiers come from
`tv.model_tiers`. The existing project stages remain intact. Cold or unreachable machines
lose their activity indicators. A failed cluster check or a confirmed outage from the
[optional local NAS monitor](war-room-nas-health.md) drives storm weather.
A missing, stale or out-of-order storage reading leaves NAS health unknown.

Each Apple or Windows builder reports its kind, all running job IDs and the full queued
count. The Runners page limits completed history to five jobs per builder. This limit
does not affect the active jobs or the TV feed.

The feed also sends `recap` (past events) and `league` (delivery counts for the local day).
See [Recap and league table](war-room-segments.md).

### Security events

`environment.security` holds up to three counts, `alerts`, `probes` and `fence`. Each is `{count, ended, valid_until}`
for one closed five-minute window ([sources](war-room-defence.md#security-events-from-wazuh-and-victorialogs)).
A missing kind is unknown, never zero. No address, user or rule is sent.

### Finished checks and merge conflicts

`environment.ci_week` is `{passed, failed}`: how many commits had their checks end in the last seven days, by the last
result of each commit. ShipOps already reads that result for the pipeline. The replay cache keeps a digest of the
commit, the project, the result and the time, and deletes them after a week. Fewer than five commits give no reading.
It counts only commits that ShipOps saw while the feed was being read, and only for projects on the board. A lost
cache starts the week again.

`prs_conflicted` is a project's number of open pull requests that conflict with the default branch, out of its five
newest. GitHub's list of pull requests has no merge state, so ShipOps reads each of these pull requests on its own. It
asks again only when a commit on either side changes, when GitHub has no answer yet, or after 15 minutes. If one
answer is missing, there is no count. A count older than 15 minutes is left out.

## Token pressure

The controller measures Claude transcript token totals, including cache reads and writes.
A positive difference dispatches a harvester. Trips can coalesce while a vehicle is busy.
A decrease establishes a new baseline. Today's total follows the VM's date. Tokens per minute
are a rounded average over two successful samples no more than 15 minutes apart. LiteLLM
spend and budget are separate monetary readings.

To opt in on managed Claude VMs, choose **Settings → ShipOps TV → Collect
Claude quota windows** and select true. The equivalent YAML value is
`tv.collect_quota: true`. Apply the normal `shipops sync-context` workflow. The collector preserves existing custom status lines
and leaves adopted VMs alone. If a custom status line already owns the slot, no automatic
collection occurs. Disable the option and sync again to remove the ShipOps status line.
The helper stores only a timestamp and the two numeric windows from the
[Claude Code status line](https://code.claude.com/docs/en/statusline) in
`~/.shipops/quota.json`. A session must supply the readings before the controller can observe them.

The smaller remaining percentage across measured five-hour and seven-day windows controls
the warning. Defaults are 20% for `tv.quota_low` and 5% for `tv.quota_critical`.
At zero or an explicitly reported rate limit the affected hauler stops. The server and
display retire a reading at its reset time or 15 minutes after measurement, whichever
comes first. A later reset timestamp with lower usage confirms a refill.
If an exhausted window disappears, the other window alone
cannot restore a positive balance while that hold is pending. An older quota
sample cannot replace a newer reading, even across a brief gap or dashboard
worker change.

Each missing quota window stays pending for at most 15 minutes from its last
measured exhaustion. A new zero for that window starts a new period. Polls,
VM activity and readings of the other window cannot extend it. The journal
sends `quota_hold_until` with an absolute Unix deadline for each pending
`five_hour` or `seven_day` check. This lets a viewer joining mid-stop or
watching delayed TV retire the hold on time. Expiry leaves that balance
unknown. It never announces a refill, dispatches a truck or clears an
independent login, rate limit or local GPU hold.

An optional [local monitor report](war-room-supply.md#connect-a-supply-monitor) can provide
project-specific rate limits and local GPU availability through the same projection.
Crews and haulers wait through missing readings after a stop. A healthy quota
does not clear a rate limit. A local GPU check applies only to the local refinery.
New measured use can resume activity when a check is missing, provided no current
reading still reports a stop. A prolonged hold frees the loading bay for the next
project. Recovery alone never dispatches a new trip. The game never switches
providers or spends a quota on its own.

### Late checks

A new dashboard poll can contain checks taken at different times. The journal
orders VM probes, logins, API limits, local GPU checks and quota readings
separately for each project, harness and provider. An older check leaves its
fields blank. A current quota still uses the configured thresholds, even if
the same poll carried an older rate limit. PR approvals remain visible.

Identical repeats of a login, rate limit or local GPU status are safe. If
two polls give different answers for the same check time, the journal
withholds that check until a newer observation arrives. Repeating either
answer cannot resolve the conflict. A crew already waiting on that check
stays on standby unless independent new spend confirms work resumed.
The comparison stays in the server cache. The TV receives no extra fields.

The journal compares each quota window’s usage and reset deadline separately.
Conflicting values for the same observation time make that window unknown
until a newer sample arrives. Repeating either version cannot confirm a refill.
If the window had cleared an earlier stop while the other was still empty,
the crew waits for confirmation again. Adding a missing window or changing
the warning thresholds does not invalidate a measurement.

For example, if a VM reports 200 tokens, an earlier probe arrives late with
700, then the next real reading is 209, the feed records one harvest of nine.
If the 700 count instead has the same probe time as the 200, the result is
also nine. A repeated probe cannot revise its first token total, daily token
count or commit count. The feed hides each conflicting count on that poll
and omits the derived rate if the token total conflicts. Other readings stay
visible. A missing counter breaks the comparison. A decrease on a newer
probe starts a new baseline.

The shared cache keeps the check times needed to reject late readings across
worker changes. After a gap longer than 45 seconds it starts a new event
history. For gaps up to 15 minutes it can still compare timestamps without
carrying forward counters, alerts or past events. Removing the project or
changing its harness or provider clears its ordering history.

### Between polls

The display checks each quota timestamp and reset against wall time, including
the four seconds a poll can spend in the TV queue. The optional
`limit_valid_until` and `local_valid_until` fields are Unix timestamps derived
by the server. They say when to retire the corresponding check. They cannot
predict when a rate limit will clear or when a GPU will come back online.

If a nonempty window expires, a remaining balance can still be displayed.
Only the server assigns a new warning level using the configured thresholds.
The director and casters check the original warning again before the camera
moves and when the poll reaches the screen. If both balances were critical
and the tighter window expired in transit, the crew keeps signalling the
surviving critical balance. The expired warning loses its place on air.
An expired rate limit also cannot become a new quota alarm.

The [before](screenshots/crew/warning-before.jpg) and
[after](screenshots/crew/warning-after.jpg) captures show the same offline
poll. The five-hour warning expired in transit. The crew still signals the
critical seven-day balance while the caster reports a current **Needs you** item.
Use `--warning-source` with the scene check below to replay this case.

The automatic camera drops a warning shot when its original reading
expires or changes enough to invalidate the report. It also clears the
shot on a feed interruption. A separate live warning can still keep
the crew on alert. In this offline drill Echo's low quota warning has
expired. [Before](screenshots/crew/camera-before.jpg), the director
lingers at Echo. [After](screenshots/crew/camera-after.jpg), the camera
resumes its tour at Foundry.

Machine replies and Vera's follow-up commentary must still be current
when they finish loading. They have 12 seconds from the original report
to start. A reply dropped before it airs leaves the next machine
intercept eligible. Use `--radio-freshness` in desktop, TV and relay
modes and run `node tools/check_frequency.mjs` for slow replies.

A missing check cannot start a recovery sequence or extend the 45-second feed
timeout. Exercise the projection with `node tools/check_command.mjs` and
`node --experimental-vm-modules tools/check_scene.mjs dist/war.html relay --expiry`.
The same scene check accepts `tv` and `desktop`.

At 15 minutes from `probe_at`, the display retires crew activity, agent waits,
load, memory, token rate, subscription quota and login status. A login check
can expire sooner at `login_valid_until`, derived from its own observation
time. The account expiry date `login_expires` has no bearing on freshness.
Recorded totals, pending approvals and independent rate limit and GPU checks
keep their own lifetimes. The TV checks alerts again at the cut so it cannot
announce an old overload or a lost login after the reading has expired.
Run the scene check above with `--probe` to exercise these boundaries.

### Classify a model

Under **Settings → ShipOps TV**, the two model maps accept exact public
aliases. Keep both empty for unclassified models. A source controls the
exchange and cache light. A tier determines the escort. An observed project
provider takes precedence over the map. The classification changes only
the display. It cannot establish current GPU availability, select a different
model or grant an account access.

```yaml
tv:
  model_providers:
    workshop-2.5: local
    expedition: claude
  model_tiers:
    workshop-2.5: scout
    expedition: artillery
```

Provider values are `local`, `claude`, `openai`, `gemini` and `api`.
The tiers are `scout`, `standard` and `artillery`. Set the critical
remaining percentage at or below the low warning. The defaults are 5 and 20.

## Runner reports

The [launcher observations](job-observations.md) produce `ci-job-start` and `ci-job-end`
reports, including for jobs completed between polls. Only an opaque event ID, event type,
allowlisted platform and local VM number reach the screen. Unknown pool mappings stay quiet.
The Runners desk lists recent reports. A cyan bay signal marks a start and a gold signal
marks a finish of any outcome. Each bay shows up to twelve pending flashes. Signals clear
when the reading expires. VM figures still require a current runner record.

## Operational gaps and recommended follow-ups

1. Add provider-specific collectors for API limits and local inference availability. The feed
   accepts explicit `provider`, `local_available` and timestamped `rate_limited` / `limit_at`
   observations. ShipOps has no universal provider collector. Add opaque subscription IDs
   before grouping projects by shared plan. Never sum account percentages.
2. Capture job transitions between samples for scale sets. ARC can confirm
   active assignments and report the oldest queued job's age on the Runners
   desk. These counts alone do not produce individual starts or finishes.
3. Track component-level outage durations when a monitor can supply them. Prism checks
   indicate cluster reachability. Keep support bots and rollbacks quiet until ShipOps
   records their activity explicitly.
4. Treat the short replay journal as a live reconnect buffer. Longer outages require
   separate historical reporting. The recap keeps only the last time of each kind of event. Snapshot-only changes between samples remain unobservable.
5. Profile the existing renderer on the shared P4 before adding assets. Several existing
   animation paths still allocate vectors, lists and particle materials during frames.

## Build queues

Every waiting build is a truck in a line (`queues.js`). There are two kinds of queue, and each stands at the building
that will do the work:

| Queue | Reading | Where |
|---|---|---|
| Runner requests | `pools`: `waiting`, `waiting_total`, `queued` | The yard behind the barracks. One lane per platform, at that platform's own bay. |
| Jobs for the shared Mac and Windows builders | `builders`: `queued` | One file beside each workshop: Mac on the west side, Windows on the east. |

- Each lane holds 30 trucks, one per waiting job. The sign over the lane always gives the true total, so a longer queue
  still reads correctly. Signs grow when the view zooms out.
- A truck keeps its request number between readings, also when the list changes order. When the request leaves the
  queue, the roller door opens and the truck drives in. The others close up. A truck from the middle pulls out and
  uses the passing lane.
- Leaving the queue is all that is known. The feed does not link a request to a VM, and it does not say whether a
  request started or was cancelled. The card says "Left the queue".
- New trucks come in from the north edge of the map on a service road. They never use the main road.
- Some pools report only a number. Those trucks are grey with a plain cover, and their card says that there is no
  request number. When the number drops, the front one goes. When it rises, one arrives.
- When the page opens, the queue is already standing there. A missing or expired reading moves nothing and switches
  the sign off. An empty queue has to be reported as empty.
- Waiting requests are no longer drawn as small figures in front of the bay. The engineers inside are identified VMs.

- A truck that a drone has burned stays in its place. A recovery truck cuts it up and takes it along, two at a time for
  each yard. A wreck goes in smoke when no crew can reach it within 100 seconds, when waiting trucks behind it cannot
  pass, or when two others are already waiting. The recovery truck is not a job and no count includes it.

**Build queue** shows the yard. `tools/check_queues.mjs` checks the paths, spacing, doors and freshness, and fills all
five lanes at once.

## Field workshops

Select **Workshops** on the map and click a bay to inspect its running job IDs
and queue depth. Mac and Windows bays combine all builders of the corresponding
kind. A queue alone lights the amber strip. A running job drives the gantry
and welding sparks. The director visits a bay only for a confirmed start that
is still running. A missing builder sample or 45 seconds without a fresh poll
clears the bay, including its inspection panel. The relay uses the displayed
snapshot's timeline. The standalone demo includes no builder readings.

### Finished builds

A finished build comes out of the hall on a short conveyor (`conveyor.js`). Mac and Windows stand behind their
workshop, Linux stands beside its barracks bay. Each platform has its own piece: an alloy tower with a mint lid, a blue
four-panel crate, or an amber drum in a frame.

| Reading | On the map |
| --- | --- |
| `passed_total` on `builders` and `pools` goes up | One piece per job. The crane stacks it on the goods lift. |
| `failed_total` goes up | A scorched piece goes to the scrap skip, under a red lamp. |
| `cancelled_total` goes up | Nothing here. A machine drone burns the job's truck in the queue. |
| `operations.league.start`, the first second of the lab's day, moves on | The lift takes the stack down and the skip is emptied. |

- The feed carries two counts per builder or pool. It has no job name, repository or number for them.
- Mac adds up the `apple` builders and the `macos` pools. Windows and Linux work the same way. If one of these rows has
  no count, the platform's result is unknown and nothing moves.
- The first reading is only a starting point, so opening the page replays nothing. The same goes for a lower count,
  another number of rows, and the first reading after 45 seconds without one.
- One piece moves at a time. At most six results wait per platform, and more are left out. The belt moves only with a
  piece on it.
- The lift holds twelve pieces. When it is full, it goes down before the next piece comes out.
- A page that opens later in the day starts with an empty lift. The stack is not a count of the day's builds.

**Finished builds** shows the three lines in turn. The director visits one at most every four minutes. Run
`tools/check_scene.mjs` with `--conveyor`. [Where the counts come from](job-observations.md#results)

## Compound placement and verification

**Project bases** cycles through [five Blender designs](war-room-bases.md). Smaller virtual machines use
smaller buildings within their plots. The capacity display uses the larger of the
vCPU count and half the GiB of RAM, with a logarithmic scale and a cap at the
plot's clear width. Unknown sizing keeps the default footprint. A cold or
powered-off project has dark lights and stationary machinery.

A project first appears when its name enters the sanitised project list.
Ideas use the build yard. Once the project has a host, core and edge use
their own compounds and lab Docker and VM-only projects share the lab
depot. Projects without a recognised host stay in the yard. A deployment
reuses the existing site and sends a convoy. A retired record frees the
plot and appears among the ruins.

The inspection panel translates the existing project percentage into a
construction phase. These are visual milestones. They add no events to the
feed. An idea reserves a slab in the yard. At VM up the crane is stationary.
During Building, steel columns lift the trusses through 27%. The ground floor
rises under the deck until 46%. The two deck halves retract by 50%, leaving
the roof and equipment to reach full height at 60%. The crane and scaffolding
remain until the project leaves construction. A missing percentage during
construction leaves a stationary foundation. Parked projects keep their
finished building.

All five shells keep their proportions as they rise. Each design has its own
ground floor and roof height. The first reading sets the visible height.
Later changes move the deck in either direction. Repeated readings hold it
in place. A change in capacity can resize the building within its plot.

| Idea | VM up | Frame at 27% | Walls at 36% |
| --- | --- | --- | --- |
| ![Reserved slab](screenshots/frame/slab.jpg) | ![First columns](screenshots/frame/posts.jpg) | ![Steel trusses](screenshots/frame/after.jpg) | ![Walls under the deck](screenshots/frame/walls.jpg) |

| Roof at 54% | Full height at 60% | Deployed | TV at 36% |
| --- | --- | --- | --- |
| ![Roof assembly](screenshots/frame/roof.jpg) | ![Roof under crane](screenshots/frame/topped.jpg) | ![Active command post](screenshots/frame/complete.jpg) | ![TV detail](screenshots/frame/tv.jpg) |

These offline demo captures follow one command post. [The previous 27% view](screenshots/frame/before.jpg)
shows the same camera and VM size. The TV capture uses the low detail assets.

[The twelve-project view](screenshots/clearance/streets.jpg) shows the gate
lane. The slot planner reserves that lane and a wall setback before fitting
rows on either side. Reordering the feed preserves lot assignments.
Vacancies are reused before the planner repacks the zone. New plots can
displace optional service sites. The placement check compares even vacant
building strips with the loaded road and ramp triangles.

Build an offline demo with `python tools/portable_war_room.py dist/War-Room.html`.
The following checks use Three.js and the packaged models.

```sh
node tools/check_bridge.mjs
node tools/check_exchange.mjs
node --experimental-vm-modules tools/check_scene.mjs dist/War-Room.html tv --placement
node --experimental-vm-modules tools/check_scene.mjs dist/War-Room.html desktop --placement
for mode in desktop tv relay; do
  node --experimental-vm-modules tools/check_scene.mjs dist/War-Room.html "$mode" --frame
  node --experimental-vm-modules tools/check_scene.mjs dist/War-Room.html "$mode" --clearance
  node --experimental-vm-modules tools/check_scene.mjs dist/War-Room.html "$mode" --apron
done
node --experimental-vm-modules tools/check_scene.mjs dist/War-Room.html tv
node --experimental-vm-modules tools/check_scene.mjs dist/War-Room.html relay
```

Placement mode checks lot boundaries and retirement under churn. On the demo
it tests for triangle crossings between opaque project assemblies, fixed
dressing, gate clearance boxes, the exchanges and workshops. It also checks each instanced perimeter panel against the tower and
checkpoint meshes. The general triangle check excludes skinned meshes,
other instances, intersections within one project and coplanar faces.

Every road vehicle has one size in the whole scene (`ROAD_SCALE` in
`bays.js`), parked or driving: a truck is almost twice the height of a guard.
A base therefore has four parking bays, in a line, or in two rows of two where
another plot shares that side of the gate. The first truck home takes the
deepest free bay. The crane handles full-size containers, so its trucks grow
on the harbour road and shrink again on the way back. Only a base with more
projects than plots, for the moment before the page reloads, has small trucks
in twelve bays. `--sizes` compares every vehicle with every person and drives
full-size trucks around standard plots.

The river has one soft highlight and two low swells (`SWELL` and `CHOP` in
`world.js`). `--water` shades it on the CPU through a day and in rain and fails
on near-white or flashing points. It does not cover the sky reflection or bloom.

Deployments use up to three carriers and keep their parking spaces until
they return. Local trucks use the service aisle, unload in single file and
reverse home. Visiting trucks fill the outside stops first so the last
arrival can lead the return down the centre. Clearance mode follows ten
orders across four compounds, checking the loaded truck bounds against
each other and 36 halls at each simulated tick. Apron mode follows four
image pickups past a returning deployment or through full parking
rows, including the harbour queue. The crew checks separately
sample glove and tool movement at the consoles. Review browser views too,
especially after changing the models or adding new routes.

On a machine with the TV extra and Playwright Chromium installed, run
`python tools/capture_war_room.py dist/War-Room.html dist/frames` to capture
the demo at 1920×1080. This includes a fixed core view, both hall lighting
states, the workshops and the GPU exchange.

### Placement review

[Original compound](screenshots/core-before.png) · [Rebuilt compound](screenshots/core-after.png) ·
[Server hall](screenshots/hall-in-map.png) · [Workshops](screenshots/workshops-in-map.png)

These are Blender renders of the Three.js demo scene geometry. The comparison
pair shares a camera, sun and framing. The renders use vertex or material
colours and simplified lights. They omit browser overlays, shader effects
and canvas textures, so they are for evaluating silhouettes and clearance.

## Radio and music

Turn on sound and select **Music** to cycle through Shortwave, Undertow,
Breakbeat and Off. Turning off music leaves radio, unit responses and
spatial effects available.

Shortwave runs at 96 BPM over a 20-second loop. Undertow pairs bowed
tones and glass bells with a slow engine rhythm in 6/8. Its 32-second
loop loads on first selection. Each piece uses two stems on one Web Audio
clock. Pressure, busy projects and battle activity bring up the percussion.

Nearby machine contacts alternate between two transmissions with a
six-second cooldown. Shortwave’s intercept reprocesses “online” from the
ShipOps Kokoro recording. Undertow’s chorus uses three detuned synthetic
voices to shape the vowels of “you are ours”. **Hear intercept** is
exclusive to offline previews.
The fallback for Rook and Vera requires an installed local English voice.
Leaving the War Room silences its audio.

Rebuild the music and intercepts with Blender 4.5 from the checkout root.

```sh
blender -b -P tools/blender/shortwave.py -- --out shipops/web/static/audio --sample Shortwave.ogg
blender -b -P tools/blender/undertow.py -- --out shipops/web/static/audio --sample Undertow.ogg
node tools/check_sound.mjs
```

The optional audition mixes run independently of the live event stream.
Shortwave includes a quota warning. Undertow introduces the chorus at 16 seconds.

## Offline art checks

Use the standalone demo to exercise the equipment. The animation test buttons
are exclusive to the downloadable version. They never update the live feed.

For an exact browser capture use `tools/capture_war_room.py`. For a separate
Cycles proof, the scene check can export the posed map into a binary mesh
and a JSON sidecar. Both files are required by the Blender script. These
proofs carry the camera, lights, rigid transforms, vertex colour, metalness,
roughness and emission. They omit the browser UI, canvas textures, decals
with depth writes disabled and procedural shader effects.

```sh
python tools/portable_war_room.py dist/war.html
node --experimental-vm-modules tools/check_scene.mjs dist/war.html desktop --still dist/map.bin Checkpoint 19.12 40 scan
blender -b -P tools/blender/map_still.py -- dist/map.bin --out dist/checkpoint.png
```

The arguments after the binary path select the camera button, local hour,
simulation ticks at 60 Hz and optional animation rehearsal. Use
`Outpost 22 90` for a night overview or `"Power station" 18.3 440 plant`
for the far side of the exchange. The fixture is always the public demo.

## Night watch

The default offline view looks toward the front of the buildings. **Checkpoint**
shows the scan turret, barrier and repair panel. **Harbour** faces the quay
from the river. The updated presets keep both cranes and the ship visible.
The
machine extractor never increments a second counter.

[Outpost at night](screenshots/night-watch/nightline.jpg) ·
[Checkpoint](screenshots/night-watch/crossing.jpg) ·
[Quay at dusk](screenshots/night-watch/quay-night.jpg) ·
[Machine generator bank](screenshots/night-watch/blackstart-online.jpg)

### Evidence and coverage

| Observation | Visible response |
| --- | --- |
| Commit count and open PR change | Up to twelve [supply cases](screenshots/night-watch/infrastructure.jpg) per apron and a convoy for a new PR. The inspector shows the source count. |
| Reported model tier | The escort uses the reported tier. An unclassified model gets an unarmed liaison. |
| Failed CI or a blocked inspection | The [wall crew](screenshots/night-watch/defence.jpg) repairs the affected section. A scan finding or refusal activates the gate. A CI pass leaves merge authority with the owner. |
| Release build | The [Image works gantry](war-room-shipping.md#image-works) runs during the reported release build. Only a separate registry observation can start a shipment. |
| Registry image, deployment and live check | A [ship and flatbed](war-room-shipping.md) deliver the image. A separate deployment sends a convoy. A successful live observation raises the flag. |
| Managed runner VMs and requests | The [barracks](screenshots/night-watch/barracks.jpg) show up to six identified VMs per platform. Queued requests are [trucks behind the bay](#build-queues), up to thirty per platform with the true total on a sign. The Runners desk keeps the full records. Pool totals alone do not identify jobs. |
| Golden images | The [armoury](screenshots/night-watch/armoury.jpg) runs while a build or test is reported. Audit messages alone can cue a shot. |
| Login and vault events | Select a site to trace the supply arc. Amber needs renewal, red is disconnected and teal is connected. The [vault](screenshots/night-watch/vault.jpg) opens once per recorded delivery. |
| Retired names | The [archive](screenshots/night-watch/ruin.jpg) pages through the northern terrace in groups of 48. |
| Expired poll | The last frame is held with a stale label after 45 seconds plus the configured director lead. The next poll resumes the simulation. |

The studio images show isolated assemblies. The three map captures at the
top of this section use the public fixture, posed mesh export and Cycles.
Count fresh pictures at the encoder when checking TV performance. The
offline scene checks measure geometry and scheduling only.

## Command console

**Map** groups the cameras by position and function. **Supply** lists measured
token use, login issues and the tightest current quota window for each project.
Select a row to visit that base and open the project record. A usage count
can appear without a quota reading. Balances stay separate even when several
projects use one provider. A passed reset time hides the old window until a
new reading arrives. An interrupted feed clears the supply list.

The Bison line follows each pickup from dispatch to unloading. The exchange
and local GPU have separate queues. **Next pickup pending** means another
measured spend arrived during an active trip. Several readings can share
one pickup. The queue counts trips, and the usage line reports tokens.
A loaded truck can still return through a rate limit. If the usage reading
drops out, its trip stays visible until it parks or the feed goes stale.

[Before](screenshots/crew/dispatch-before.jpg) and
[after](screenshots/crew/dispatch-after.jpg) show the same offline drill.
Echo is rate limited on the road. Forge and Relay are queued at the
exchange while Depot waits for the local GPU. Use the scene check
`--supply-trips` to replay the queue, interruption and recovery cases.

**Radio** controls the score. **Drills** and the recorded field tour are
available in the downloadable preview. H folds the console. Broadcast mode
keeps it off screen. Run `node tools/check_command.mjs` to check the supply
ordering, quota expiry and unknown readings.

### Supply map

The lower-left map follows the displayed scene, including the TV delay.
It uses the world’s roads, bridge, gates, dirt tracks and loading sites.
The white outline shows where the camera looks at the height of its target.
It rotates and changes size with the view. Each cream arrow shows the
heading of a visible Bison. A reversing truck still faces forward.

| Mark | Reading |
| --- | --- |
| Red cross | A confirmed supply stop, including a cut login or unavailable local GPU |
| Amber diamond | Low or critical quota |
| Blue ring | A previous stop still needs a fresh check |
| Grey dot | Offline or parked |
| Mint or violet dot | Project marker in its team colour |
| Red outline | Measured overload at an active base |
| Teal and violet line in the west | Our side and the machines' side of the [front line](war-room-defence.md). Dim without a reading |
| Amber dot on that line | A skirmish over a merge conflict |

A confirmed stop takes priority over a missing check. Otherwise a pending
check takes priority over a low balance. Select a project marker on desktop
to inspect the individual readings or select a Bison arrow to follow it.
The TV has no pointer controls. A feed interruption hides the map until a
fresh snapshot arrives.

Compare [the old map](screenshots/crew/map-before.jpg) and
[the supply map](screenshots/crew/map-after.jpg) in the same offline TV
scene. The [enlarged map](screenshots/crew/map-detail.png) shows the Bison
stopped on the bridge. Run the scene check `--minimap` in desktop, TV
and relay modes to test the projection, supply deadlines, truck positions
and marker spacing.

### Inspect a base

Mint brackets mark the selected project's service apron. They follow the
lot if new projects move the base or change its scale. Selecting the base
raises the camera over the wall to show the crew, supply console and
rally spaces. Selecting a Bison keeps the road in view. A stale feed clears
the brackets until the next fresh reading.

Run `node --experimental-vm-modules tools/check_scene.mjs dist/war.html desktop --selection`
on a portable build. Repeat with `tv` and `relay` to test the lighter model
and delayed playback.

### Feed interruptions

After 45 seconds without a fresh poll, the camera can still explore the
last picture. A delayed TV cut adds its four seconds to that deadline.
Project inspectors show the name and **Feed interrupted**. Hover details,
supply alerts, crew and tracking controls, and **Needs you** wait for new
data. Clicking a base stays quiet. An open inspector updates in place on
the next fresh reading, or closes if the base disappears.

Replaying a cached response cannot extend the deadline. A TV update that
expires while the page sleeps is skipped when playback resumes.
Run `node --experimental-vm-modules tools/check_scene.mjs dist/war.html relay --feed-hold`
and repeat with `desktop` and `tv` in place of `relay`.

### Disconnected subscriptions

A current `needs_login` or `wrong_auth` check cuts the Claude subscription
link for that project. The balance stays visible. The drones land and the
engineer radios for help. The loader holds for six simulated seconds before
backing out empty and freeing the bay. Already loaded cargo can return home.
Other bases and local GPU work keep their own checks.

**Needs you** counts the affected base once, even with a pending approval.
Open its inspector for the sign-in issue and any separate requests.
A lit **LOGIN NEEDED** board stands at the base while the check says so. A new
loss also sends one scout (see [defence](war-room-defence.md)).
An expired check removes the warning and leaves the crew quiet. A working
login, including one due for renewal, clears the login hold. Measured new
use can bridge a missing check. A current limit or exhausted quota still
stops pickups. A vault delivery or reconnection alone never launches a trip.

Run `node tools/check_exchange.mjs` and
`node --experimental-vm-modules tools/check_scene.mjs dist/war.html relay --login`.
The scene check also accepts `desktop` and `tv`.

### Crew on standby

A stopped crew can outlast the reading that stopped it. When that check
expires or arrives out of order, the inspector and **Supply** list the checks
still needed. For example, a confirmed balance can coexist with a missing
login or rate limit check. The hover card lists confirmed stops in red
and pending checks in blue. The TV ticker names the same missing checks,
even after the VM stops reporting a shift.

The green line to the vault confirms a working login. If a separate
rate limit check is still pending, the base beacon stays dark and the
drones remain grounded. A confirmed stop still lights the beacon red.
Compare [before](screenshots/crew/standby-before.jpg) and
[after](screenshots/crew/standby-after.jpg) in the same offline drill.
Foundry has reconnected and is waiting for its rate limit check.

During a hold the inspector shows the measured session total and any agents
awaiting human input. Standby alone adds nothing to **Needs you** and makes
no radio call. A crew with no measured shift or with every agent waiting
for input gets no standby label. The TV ticker distinguishes an active
rate limit from an exhausted quota and reports a local GPU outage only
for a project using local compute.

Run `node tools/check_command.mjs` and
`node --experimental-vm-modules tools/check_scene.mjs dist/war.html relay --standby`.
Use `tv` and `desktop` for the direct views, and `--expiry` to step past
the quota and rate limit deadlines.

### Local GPU interruptions

When a project's active provider is `local`, a confirmed change from
available to unavailable produces `local-unavailable`. A fresh positive
check after that stop produces `local-restored`, including after a missing
check while the crew was still on standby. A first observation establishes
a baseline. A change to spare GPU availability on a cloud project still
uses `local-model` and leaves that project's supply alone.

Vera reports the current result when it leads the broadcast. The automatic
camera can show a working crew responding. The TV drops the shot and
withdraws live speech and captions when the check expires. A delayed viewer
cannot replay an earlier interruption after the check disappears, changes
direction or switches provider.

A working engineer closes the breaker on confirmed recovery. A pickup
backed by new spend waits for that movement to finish, even if the caption
expires first. The recovery itself creates no order. A lone drone or a
crew waiting entirely on people skips the breaker animation.

During **Resetting breaker**, the inspector and hover card show the
session count. Agents waiting for human input keep their own count in
the inspector. A working login can light the link to the vault while the
base beacon stays dark. On the frame the breaker closes, the console
turns green, the working count returns and the lift can move. No new
poll is needed. The engineer can then step back from the console.

Compare [before](screenshots/crew/breaker-before.jpg) and
[after](screenshots/crew/breaker-after.jpg) in the same offline drill.
Foundry has six sessions, including two waiting on a person. The four
others resume when the breaker closes. Use `--breaker` and `--inspect-crew`
to replay the timing and camera checks.

A second confirmed stop and recovery starts a fresh breaker stroke even
if both readings arrive between frames. The lift and loader wait for the
new stroke. Engineers joining mid-stroke match the lead engineer. Repeated
healthy readings leave the timing alone.

If the project moves between zones during a reset, its crew finishes the
same stroke at the new base. The director follows any remaining close-up
and the breaker sound comes from the new console. A queued pickup keeps
its original deadline and waits at the new lift. Changing the provider or
harness clears the old source’s reset.

Run `node --experimental-vm-modules tools/check_scene.mjs dist/war.html relay --refinery`
against a portable build. Repeat with `tv` and `desktop` for the direct views.

### Watch a specific crew

Select a base on the map or in **Supply**, then choose **View crew** in
its inspector. **View base** pulls back to the same lot. Selecting a Bison
keeps the road in view until you explicitly choose **View crew**. On
smaller screens a compact crew card leaves the stations visible.

The camera follows the lead station during a critical warning, supply stop
or breaker reset. At other times it frames the handoff to an agent waiting
for input, or a lone drone at its landing pad. The waiting count is part of
the session total. Watching never triggers a gesture or sends a pickup.

When the last worker leaves, the shift becomes unavailable, the probe
expires or the base powers down, the camera returns to the same base.
**View base** still works if the reading expires just as you click.
A fresh shift makes **View crew** available again. A feed interruption
holds the last picture until a new reading restores the base view.

Compare the same offline project [from above](screenshots/crew/inspect-before.jpg)
and [at the signalling station](screenshots/crew/inspect-after.jpg).
The [breaker stroke](screenshots/crew/inspect-reset.jpg) follows a separate
rate-limit clearance while the quota remains critical. Run the scene check
`--inspect-crew` in desktop, TV and relay modes.

### Agents waiting for input

**Map → Service crew** looks at a waiting station and its neighbour when
possible. The probe counts finished turns in `agents_waiting` as part of
`agents`. Waiting drones land. A waiting engineer has a cyan console and
can radio for input. The other stations continue working unless supply stops.
When a turn resumes, the same crew member gets back to work.

Each apron shows up to eight sessions, reserving one visible place for a
waiting agent on larger shifts. The inspector shows the full working and
waiting counts. Missing or inconsistent counts leave the split unknown.
**Needs you** counts affected bases once. **Operations → Dispatches** keeps
agent waits, requests and PR approvals separate. A wait alone gives no
information about the content of a turn or whether any approval is needed.

Run `node tools/check_operations.mjs` and
`node --experimental-vm-modules tools/check_scene.mjs dist/war.html tv --crew`
against a portable build. The same scene check accepts `desktop`.

## Motor lift and Bison tracking

**Map → Motor lift** looks inside the core checkpoint. **Follow Bison**
appears while a vehicle has the road or is loading at an exchange. Use
the camera controls to leave tracking. The gate lights turn amber during
the lift stroke and return to green when the shutter closes. The cache
gauge pulses during unloading. Its level continues to come from the
observed token count, even if several observations shared one trip.

Select a Bison or its base to see the trip in the project inspector.
Selecting the truck leaves the road or dock in view. The inspector
identifies the exchange or the local GPU refinery. **Follow**
tracks that project's vehicle even when a second truck has the road.
The Supply board and project inspector show what is holding up the
first pickup at each exchange. **Bison in use** means the assigned
truck is still on another trip, even if it has released its bay.
**Shared road busy** means the other exchange has the road. **Return
has priority** lets a truck waiting at the dock come home first.
**Lift occupied** and **Junction occupied** identify traffic along
the route. **Awaiting dispatch** appears before a reservation is made
when there is no specific hold to report.

When several projects are waiting, positions count queued trips at
that exchange. A truck on the road or at the dock is excluded. In
the [before](screenshots/crew/waits-before.jpg) and
[after](screenshots/crew/waits-after.jpg) drill, Echo's rate limit
holds the truck on the road. Forge needs that same Bison. Depot has
a local GPU and its own truck, but it needs the same road.

While following a Bison, select the upper-right card to inspect its base.
The card shows the truck's movement separately from its project's supply.
A loaded Bison can return while its project is rate limited. If the limit
reading expires, **Pending · Rate limit** means the crew still needs a
fresh check. When a quota is shown, the percentage belongs to the tightest
current window for that project. The card clears when the trip ends, the
project loses the vehicle, tracking stops or the feed goes stale. The TV
has no follow controls.

Compare [before](screenshots/crew/follow-before.jpg) and
[after](screenshots/crew/follow-after.jpg) in the same offline bridge
scene. The desktop `--trip` check covers the readout during a hold, a
loaded return, a change of provider and a withdrawal below the shutter.

Each exchange reuses one Bison. The motor lift admits the next project
once the road and its bay are free. A burst of more than eight projects
can queue without dropping pickups or adding vehicles. Further usage for
a queued project keeps its place. Usage during an active trip can request
one follow-up at the back of the line. A supply stop cancels a queued
pickup. Recovery alone leaves the truck parked.

When both exchanges need the shared road, the oldest ready pickup goes
first. A crew resetting its breaker keeps its place. If traffic blocks
one lift, the other exchange can use a clear route. A truck waiting to
return from the dock still has priority over new departures.

In this offline drill, a rate limit sends Echo back to the lift. Depot
is already waiting for the local GPU when Forge requests a pickup.
[Before](screenshots/crew/road-before.jpg), Forge took the road first.
[After](screenshots/crew/road-after.jpg), Depot heads out and Forge can
leave once Depot reaches the dock. The `--loaded-return` scene check
also covers fresh token use by the returning truck’s own project.

The amber roof bar warns of a supply hold or cancelled pickup. It pulses
once per second and stays steady with reduced motion enabled. The red
lamps show braking. White reversing lamps come on as the truck backs
away from the loader or reverses along its outbound route after a recall.
A loaded Bison drives forward on the return road with those lamps off.

The ochre marks on the rollers turn with the distance the Bison travels.
The outside track runs faster on bends. Both tracks stop during supply
holds and vertical lift movement. A recall reverses them. The desktop
close-up also shows the steel shoes moving around each belt. The TV model
keeps the moving rollers and omits individual shoes.

[Before](screenshots/clearance/tracks-before.jpg) and
[after](screenshots/clearance/tracks-after.jpg) show the same point on
the route in the offline preview. Run the `--tracks` scene check to verify
turns, pauses, recalls and loaded returns in desktop, TV and relay modes.

**Loading paused** can outlast a rate limit warning while the crew waits
for a fresh check. A cancelled load returns empty. A truck that finished
loading returns with cargo. These labels describe movement on the map.
Only measured usage changes the project's token total. The trip disappears
when the lift parks the truck or the feed goes stale.

**Drills → Dispatch Bison** in the portable preview runs a round trip
from the lift without adding a harvest event. **Load Bison** starts a
separate close-up from the exchange when the vehicle is idle.
Run `node tools/check_exchange.mjs` to check the signals, queue and
retirement. Use `node --experimental-vm-modules tools/check_scene.mjs
dist/war.html tv --dispatch` for a full tracking pass. Repeat with
`--trip` to check project selection, simultaneous trips, a rate limit
expiring at the dock and both kinds of return.

### Patrol traffic at the field turn

A Bison needs both lanes between its gate and the dirt track. Incoming patrols
brake before the shared stretch. Vehicles already inside it or too close to
stop continue through. A Bison paused inside its gate releases both patrol
lanes. It can reverse onto the lift immediately, but must get clearance again
to leave. Once it starts down the ramp, a stop keeps both lanes reserved.

Patrols resume when the truck clears the field turn. On the return, a loaded
truck drives forward and a recalled truck backs along the track. Both approach
the same stopping point before the junction while the last patrol passes.

A supply interruption stops an outbound truck. If the interruption clears
within six simulated seconds the truck accelerates from rest and continues
its trip. Otherwise it backs along the outbound route to its lift, keeping
the forks aligned with the bridge rails. A cold or powered-off base recalls
the truck immediately. A recall returns empty and never raises the silo
gauge. Cargo already collected still goes home.

Run `node --experimental-vm-modules tools/check_scene.mjs dist/war.html tv --traffic`
with a portable build. Repeat with `desktop` for the other detail setting.
The simulation checks the four compounds, both directions across the bridge,
wet roads, queue spacing, a cancelled trip and a close approach at 8× speed.
Use `--recall` in place of `--traffic` to check the visible Bison meshes
against the bridge opening and exercise interruptions on the lift and track.
Use `--crossing-recall` to test a stop at each gate, a short interruption
on the ramp and an empty return from both field spurs.
