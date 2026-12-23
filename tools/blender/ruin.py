"""Retired server outpost, occupied by a machine salvage relay. Blender 4.5, front -Y."""
import argparse
from math import cos, sin, tau
from pathlib import Path
import random
import sys

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = args.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
rng = random.Random(28)
verts, faces, colors, signals = [], [], [], []
concrete = (.33, .317, .266)
slab = (.162, .154, .146)
steel = (.071, .078, .089)
carbon = (.021, .023, .026)
alloy = (.48, .533, .557)
armour = (.177, .201, .092)
turquoise = (.034, .52, .659)
copper = (.672, .328, .114)
signal = (.51, .049, .945)


def mesh(color, points, polys):
    points = list(points)
    offset = len(verts)
    verts.extend(points)
    variation = rng.uniform(.84, 1.09)
    for poly in polys:
        faces.append(tuple(offset+i for i in poly))
        signals.append(int(color == signal))
        for i in poly:
            # Soot darkens the footing and fractured edges.
            shade = variation * min(1, .56+.21*points[i][2]) * rng.uniform(.88, 1.02)
            colors.append(tuple(v*shade for v in color)+(1,))


def prism(color, lower, upper):
    n = len(lower)
    mesh(color, lower+upper, [tuple(reversed(range(n))), tuple(range(n, n*2))] +
         [(i, (i+1)%n, (i+1)%n+n, i+n) for i in range(n)])


