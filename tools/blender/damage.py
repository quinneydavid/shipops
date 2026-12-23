"""Battle damage for the project halls in Blender 4.5. Metres, outward -Y.

Every mesh lies on the Y=0 plane of a wall, or on Z=0 for the ground marks.
Soot and Scorch fade out through vertex alpha. The game places the parts on
the existing halls, so no hall design changes.
"""
import argparse
from math import cos, pi, sin
from pathlib import Path
from random import Random
import sys

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = args.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
rng = Random(1944)
void, char = (.006, .006, .007), (.03, .027, .025)
plate, inner, bare = (.13, .14, .075), (.055, .058, .06), (.36, .37, .36)
parts = {}


def add(name, points, faces, colors):
    verts, polys, paint = parts.setdefault(name, ([], [], []))
    start = len(verts)
    verts.extend(points)
    for face, tint in zip(faces, colors):
        polys.append(tuple(start+i for i in face))
        paint.append(tint)


def slab(name, color, pos, size, turn):
    corners = [Vector(pos) + turn @ Vector((x*size[0]/2, y*size[1]/2, z*size[2]/2))
               for z in (-1, 1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    add(name, corners, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)],
        [[color]*4]*6)


def smudge(name, n, place, rings):
    # A radial patch. Each ring gives a radius and an opacity.
    wobble = [rng.uniform(.82, 1.18) for _ in range(n)]
    points = [place(0, 0)]
    for r, _ in rings:
        points += [place(r*wobble[i]*cos(2*pi*i/n), r*wobble[i]*sin(2*pi*i/n)) for i in range(n)]
    tint = lambda a: (.010, .009, .008, a)
    faces, colors = [], []
    for i in range(n):
        j = (i+1) % n
        faces.append((0, 1+i, 1+j))
        colors.append([tint(rings[0][1])]*3)
        for k in range(len(rings)-1):
            a, b = 1+k*n, 1+(k+1)*n
            faces.append((a+i, b+i, b+j, a+j))
            colors.append([tint(rings[k][1]), tint(rings[k+1][1]), tint(rings[k+1][1]), tint(rings[k][1])])
    add(name, points, faces, colors)


n = 9 if lod else 14
# Soot climbs the wall above the hole.
smudge("Soot", n, lambda x, z: (x*1.15, -.02, z*1.05+(.45*z*z*.5 if z > 0 else 0)),
       [(.62, .93), (1.02, .62), (1.55, 0)])
smudge("Scorch", n, lambda x, y: (x*1.35, y, 0), [(.32, .88), (.68, .6), (1.15, 0)])

# A torn opening: black void, a lip of bare metal and plates peeled outward.
hole = [(rng.uniform(.56, .8)*cos(2*pi*i/n), rng.uniform(.46, .66)*sin(2*pi*i/n)) for i in range(n)]
add("Breach", [(x, -.05, z) for x, z in hole], [tuple(range(n))], [[void]*n])
for i in range(n):
    (x, z), (u, v) = hole[i], hole[(i+1) % n]
    k = rng.uniform(1.08, 1.24)
    add("Breach", [(x, -.05, z), (u, -.05, v), (u*k, -.09, v*k), (x*k, -.09, z*k)], [(0, 1, 2, 3)],
        [[bare if i % 3 else char]*4])
for i in range(4 if lod else 7):
    a = 2*pi*i/(4 if lod else 7)+.5
    out = Matrix.Rotation(-a, 3, "Y") @ Matrix.Rotation(-rng.uniform(.5, 1.0), 3, "Z")
    slab("Breach", plate if i % 2 else inner, (.74*cos(a), -.2, .6*sin(a)),
         (rng.uniform(.34, .5), .035, rng.uniform(.26, .42)), out)
# Bent frame members and a cable cross the opening.
for x, tilt in ((-.22, .22), (.2, -.34)):
    slab("Breach", inner, (x, -.075, 0), (.07, .05, 1.05), Matrix.Rotation(tilt, 3, "Y"))
slab("Breach", char, (.1, -.12, -.5), (.045, .045, .75), Matrix.Rotation(.12, 3, "Y"))

# Glow deep inside the hole. Lit only while the reading is still bad.
glow = [(.62*x, -.062, .55*z-.08) for x, z in hole]
add("Ember", glow, [tuple(range(n))], [[(1, 1, 1)]*n])

# Loose plates and masonry at the foot of the wall.
for i in range(5 if lod else 11):
    size = rng.uniform(.12, .3)
    turn = Matrix.Rotation(rng.uniform(0, 6), 3, "Z") @ Matrix.Rotation(rng.uniform(-.5, .5), 3, "X")
    slab("Rubble", (plate, inner, char, bare)[i % 4], (rng.uniform(-.75, .75), rng.uniform(-.22, .16), size*.24),
         (size*1.5, size, size*.42), turn)

for name, (verts, faces, colors) in parts.items():
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    shader = nodes["Principled BSDF"]
    shader.inputs["Roughness"].default_value = .86
    paint = nodes.new("ShaderNodeVertexColor")
    paint.layer_name = "Color"
    material.node_tree.links.new(paint.outputs["Color"], shader.inputs["Base Color"])
    if name in ("Soot", "Scorch"):
        material.node_tree.links.new(paint.outputs["Alpha"], shader.inputs["Alpha"])
        material.surface_render_method = "BLENDED"
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.materials.append(material)
    layer = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for face, tints in zip(data.polygons, colors):
        for k, tint in zip(face.loop_indices, tints):
            layer.data[k].color = tint if len(tint) == 4 else (*tint, 1)
    scene.collection.objects.link(bpy.data.objects.new(name, data))
args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
