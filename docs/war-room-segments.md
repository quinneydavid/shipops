# War Room segments: recap and league table

The TV channel (`#/war?broadcast=1`) has two short segments. Neither airs on the desktop map or
the screensaver. The code is in `shipops/web/static/js/recap.js`.

## When a segment airs

- "Previously on The Token Wars" airs once after the channel comes on, in the first quiet moment
  between 8 seconds and 5 minutes. The stream starts its page when somebody tunes in after idle.
- It also airs at 08:00, 13:00, 18:00 and 22:00 in the lab's time zone.
- The league table airs at half past every hour.
- A set time stays open for ten minutes. If the board is busy for all of it, that segment is skipped.

A quiet board has no overloaded base, no machine on its way or fighting, no crew or vault scene and
no presenter talking. A lead story ends a segment at once and keeps the next one away for 20 seconds.
On the delayed channel the story ends it when the poll arrives, four seconds before the cut. A stale
feed also ends it. An interrupted segment does not come back. The picture is free
at once. The narrator finishes the sentence on air, then the live report speaks (docs/war-room-speech.md).

## The recap

Three or four past events, oldest first, in the ordinary voices of Rook and Vera. The camera shows
each base. The screen has an amber tint, a `PREVIOUSLY` tag with the time of the event, and `RECAP` in
place of the live badge. Fewer than three events means no recap.

An event must be 10 minutes to 24 hours old and its base must still be on the map. Each base tells
only the latest event of a kind (load, checks, supply, login, release, merge) and at most two.

The feed sends `recap`, a list of `{type, project, at}`. The type is one of the fixed words in
`tv.RECAP_EVENTS`. `at` is a whole Unix second. The entries have no event ID and never enter the event
feed, so they cannot start an alarm, a unit, a counter or a crew.

- Merges, tags and releases come from the audit log, so they are complete.
- Load, checks, limits, logins, image deployments and live checks come from the TV journal. The
  journal compares polls, so it only knows changes seen while a viewer was polling. It keeps the last
  time of each kind per project for a day in `.tv-cache`, also across the 45-second replay window.

## The league table

A release that reached the lab is worth three points. A merge through the Gate is worth one. The
table shows both counts, so a viewer can add up the score. Bases level on points are split by
commits today. If they are level on commits too, or if one of them has no commit reading, they share
the place (`=`). Commits never add points.

The feed sends `league`: `start` and `end` of the local day as Unix seconds, and a list of `bases` with
`project`, `releases` and `merges`. The counts come from the audit log since local midnight. They are
complete even when nobody watched. A version that reports deployed and then live counts once.

The commits are the project's own `commits_today`. A probe from before midnight or older than 15
minutes shows as `no reading`, never as zero. The VM counts from midnight on its own clock, so it
needs the lab's time zone. The table comes off at local midnight. Six bases fit on the screen, and
the foot says how many more there are. Fewer than two bases with a delivery means no table.

Fixed checks are not in the table. The feed sees them only while somebody watches, so a daily count
would be wrong. A demo has no audit log, so it has no table.

## Checks

```sh
python -m pytest tests/test_tv_recap.py
node tools/check_league.mjs
node --experimental-vm-modules tools/check_scene.mjs dist/war.html relay --recap
```