def box(color, pos, size, angle=0, axis="Z"):
    rot = Matrix.Rotation(angle, 3, axis)
    faces = [[Vector(pos)+rot @ Vector((x*size[0]/2, y*size[1]/2, z*size[2]/2))
              for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for z in (-1, 1)]
    prism(color, *faces)


def rod(color, a, b, radius, n=5):
    rot = Vector((0, 0, 1)).rotation_difference((Vector(b)-Vector(a)).normalized())
    prism(color, *[[Vector(p)+rot@Vector((radius*cos(i*tau/n), radius*sin(i*tau/n), 0))
                    for i in range(n)] for p in (a, b)])


def wall(x, y, angle, breaks):
    # A matching fracture profile on both faces exposes the thickness of the shell.
    line = [(breaks[0][0], .15), *breaks, (breaks[-1][0], .15)]
    prism(concrete, *[[(x+u*cos(angle)-v*sin(angle), y+u*sin(angle)+v*cos(angle), z)
                       for u, z in line] for v in (-.18, .18)])


box(slab, (0, 0, .029), (9.2, 7.4, .412))
wall(0, 2.93, 0, [(-3.94, 4.36), (-1.67, 4.36), (-1.14, 3.32), (-.87, 3.65),
                   (.09, 2.07), (.58, 2.24), (1.12, .74), (2.55, .38), (3.85, 1.36)])
wall(-3.76, 0, tau/4, [(-2.93, .67), (-1.34, 1.21), (-1.23, 2.46), (-.5, 2.25),
                        (.55, 3.17), (1.39, 2.96), (1.67, 4.36), (2.72, 4.36)])
wall(3.68, 0, tau/4, [(-2.86, .92), (-1.84, .56), (-.75, 1.74), (.18, 1.46), (1.08, .46), (2.76, 1.31)])
# Broken rear girder, collapsed canopy and two deactivated server cabinets.
box(steel, (-1.57, 2.91, 4.47), (5.14, .43, .29))
box(armour, (-1.64, 1.79, 4.68), (4.91, 3.12, .19), -.049, "Y")
box(steel, (-3.44, .55, 2.28), (.31, .28, 4.17))
box(armour, (1.71, .77, 1.62), (3.78, 3.44, .24), .731, "Y")
box(steel, (1.72, -.84, 1.54), (3.82, .24, .29), .731, "Y")
for x in (-2.78, -1.51):
    box(carbon, (x, 1.39, 1.74), (1.15, 1.64, 3.02))
    if lod < 2:
        for j in range(8):
            box(steel, (x, .538, .537+j*.343), (1.026, .105, .253))
            box(alloy, (x-.42, .472, .539+j*.343), (.062, .042, .164))
        for i in (-1, 1):
            box(slab, (x+i*.556, .541, 1.74), (.041, .141, 3.012))
# A toppled piece of coalition facade with its two blue slashes.
box(armour, (-1.92, -2.11, .689), (3.39, .52, .94), -.116, "Y")
for x in (-3.052, -2.604):
    z = .19 + (x+1.92)*.115
    mesh(turquoise, [(x, -2.38, z+.11), (x+.24, -2.38, z+.134), (x+.596, -2.38, z+.944),
                     (x+.361, -2.38, z+.919)], [(0, 1, 2, 3)])

# The machine relay clamps a salvaged unpainted optical unit onto the girder.
# Its sensor lenses face the breach. The original hall has no working lights.
box(carbon, (-.3, 1.28, 4.961), (1.19, .95, .545))
rod(steel, (-.59, 1.27, 5.06), (.05, .71, 6.24), .216)
box(alloy, (.03, .58, 6.316), (1.25, .956, .755), -.09, "Y")
box(carbon, (.03, .071, 6.288), (1.23, .17, .541), -.09, "Y")
box(signal, (.17, -.036, 6.292), (.759, .073, .193), -.09, "Y")
rod(steel, (-.48, .833, 6.47), (-.73, .95, 7.883), .049, 4)
if lod < 2:
    for x in (-.437, -.22):
        rod(signal, (x, -.037, 6.263), (x, -.064, 6.263), .054, 7)
    for i in range(7):
        box(steel, (-.38+i*.139, .687, 6.72), (.068, .594, .176))
    for sign in (-1, 1):
        rod(steel, (-.18, .91, 5.19), (sign*.94, .92, 5.5), .112)
        rod(alloy, (sign*.94, .92, 5.5), (sign*1.26, .01, 4.61), .081)
        rod(steel, (sign*1.26, .01, 4.61), (sign*1.82, -.011, 4.31), .056)
        box(steel, (sign*.671, .634, 6.316), (.137, .58, .42))
        box(signal, (sign*.746, .636, 6.316), (.019, .294, .086))
    # Electrical leads stripped from the rack and looped over the roof edge.
    for i in range(3):
        path = [(-.45, 1.1, 5.144), (-1+i*.1, .11, 4.864), (-1.29+i*.12, -.31, 3.56),
                (-1.855+i*.09, -.29, 2.566), (-2.133+i*.22, .46, 2.34)]
        for a, b in zip(path, path[1:]):
            rod(copper if i == 2 else carbon, a, b, .054, 6)
    for i in range(7):
        box(steel, (-3.61+i*.67, 1.791, 4.795+i*.033), (.104, 3.121, .108))
        box(slab, (1.723, -.675+i*.461, 1.782), (3.716, .093, .126), .731, "Y")
    for i in range(10):
        z = rng.uniform(1.24, 1.54)
        x = rng.uniform(-3.21, -.492)
        rod(steel, (x, -2.12, .854), (x+.097, -2.14, z), .032, 4)
    for y in (-2.15, -.34):
        box(slab, (3.914, y, .639), (.17, .25, .98))
    for x in (-3.78, -1.428):
        box(steel, (x, 2.7, 2.291), (.178, .28, 4.26))

# Spalled concrete fragments keep a ragged silhouette even at the smallest LOD.
rng.seed(81)
for i in range((74, 27, 7)[lod]):
    x, y = rng.uniform(-3.932, 3.944), rng.uniform(-3.098, -1.301)
    w = rng.uniform(.209, .563) if i < 12 else rng.uniform(.086, .267)
    prism(concrete if i%3 else slab,
          [(x-w, y-w*.54, .206), (x+w, y-w*.75, .21), (x+.158, y+w, .201)],
          [(x-w*.43, y-w*.36, .228+w), (x+w*.647, y-.091, .21+.44*w), (x, y+.36*w, .244+w*.62)])
if not lod:
    for i in range(12):
        x = -3.63+i*.282
        box(slab, (x, -1.984, 1.15+(x+1.92)*.115), (.061, .203, .093))
        box(steel, (x, -2.373, .541+(x+1.92)*.115), (.033, .033, .24))
    for i in range(3):
        rod(copper, (-3.42, .16+i*.13, 4.83), (-3.45, .14+i*.13, 2.54), .055)
        rod(copper, (-3.45, .14+i*.13, 2.54), (-3.282, -.97+i*.13, 1.62), .055)
    for x in (-2.78, -1.51):
        for i in range(7):
            for j in range(8):
                box(carbon, (x-.291+i*.109, .479, .537+j*.343), (.054, .042, .111))

data = bpy.data.meshes.new("Shattered outpost")
data.from_pydata(verts, [], faces)
tint = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
for value, color in zip(tint.data, colors):
    value.color = color
for index, name in enumerate(("Scorched frames", "Relay optics")):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes["Principled BSDF"]
    if index:
        bsdf.inputs["Base Color"].default_value = (*signal, 1)
        bsdf.inputs["Emission Color"].default_value = (*signal, 1)
        bsdf.inputs["Emission Strength"].default_value = 4.1
    else:
        bsdf.inputs["Roughness"].default_value = .685
        bsdf.inputs["Metallic"].default_value = .21
        vertex = nodes.new("ShaderNodeVertexColor")
        vertex.layer_name = "Color"
        mat.node_tree.links.new(vertex.outputs["Color"], bsdf.inputs["Base Color"])
    data.materials.append(mat)
for face, lit in zip(data.polygons, signals):
    face.material_index = lit
scene.collection.objects.link(bpy.data.objects.new("Salvage relay", data))
args.out.parent.mkdir(parents=True, exist_ok=True)
print("Triangles", sum(len(face)-2 for face in faces))
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
