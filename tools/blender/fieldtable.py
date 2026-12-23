"""Command table in Blender 4.5. Metres, forward -Y, feet on Z=0.

The staff officer stands at the origin side (+Y edge) and faces -Y. The empty
chair is on the far side. Case and Lamp are separate meshes: the game shows
them only for a measured decision.
"""
import argparse
from math import cos, pi, sin
from pathlib import Path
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
wood, edge = (.30, .20, .10), (.13, .085, .045)
iron, black = (.06, .068, .075), (.018, .02, .023)
canvas, gold = (.19, .21, .105), (.78, .46, .07)
paper, river, ink = (.74, .69, .52), (.10, .30, .46), (.42, .06, .03)
red, white = (.52, .028, .018), (.86, .83, .72)
parts = {}


def box(name, color, pos, size, angle=0, axis="X"):
    verts, faces, colors = parts.setdefault(name, ([], [], []))
    start = len(verts)
    turn = Matrix.Rotation(angle, 3, axis)
    verts.extend(Vector(pos) + turn @ Vector((x*size[0]/2, y*size[1]/2, z*size[2]/2))
                 for z in (-1, 1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)))
    for face in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        faces.append(tuple(start+i for i in face))
        colors.append(color)


# Folding table, .76 m high. The near edge is .3 m in front of the officer.
top = .76
box("Table", wood, (0, -.66, top-.02), (1.36, .72, .04))
for s in (-1, 1):
    box("Table", edge, (0, -.66+s*.355, top-.035), (1.38, .03, .06))
    box("Table", edge, (s*.68, -.66, top-.035), (.03, .74, .06))
    for t in (-1, 1):
        box("Table", iron, (s*.56, -.66, .37), (.04, .04, .86), t*.62)
# Map sheet with a river, a route and two marked positions.
box("Table", paper, (-.2, -.68, top+.004), (.72, .56, .008), .06, "Z")
if lod == 0:
    for i in range(5):
        box("Table", river, (-.46+i*.12, -.62+.05*sin(i*1.4), top+.011), (.135, .035, .006), .5*cos(i*1.4), "Z")
    for x, y in ((-.36, -.8), (0, -.74)):
        box("Table", ink, (x, y, top+.012), (.05, .05, .008), pi/4, "Z")
    # Field telephone.
    box("Table", canvas, (-.56, -.47, top+.06), (.17, .13, .12))
    box("Table", black, (-.56, -.47, top+.14), (.22, .05, .045))
    for s in (-1, 1):
        box("Table", black, (-.56+s*.09, -.47, top+.125), (.05, .06, .05))
else:
    box("Table", river, (-.2, -.63, top+.01), (.58, .05, .006), .12, "Z")
    box("Table", canvas, (-.56, -.47, top+.07), (.18, .12, .14))
# Empty canvas chair, waiting for the commander. The star is on its back.
y = -1.24
box("Table", canvas, (0, y, .45), (.5, .42, .035))
box("Table", canvas, (0, y-.24, .84), (.5, .03, .3), .1)
for s in (-1, 1):
    box("Table", wood, (s*.27, y-.23, .52), (.035, .035, 1.0), .06)
    box("Table", wood, (s*.27, y+.19, .33), (.035, .035, .64))
    box("Table", wood, (s*.27, y-.01, .65), (.06, .5, .03))
    box("Table", wood, (0, y+s*.17, .23), (.68, .03, .035), .62*s, "Y")
for a in ((0, pi/4) if lod else (0, pi/5, 2*pi/5)):
    box("Table", gold, (0, y-.262, .84), (.17, .014, .05 if lod else .035), a, "Y")
# A dispatch case standing on its base, matched to the one the officer carries.
box("Case", red, (0, 0, .155), (.125, .46, .31))
box("Case", white, (0, 0, .17), (.131, .466, .07))
box("Case", black, (0, 0, .35), (.03, .15, .026))
for s in (-1, 1):
    box("Case", black, (0, s*.066, .33), (.026, .02, .05))
    if not lod:
        box("Case", gold, (0, s*.14, .295), (.135, .045, .05))
# Signal lamp at the corner of the table.
box("Table", iron, (.56, -.92, top+.03), (.13, .13, .06))
box("Lamp", (1, 1, 1), (.56, -.92, top+.12), (.09, .09, .12))
box("Table", iron, (.56, -.92, top+.195), (.11, .11, .03))

material = bpy.data.materials.new("Field kit")
material.use_nodes = True
nodes = material.node_tree.nodes
shader = nodes["Principled BSDF"]
shader.inputs["Roughness"].default_value = .72
paint = nodes.new("ShaderNodeVertexColor")
paint.layer_name = "Color"
material.node_tree.links.new(paint.outputs["Color"], shader.inputs["Base Color"])
for name, (verts, faces, colors) in parts.items():
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.materials.append(material)
    layer = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for face, color in zip(data.polygons, colors):
        for k in face.loop_indices:
            layer.data[k].color = (*color, 1)
    scene.collection.objects.link(bpy.data.objects.new(name, data))
args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
