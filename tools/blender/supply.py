"""Dispatch cases and hydraulic service bays. Blender 4.5, authored in map units.

The case and each platform are one vertex-colour draw. All roots share a
floor origin. The War Room instances the cases and places the lifts.
"""
import argparse
import sys
from pathlib import Path

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
bpy.ops.wm.read_factory_settings(use_empty=True)
lod = args.lod
paint = bpy.data.materials.new("Enamel")
paint.use_nodes = True
nodes = paint.node_tree.nodes
shader = nodes.get("Principled BSDF")
shader.inputs["Metallic"].default_value = .33
vertex = nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
paint.node_tree.links.new(vertex.outputs["Color"], shader.inputs["Base Color"])
gold = (.96, .441, .027)
trim = (.053, .061, .058)
plate = (.158, .174, .171)
sand = (.398, .294, .148)
steel = (.297, .323, .343)
white = (.81, .788, .673)
teal = (.027, .639, .743)
verts, faces, colours = [], [], []


def block(mat, x, y, z, w, d, h):
    start = len(verts)
    for height in (z-h/2, z+h/2):
        verts.extend((x+i*w/2, y+j*d/2, height) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1)))
    for face in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        faces.append(tuple(start+i for i in face))
        colours.append(mat)


def finish(name):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(paint)
    colors = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for face, rgb in zip(mesh.polygons, colours):
        for i in face.loop_indices:
            z = verts[mesh.loops[i].vertex_index][2]
            k = .68 + .32 * min(1, z/.128) if name == "Case" else 1
            colors.data[i].color = (*[c*k for c in rgb], 1)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if not lod:
        edge = obj.modifiers.new("Pressed edges", "BEVEL")
        edge.width, edge.segments, edge.harden_normals = .003, 1, True
        obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")
    verts.clear()
    faces.clear()
    colours.clear()


# One labelled dispatch case. Bands and feet stay inside a .46 x .47 slot.
block(sand, 0, 0, .139, .414, .412, .263)
block(teal, 0, 0, .274, .17, .371, .012)
for s in (-1, 1):
    block(trim, s*.146, 0, .14, .038, .429, .28)
    if lod < 2:
        block(white, 0, s*.208, .166, .139, .01, .069)
        block(trim, s*.212, 0, .176, .012, .14, .045)
        block(steel, s*.217, 0, .183, .009, .106, .014)
        if not lod:
            for side in (-1, 1):
                block(steel, s*.146, side*.219, .159, .051, .017, .048)
                for z in (.044, .242):
                    block(trim, s*.196, side*.192, z, .041, .046, .041)
finish("Case")

# The apron equipment strip is .98 wide. The checkpoint side lane is
# narrower and carries both an escort and a six-wheel transport.
for name, w, d in (("Magazine", .994, 1.047), ("Bay", .873, 1.591), ("Lift", .648, 2.847)):
    block(trim, 0, 0, .013, w, d, .026)
    block(plate, 0, 0, .029, w-.071, d-.046, .014)
    for s in (-1, 1):
        block(gold, 0, s*(d/2-.051), .038, w-.094, .036, .005)
        if lod < 2:
            block(steel, s*(w/2-.031), 0, .036, .033, d-.047, .014)
            for i in range(4 if lod else 8):
                y = d*((i+.5)/(4 if lod else 8)-.5)
                block(gold, s*(w/2-.031), y, .046, .034, .073, .008)
    if not lod:
        for i in range(5):
            block(trim, 0, (i-2)*d/5, .037, w-.14, .012, .004)
    finish(name)

args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animations=False)
