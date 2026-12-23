"""Perimeter watchtower. Blender 4.5, metres, front along -Y, slab on Z=0. No external assets."""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
pi = math.pi


def material(name, rgb, metal=0.5, rough=0.42):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = rough
    return m


olive = material("Field olive", (.164, .181, .091), .38)
sage = material("Upper armour", (.26, .269, .149), .36)
iron = material("Parkerized steel", (.068, .078, .086), .72)
rubber = material("Rubber", (.019, .023, .027), .08, .74)
alloy = material("Machined alloy", (.44, .49, .5), .88, .23)
gold = material("Safety ochre", (.92, .396, .027), .4)
concrete = material("Precast base", (.245, .26, .25), .06, .85)
ceramic = material("Ceramic", (.65, .65, .55), .17)
stripe = material("Coalition stripes", (.02, .69, .82), .24)
glass = material("Laminated armour glass", (.014, .052, .071), .45, .16)
light = material("Guard light", (.94, .65, .34), .1)
shader = light.node_tree.nodes.get("Principled BSDF")
shader.inputs["Emission Color"].default_value = (1, .63, .27, 1)
shader.inputs["Emission Strength"].default_value = 2.7
verts, faces, slots, indices = [], [], [], []


def mesh(mat, points, polygons):
    if mat not in slots:
        slots.append(mat)
    offset = len(verts)
    verts.extend(points)
    faces.extend(tuple(offset+i for i in poly) for poly in polygons)
    indices.extend([slots.index(mat)]*len(polygons))


