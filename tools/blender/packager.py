"""Field image packaging gantry. Blender 4.5, metres, front -Y."""
import argparse
from collections import defaultdict
from math import cos, sin, pi
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.render.fps = 24
scene.frame_end = 97
parts = defaultdict(lambda: ([], [], [], []))
olive = (.168, .181, .087)
sage = (.282, .273, .168)
steel = (.073, .081, .088)
black = (.019, .022, .026)
gold = (.844, .378, .036)
alloy = (.498, .532, .541)
signal = (.018, .028, .03)


def prism(color, low, high, assembly):
    verts, faces, colors, lit = parts[assembly]
    offset, n = len(verts), len(low)
    verts.extend(low + high)
    for polygon in [tuple(reversed(range(n))), tuple(range(n, 2*n))] + [
            (i, (i+1)%n, n+(i+1)%n, n+i) for i in range(n)]:
        faces.append(tuple(offset+i for i in polygon))
        lit.append(color == signal)
        colors.extend([(*color, 1)] * len(polygon))


def box(color, xyz, size, assembly="Housing", angle=0, axis="Z"):
    rot = Matrix.Rotation(angle, 3, axis)
    prism(color, *[[Vector(xyz)+rot @ Vector((x*size[0]/2, y*size[1]/2, z*size[2]/2))
                    for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for z in (-1, 1)], assembly)


def cylinder(color, x, y, z, r, height, assembly="Housing", n=None):
    n = n or (12, 6)[lod]
    prism(color, *[[(x+r*cos(i*2*pi/n), y+r*sin(i*2*pi/n), h) for i in range(n)]
                    for h in (z, z+height)], assembly)


# The machine sits across the back service strip. Its shutter runs outside
# the tool rails, so it can close with the carriage stopped at any point.
teal = (.033, .373, .362)
orange = (.794, .236, .041)
box(steel, (0,0,.155), (8.2,2.16,.31))
box(black, (0,.964,1.72), (7.97,.167,2.82))
box(sage, (0,0,3.37), (8.17,2.13,.48))
box(steel, (0,-1.03,3.36), (5.99,.14,.42))
box(signal, (0,-1.106,3.4), (3.14,.027,.114))
for side in (-1,1):
    x = side*3.59
    box(olive, (x,0,1.72), (.906,2.06,2.82))
    box(steel, (x,-1.04,1.81), (.751,.079,2.38))
    box(gold, (side*3.1,-1.041,1.72), (.108,.132,2.82))
    box(gold, (side*3.71,0,3.618), (.409,2.06,.055))
    box(black, (side*2.44,0,3.62), (1.53,1.567,.052))
    box(steel, (side*2.44,0,3.656), (1.33,1.32,.051))
    if not lod:
        for i in range(8):
            box(alloy, (side*2.44,-.56+.16*i,3.693), (1.205,.081,.043))
            box(sage, (x,-1.1,.848+.188*i), (.61,.077,.1), angle=.21, axis="X")
        for z in (.44,3.03):
            box(orange, (x,-1.045,z), (.752,.107,.154))
        for y in (-.67,.67):
            cylinder(steel, side*3.71,y,3.65,.081,.08,n=6)
        for i in range(5):
            box(alloy, (side*(2.16+i*.154),-1.112,3.37), (.067,.027,.23), angle=.43*side, axis="Y")
for y in (-.692,.692):
    box(alloy,(0,y,2.912),(6.225,.11,.128))
    box(steel,(0,y,.433),(6.07,.143,.201))
box(black,(0,0,.453),(5.782,1.318,.247))
# A single corrugated workpiece conveys the process, never an image count.
box(teal,(0,0,1.192),(4.64,1.26,1.226))
for z in (.626,1.773):
    box(steel,(0,-.639,z),(4.74,.104,.098))
for i in range(15 if not lod else 8):
    box(steel,(-2.17+i*(.31 if not lod else .62),-.65,1.196),(.059,.075,1.031))
for x in (-2.186,2.186):
    box(gold,(x,-.612,1.194),(.163,.192,1.224))
if not lod:
    for i in range(4):
        box(alloy,(-.567+i*.286,-.723,1.2),(.164,.049,.461),angle=.51,axis="Y")
    for i in range(16):
        box(black,(-1.26+.167*i,0,3.626),(.083,1.459,.035))

box(steel,(0,0,.01),(.73,1.65,.31),"Head")
box(orange,(0,0,-.284),(.87,1.71,.31),"Head")
box(steel,(0,0,-.519),(.4,1.241,.16),"Head")
box(signal,(0,0,-.646),(.232,1.221,.09),"Head")
box(signal,(0,-.86,-.26),(.626,.033,.074),"Head")
if not lod:
    for i in range(4):
        box(alloy,(-.234+.157*i,-.837,.031),(.067,.026,.187),"Head")

box(steel,(0,0,-1.402),(6,.083,2.804),"Shutter")
for i in range(10 if not lod else 5):
    box(sage,(0,-.051,-.135-i*(.267 if not lod else .54)),(5.96,.044,.212 if not lod else .458),"Shutter")
box(gold,(0,0,-2.733),(6,.173,.142),"Shutter")
for index, name in enumerate(("Housing steel", "Packaging signal")):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes = m.node_tree.nodes
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Metallic"].default_value = .38
    bsdf.inputs["Roughness"].default_value = .48
    if index:
        bsdf.inputs["Base Color"].default_value = (*signal, 1)
    else:
        vertex = nodes.new("ShaderNodeVertexColor")
        vertex.layer_name = "Color"
        m.node_tree.links.new(vertex.outputs["Color"], bsdf.inputs["Base Color"])

for name, (verts, faces, colors, lit) in parts.items():
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    tint = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for value, color in zip(tint.data, colors):
        value.color = color
    data.materials.append(bpy.data.materials["Housing steel"])
    if any(lit):
        data.materials.append(bpy.data.materials["Packaging signal"])
        for face, enabled in zip(data.polygons, lit):
            face.material_index = int(enabled)
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    if not lod:
        bevel = obj.modifiers.new("Machined edges", "BEVEL")
        bevel.width = .012
        obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")


shutter = bpy.data.objects["Shutter"]
shutter.location = (0,-.962,3.13)
head = bpy.data.objects["Head"]
for frame, x, z in ((1,-2.371,2.666),(9,-2.371,2.571),(42,2.371,2.571),(49,2.371,2.666),
                    (57,2.371,2.571),(90,-2.371,2.571),(97,-2.371,2.666)):
    head.location = (x,0,z)
    head.keyframe_insert(data_path="location", frame=frame)
head.animation_data.action.name = "work"
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animation_mode="ACTIONS", export_force_sampling=True)
