"""Selection brackets for one service apron. Metres, front -Y, Blender 4.5."""
import argparse
import sys
from pathlib import Path

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
bpy.ops.wm.read_factory_settings(use_empty=True)

# Mirror around the apron centre, 0.8 m in front of the hall origin.
# The lot extends from -3.1 to 4.7 on the exported Z axis. Leave room
# between adjacent markers and keep the six front rally spaces open.
vertices, faces, colors = [], [], []
mint = (.135, 1, .71, 1)
ink = (.007, .035, .038, 1)


def strip(sx, sy, left, right, color):
    for a, b, c, d in zip(left, left[1:], right[1:], right):
        face = [a, b, c, d]
        if sx * sy > 0:
            face.reverse()
        first = len(vertices)
        vertices.extend((sx * (3.97 - x), sy * (3.87 - y) - .8, .072) for x, y in face)
        faces.append(tuple(range(first, first + 4)))
        colors.extend([color] * 4)


def corner(offset):
    bevel = .34 + .414214 * offset
    return [(1.82, offset), (bevel, offset), (offset, bevel), (offset, 1.82)]


for x in (-1, 1):
    for y in (-1, 1):
        # One continuous bracket, with dark keylines against concrete.
        strip(x, y, corner(.035), corner(.22), mint)
        strip(x, y, corner(0), corner(.035), ink)
        strip(x, y, corner(.22), corner(.255), ink)
        if not args.lod:
            for start, end in ((2.01, 2.34), (2.51, 2.65)):
                strip(x, y, [(end, .055), (start, .055)], [(end, .2), (start, .2)], mint)
                strip(x, y, [(.055, start), (.055, end)], [(.2, start), (.2, end)], mint)

mesh = bpy.data.meshes.new("Apron selection")
mesh.from_pydata(vertices, [], faces)
tint = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
for slot, color in zip(tint.data, colors):
    slot.color = color
material = bpy.data.materials.new("Selection paint")
material.use_nodes = True
nodes = material.node_tree.nodes
vertex = nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
material.node_tree.links.new(vertex.outputs["Color"], nodes["Principled BSDF"].inputs["Base Color"])
mesh.materials.append(material)
bpy.context.scene.collection.objects.link(bpy.data.objects.new("Apron selection", mesh))
args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