def box(mat, pos, size, angle=0, axis="X"):
    rot = Matrix.Rotation(angle, 3, axis)
    points = [Vector(pos) + rot @ Vector((x * size[0]/2, y * size[1]/2, z * size[2]/2))
              for z in (-1, 1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mesh(mat, points, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])


def rod(mat, a, b, radius, n=10):
    rot = Vector((0, 0, 1)).rotation_difference((Vector(b)-Vector(a)).normalized())
    points = [Vector(p)+rot@Vector((radius*math.cos(i*2*pi/n), radius*math.sin(i*2*pi/n), 0))
              for p in (a, b) for i in range(n)]
    mesh(mat, points, [tuple(reversed(range(n))), tuple(range(n, 2*n))]
         + [(i, (i+1)%n, (i+1)%n+n, i+n) for i in range(n)])


def face(mat, x, y, z, width, height, skew=0):
    mesh(mat, [(x, y, z), (x+width, y, z), (x+width+skew, y, z+height), (x+skew, y, z+height)], [(0, 1, 2, 3)])


# Stack chamfered rings instead of interpenetrating boxes. Sloped glazing
# widens towards the canopy to keep the sentry's view of the wall clear.
def ring(z, r, chamfer):
    a = r-chamfer
    return [(x, y, z) for x, y in ((-a, -r), (a, -r), (r, -a), (r, a),
                                    (a, r), (-a, r), (-r, a), (-r, -a))]


sections = [
    (concrete, .31, 1, .118),
    (sage, .43, .89, .109),
    (concrete, 1.95, .89, .109),
    (iron, 2.012, .891, .109),
    (concrete, 2.312, 1.216, .267),
    (olive, 2.716, 1.216, .267),
    (iron, 2.794, 1.137, .246),
    (glass, 3.579, 1.236, .299),
    (iron, 3.628, 1.338, .32),
    (sage, 3.775, 1.338, .32),
    (olive, 3.871, 1.217, .272),
]
bottom = ring(0, 1, .118)
mesh(concrete, bottom, [tuple(reversed(range(8)))])
for mat, z, radius, cut in sections:
    top = ring(z, radius, cut)
    mesh(mat, bottom+top, [(i, (i+1)%8, (i+1)%8+8, i+8) for i in range(8)])
    bottom = top
mesh(olive, bottom, [tuple(range(8))])

# The fixed lamp is canted down over the perimeter, bolted into a sliding yoke.
box(iron, (0, -.478, 3.971), (.616, .476, .211))
box(olive, (0, -.643, 4.238), (.531, .664, .41), .27)
box(iron, (0, -.992, 4.141), (.592, .162, .47), .27)
box(light, (0, -1.08, 4.116), (.49, .049, .358), .27)
box(iron, (-.79, .714, 4.085), (.372, .363, .44))
box(alloy, (-.79, .714, 4.637), (.054, .055, .71))
box(sage, (.609, .596, 4.028), (.801, .769, .318))
for i in range(2):
    face(stripe, .081+i*.239, -1.222, 2.321, .173, .385, .198)
face(light, -.679, -1.223, 2.461, .526, .094)
for side in (-1, 1):
    for j in (-1, 1):
        box(iron, (side*.94, j*1.187, 3.192), (.11, .084, .812), -j*.124)
        if lod < 2:
            box(iron, (side*1.187, j*.94, 3.192), (.084, .11, .812), side*.124, "Y")
    if lod < 2:
        for x in (-.331, .331):
            box(iron, (x, side*1.191, 3.191), (.051, .054, .826), -side*.124)
            box(iron, (side*1.191, x, 3.191), (.054, .051, .826), side*.124, "Y")
        box(light, (side*1.223, -.646, 2.52), (.022, .386, .09))
        box(iron, (side*.314, -.574, 4.153), (.066, .223, .345))
        rod(alloy, (side*.321, -.614, 4.226), (side*.39, -.614, 4.226), .083, n=8)
        for i in (-1, 1):
            box(sage, (side*.694, i*.904, 1.216), (.151, .082, 1.529))
            box(olive, (side*1.235, i*.794, 2.511), (.079, .103, .494))
        box(iron, (side*.904, 0, 1.33), (.049, .964, .527))
        for i in range(4 if lod else 7):
            box(olive, (side*.931, 0, 1.108 + i*(.134 if lod else .069)), (.082, .858, .048), side*.49, "Y")
    if not lod:
        box(alloy, (side*.593, .041, 3.906), (.074, 1.788, .071))
        for y in (-.678, -.22, .22, .678):
            for z in (.589, 1.81):
                rod(iron, (side*.889, y, z), (side*.904, y, z), .029, n=6)
        box(gold, (side*1.228, .032, 2.379), (.042, .941, .043))
if lod < 2:
    box(iron, (0, .891, 1.124), (1.109, .05, 1.634))
    box(olive, (0, .926, 1.126), (.981, .04, 1.542))
    box(light, (0, .962, 1.857), (.454, .062, .06))
    for i in range(7 if lod else 12):
        box(iron, (.609, .291+i*(.099 if lod else .054), 4.193), (.611, .026, .03))
    for i in range(2):
        rod(iron, (-.79, .714, 4.335+i*.296), (-.79, .714, 4.461+i*.296), .07, n=6)
    box(iron, (0, -1.001, 4.393), (.642, .279, .043), .27)
if not lod:
    for z in (2.37, 2.657, 3.693):
        for x in (-.846, -.089, .789):
            y = -1.329 if z > 3 else -1.21
            rod(alloy, (x, y, z), (x, y-.017, z), .026, n=6)
    for x in (-.129, .129):
        for z in (4.07, 4.207):
            rod(ceramic, (x, -1.121, z), (x, -1.151, z), .075)
    for z in (.711, 1.122, 1.529):
        box(iron, (0, -.897, z), (1.374, .014, .018))
    for i in range(3):
        box(iron, (-.79, .501, 3.982+i*.087), (.279, .064, .024))
    rod(iron, (-.797, -.526, 3.867), (-.797, -.526, 4.039), .138)
    rod(alloy, (-.797, -.526, 4.037), (-.797, -.526, 4.554), .024)
    for i in range(6):
        box(iron, (0, -.621+i*.094, 4.468+i*.026), (.401, .062, .047), .27)
    box(iron, (.348, .947, 1.2), (.102, .055, .241))
    box(gold, (.308, .989, 1.219), (.163, .052, .053))

# The TV mesh has one vertex-coloured shell and one independently dimmable light.
data = bpy.data.meshes.new("Observation post")
data.from_pydata(verts, [], faces)
if lod:
    paint = material("Panel paint", (1, 1, 1), .31)
    nodes = paint.node_tree.nodes
    vertex = nodes.new("ShaderNodeVertexColor")
    vertex.layer_name = "Color"
    paint.node_tree.links.new(vertex.outputs["Color"], nodes.get("Principled BSDF").inputs["Base Color"])
    data.materials.append(paint)
    data.materials.append(light)
    colors = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for f, i in zip(data.polygons, indices):
        mat = slots[i]
        if mat == light:
            f.material_index = 1
        else:
            color = mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value
            for idx in f.loop_indices:
                colors.data[idx].color = color
else:
    for mat in slots:
        data.materials.append(mat)
    for f, i in zip(data.polygons, indices):
        f.material_index = i
obj = bpy.data.objects.new("Watchtower", data)
scene.collection.objects.link(obj)
if not lod:
    bevel = obj.modifiers.new("Edge catches", "BEVEL")
    bevel.width, bevel.segments, bevel.harden_normals = .008, 1, True
    obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True, export_yup=True)
