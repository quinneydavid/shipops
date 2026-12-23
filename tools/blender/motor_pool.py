"""Four covered service bays with a photovoltaic awning, Blender 4.5."""
import argparse
from pathlib import Path
from random import Random
import sys

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = args.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
rng = Random(2028)
points, faces, colours, slots = [], [], [], []
tar = (.045, .059, .065)
rubber = (.013, .017, .022)
iron = (.101, .121, .123)
steel = (.299, .324, .341)
concrete = (.237, .236, .206)
amber = (.896, .392, .039)
white = (.754, .739, .595)
olive = (.197, .205, .096)
jade = (.021, .444, .409)
pv = (.013, .056, .098)


def face(c, verts, material=0):
    offset = len(points)
    points.extend(verts)
    faces.append(tuple(range(offset, len(points))))
    slots.append(material)
    colours.extend([(*c, 1)]*len(verts))


def plate(x, y, z, w, d, tint, skew=0, pitch=0):
    face(tint, [(x+i*w/2+j*skew/2, y+j*d/2, z+j*d*pitch/2)
                for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def box(x, y, z, w, d, h, tint, material=0, pitch=0):
    verts = [(x+i*w/2, y+j*d/2, z+k*h/2 + j*d*pitch/2)
             for k in (-1, 1) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for indexes, value in (((0, 3, 2, 1), .53), ((4, 5, 6, 7), 1), ((0, 1, 5, 4), .88),
                           ((1, 2, 6, 5), .77), ((2, 3, 7, 6), .67), ((3, 0, 4, 7), .77)):
        face(tuple(v*value for v in tint), [verts[k] for k in indexes], material)


# Y points towards the back wall. Floor joints, drain trench and skid marks.
box(0, 0, .011, 7.76, 6.24, .022, tar)
for i in range(8):
    for j in range(6):
        age = rng.uniform(.68, .92) * (1 if j < 4 else .71)
        plate((i-3.5)*.97, (j-2.5)*1.04, .025, .958, 1.029, tuple(v*age for v in concrete))
for side in (-1, 1):
    x = side*3.64
    plate(x, 0, .029, .085, 5.92, amber)
    plate(side*3.27, -2.96, .029, .82, .085, amber)
    if lod != 2:
        for i in range(19):
            plate(side*3.46, -2.7+.295*i, .031, .165, .123, white, .072)
plate(0, -.84, .031, 6.68, .143, rubber)
for i in range((92, 37, 0)[lod]):
    step = 6.68 / (92 if not lod else 37)
    plate(-3.34+step*(i+.5), -.84, .033, step*.49, .134, steel)
for i in range(5):
    x = (i-2)*1.65
    plate(x, .76, .035, .053, 3.98, white)
    plate(x, -1.23, .036, .24, .056, white)
    box(x, 2.57, .87, .17, .19, 1.69, iron)
    box(x, 2.55, .27, .248, .281, .49, amber)
    if lod < 2:
        box(x, 2.55, .33, .252, .285, .13, tar)
        box(x, 1.94, 1.59, .111, 1.43, .098, steel, pitch=.11)
        box(x, 2.48, 1.117, .096, .078, .82, steel)
    if i == 4:
        continue
    x += .825
    # Each bay has a wheel stop, a hanging inspection lamp and a numbered set of bars.
    box(x, 2.16, .092, 1.02, .134, .134, iron)
    box(x, 1.279, 1.46, .61, .08, .043, white, 1)
    for k in range(i+1):
        plate(x+.112*(k-i*.5), -1.213, .039, .053, .298, amber, .081)
    if lod < 2:
        for side in (-1, 1):
            plate(x+side*.297, .01, .027, .143, 2.25, (.125, .129, .117))
            box(x+side*.325, 2.16, .162, .178, .126, .009, amber)
        # Flush wall-mounted rectifiers and their louvres.
        box(x, 2.68, .715, 1.21, .38, 1.38, olive)
        box(x, 2.474, 1.22, .87, .034, .064, jade)
        for j in range(5):
            box(x, 2.466, .67+.085*j, 1.02, .056, .027, rubber)

# Cantilevered solar roof. The front ends above the truck beds.
box(0, 2.12, 1.67, 7.34, 1.75, .115, iron, pitch=.11)
box(0, 1.237, 1.571, 7.35, .064, .136, amber)
for i in range(8):
    x = (i-3.5)*.897
    plate(x, 2.12, 1.734, .866, 1.65, pv if i%3 else (.022, .081, .117), pitch=.11)
    if lod < 2:
        for j in range(1, 8 if not lod else 4):
            y = 1.295 + j*1.65/(8 if not lod else 4)
            plate(x, y, 1.739+(y-2.12)*.11, .866, .013, steel)
        if not lod:
            for j in (-.216, 0, .216):
                plate(x+j, 2.12, 1.741, .009, 1.65, steel, pitch=.11)
    if i in (0, 3, 4, 7):
        box(x, 1.19, 1.57, .381, .044, .091, iron)
        box(x, 1.16, 1.57, .277, .02, .049, white, 1)

# A lift over the left-hand service pit, clear of the south patrol parking lane.
plate(-1.88, -2.162, .028, 2.73, .953, tar)
for x in (-3.21, -.55):
    box(x, -2.16, .5, .146, .183, .95, amber)
    box(x, -2.16, .162, .31, .28, .265, iron)
    if lod < 2:
        box(x, -2.16, .943, .29, .27, .173, olive)
        box(x, -2.16, .89, .3, .28, .035, jade)
for j in (-1, 1):
    box(-1.877, -2.16+j*.326, .087, 2.483, .19, .124, steel)
    if lod < 2:
        for k in range(11):
            plate(-2.96+.216*k, -2.16+j*.326, .152, .084, .19, amber, .107)
if not lod:
    # Black and amber curb and tool chests.
    for j in range(14):
        plate(-3.17+j*.203, -2.784, .033, .101, .157, amber, .09)
    for i in range(3):
        x = -.15+i*.408
        box(x, -2.706, .17, .362, .242, .296, olive)
        box(x, -2.706, .329, .375, .253, .052, steel)
        box(x, -2.844, .246, .102, .031, .123, iron)

mesh = bpy.data.meshes.new("Motor pool")
mesh.from_pydata(points, [], faces)
attr = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
for field, rgb in zip(attr.data, colours):
    field.color = rgb
for name in ("Service yard", "Bay lamp"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    bs = tree.nodes["Principled BSDF"]
    colour = tree.nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "Color"
    tree.links.new(colour.outputs["Color"], bs.inputs["Base Color"])
    bs.inputs["Metallic"].default_value = .34
    bs.inputs["Roughness"].default_value = .57
    if name == "Bay lamp":
        bs.inputs["Emission Color"].default_value = (1, .72, .41, 1)
        bs.inputs["Emission Strength"].default_value = 2
    mesh.materials.append(mat)
for poly, index in zip(mesh.polygons, slots):
    poly.material_index = index
scene.collection.objects.link(bpy.data.objects.new("Motor pool", mesh))
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
