"""GPU exchange. Blender 4.5, metres, front along -Y, slab on Z=0. No external assets."""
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
scene.frame_end = 96
pi = math.pi


def material(name, rgb, metal=0.5, rough=0.42, glow=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = rough
    if glow:
        shader.inputs["Emission Color"].default_value = (*rgb, 1)
        shader.inputs["Emission Strength"].default_value = glow
    return m


olive = material("Field olive", (.164, .181, .091), .38)
sage = material("Upper armour", (.26, .269, .149), .36)
iron = material("Parkerized steel", (.068, .078, .086), .72)
rubber = material("Rubber", (.019, .023, .027), .08, .74)
alloy = material("Machined alloy", (.44, .49, .5), .88, .23)
gold = material("Safety ochre", (.92, .396, .027), .4)
glass = material("Laminated glass", (.022, .087, .128), .53, .14)
amber = material("Cell status", (1, .286, .009), .18, .25, 2.5)
cyan = material("Coalition IFF", (.017, .84, 1), .15, .2, 3)
white = material("Work light", (1, .91, .78), .1, .2, 2)
stencil = material("Stencil", (.79, .79, .62), .15)
red = material("Stop lamp", (.83, .024, .009), .1, .3, 1.8)


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


root = pivot("GPU exchange")
lift = pivot("Transfer", root)
cargo = pivot("Cartridge", root)
fans = []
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


def hull(mat, x, width, profile, parent=root):
    # Counterclockwise outline in the YZ plane, extruded across the vehicle.
    n = len(profile)
    mesh(parent, mat, [(x + side * width / 2, y, z) for side in (-1, 1) for y, z in profile],
         [tuple(reversed(range(n))), tuple(range(n, n * 2))] +
         [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])


# Two ISO-sized equipment banks flank a transfer cradle. Keep the centre aisle open for 2.88 m packs.
concrete = material("Concrete", (.28, .289, .263), .03, .83)
ceramic = material("Insulator", (.59, .61, .54), .22, .36)
copper = material("Copper", (.59, .23, .09), .7, .28)
block(concrete, (0, 0, .14), (10.8, 7.85, .28))
block(iron, (0, 2.44, 1.98), (9.54, 2.04, 3.4))
block(sage, (0, 2.44, 3.8), (9.95, 2.25, .24))
for side in (-1, 1):
    x = side * 3.32
    block(iron, (x, -.88, 1.81), (2.6, 5.12, 3.06))
    block(olive, (x, -.85, 3.4), (2.74, 5.34, .18))
    block(sage, (x, -3.49, 2.98), (2.45, .16, .56))
    block(gold, (x, -3.58, 2.76), (2.44, .03, .06))
    for dx in (-1.22, 1.22):
        block(sage, (x+dx, -3.51, 1.52), (.145, .14, 2.5))
    for i in (-1, 0, 1):
        rx = x + i*.748
        block(rubber, (rx, -3.47, 1.51), (.708, .11, 2.28))
        for j in range(13 if lod == 0 else 6 if lod == 1 else 2):
            rz = .52 + j*(.166 if lod == 0 else .35 if lod == 1 else 1.1)
            block(iron, (rx, -3.545, rz), (.637, .07, (.13,.3,.99)[lod]))
            if lod < 2:
                block(alloy, (rx-.225, -3.586, rz), (.1, .018, .03))
    for k in range(4):
        ry = -2.8 + k*1.24
        block(olive, (side*4.644, ry, 1.83), (.06, 1.18, 2.8))
        block(rubber, (side*4.69, ry, 2.58), (.036, .95, .8))
        if lod < 2:
            for j in range(6):
                block(iron, (side*4.726, ry, 2.29+j*.117), (.068, .95, .072), angle=.38*side, axis="Y")
            block(alloy, (side*4.69, ry-.43, 1.65), (.045,.07,.36))
    # Fan shrouds and rotating impellers, separately addressable for measured activity.
    for i, y in enumerate((-2.14, .28)):
        rod(alloy, (x,y,3.49), (x,y,3.64), 1.12, n=(32,18,10)[lod])
        rod(rubber, (x,y,3.64), (x,y,3.66), 1.015, n=(32,18,10)[lod])
        fan = pivot(f"Fan {len(fans)+1}", root, (x,y,3.685))
        fans.append(fan)
        for k in range(8 if lod < 2 else 4):
            a = k*pi/(4 if lod < 2 else 2)
            block(sage, (.56*math.cos(a), .56*math.sin(a), 0), (.78,.18,.04), fan, a+.24, "Z")
        rod(iron, (0,0,0), (0,0,.08), .215, fan)
        if lod == 0:
            for k in range(-5,6):
                dx = k*.18
                chord = math.sqrt(1.03**2-dx**2)
                rod(iron,(x+dx,y-chord,3.81),(x+dx,y+chord,3.81),.017,n=5)
    # Coolant supply and return. Pairs rise from the slab and run over to the dry cooler.
    for j, mat in enumerate((alloy,copper)):
        xo, yo = side*(4.92+.23*j), 2.06+.92*j
        rod(mat,(xo,yo,.28),(xo,yo,4.22),.144)
        rod(mat,(xo,yo,4.22),(side*.95,yo,4.22),.144)
        for z in (.55, 2.63, 4.1):
            rod(iron,(xo,yo,z),(xo,yo,z+.11),.198)
        if lod < 2:
            for p in (1.55,3.3,4.59):
                rod(iron,(side*p,yo,4.22),(side*(p+.095),yo,4.22),.196)
    for px in (1.78,4.36):
        rod(gold, (side*px,-3.73,.28), (side*px,-3.73,1.14), .093)
        rod(iron, (side*px,-3.73,.78), (side*px,-3.73,.95), .1)
    block(iron,(side*1.79,-.88,.41),(.28,4.8,.24))
    block(gold,(side*1.79,-2.65,1.86),(.23,.39,3.16))
    block(iron,(side*1.79,-2.872,1.86),(.085,.06,2.84))
    block(gold,(side*1.79,1.22,1.86),(.23,.39,3.16))
    for j in range(2 if lod == 2 else 5):
        block(iron,(side*1.74,-.74,.53+j*.035),(.045,3.97,.035))
    # Receiver rails, spaced around the vehicle's two fork tines.
    for px in (.28,1.27):
        block(alloy,(side*px,-1.3,.63),(.18,4.66,.14),lift)
        block(gold,(side*px,-3.65,.63),(.18,.066,.14),lift)
block(iron,(0,2.49,4.01),(2.06,1.96,.29))
block(olive,(0,2.49,4.48),(1.94,1.8,.74))
for i in range(-3,4):
    block(rubber,(0,2.49+.23*i,4.86),(1.67,.12,.035))
# Overhead loader. Clear opening for the Bison and a 2.88 m-wide cassette pack.
for side in (-1, 1):
    x = side * 2.25
    block(iron, (x,-10.25,3.09), (.22,.22,6.18))
    block(gold, (x,-10.25,.52), (.39,.39,1.04))
    block(iron, (x,-1.04,4.82), (.22,.22,2.76))
    block(gold, (x,-5.65,6.14), (.21,9.81,.3))
    if lod < 2:
        block(iron,(x,-5.65,6.31),(.25,9.84,.06))
        rod(iron, (x,-10.25,4.6), (x,-8.91,6.01), .09)
block(olive,(0,-10.29,6.12),(4.8,.44,.42))
block(iron,(0,-10.53,6.12),(3.18,.09,.248))
meter = pivot("Capacity",root,(-1.5,-10.59,6.12))
block(amber,(1.5,0,0),(3,.025,.097),meter)
bridge = pivot("Bridge",root,(0,-1.8,5.85))
block(gold,(0,0,0),(4.59,.37,.27),bridge)
for side in (-1,1):
    block(iron,(side*1.19,0,-.21),(.44,.52,.27),bridge)
    cable = pivot("CableL" if side < 0 else "CableR", bridge, (side*1.19,0,-.345))
    rod(alloy,(0,0,0),(0,0,-1),.037,cable)
    cable.scale.z = 3.68

# Matches the truck's four individual slots. Local origin is the loading deck.
for j in range(4):
    y = (j-1.5)*.765
    block(iron, (0,y,.5), (2.83,.69,1),cargo)
    block(amber, (0,y,.52), (2.88,.595,.79),cargo)
    block(gold, (0,y,1.01), (2.79,.61,.078),cargo)
    if lod < 2:
        for side in (-1,1):
            for z in (.31,.52,.73):
                block(iron,(side*1.45,y,z),(.045,.63,.046),cargo)
            block(iron,(side*.91,y,1.055),(.19,.67,.055),cargo)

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
            if mat in (cyan, white, amber, red):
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
    if not lod and parent not in fans and parent != cargo:
        bevel = obj.modifiers.new("Edge catches", "BEVEL")
        bevel.width, bevel.segments, bevel.harden_normals = .024, 1, True
        obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")

# The rails rise before the truck enters. Lift the pack clear of the cab before traversing.
# Each moving assembly gets linear channels on the same timeline.
for frame, rail, travel, bottom in [(1,0,1.8,.7), (23,.63,1.8,1.33), (96,.63,1.8,1.33),
                                    (138,0,1.8,4.15), (208,0,9.0435,4.15), (240,0,9.0435,2.31)]:
    lift.location.z = rail
    bridge.location.y = -travel
    cargo.location = (0,-travel,bottom)
    for part in (lift,bridge,cargo):
        part.keyframe_insert(data_path="location", frame=frame)
    for cable in bridge.children:
        if cable.name.startswith("Cable"):
            cable.scale.z = 5.505 - bottom - 1.05
            cable.keyframe_insert(data_path="scale",frame=frame)
for obj in (lift,bridge,cargo,*bridge.children):
    if obj.animation_data:
        obj.animation_data.action.name = "work_" + obj.name
        for curve in obj.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
scene.frame_end = 240
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animation_mode="SCENE", export_force_sampling=False)
