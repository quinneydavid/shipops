# Service crew

[Earlier service lane](screenshots/crew/before.jpg) ·
[Critical quota drill](screenshots/crew/signal.jpg)

Both images are Chromium captures of the public offline demo at 1920 × 1080.
The first shows the low setting from Project bases. The second shows the
desktop setting from Service crew. The new camera cycles between staffed sites.

One active agent animates one unit, up to four drone and engineer pairs per
project. The crew represents real agent activity. It does not measure human
headcount or claim anyone made a call.

| Supply reading | Crew response |
| --- | --- |
| Low | Faster work and an amber light |
| Critical | The first engineer signals overhead and the rest work faster |
| Empty or rate limited | Red interlocks, drones land and the lead engineer calls in |
| Unknown after an interruption | Interlocks go dark and grounded drones wait for evidence |
| Confirmed quota reset or limit cleared after a stop | Engineers pull the switch and drones lift off as the lever returns |
| Local GPU unavailable | Only the affected local crew stands down |

Each Courier has a marked pad behind its engineer's console. When work
stops, the drone aligns over the rails, retracts its tool and levels out.
Both skids touch down after 0.75 seconds. The fans coast to a stop at
one second. Changing camera detail keeps the drone in the same pose.

A drone waiting on a human keeps its blue status lights and stays down
when the other drones return to work. If the last supply check expires
during a stop, the affected drones wait with their supply lights off.
Landing and takeoff neither consume tokens nor dispatch a harvester.

A quota window can reset while a board is in transit or between polls.
The crew waits up to 15 minutes from the last measured zero for that
window. Once that time runs out, agents still reported as working resume
their tasks unless another check is holding them. The balance stays
unknown. The engineer leaves the breaker alone and the radio stays quiet.

[Before](screenshots/crew/hold-before.jpg) and [after](screenshots/crew/hold-after.jpg)
show the same offline reading just after the deadline. The inspector and
the crew both update without another poll.

A project needing its owner can prompt a radio gesture independently.
The staff officer below brings the same question to the commander.
A quota alert never implies a CI failure, an outage or an approval.
The offline drill buttons animate one crew without changing project records,
dispatching harvesters or sending events. End drill returns to the demo.

Run the crew checks from the repository root. The touchdown check traces
both skids against the apron at all four stations and tests clearance
during a second stop just after takeoff.

```sh
python tools/portable_war_room.py Token-Wars.html
for mode in tv desktop; do
  node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html "$mode" --crew
done
for mode in tv desktop relay; do
  node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html "$mode" --touchdown
  node --experimental-vm-modules tools/check_scene.mjs Token-Wars.html "$mode" --hold-deadline
done
```

## The commander's table

Every base has a map table with an empty canvas chair, left of the crew. It is
scenery. When a project needs its owner, a staff officer in a tan coat carries
a red dispatch case out of the hall, sets it on the table and waits by the
empty chair. An amber lamp flashes. Now and then the officer checks the time.

| Reading | What happens |
| --- | --- |
| An approval, a dispatch, a Needs you item, a waiting agent or a lost login | The officer brings a case and stays |
| Two or three items | Two or three cases on the table. Counters can describe the same request, so the largest one counts. |
| One of several items settled | The officer takes one case back and returns |
| Every reading that raised the question says it is settled | The officer salutes, collects the case and walks back in |
| A reading is missing or expired | The lamp stops. The officer stays until there is an answer. |

If the page opens on an old question, the officer is already at the table. A
new question gets one short shot in the automatic camera. One person at a time
crosses the strip in front of a hall, so the officer never meets a repair crew.

`officers.js` holds the scene and `footmen.js` the shared walking figures. All
officers use one set of instanced meshes. `tools/check_scene.mjs PAGE MODE
--officers` follows the walk and tests it against the base.

The crew's drones hover at head height over the officer's route. They rise when an officer or a repair engineer walks up,
and sink back afterwards.

## Quiet evenings

Every compound has a camp along its back wall: a field kitchen, a fire, a card table, a rifle bench and a parked truck.
The camp is scenery and stays cold by day. In the evening the people of quiet bases sit there.

| Reading | What happens |
| --- | --- |
| The live check passes and the project is measured idle | One person off duty |
| CI passes as well | A second person. This is the same count as the guard pairs of that base. |
| A measured agent session at one of those bases | One mechanic works at the truck under a lamp |
| Work starts, a check fails or the base goes off | Its people go in |
| A reading is missing | Nobody moves |
| A reading has expired | Everything stands still |

The hour comes from the lab's time zone. People are out from 18:30, at most eight in one camp. After 23:30 only three
stay up, and the mechanic goes in. At 05:30 the last ones leave. The stations fill in a fixed order: fire, seat,
rifle, kitchen, cards, fire, and last a medic who walks from group to group. On the hour the two at the fire go in with
their rifles, and two others come out.

Any machine on the map, any current cause of an attack or any outage is an alarm. They douse the fire and run into the
corner tower, one behind the other. They return after forty calm seconds. If the page opens on a quiet evening, everybody
is already in place.

`evening.js` holds the scene. `tools/check_scene.mjs PAGE MODE --evening` tests the readings, the hours, the alarm, the
distance between people and the triangle budget.
