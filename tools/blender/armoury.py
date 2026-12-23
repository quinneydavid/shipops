"""Golden image press and indexing magazine. Blender 4.5, metres, front -Y."""
import argparse
from collections import defaultdict
from math import cos, sin, pi
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.render.fps = 24
scene.frame_end = 145
parts = defaultdict(lambda: ([], [], [], []))
olive = (.168, .181, .087)
sage = (.282, .273, .168)
concrete = (.321, .326, .31)
steel = (.073, .081, .088)
black = (.019, .022, .026)
gold = (.844, .378, .036)
alloy = (.498, .532, .541)
cyan = (.044, .603, .784)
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


def box(color, xyz, size, assembly="Armoury", angle=0, axis="Z"):
    rot = Matrix.Rotation(angle, 3, axis)
    prism(color, *[[Vector(xyz)+rot @ Vector((x*size[0]/2, y*size[1]/2, z*size[2]/2))
                    for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for z in (-1, 1)], assembly)


def cylinder(color, x, y, z, r, height, assembly="Armoury", n=None):
    n = n or (18, 10, 6)[lod]
    prism(color, *[[(x+r*cos(i*2*pi/n), y+r*sin(i*2*pi/n), h) for i in range(n)]
                    for h in (z, z+height)], assembly)


# Two clamp towers shelter a rack of blank drive sleds at the rear.
box(concrete, (0, 0, .092), (8.94, 6.26, .31))
box(steel, (0, 1.901, 2.216), (8.21, 2.054, 4.114))
box(black, (0, .901, 2.416), (4.641, .179, 3.658))
box(olive, (0, .117, 4.443), (8.59, 5.771, .578))
box(steel, (0, .119, 4.794), (8.672, 5.877, .131))
box(sage, (0, .817, 4.969), (7.861, 4.067, .267))
box(steel, (0, -2.822, 4.482), (4.692, .169, .363))
box(signal, (0, -2.941, 4.48), (4.199, .086, .176))
for sign in (-1, 1):
    x = sign*3.32
    box(concrete, (x, -.914, .642), (2.125, 3.823, .901))
    box(olive, (x, -.816, 2.618), (1.831, 3.567, 3.11))
    box(steel, (x, -2.644, 2.511), (1.341, .126, 2.27))
    box(black, (x, -2.727, 2.33), (1.043, .096, 1.511))
    box(signal, (x, -2.771, 3.382), (.982, .071, .176))
    box(gold, (sign*2.38, -2.654, 2.588), (.226, .34, 3.013))
    for j in range(2):
        box(cyan, (x-.266+.469*j, -2.845, .663), (.213, .073, .805), angle=.433, axis="Y")
    if lod < 2:
        for j in range(7):
            box(sage, (x, -2.761, 1.718+.205*j), (1.012, .161, .081), angle=.27, axis="X")
            box(steel, (x-.792+.267*j, .513, 5.162), (.141, 2.966, .133))
        for j in range(5):
            box(steel, (sign*4.242, -2.347+.605*j, 2.712), (.084, .093, 2.878))
            box(black, (x-.676+.348*j, -2.782, 4.427), (.111, .05, .514), angle=.51, axis="Y")
        for j in range(4):
            box(steel, (sign*1.599, .63, 1.453+.681*j), (.946, .311, .532))
            box(alloy, (sign*1.599, .451, 1.454+.681*j), (.781, .09, .067))
        cylinder(alloy, sign*1.982, -1.973, .253, .119, 3.951)
    if not lod:
        for y in (-1.82, -1.537, -1.248):
            cylinder(alloy, sign*2.294, y, 1.019, .082, 3.18)
        for x0 in (-.713, .713):
            for j in range(7):
                cylinder(gold, x+x0, -.786+.451*j, 5.061, .065, .199, n=6)

# Access hatch above the ram, with two hold-down rails and a service stripe.
box(steel, (0, .372, 5.134), (3.841, 2.711, .105))
box(olive, (0, .372, 5.211), (3.582, 2.432, .102))
if lod < 2:
    for side in (-1, 1):
        box(steel, (side*1.56, .358, 5.316), (.147, 2.334, .123))
        box(gold, (side*.264, .382, 5.268), (.232, 1.443, .039), angle=-.44)
        for y in (-.547, 1.294):
            cylinder(alloy, side*1.56, y, 5.33, .103, .096, n=6)

cylinder(steel, 0, -.924, .244, 1.683, .491, n=(48, 28, 14)[lod])
cylinder(black, 0, 0, 0, 1.697, .261, "Carousel", (48, 28, 16)[lod])
cylinder(alloy, 0, 0, .261, .381, .172, "Carousel")
# Indexed sockets keep the workpiece stationary for the entire press stroke.
for i in range(4):
    a = i*pi/2
    x, y = sin(a)*1.047, -cos(a)*1.047
    box(steel, (x, y, .323), (1.265, .981, .161), "Carousel", a)
    box(gold, (x, y, .563), (1.047, .803, .366), "Carousel", a)
    if lod < 2:
        for side in (-1, 1):
            box(black, (x+side*.362*cos(a), y+side*.362*sin(a), .573), (.08, .834, .401), "Carousel", a)
        box(alloy, (x*1.404, y*1.404, .556), (.443, .06, .089), "Carousel", a)

cylinder(steel, 0, -1.971, 3.602, .742, .609)
cylinder(alloy, 0, 0, .462, .344, 1.786, "Press")
box(steel, (0, 0, .229), (1.449, 1.102, .456), "Press")
box(gold, (0, 0, .554), (1.571, 1.228, .23), "Press")
box(signal, (0, -.571, .286), (.926, .081, .109), "Press")
if lod < 2:
    for x in (-.63, .63):
        cylinder(steel, x, 0, .63, .078, 1.603, "Press")
    for i in range(3):
        cylinder(gold, 0, -1.971, 3.66+i*.166, .762, .071)

for index, name in enumerate(("Armour plating", "Press signal")):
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
    data.materials.append(bpy.data.materials["Armour plating"])
    if any(lit):
        data.materials.append(bpy.data.materials["Press signal"])
        for face, enabled in zip(data.polygons, lit):
            face.material_index = int(enabled)
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    if not lod:
        bevel = obj.modifiers.new("Machined edges", "BEVEL")
        bevel.width = .018
        obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")

table, die = bpy.data.objects["Carousel"], bpy.data.objects["Press"]
table.location = (0, -.924, .735)
die.location = (0, -1.971, 2.27)
for i in range(4):
    for frame, z in ((1, 2.27), (9, 1.515), (13, 1.515), (21, 2.27), (37, 2.27)):
        die.location.z = z
        die.keyframe_insert(data_path="location", frame=36*i+frame)
    for frame, step in ((1, i), (22, i), (37, i+1)):
        table.rotation_euler.z = step*pi/2
        table.keyframe_insert(data_path="rotation_euler", frame=36*i+frame)
table.animation_data.action.name = "index"
die.animation_data.action.name = "work"
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animation_mode="ACTIONS", export_force_sampling=True)
