# Perimeter and maintenance

The War Room can display two independent reports. Both are optional and off by default. They come from
a local file, or from a [collector](#collectors) in the dashboard. Reading files needs no external request
and no credential. The browser receives only the [TV feed](war-room-feed.md).

| Observation | On the map | In the inspector |
| --- | --- | --- |
| Fresh five-minute bucket with blocks | The zone gate tracks briefly with cyan lights | Approximate request count, window end, and any unambiguous category and source IP country |
| Unassigned blocks | No gate action | Operations → Gate shows an approximate count |
| Security events from Wazuh or VictoriaLogs | A fight at [the outer fence](#the-outer-fence) | Operations → Gate shows the three counts |
| Open CVEs | Amber strip at the affected building, orange for critical findings. The gate carriage inspects the wall. | Maintenance badge, open count, optional critical count and scan time |
| Fresh scan showing zero | The strip returns to its usual colour. Inspection stops when the last affected project in the zone clears. | Zero open |
| Expired scan | Maintenance indicators stand down | Awaiting scan |

The first snapshot sets the baseline. A new positive bucket can cue the gate once per project.
Repeated snapshots and resuming the same bucket after a gap are silent. Simultaneous blocks share
a gate response. A CI fault takes priority over inspection and can still show a damaged wall.
A finding alone supplies no evidence of exploitation, an outage, a fix or a change in app performance.

## Local files

Set absolute paths on the dashboard process. Use a private, trusted directory outside the web root.
Write UTF-8 JSON to a temporary file in the same directory, then rename it atomically.
The reader rejects duplicate JSON keys, symlinks at the final path, pipes and oversized files.
Both dashboard listeners share parsed snapshots. Each poll checks file identity, size and timestamps
on the open file, then checks report age and current project eligibility. Replacing a file takes effect
on the next poll even if its modification time stays the same. A missing file contributes no readings.
Keep the previous successful observation time on retries. Missing readings never produce zeroes.
All examples below are synthetic. Timestamps are fixed for illustration and will expire.

### Public tunnel bindings

`SHIPOPS_TV_PUBLIC_ROUTES_FILE` names a private file of exact hostnames and project slugs, up to 64 KiB.
Only include verified public tunnel routes. A public repository flag or a LAN route cannot establish
this binding. Publish bindings valid for the whole window and omit ambiguous or changing hosts.

```json
{"app.demo.example": "demo"}
```

An explicit binding must match a current core, edge or lab-docker project that already existed
at the start of the window. Hostnames compare case-insensitively. There is no wildcard, prefix
or suffix matching. Unmatched hosts and VM-only projects contribute only to the unassigned total.
An absent or invalid binding file disables the edge report.

### Edge analytics

`SHIPOPS_TV_EDGE_FILE` names a file up to 1 MiB. The publisher extracts **one closed five-minute
bucket** from grouped analytics. It must include the bucket dimension and mark the snapshot
complete only when the entire bucket has been retrieved, with no truncated or missing pages.
Select a settled bucket to allow for ingestion delay. Publish each bucket once. Never submit
a rolling 15-minute total or relabel an older window with the current time.

```json
{
  "start": "2026-12-21T12:15:00Z",
  "complete": true,
  "groups": [
    {
      "count": 42,
      "dimensions": {
        "datetimeFiveMinutes": "2026-12-21T12:15:00Z",
        "clientRequestHTTPHost": "app.demo.example",
        "securityAction": "block",
        "securitySource": "firewallCustom",
        "clientCountryName": "XX"
      }
    }
  ]
}
```

Only positive counts with the literal action `block` contribute. A challenge, log entry or skip
cannot engage a gate. Duplicate block groups and mixed windows invalidate the report. The count
is always labelled approximate because the source can sample traffic. It counts requests.
It cannot establish how many people or machines were involved. A single reported source IP
country is geographic context only. Mixed countries, XX and ZZ are omitted. Protection labels
come from a fixed list and appear only for an unambiguous source. No attribution to a nation,
operator or AI model is inferred.

The project feed can carry `waf.{blocked,ended,source?,country?}` and `waf_valid_until`.
The environment can carry `unassigned_blocks` and `unassigned_valid_until`. Both expire ten
minutes after the window ends. No hostnames, rule identifiers, addresses or request data
are forwarded to the TV or stored in its journal.

### Existing scan summaries

`SHIPOPS_TV_CVE_FILE` names a separate file up to 64 KiB. Include a project only when the existing
scanner has a complete summary for that project. The observation time is the scan completion
time in Unix seconds. Critical findings must be a subset of the open count. Omit critical when
the scanner lacks that breakdown. Omit project details, identifiers and finding descriptions.

```json
{"demo": {"observed_at": 1797855300, "open": 3, "critical": 1}}
```

The project feed can carry `cve.{open,critical?,scanned}` and `cve_valid_until`. The initial
freshness limit is 24 hours. An expired summary yields only `cve_pending`. The client also
remembers a previously monitored project through a missing report. A new scan is required to
confirm a zero. Confirm the reporting cadence before enabling this in production.

## Collectors

The dashboard can fetch these reports itself (`tvsources.py`, `tvsecurity.py`). A collector runs in the background, only
while a War Room is open, and keeps its answer in memory. The rules above still apply to its result. If
the matching file variable is set, even to an empty value, the collector stays off. The dashboard logs
one line when a source starts or stops working, without addresses or names.

A failed read changes nothing. The last good answer expires by its own time and is then unknown.

### Blocked requests from Cloudflare

| Setting | Value |
| --- | --- |
| `tv.edge_zones` | Zone IDs, up to 10 |
| `tv.edge_token` | Reference to an API token that can only read analytics |
| `tv.public_routes` | Exact public host name to project, approved by the owner |

All three are required. The collector asks the GraphQL Analytics API for the `block` events of one closed
five-minute bucket, two minutes after it ends, once per bucket. It asks for the host name, the action, the
protection and the time. It never asks for an address, a path or a country: a few requests from one country
can point at a person. If one zone fails, or a bucket reaches 5,000 events, the whole bucket is unknown.

```yaml
tv:
  edge_zones: ["0123456789abcdef0123456789abcdef"]
  edge_token: file:/run/secrets/shipops/CLOUDFLARE_ANALYTICS_TOKEN
  public_routes: {app.demo.example: demo}
```

### Security events from Wazuh and VictoriaLogs

| Setting | Value |
| --- | --- |
| `tv.wazuh` | `url` of the Wazuh indexer (https). Optional: `level` (12), `probes` and `fence` (rule groups or rule numbers), `index`, `ca` and `server_name` for a private certificate |
| `tv.wazuh_credential` | Reference to `user:password` of a user that may only read the alert index |
| `tv.log_counts` | `url` of VictoriaLogs and one LogsQL filter for each kind: `alerts`, `probes`, `fence` |
| `tv.log_token` | Optional reference to a bearer token, for an auth proxy in front of VictoriaLogs |

Either product is enough. There are three kinds of events:

| Kind | Meaning | From Wazuh without further settings |
| --- | --- | --- |
| `alerts` | Serious security alerts | Rule level 12 or higher |
| `probes` | Refused logins | Groups `authentication_failed`, `authentication_failures`, `invalid_login` |
| `fence` | Traffic a firewall blocked | Group `firewall_drop` |

The collector asks for totals of one closed five-minute window and never for an alert, a log line, an
address or a user name. A kind with a log filter is not read from Wazuh, so an event that reaches both
products counts once. A failed or partial answer is unknown. A count expires ten minutes after its window ends.

Choose filters that only match what the kind says. If a firewall logs allowed and blocked traffic under
one rule group, list the numbers of the rules for blocked traffic.

```yaml
tv:
  wazuh: {url: "https://wazuh-indexer.example.org:9200", level: 12, fence: [100201, 100220]}
  wazuh_credential: file:/run/secrets/shipops/WAZUH_READER
  log_counts: {url: "http://logs.example.org:9428", probes: '"Failed password" OR "Invalid user"'}
```

### Open CVEs from Harbor

Set `tv.cve_registry: true` if Harbor scans the images that ShipOps releases. The collector uses
`pipeline.registry_url` and reads the scan summary of the exact digests in the project's last finished
release. It uses `tv.cve_credential`, or else `pipeline.registry_credential`, as `user:password`. That
account needs to read artifacts. The registry must use HTTPS.

- The count is the total of all severities, summed over the project's images. The same CVE in two images
  counts twice.
- Every image needs a finished scan. The oldest scan sets the time.
- While a release is under way it is unsure what runs, so the project has no reading.
- A project that ShipOps did not release has no reading.
- Readings expire after 24 hours. Harbor must scan everything more often than that. A scan on push alone
  leaves every base at **Awaiting scan** a day later.

## Visual checks

Compare the gate [at rest](screenshots/perimeter/before.jpg) and [responding to a block](screenshots/perimeter/gate.jpg).
Compare the project [without telemetry](screenshots/perimeter/quiet.jpg) and [under maintenance](screenshots/perimeter/after.jpg).
All four images use an offline demo. Run the automated checks from the repository root.

```sh
pytest --basetemp=.pytest-tmp tests/test_tvdefence.py
python tools/portable_war_room.py dist/war-room.html
node tools/check_operations.mjs
for mode in desktop tv relay
do
  node --experimental-vm-modules tools/check_scene.mjs dist/war-room.html "$mode" --perimeter
done
```

## Machine contact

Four readings bring machines to a base. None of them says anything about a real intruder.

| Reading | On the map | Ends when |
| --- | --- | --- |
| Overload | Machines keep coming and a Sentinel defends the base | The load eases or the reading expires |
| CI starts failing | Two Magpies shoot at the zone gate, once per failure | Both fall, or CI stops failing |
| Tokens go critical or run out | Two Magpies shoot at the token lift by the gate. A base gets one raid at a time. | Both fall, or the reading recovers |
| Claude login is newly lost | One Spindle sneaks to the gate. The guards spot it and open fire, once per loss. | It falls or runs, usually within a minute. It turns back if the login returns or its reading expires. |

The machines have their own ground west of the power station. It reports the same readings.

| Building | Runs while |
| --- | --- |
| The Foundry | A machine is due at a base or already on the map |
| The Heap | One light for each base with a current cause, up to six. A lost login counts until its scout has set out. |
| The Cortex | Fresh readings show tokens being used. It turns faster with more. |
| The Stripper | CI is failing at a base that is powered on |

A new threat gives it a five-second shot in the automatic camera. **Machine territory** in the map
controls goes there at any time.

Between that ground and the bases lies the old front line: wrecked tanks and Spindles, craters, tank
traps and trenches, with a ruined city on the horizon. This is scenery and stands for no event. The
wrecks smoke and gunfire lights the horizon only while a base has a current cause. Reduced motion
turns the gunfire off.

The Cortex also flies a drone swarm over its own ground (`swarm.js`). The number in the air follows the same token
rate. Four times the tokens put twice as many drones up, and all 48 fly at 100,000 tokens per minute. The others wait
on the roost above the Foundry. Without a fresh reading they all land. They stay west of every base and of the
helicopter.

Every machine walks out of the Foundry, crosses to a breach beside the main road, goes under and
surfaces on the approach to its target. It never walks through road traffic.

Defenders hold their fire until a machine is in position. It speaks, shoots back and falls after
a few seconds.

Each gate admits one machine at a time. An assault goes first, then a gate raid, a token raid and a scout.
Opening the page during an old CI failure shows the damaged gate without a new raid. Offline and
parked bases draw no contact. The login board below does not need a machine. Run `tools/check_scene.mjs` with `--raids`, or every scene check with
`python tools/check_war_room.py --jobs 2`.

### A lost login

`scouts.js` follows `p.login` for projects on the Claude subscription (`loginCut` in `fielddesk.js`).

1. A login that was good in one reading and is lost in a later one sends one scout. It marches in like every machine and
   walks slowly up the ramp. Until it is inside the gate nobody reacts.
2. At the gate the field desk calls it out, the soldiers in range fire and a Sentinel comes out. The scout shoots back
   at the Sentinel. It has less armour than a raider. After 14 seconds without a kill it runs.
3. Nothing stays in the base and nothing returns while the login stays lost. A change between `needs_login` and
   `wrong_auth` is the same loss.

A page that opens on a lost login sends no scout. Neither does a missing check, or a feed that stalled and comes back.
If the gate is busy, the scout waits for two minutes and then stays home. A more serious cause still goes first: a scout
on its way turns back and does not return. When several logins at one base are lost together, the scouts come one at a time.

While the login is lost, a lit **LOGIN NEEDED** board stands behind the hall of that base and looks over its roof.
The login beacon in front still turns red as before. The board shows the current state, so it is there when the page opens. It
goes when the login is good or the reading expires, also while the feed is stalled. The red supply line, the inspector and
**Needs you** are unchanged.

`tools/check_scene.mjs PAGE MODE --scouts` covers all of this.

## Outages, infiltrators and gathering machines

Four more operations live in `assaults.js`. Each starts only on a new event. The reading alone sends nobody, so opening
the page never replays one. Each ends when its reading recovers, expires or goes missing.

| Reading | On the map | Ends when |
| --- | --- | --- |
| `health-failed` for `cluster` or `nas` | Three machines per base march in together and shoot out the floodlight mast nearest the gate. The compound goes dark under a sign, `Cluster down` or `Storage down`. | The wave falls, or the check passes or goes missing |
| Two or more of `cluster`, `nas`, `gate` and `vault` down | Red lamps on every base, and a Sentinel on guard at each | Fewer than two are down |
| `scan-blocked` | One Magpie crawls flat along the ramp. The gate shoots it before it gets in. | It is caught, usually within ten seconds |
| `tokens-low`, `tokens-critical` or `tokens-empty` | Three Magpies gather west of the token exchange. Nobody fires. | No project that raised a warning is still short |
| `login-expiring` | One Spindle for each expiring login, two at most, watches the supply vault | The login is renewed, is lost, or its reading expires |

The floodlight masts are the human power grid on this map. The Blackstart power station belongs to the machines. A
cluster outage hits Core and Edge, where cluster apps run. A storage outage hits the Build Yard and the Lab Depot. A
base with no powered-on project draws no assault. The assault outranks every other cause at its gate.

The red lamps and the Sentinels show the current state, so they also appear when the page opens during an outage. The
storm is unchanged.

### What an outage looks like

`outage.js` follows `environment.health.cluster` and `environment.health.nas`. No other field is read.

1. A new `health-failed` event: the sign appears over the mast and the lamps flicker. The TV camera shows the mast.
2. The machines take their posts beside the mast and raise their guns. Every tracer ends at the lamps. The camera holds
   the mast, the machines and the sign in one picture.
3. After nine hits the lamps burst and the frame hangs from its yoke. The masts, wall lamps, tower windows and light
   pools of that compound go out. Halls keep their emergency power. The switchgear smokes while the check stays failed.
4. The check passes: the sign goes. When the machines have left, an engineer comes out of the corner tower and repairs
   the mast. Then the lights return.

If no machine comes, for example because every project there is off, the lights go out without a fight. A page opened
during an outage shows the dark compound at once, without the attack. A missing reading removes the sign and the smoke
and sends the machines home, but the lamps keep their last state until a check passes. If it goes missing before the
lamps burst, they burn on. In an outage the machines of one base share the ramp as a column. Every other cause still
sends one at a time.

`tools/check_scene.mjs PAGE MODE --outage` follows both systems from the first flicker to the repair.

`gate-refused` keeps its own gate response and sends no infiltrator. A refusal says nothing about a secret. If traffic
blocks the ramp for 12 seconds, the infiltrator does not appear. The gate still shows the block.

Three soldiers stand at the exchange. They are scenery until a cloud quota turns critical or empty. Then they pull back
towards the road, and gathered machines take their line. They walk back when no cloud project is that short. The levels
come from `p.pressure`. The server grades it with `tv.quota_low` and `tv.quota_critical`, 20 and 5 by default.
The token raid at the base is separate and still starts at critical.

`p.login` already reports `renew_soon` when a login has three days or less left, so the feed has no new field.

`tools/check_scene.mjs PAGE MODE --assaults` follows all four.

## The outer fence

West of the token exchange a fence with four riflemen keeps the machines out (`wire.js`). It belongs to the
whole lab, not to one project, and follows [three counts](#security-events-from-wazuh-and-victorialogs):

| Reading | On the map | Ends when |
| --- | --- | --- |
| `fence`: blocked traffic | Magpies attack the wire: one for up to nine blocks, one more for each further digit, four at most | The count is zero or unknown |
| `probes`: refused logins | One or two machines try the lock at the gate. It stays shut. | The count is zero or unknown |
| `alerts`: serious alerts | The sirens glow and one machine gets through the gate, once per window. The desk reports it. | The guards shoot it. The sirens glow until the count is zero or unknown. |

Up close a sign shows the counts. The live wire on top is lit while any reading is current, and dark without
one. Then nobody attacks and nobody fires. A window that was already there when the page opened sends no
intruder. The map shows the event count, not whether an attack succeeded.

## The moving front line

A line of four positions crosses the old battlefield, north of the main road (`frontline.js`). We hold sandbags and
searchlight masts under a teal flag. The machines hold scrap barricades and violet spires. The supply map shows both
sides as a teal and a violet line.

| Reading | On the map |
| --- | --- |
| `environment.ci_week`: commits whose checks passed or failed in the last seven days | The share that passed picks one of five lines. All passed is the most western one, all failed the most eastern one |
| `prs_conflicted`: a project's open pull requests with a merge conflict | One pair from each side fights over the ground between them, under the project's name |

The line moves one position at a time, at most every 30 seconds. Both sides take down their works, walk and dig in
again. A small margin stops a single result from moving it back and forth. When the page opens, the line is already in
its place. While there is a reading, every other wide shot of the automatic camera shows this line and the machines'
ground. The searchlights sweep only while there is a reading, and their beams show at night.

There is room for four skirmishes, one per project. More conflicts wait for a free place. A skirmish ends when the
conflict is gone or the project leaves the board. If the state is unknown, both sides stay and hold their fire. Nobody
falls: a conflict has no winner until somebody resolves it.

Without a weekly reading the line stays where it is, unlit. Nobody fires on this line except in a skirmish. The lanes
in `front.js` keep the old wrecks and all plants away from every possible position. Run `tools/check_scene.mjs` with
`--frontline`.

## Scout drones

The coalition has six scout drones on a pad west of the core base (`skywatch.js`). They are olive and teal, with ducted
rotors, red and green position lights and a white strobe. They fly while the local graphics card has room.

| Reading | On the map |
| --- | --- |
| `environment.gpu_free`, valid until `gpu_valid_until` | Under 10 percent nobody flies. Above that, one drone for every started sixth of the card. |
| `local_available: true` on a project, without a share | A pair flies. |
| `local_available: false` in the newest check, or two different answers for one moment | All land, whatever the share says. |
| No reading, or one that ran out | All land. |

The share can jump with every sample. The number of drones changes only when three measurements in a row ask for more,
or for fewer, and only as far as all three agree. A drone that took off stays up for at least two minutes, unless the
reading runs out or the card is gone. The feed repeats a measurement until the next one, and it counts once.

One drone at a time uses the air over the pad. Each has its own height, between 4.6 and 7.1, so no two can meet. They
patrol over the moving front line. When the page opens, they are already on patrol.

While a base has a measured cause for an attack, they switch on their lamps, fly further south and light up the nearest
machine. They do not shoot, and they change nothing about the attack.

The share comes from [the card's own monitor](war-room-supply.md#measure-how-busy-the-cards-are) or a file. Run
`tools/check_scene.mjs` with `--drones`.

## Recruits and squads

Each base can hold four soldiers, in two pairs:

| Pair | Arrives when | Lost when |
|---|---|---|
| Guards | The project is confirmed live | Its live check fails |
| Infantry | CI passes | CI fails |

A missing reading changes nothing: nobody arrives and nobody falls. When the page opens, squads whose readings already
hold are at their posts. After that, every soldier travels.

New soldiers come up a vehicle lift in the yard beside the barracks (`MUSTER` in `barracks.js`). They board a truck, ride
to their base and walk to their posts. The barracks lanes still show only identified CI runners. Recruits never use them. The trucks behind
the barracks are queued builds ([build queues](war-room-feed.md#build-queues)) and have their own road.

| Event | Vehicle |
|---|---|
| CI passes, or a project goes live | Troop truck |
| Pull request merged | Equipment truck |
| Deployment | Armoured carrier |

Any vehicle also brings soldiers the base is missing. It parks in the base's front row and joins later deployments. One
party uses the lift at a time, up to eight orders wait, and repeats for the same base and vehicle are combined. A party
waits for the base's own trucks to park first. The main road is reserved for it like a bridge crossing, so patrols stop
on both sides.

Posted soldiers fire only at a machine in position at a base. All soldiers share one set of instanced meshes
(`squads.js`), so more bases add no draw calls.

`tools/check_scene.mjs PAGE MODE --recruits` follows a party from the lift to its posts.

## Lasting damage

Three readings mark a project hall. The damage stays until its own cause clears.

| Cause | Where | Repaired when |
|---|---|---|
| CI fails | A hole in the front wall, and the exposed panel at the zone gate | CI passes |
| The live check fails | A second hole in the front wall | The project is confirmed live |
| An overload attack | A hole in the right-hand wall, once a machine has reached the base | The load is measured below overload |

A hole glows and smokes only while its reading is still bad and the base is powered on. If the reading expires, or CI is
running again, the hole stays but goes cold. After a recovery an engineer leaves the hall, closes the hole and walks back.
The soot, the loose plates and the scorched ground go with it. No engineer comes out while machines are at the base. A
repair ends after at most about 75 seconds, whatever happens. The gate panel closes at once.

If the page opens during an old failure, the damage is there without an explosion. A project that recovered before the
page opened is clean. A hall under construction has no finished wall, so only the ground is marked.

The five hall designs do not change. `damage.js` finds the wall surface on the design in use and lays shared, instanced
parts on it: five draw calls for the whole map. `tools/check_scene.mjs PAGE MODE --damage` tests all five designs.

## Salvage crews

A machine that is shot down drags itself out of the traffic lane and falls beside the gate. If there is no free place it
can reach, it goes up in smoke as before. At most three wrecks lie in one compound. The free places depend on the
plots: beside the gate, clear of every parking row. A gate in a near wall hides the ground on its left, so the right side
comes first. A full compound can have no free place at all. Then every machine goes up in smoke.

A recovery truck comes when all of this is true for eight seconds: no machine and no current cause of an attack in that
zone, and the cluster and storage behind it are healthy. A failed check that has already had its raid does not keep the
crew away.

1. The truck comes up the barracks lift and takes the main road with the same reservation as reinforcements.
2. It turns inside the gate, backs up beside the lane and keeps the gate for itself until it leaves.
3. Two engineers cut the wreck up. The winch pulls the scrap closer and the crane loads it.
4. The truck does the next wreck, then leaves the map in its own lane. The patrols keep their distance.

A new cause in that zone sends the two people back into the truck at once. The machines wait at the bottom of the ramp
until it is gone. The remaining wrecks wait for the next crew. No wreck stays longer than five minutes, unless a crew is
working on it. Only one crew is on the road. If the feed expires, everything stands still.

Trucks burned in the build queues are cleared the same way, see [Build queues](war-room-feed.md#build-queues). The
engineer who repairs holes and floodlights is somebody else, and works at the hall or the mast (`damage.js`, `outage.js`).

`salvage.js` holds the scene. `tools/check_scene.mjs PAGE MODE --salvage` clears all four compounds and both queue yards,
starts an attack during the work and tests the limits.
