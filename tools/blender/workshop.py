"""Field workshop. Blender 4.5, metres, front along -Y, slab on Z=0. No external assets."""
import argparse
import math
import sys
from collections import defaultdict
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
scene.render.fps = 24
scene.frame_end = 97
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
copper = material("Torch copper", (.65, .24, .11), .74, .31)
signal = material("Bay signal", (.025, .045, .05), .18, .22)


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


root = pivot("Workshop")
torch = pivot("Torch", root, (-1, -1.6, 1.15))
# Batch pieces into one mesh per moving assembly. Local-space dimensions keep pivots usable in Three.js.
parts = defaultdict(lambda: ([], [], [], []))


def mesh(parent, mat, points, faces):
    vs, fs, slots, indices = parts[parent]
    if mat not in slots:
        slots.append(mat)
    offset = len(vs)
    vs.extend(points)
    fs.extend(tuple(offset + i for i in f) for f in faces)
    indices.extend([slots.index(mat)] * len(faces))


def block(mat, pos, size, parent=root, angle=0, axis="X"):
    rot = Matrix.Rotation(angle, 3, axis)
    verts = [Vector(pos) + rot @ Vector((x * size[0] / 2, y * size[1] / 2, z * size[2] / 2))
             for z in (-1, 1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mesh(parent, mat, verts, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])


def rod(mat, a, b, r, parent=root, n=None):
    n = n or (12, 8, 6)[lod]
    direction = Vector(b) - Vector(a)
    rot = Vector((0, 0, 1)).rotation_difference(direction.normalized())
    verts = [Vector(p) + rot @ Vector((r * math.cos(i * 2 * pi / n), r * math.sin(i * 2 * pi / n), 0))
             for p in (a, b) for i in range(n)]
    mesh(parent, mat, verts, [tuple(reversed(range(n))), tuple(range(n, n * 2))] +
         [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])


# A precast skid supports a shielded tool crib behind the open machining bed.
block(concrete, (0, 0, .09), (4.2, 4.6, .18))
block(iron, (0, .985, 1.42), (3.8, 2.33, 2.48))
block(sage, (0, .9, 2.73), (4.05, 2.6, .21))
block(olive, (0, -.21, 1.43), (3.5, .11, 2.28))
block(iron, (0, -.414, 2.73), (3.28, .16, .236))
# The signal spans both the lintel and its upper face, visible from overhead.
block(signal, (0, -.508, 2.78), (2.92, .1, .148))
block(iron, (0, -.28, 1.62), (1.9, .09, 1.28))
if lod < 2:
    for i in range(11):
        block(sage, (0, -.344, 1.06 + i*.11), (1.84, .07, .096))
    for i in range(9):
        x = (i-4)*.41
        block(olive, (x, 2.163, 1.42), (.385, .05, 2.36))
        if lod == 0:
            for offset in (-.105, .105):
                block(sage, (x+offset, 2.2, 1.42), (.055, .055, 2.29))

# The roof carries a fume extractor and a dry cooler on opposite sides.
block(iron, (.86, .91, 2.92), (1.53, 1.88, .2))
for j in range((12, 7, 4)[lod]):
    pitch = 1.65/(12, 7, 4)[lod]
    block(sage, (.86, .095+pitch*(j+.5), 3.038), (1.34, pitch*.61, .074), angle=.22)
rod(iron, (-.88, .94, 2.82), (-.88, .94, 2.97), .8, n=(36, 18, 9)[lod])
rod(rubber, (-.88, .94, 2.97), (-.88, .94, 2.99), .706, n=(36, 18, 9)[lod])
if lod < 2:
    for i in range(8):
        a = i*pi/4
        block(alloy, (-.88+.361*math.cos(a), .94+.361*math.sin(a), 3), (.536, .146, .016), root, a+.28, "Z")
    rod(olive, (-.88, .94, 2.99), (-.88, .94, 3.04), .17)
    if lod == 0:
        for i in range(-7, 8):
            h = math.sqrt(.724**2-(i*.096)**2)
            rod(iron, (-.88-h, .94+i*.096, 3.054), (-.88+h, .94+i*.096, 3.054), .013, n=6)

for side in (-1, 1):
    # Service cabinets and insulated feeds under the eaves.
    x = side*1.74
    block(sage, (side*1.927, 1, 1.45), (.072, 2.14, 2.3))
    block(iron, (side*1.984, .94, 1.94), (.049, 1.74, .88))
    block(olive, (side*1.99, 1.23, .89), (.072, 1.32, .9))
    block(iron, (side*1.36, -.315, 1.38), (.52, .17, 2.12))
    if lod < 2:
        for i in range(7):
            block(olive, (side*2.02, .94, 1.56+i*.12), (.076, 1.68, .074), root, side*.4, "Y")
        for z in (.66, 1.16, 1.66, 2.16):
            block(sage, (side*1.36, -.435, z), (.46, .1, .466))
            block(alloy, (side*1.36, -.5, z+.12), (.27, .042, .044))
        for i in range(2):
            xpos = side*(1.71+i*.126)
            rod(copper, (xpos, -.31, .2), (xpos, -.31, 2.5), .043)
            for z in (.66, 1.84, 2.4):
                rod(iron, (xpos, -.31, z), (xpos, -.31, z+.07), .061)
    # Load-bearing uprights, inclined braces and interlocked safety bumpers.
    block(iron, (x, -1.28, 1.4), (.26, .3, 2.44))
    block(gold, (x, -1.45, 1.67), (.21, .09, 1.72))
    block(olive, (x, -1.48, .59), (.46, 1.06, .82))
    block(sage, (x, -1.28, 2.43), (.37, .48, .33))
    block(iron, (x, -.758, 2.36), (.18, 1.09, .19), angle=.31)
    block(gold, (x, -2.04, .72), (.39, .08, .51))
    block(rubber, (x, -2.089, .74), (.4, .031, .18))
    if lod < 2:
        block(rubber, (x, -1.507, 1.65), (.104, .03, 1.16))
        for i in range(8):
            block(sage, (x, -1.787+i*.056, 1.023), (.37, .035, .06))
        for i in range(3):
            block(ceramic, (x+side*.244, -1.76+i*.12, .86), (.04, .058, .12))
        for z in (.35, 1.2, 2.41):
            rod(alloy, (x-.19, -1.28, z), (x+.19, -1.28, z), .048)
    block(iron, (side*1.17, -1.59, 1.05), (.165, .63, .23))
    block(gold, (side*1.17, -1.74, 1.17), (.186, .4, .056))

# Conveyor base, replaceable workpiece and travel rail.
block(iron, (0, -1.25, .52), (2.85, 1.58, .68))
block(sage, (0, -1.26, .87), (3, 1.76, .14))
block(alloy, (0, -1.6, 1.026), (2.26, .63, .172))
block(iron, (0, -1.28, 2.238), (3.51, .25, .36))
block(gold, (0, -1.435, 2.238), (3.2, .071, .19))
block(alloy, (0, -1.476, 2.238), (3.24, .032, .061))
if lod < 2:
    for x in (-.97, 0, .97):
        block(olive, (x, -2.065, .536), (.89, .07, .485))
        block(rubber, (x, -2.105, .63), (.5, .03, .085))
    for i in range(7):
        block(iron, (0, -.518-i*.1, .96), (2.76, .064, .05))
    if lod == 0:
        for i in range(24):
            block(iron, (-1.334+i*.116, -2.151, .881), (.049, .02, .118), root, .51, "Y")
        for i in range(17):
            block(alloy, (-.94+i*.118, -2.018, .96), (.06, .16, .05))

# Torch local origin is the welding nozzle. Its tip clears the plate by 38 mm.
block(gold, (0, -.025, 1.078), (.459, .244, .538), torch)
block(iron, (0, -.16, 1.095), (.34, .086, .34), torch)
block(sage, (0, -.025, .705), (.34, .244, .33), torch)
rod(iron, (0, 0, .184), (0, 0, .57), .108, torch)
rod(copper, (0, 0, 0), (0, 0, .184), .052, torch)
if lod < 2:
    for i in range(4):
        rod(alloy, (0, 0, .237+i*.072), (0, 0, .267+i*.072), .139, torch)
    for x in (-.115, .115):
        rod(ceramic, (x, -.124, .531), (x, -.124, .974), .027, torch)
    rod(alloy, (0, -.256, 1.095), (0, -.166, 1.095), .099, torch)

paint = material("Panel paint", (1, 1, 1), .31)
nodes = paint.node_tree.nodes
vertex = nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
paint.node_tree.links.new(vertex.outputs["Color"], nodes.get("Principled BSDF").inputs["Base Color"])

for parent, (vertices, faces, slots, indices) in parts.items():
    data = bpy.data.meshes.new(parent.name)
    data.from_pydata(vertices, [], faces)
    if lod:
        # Collapse opaque surfaces into a single vertex-coloured draw per assembly.
        data.materials.append(paint)
        colors = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
        for f, i in zip(data.polygons, indices):
            mat = slots[i]
            if mat == signal:
                if mat.name not in data.materials:
                    data.materials.append(mat)
                f.material_index = data.materials.find(mat.name)
            else:
                color = mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value
                for idx in f.loop_indices:
                    colors.data[idx].color = color
    else:
        for mat in slots:
            data.materials.append(mat)
        for f, i in zip(data.polygons, indices):
            f.material_index = i
    obj = bpy.data.objects.new(parent.name + " shell", data)
    scene.collection.objects.link(obj)
    obj.parent = parent
    if not lod:
        bevel = obj.modifiers.new("Edge catches", "BEVEL")
        bevel.width, bevel.segments, bevel.harden_normals = .014, 1, True
        obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")

for frame, x in ((1, -1), (49, 1), (97, -1)):
    torch.location.x = x
    torch.keyframe_insert(data_path="location", frame=frame)
torch.animation_data.action.name = "work"
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animation_mode="ACTIONS", export_force_sampling=False)
