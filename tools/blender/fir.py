"""Fir for the high banks. Blender 4.5, metres, origin at the roots, no external assets."""
import argparse
from math import cos, hypot, pi, sin
from pathlib import Path
from random import Random
import sys

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
points, faces, colors = [], [], []
bark = (.13, .078, .037)
deep = (.012, .031, .019)
needle = (.034, .078, .044)
bud = (.135, .203, .067)


def tint(rgb, k):
    return tuple(v*k for v in rgb)


def vertex(p, rgb):
    points.append(p)
    colors.append((*rgb, 1))
    return len(points)-1


def radial(a):
    return Vector((cos(a), sin(a), 0))


up = Vector((0, 0, 1))
# The trunk tapers through the foliage, with stronger buttress roots up close.
n = (9, 6, 5)[lod]
rings = [(0, .105), (.28, .061), (1.63, .038), (3.25, .016)]
if lod == 2:
    rings = [rings[0], rings[-1]]
elif lod == 1:
    rings.pop(2)
previous = None
for z, radius in rings:
    ring = [vertex(up*z + radial(i*2*pi/n)*radius*(1+.11*sin(5*i)), tint(bark, .68+.3*cos(7*i))) for i in range(n)]
    if previous:
        for i in range(n):
            faces.append((previous[i-1], previous[i], ring[i], ring[i-1]))
    previous = ring


def spray(origin, axis, rise, width, shade, rng, detail):
    """A ridged, drooping branch with a brighter tuft at the outer tip."""
    cross = up.cross(axis).normalized()*width
    base = vertex(origin, tint(deep, .52*shade))
    tip = vertex(origin+axis+up*rise, tint(bud, .95*shade))
    sides = []
    for sign in (-1, 1):
        k = rng.uniform(.27, .64)
        p = origin + axis*k + cross*(sign*rng.uniform(.68, 1.22)) + up*(k*rise-width*rng.uniform(.52, 1.06))
        sides.append(vertex(p, tint(needle, rng.uniform(.85, 1.35)*shade)))
    right, left = sides
    if detail == 2:
        faces.extend([(base, right, tip), (base, tip, left)])
    else:
        crest = vertex(origin+axis*.4+up*(rise*.4+width*.68), tint(needle, 1.32*shade))
        faces.extend([(base, right, crest), (right, tip, crest), (tip, left, crest), (left, base, crest)])
    if detail == 0:
        keel = vertex(origin+axis*.52+up*(rise*.52-width*1.1), tint(deep, .89*shade))
        faces.extend([(right, base, keel), (tip, right, keel), (left, tip, keel), (base, left, keel)])
    else:
        faces.extend([(base, left, right), (right, left, tip)])


# Each whorl is offset from the preceding layer. Older outer branches hang
# downward while younger shoots climb. Keep the same silhouette as LOD changes.
rng = Random(2028)
whorls = [(1.03, .90, 6), (1.37, .895, 6), (1.73, .82, 5), (2.04, .702, 5),
          (2.34, .58, 5), (2.57, .458, 4), (2.83, .342, 4), (3.05, .212, 3)]
for layer, (z, radius, count) in enumerate(whorls):
    for j in range(count):
        a = 2*pi*j/count + layer*2.4 + rng.uniform(-.16, .16)
        branch = radial(a) * radius * rng.uniform(.82, 1.01)
        origin = up * (z+rng.uniform(-.066, .052))
        rise = branch.length * (-.53+.088*layer+rng.uniform(-.13, .1))
        shade = (.68 + layer*.067) * rng.uniform(.8, 1.22)
        # Use a separate sequence so extra shoots never move a primary limb.
        detail = Random(791*layer + 29*j)
        width = radius * (.27 if lod else .165)
        spray(origin, branch, rise, width, shade, detail, lod)
        if lod == 0:
            for k in range(7 if j == 0 else 6):
                sign = (-1, 1)[k % 2]
                t = .135+.098*k + detail.uniform(-.05, .06)
                at = origin + branch*t + up*(t*rise+.019)
                axis = radial(a + sign*detail.uniform(.65, 1.32)) * (radius*(.494-.044*k))
                drop = rise*.37 + radius*detail.uniform(-.24, .06)
                spray(at, axis, drop, width*detail.uniform(.38, .62), shade*detail.uniform(.77, 1.35), detail, 2)
        if lod == 0 or (lod == 1 and j % 3):
            # Young terminal buds break up the outline of the descending branch.
            at = origin + branch*.77 + up*(rise*.77)
            spray(at, branch*.22, radius*.103, width*.345, shade*1.36, detail, 2)

# Narrow leader above the highest whorl. Its four tips vary in elevation.
apex = vertex(up*3.4, bud)
lower = vertex(up*2.93, deep)
crown = [vertex(radial(i*pi/2)*.046 + up*(3.09+.041*sin(i*4)), tint(needle, 1.35)) for i in range(4)]
for i in range(4):
    faces.extend([(crown[i-1], crown[i], apex), (crown[i], crown[i-1], lower)])

if lod < 2:
    for i in range(6):
        spray(up*(3.05+.032*i), radial(i*2.4)*(.151-.015*i), .04, .037, 1.32, rng, 2)

# One mesh and one material let the renderer instance the whole stand in batches.
data = bpy.data.meshes.new("Bank fir")
data.from_pydata(points, [], faces)
paint = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="POINT")
for p, color in zip(paint.data, colors):
    p.color = color
mat = bpy.data.materials.new("Fir needles and bark")
mat.use_nodes = True
nodes = mat.node_tree.nodes
bsdf = nodes["Principled BSDF"]
bsdf.inputs["Roughness"].default_value = .88
vc = nodes.new("ShaderNodeVertexColor")
vc.layer_name = "Color"
mat.node_tree.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
data.materials.append(mat)
scene.collection.objects.link(bpy.data.objects.new("Bank fir", data))
data.calc_loop_triangles()
extent = max(hypot(x, y) for x, y, z in points)
print("Fir", lod, len(data.loop_triangles), "triangles, radius", extent)
assert extent <= .92 and min(p.z for p in points) == 0 and abs(max(p.z for p in points)-3.4) < 1e-5
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True, export_yup=True)
