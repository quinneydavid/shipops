# Realistic surfaces and light

`realism.js` gives the War Room worn surfaces and outdoor light. It changes no model, adds no draw call, no triangle
and no shader program.

## Surfaces

One small texture array holds eight tiling layers made in code: concrete, paint, metal, cloth, rubber, stone, earth and
grime. The shader lays them over each finish by box projection, in map units. A vehicle carries its own marks along.
Concrete, roads and ground are fixed to the map.

The finish follows the material name in the Blender model. The table at the top of `realism.js` names every material:
a finish, or `none`. Lamps, team and platform colours, signs, glass and plants are `none` and stay exactly as they
were. A new material name fails `check_realism.mjs` until someone decides.

`wearEdges` gives painted and concrete meshes the distance to their outer edges at load, so paint wears where it would.
A small height map of the ground lets dust gather at the foot of walls and vehicles, on the TV too.
In rain, floors hold puddles until the ground has dried.

## Light

The river keeps the old studio reflections, because it looked pale and flat under the sky formula.
Reflections and ambient light of everything else come from a sky formula: zenith, horizon with a dark treeline, ground, clouds and the sun,
in the colours that `env.js` computes for the hour and the weather. `lighting.js` still sets the strength.

## Turning it off

- `?look=plain` in the address starts with the old look. `realism.set(0)` and `realism.set(1)` switch while running.
  Both only change shared numbers, so nothing is compiled again.
- Below 22 frames per second (or 80% of the rate a stream asks for) for three periods of six seconds the surfaces go first, then the sky. This also works
  on the TV, which has no other step-down. It does not switch back by itself.
- Fine marks fade when the camera zooms out, so they do not shimmer.

## Cost

Textures: 2.8 MB on the TV, 6.2 MB on the desktop. Split corners add about 2 MB of vertices on the TV and 10 MB on the
desktop. Making the textures and edges adds about half a second to the start on the TV and one second on the desktop.
Each painted pixel reads two more texture samples, and the sky formula replaces the two studio lookups. The real frame
rate must be measured on the TV's own GPU, see `war-room-draw-rate.md`.
