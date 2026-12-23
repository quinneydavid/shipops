# Reading the TV frame-rate check

`shipops tv check --profile native --seconds 60` reports two five-second samples,
one idle and one during capture and encoding. Each measures browser callbacks
(`raf_fps`) and completed calls to the War Room renderer (`draw_fps`) over the
same interval. Idle keys end in `_idle`. A 60 Hz browser can draw just 15 game
frames per second.

`fresh_fps`, `repeat_pct` and `longest_still_ms` come from the finished video. The
check puts the number of each drawn picture in the top-left corner as 20 black or
white squares and reads them back from the encoded segments (at most the last
three minutes). The channel itself never shows them. `capture_fps` and `fed_fps`
count pictures on the way there: taken from the page, and given to ffmpeg. With tab
capture `capture_fps` counts one picture per drawing; the ones skipped because they
show the same drawing again are only in `captured_ms`.
`capture` is the method that ran last (`tab` or `screencast`), and
`capture_reason` says why an earlier one was given up. `renewed` counts fresh
starts to free memory. `memory_peak_mb` and `cpu_cores` cover the whole container.

Every profile fails when the finished video stands still for more than a second
(`longest_still_ms`).

## Where pictures get lost

The report gives the spacing at each step as median, 95th percentile and longest, in
milliseconds:

- `drawn_ms`: between drawings in the page.
- `captured_ms`: between all the pictures the browser gave.
- `copied_ms`: between the first pictures of each new drawing (tab capture only).
- `fed_ms`: between new pictures given to ffmpeg.

`drawings_unused` counts drawings that never reached the video, `drawings_twice` those
shown in more than one picture. With tab capture, `drawings_missed` counts the unused
ones that the browser never captured, and `marks_unread` the pictures whose drawing
number could not be read. If `marks_unread` is high, the pictures pass as they did up to 0.3.89.

The scene draws 30 times a second, but the ticker moves on every screen refresh, so the
browser captures about 60. Each drawing comes about twice, with some late and some
missing. Up to 0.3.89 the stream took every second picture, so it showed some drawings
twice and others never. Tab capture now reads a small mark in the bottom left corner with
the drawing's number, copies each drawing once, hides the mark, and shows each picture
0.2 s after it was taken. The sound waits as long. The screencast has no such
mark: it still picks by turn.

## Limits

Native and relay require a 1920 × 1080 canvas, at least 28.5 drawn and fresh
frames per second and at most 5% repeats, in addition to GPU and encoder
checks. `peak_triangles` covers the page lifetime. A measured peak of 300,000
or more exceeds the scene budget. With `quality=full` the budget is 2,500,000,
because the shadow and depth passes count too, and the check fails if the page
had to drop effects (`film_level` below 2). `triangle_budget_ok` is null when the peak
is unknown. `canvas_1080p` reflects the canvas backing dimensions.

Older consumers can still use `page_fps`. It carries the draw rate when
available and otherwise the callback rate. A missing or reset draw counter
leaves `draw_fps` null and cannot pass a new native or relay check.

## Lighter shapes in the wide views

From zoom 16.5 on (the overview is 30) `slim.js` draws lighter shapes on the TV and the relay. Each shape gets a
second list of triangles, made once by edge collapse. How far a surface may move, in map units:

| What | Limit | Why |
| --- | --- | --- |
| People, machines, crowds, small things | 0.04 | half a pixel in the overview at 720 lines, 0.75 at 1080 |
| Buildings and other large things | 0.015 | thin plates on walls and roofs must stay in front |
| Gates, breakers and the supply yard | not changed | their plates lie closer still |
| Roads | 0.004 | the light on the crown. The wheel tracks are paint and stay, as all paint does |
| Ground | sinks 0.04, rises 0.012 | nothing laid on it is covered. It keeps its colour, slope and shore |
| Rocks and plants | 0.06 before their own size | they also lose the undersides nobody sees from above |

A separate part smaller than 0.04, such as a rivet, is left out.

The switch is made on the shape, so everything that uses it changes at once, crowds too. There are no more draw
calls. Closer than 16.5, and in every ground-level close-up, all shapes are the full ones. The desktop and
`quality=full` never use this. Shapes are made while the page loads (1.3 seconds more on the project VM).
A shape that appears later is made within ten seconds, at most about 4 ms of new work in a frame.

A geometry whose points are changed while running needs `setUsage(THREE.DynamicDrawUsage)` on its positions, or a
stale copy would show in the wide views.

`check_budget.mjs` (`--budget`, with `--table` for the cost of each model) builds the worst evening: every project
live, everybody out, full lifts, six scouts up, 60 jobs waiting in each queue, then an outage of both systems with
every kind of attack at once. The sample board must stay at 270,000 triangles and the worst case under 300,000, in
the overview and at every base. A feature that shows more belongs in that scene.

The TV's own counter, `peak_triangles`, leaves out the sun's shadow pass. The check prints that apart.
