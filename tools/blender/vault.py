"""Field vault. Blender 4.5, metres, front along -Y, slab on Z=0. No external assets."""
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
scene.frame_end = 145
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
signal = material("Vault signal", (.025, .045, .05), .18, .22)


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


root = pivot("Vault")
door = pivot("Drum", root, (0, -1.82, 2.39))
tray = pivot("Carriage", root, (0, .21, 1.006))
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



# Concrete bunker with an offset drum that slides across the recessed left jamb.
block(concrete, (0, 0, .096), (9.9, 7.34, .288))
block(iron, (0, 2.368, 2.073), (9.3, 1.428, 3.796))
block(rubber, (0, 1.574, 2.046), (3.08, .198, 3.53))
block(olive, (0, .826, 4.067), (9.57, 4.878, .49))
block(sage, (0, .865, 4.357), (9.648, 4.942, .151))
block(iron, (0, -1.572, 3.982), (9.56, .34, .365))
block(concrete, (0, .201, .471), (3.32, 3.662, .608))
for sign in (-1, 1):
    x = sign*3.086
    block(concrete, (x, .115, 2.033), (3.146, 3.02, 3.616))
    block(olive, (x, -1.446, 2.069), (2.961, .09, 3.314))
    block(iron, (1.607*sign, -.084, 2.13), (.202, 3.07, 3.47))
    block(iron, (sign*.687, -.943, .854), (.208, 4.959, .137))
    block(alloy, (sign*.687, -.948, .946), (.113, 4.954, .047))
    block(concrete, (sign*4.471, 1.09, 2.398), (.69, 3.65, 4.38))
    block(iron, (sign*4.459, 1.09, 4.654), (.746, 3.675, .167))
    block(signal, (sign*2.865, -1.762, 3.969), (1.44, .074, .125))
    for j in range(3):
        block(gold, (sign*(1.214+.418*j), -3.073, .251), (.219, .876, .041), root, .388, "Z")
    if lod < 2:
        for j in range(5):
            block(iron, (x, -1.518, .639+j*.706), (2.749, .041, .038))
        for y in (0, .76, 1.52, 2.28):
            block(iron, (sign*4.819, y, 2.734), (.083, .116, 3.113))
        for y in (-3.24, -2.77, -2.3, -1.83, -1.36, -.89):
            block(iron, (sign*.687, y, .524), (.169, .121, .619))
        for j in range(6):
            block(iron, (x-1+j*.412, 1.306, 4.52), (.243, 2.495, .204))
        for j in range(3):
            block(ceramic, (sign*(3.07+.228*j), -1.567, 2.941), (.129, .039, .586), root, .37, "Y")

# Round steel door and radial locking ribs. The drum travels clear of the rails.
block(iron, (0, .139, 0), (3.1, .071, 2.797), door)
rod(iron, (0, -.193, 0), (0, .12, 0), 1.391, door, (52, 28, 14)[lod])
rod(alloy, (0, -.264, 0), (0, -.196, 0), 1.31, door, (48, 24, 14)[lod])
rod(olive, (0, -.337, 0), (0, -.266, 0), 1.108, door, (42, 24, 14)[lod])
rod(iron, (0, -.574, 0), (0, -.329, 0), .447, door)
rod(gold, (0, -.614, 0), (0, -.568, 0), .287, door)
for i in range(6):
    a = i*pi/3
    block(iron, (.777*math.cos(a), -.385, .777*math.sin(a)), (.972, .135, .139), door, -a, "Y")
    if lod < 2:
        rod(alloy, (.9*math.cos(a), -.514, .9*math.sin(a)),
            (.9*math.cos(a), -.433, .9*math.sin(a)), .113, door, 6)
if not lod:
    for i in range(24):
        a = i*pi/12
        x, z = 1.212*math.cos(a), 1.212*math.sin(a)
        rod(iron, (x, -.317, z), (x, -.263, z), .043, door, 6)

# Shielded transfer cassette and status strip. The tray parks behind the drum.
block(iron, (0, 0, .068), (1.829, 1.48, .19), tray)
block(sage, (0, 0, .702), (1.379, 1.08, 1.068), tray)
block(gold, (0, 0, 1.257), (1.419, 1.124, .138), tray)
block(rubber, (0, -.56, .843), (.913, .08, .359), tray)
block(signal, (0, -.616, .843), (.691, .046, .127), tray)
if lod < 2:
    for x in (-.569, .569):
        block(iron, (x, 0, .74), (.096, 1.153, 1.203), tray)
        block(alloy, (x, -.61, 1.008), (.171, .07, .292), tray)
    for j in range(4):
        block(iron, (0, -.558, .316+j*.085), (.933, .058, .035), tray)
    block(iron, (0, .84, 4.542), (2.669, 2.846, .333))
    for j in range(11):
        block(sage, (-1.131+j*.225, .965, 4.75), (.136, 2.13, .14))

# The map's supply-line overlay terminates at this antenna.
rod(iron, (0, 0, 4.423), (0, 0, 5.391), .294)
rod(alloy, (0, 0, 5.263), (0, 0, 6.321), .129)
rod(signal, (0, 0, 6.226), (0, 0, 6.557), .157)
if lod < 2:
    for z in (5.439, 5.787, 6.061):
        block(iron, (0, 0, z), (1.49, .181, .109))
        for x in (-.687, .687):
            block(alloy, (x, 0, z), (.093, .611, .104))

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


# Six seconds, including a lead for the camera. Only the transfer event plays this clip.
for obj, key, poses in (
    (door, "x", [(1, 0), (19, 0), (44, -3.047), (110, -3.047), (138, 0), (145, 0)]),
    (tray, "y", [(1, .21), (45, .21), (71, -2.602), (84, -2.602), (109, .21), (145, .21)]),
):
    for frame, value in poses:
        setattr(obj.location, key, value)
        obj.keyframe_insert(data_path="location", frame=frame)
    obj.animation_data.action.name = "transfer_" + obj.name
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animation_mode="ACTIONS", export_force_sampling=False)
