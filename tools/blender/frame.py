"""Coalition climbing formwork. Blender 4.5, metres, front -Y, slab on Z=0.

The two sliding leaves share the building footprint. Posts telescope from
sockets on the deck. The runtime feeds the measured height to the pivots.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
lod = args.lod
parts = defaultdict(lambda: ([], [], []))
slab = (.28, .30, .286)
steel = (.348, .396, .42)
iron = (.063, .08, .088)
rubber = (.022, .032, .037)
ochre = (.96, .401, .022)
teal = (.019, .455, .554)
ivory = (.718, .725, .659)
red = (.486, .08, .028)


def pivot(name, pos):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.location = pos
    return obj


def girder(part, color, start, end, width, depth=None):
    verts, faces, colors = parts[part]
    delta = Vector(end)-Vector(start)
    orientation = Vector((0, 0, 1)).rotation_difference(delta.normalized())
    i = len(verts)
    for pos in (start, end):
        for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            verts.append(Vector(pos)+orientation @ Vector((a*width*.5, b*(depth or width)*.5, 0)))
    for face in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        faces.append(tuple(i+j for j in face))
        colors.append(color)


def box(part, tint, x, y, z, w, d, h):
    girder(part, tint, (x, y, z-h/2), (x, y, z+h/2), w, d)


posts = pivot("Columns", (0, 0, .35))
trusses = pivot("Trusses", (0, 0, 4.55))
for s, name in ((-1, "LeftDeck"), (1, "RightDeck")):
    leaf = pivot(name, (7*s, 0, 0))
    center = -3.5*s
    box(leaf, iron, center, 0, .109, 6.996, 9.996, .218)
    box(leaf, slab, center, 0, .25, 6.948, 9.94, .064)
    box(leaf, ochre, center, -4.973, .227, 6.946, .052, .087)
    box(leaf, iron, -6.861*s, 0, .294, .18, 9.93, .024)
    box(leaf, teal, center, 0, .298, .116, 9.9, .032)
    for x in (1.91, 5.79):
        box(leaf, iron, -s*x, 0, .294, .31, 9.33, .024)
        if lod < 2:
            for side in (-1, 1):
                box(leaf, steel, -s*x+side*.14, 0, .313, .037, 9.32, .022)
            for i in range(12):
                box(leaf, rubber, -s*x, -4.225+i*.773, .315, .19, .11, .018)
    if lod < 2:
        for y in (-2.12, 2.12):
            box(leaf, iron, center, y, .287, 6.91, .028, .01)
        for y in (-4.019, 4.019):
            box(leaf, ivory, center, y, .305, 6.48, .081, .019)
        for i in range(5):
            x = -s*(2.84+i*.318)
            girder(leaf, ivory, (x, -.91, .316), (x-.22, -.51, .316), .129, .036)
    # The outer rails bear on four jack feet. Each front opening remains clear.
    box(trusses, iron, s*6.39, 0, .12, .297, 9.28, .24)
    for y in (-4.48, 0, 4.48):
        x = s*6.39
        box(leaf, iron, x-s*7, y, .316, .792, .739, .068)
        box(posts, steel, x, y, 2.1, .234, .266, 4.2)
        box(posts, ochre, x, y, .52, .35, .362, 1.04)
        box(posts, iron, x, y, 3.878, .328, .331, .644)
        if lod < 2:
            box(posts, steel, x, y-.152, 2.30, .35, .053, 2.51)
            box(posts, steel, x, y+.152, 2.30, .35, .053, 2.51)
            for z in (.24, .69):
                box(posts, rubber, x, y, z, .375, .374, .175)
            box(trusses, ochre, x, y, .445, .43, .48, .407)
            if not lod:
                for a in (-.274, .274):
                    for b in (-.258, .258):
                        box(leaf, steel, x-s*7+a, y+b, .388, .078, .078, .076)
    for y in (-4.28, .16):
        girder(posts, iron, (s*6.41, y, .4), (s*6.41, y+4.09, 3.95), .119)
        if lod < 2:
            girder(posts, steel, (s*6.27, y, 3.95), (s*6.27, y+4.09, .4), .10)
    if lod < 2:
        box(trusses, steel, s*4.02, 0, .709, .178, 9.56, .156)
        for y in (-4.48, 0, 4.48):
            girder(posts, iron, (s*6.16, y, 3.14), (s*5.11, y, 4.158), .135)
    if not lod:
        for y in (-3.56, -2.48, -1.41, 1.41, 2.48, 3.56):
            box(trusses, steel, s*5.157, y, .614, 2.41, .075, .09)

# Upper and lower chords and alternating diagonal web members.
for y in (-4.48, 0, 4.48):
    box(trusses, iron, 0, y, .094, 12.46, .208, .188)
    box(trusses, ochre, 0, y, .56, 13.24, .222, .143)
    count = (16, 10, 6)[lod]
    for i in range(count):
        x, u = -6.16 + i*12.32/count, -6.16+(i+1)*12.32/count
        girder(trusses, steel, (x, y, .166 if i % 2 else .517),
               (u, y, .517 if i % 2 else .166), .084)
        if not lod:
            box(trusses, red, u, y-.119, .145 if i % 2 == 0 else .533, .113, .038, .107)
    if lod < 2:
        box(trusses, teal, 0, y-.123, .365, 1.21, .049, .394)
        for x in (-.37, -.072, .226):
            girder(trusses, ivory, (x, y-.164, .244), (x+.136, y-.164, .482), .073)

mat = bpy.data.materials.new("Site steel")
mat.use_nodes = True
shader = mat.node_tree.nodes.get("Principled BSDF")
shader.inputs["Metallic"].default_value = .39
shader.inputs["Roughness"].default_value = .48
channel = mat.node_tree.nodes.new("ShaderNodeVertexColor")
channel.layer_name = "Color"
mat.node_tree.links.new(channel.outputs["Color"], shader.inputs["Base Color"])
for parent, (verts, faces, colors) in parts.items():
    data = bpy.data.meshes.new(parent.name+" steel")
    data.from_pydata(verts, [], faces)
    data.update()
    data.materials.append(mat)
    # Bake short-range contact shading per rigid assembly.
    tree = BVHTree.FromPolygons(verts, faces)
    channel = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for face, color in zip(data.polygons, colors):
        q = Vector((0, 0, 1)).rotation_difference(face.normal)
        rays = [q @ Vector((x, y, .6)) for x, y in ((.8, 0), (0, .8), (-.8, 0), (0, -.8))]
        for i in face.loop_indices:
            v = verts[data.loops[i].vertex_index].lerp(face.center, .04) + face.normal*.009
            hits = sum(tree.ray_cast(v, r, .57)[0] is not None for r in rays)
            channel.data[i].color = tuple(c*(1-.123*hits) for c in color)+(1,)
    obj = bpy.data.objects.new(data.name, data)
    scene.collection.objects.link(obj)
    obj.parent = parent

args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animations=False)
