"""Hydro server hall. Blender 4.5, metres, front along -Y, slab on Z=0. No external assets."""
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
scene.name = "work"
scene.unit_settings.system = "METRIC"
scene.render.fps = 24
scene.frame_end = 25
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
copper = material("Busbar copper", (.65, .24, .11), .74, .31)


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


blue = material("River feed", (.012, .117, .33), .48)
stripe = material("Coalition stripes", (.02, .69, .82), .24)
light = material("Hall light", (.92, .44, .09), .05)
shader = light.node_tree.nodes.get("Principled BSDF")
shader.inputs["Emission Color"].default_value = (1, .36, .042, 1)
shader.inputs["Emission Strength"].default_value = 3.5
root = pivot("Hydro hall")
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


# Keep small hardware sharp, rounding only major metal panels at inspection scale.
rounded = set()


def block(mat, pos, size, parent=root, angle=0, axis="X"):
    if not lod and parent == root and max(size) > 1.2 and min(size) > .07 and mat != light:
        first = len(parts[parent][0])
        rounded.update(range(first, first+8))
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


def pipe(mat, points, radius):
    # A continuous tube, with rings perpendicular to the bisector at elbows.
    n = (10, 6, 5)[lod]
    path = list(map(Vector, points))
    verts, faces = [], []
    for i, p in enumerate(path):
        tangent = (path[min(i + 1, len(path)-1)] - path[max(0, i-1)]).normalized()
        # Bends lie in the YZ plane. X is common to all rings.
        normal = Vector((1, 0, 0))
        up = tangent.cross(normal)
        for k in range(n):
            a = 2*pi*k/n
            verts.append(p + radius*(normal*math.cos(a) + up*math.sin(a)))
            if i:
                j, m = (i-1)*n+k, (i-1)*n+(k+1)%n
                faces.append((j, m, m+n, j+n))
    mesh(root, mat, verts, faces)


def marking(mat, x, y, z, w, h, skew=0):
    # Thin painted markings on front-facing panels.
    mesh(root, mat, [(x, y, z), (x+w, y, z), (x+w+skew, y, z+h), (x+skew, y, z+h)], [(0, 1, 2, 3)])


# Raised concrete raft, structural walls and two open chamfered portals.
block(concrete, (0, 0, .118), (14, 10, .236))
block(iron, (0, 4.65, 2.33), (13.48, .39, 4.32))
block(iron, (0, 0, 4.76), (13.55, 9.6, .45))
block(olive, (0, 0, 5.075), (13.74, 9.62, .222))
block(olive, (0, -4.45, 4.51), (13.62, .826, .57))
block(olive, (-5.56, 0, 2.28), (2.49, 9.64, 4.14))
block(olive, (6.5, 0, 2.28), (.555, 9.64, 4.14))
block(olive, (2.06, -.04, 2.28), (.816, 9.54, 4.14))
for x, direction in [(-4.31, -1), (1.66, 1), (2.46, -1), (6.22, 1)]:
    block(olive, (x-.04*direction, -4.42, 4.12), (.65, .79, .65), root, pi*.25, "Y")
    if lod < 2:
        block(iron, (x, -4.355, 2.023), (.162, .72, 3.56))
        block(light, (x, -4.733, 2.24), (.069, .049, .89))
        block(iron, (x-.033*direction, -4.31, 4.03), (.792, .71, .18), root, direction*pi*.25, "Y")
        rod(gold, (x-.16*direction, -4.824, .21), (x-.16*direction, -4.824, 1.02), .068)
for x in (-2.88, .29, 4.36):
    block(light, (x, -4.882, 4.435), (1.25, .04, .081))
block(iron, (-5.94, -4.833, 1.181), (1.235, .115, 1.88))
block(sage, (-5.94, -4.91, 1.162), (1.105, .061, 1.79))
block(light, (-5.94, -4.91, 2.245), (.7, .065, .08))
block(olive, (2.06, -4.82, 1.864), (.814, .101, .709))
for i in range(2):
    marking(stripe, -5.96+i*.433, -4.828, 2.45, .296, 1.66, .671)
    marking(stripe, 1.68+i*.269, -4.876, 1.52, .174, .682, .311)
if lod < 2:
    block(iron, (-6.304, -4.956, 1.21), (.097, .061, .31))
    for x in (-6.69, -4.454, 1.808, 2.308, 6.594):
        block(sage, (x, -4.841, 2.28), (.137, .031, 4.01))
    for x in (-5.546, -2.58, .456, 4.317):
        block(iron, (x, -4.875, 4.879), (1.89, .06, .28))
        for k in range(3 if not lod else 1):
            block(sage, (x, -4.916, 4.781+.09*k), (1.842, .054, .046), angle=.24)
    if not lod:
        # Break the cladding into removable panels with recessed fasteners.
        for x in (-6.51, -5.13, -4.464, -3.867, -1.059, 1.676, 2.425, 3.108, 5.648, 6.617):
            block(iron, (x, -4.867, 4.51), (.021, .02, .538))
            for z in (4.304, 4.696):
                rod(iron, (x+.071, -4.875, z), (x+.071, -4.853, z), .031, n=6)
        for dx, z in ((0, 1.266), (.17, 1.118)):
            rod(iron, (-5.237+dx, -4.901, z), (-4.61, -4.901, z), .066)
            rod(iron, (-5.213+dx, -4.901, .236), (-5.213+dx, -4.901, z), .066)
        for i in range(3):
            block(iron, (-4.837, -4.922, .45+i*.235), (.493, .064, .158))
        for u in (1.908, 2.207):
            block(iron, (u, -4.862, .974), (.196, .149, .338))
            marking(gold, u-.057, -4.939, 1.011, .115, .088)
    for side in (-1, 1):
        for j in range(6):
            y = -3.92+1.571*j
            block(sage, (side*6.814, y, 2.554), (.078, 1.54, 4.35))
            block(iron, (side*6.86, y, 3.63), (.058, 1.278, 1.28))
            if not lod:
                for k in range(8):
                    block(olive, (side*6.903, y, 3.113+k*.147), (.111, 1.24, .091), root, .52*side, "Y")
                block(olive, (side*6.87, y, 1.568), (.06, 1.35, 2.2))
                block(alloy, (side*6.929, y-.525, 1.87), (.046, .074, .418))
        if not lod:
            for i in range(7):
                block(olive, (side*(.46+i*.951), 4.866, 2.328), (.904, .094, 3.98))
            for i in range(2):
                x = side*(.54+i*.37)
                rod(alloy, (x, 4.922, .24), (x, 4.922, 4.68), .061)

# Racks are staggered into three hot aisles. Split the near cabinets into
# individual sleds only on the inspection model.
for x in (-3.411, -1.332, .706):
    block(iron, (x, .36, 1.73), (1.015, 7.36, 2.95))
    block(rubber, (x, -3.37, 1.73), (.875, .113, 2.754))
    if lod:
        for side in (-1, 1):
            marking(light, x+side*.303-.042, -3.43, .511, .084, 2.448)
            if lod == 1:
                for j in range(6):
                    block(light, (x+side*.515, -3.048+j*1.229, 1.75), (.048, .121, 2.41))
    else:
        for j in range(15):
            z = .46+.177*j
            block(iron, (x, -3.452, z), (.826, .081, .144))
            for side in (-1, 1):
                marking(light, x+side*.319-.036, -3.494, z-.028, .072, .061)
        for side in (-1, 1):
            for j in range(6):
                y = -2.752+j*1.215
                block(rubber, (x+side*.528, y, 1.74), (.106, 1.147, 2.764))
                block(light, (x+side*.584, y-.402, 1.75), (.037, .089, 2.44))
                for k in range(9):
                    block(iron, (x+side*.594, y, .553+.29*k), (.056, 1.045, .063))
    if lod < 2:
        block(iron, (x, .392, 3.919), (1.009, 7.61, .145))
        block(light, (x, -.016, 3.822), (.101, 7.31, .064))
        if not lod:
            for j in (-1, 0, 1):
                u = x+j*.237
                pipe(copper, [(u, 4.5, 4.146), (u, -2.397, 4.146), (u, -2.666, 4.089),
                              (u, -2.798, 3.89), (u, -2.798, 3.166)], .091)
            for y in (-2.138, -.17, 1.826, 3.553):
                block(iron, (x, y, 4.255), (.936, .109, .61))
        for side in (-1, 1):
            block(gold, (x+side*.616, .16, .245), (.05, 8.064, .014))

# Hoist and suspended cooling cassette. The aisle stays open beneath the trolley.
block(gold, (4.345, -3.299, 3.445), (3.839, .319, .391))
block(iron, (4.52, -3.3, 3.478), (.688, .642, .662))
block(gold, (4.52, -3.641, 3.497), (.568, .126, .51))
block(iron, (4.52, -3.3, 2.886), (.069, .073, .815))
block(ceramic, (4.52, -3.3, 1.474), (1.525, 1.268, 1.416))
block(iron, (4.52, -3.936, 1.47), (1.166, .076, .99))
for side in (-1, 1):
    block(gold, (4.52+side*.319, -3.3, 2.37), (.77, .065, .075), root, side*.54, "Y")
    if lod < 2:
        block(iron, (4.35+side*1.625, 0, 3.737), (.217, 8.965, .638))
        block(gold, (4.35+side*1.423, 0, .247), (.123, 9.62, .018))
        block(alloy, (4.52+side*.591, -3.3, .735), (.147, 1.358, .104))
        if not lod:
            block(iron, (4.52+side*.769, -3.3, 1.467), (.054, 1.021, 1.18))
            for k in range(11):
                block(alloy, (4.52+side*.807, -3.3, .97+k*.095), (.035, .979, .04))
            for k in range(10):
                block(iron, (4.35+side*1.423, -4.184+.93*k, .26), (.136, .426, .023))
if lod < 2:
    for k in range(8):
        block(alloy, (4.52, -3.986, 1.064+k*.117), (1.095, .04, .049))
    rod(iron, (4.52, -3.738, 3.5), (4.52, -3.689, 3.5), .124)

# Two independent heat exchanger banks. The return manifold runs forward
# over the lower roof so the pipes read at high camera angles.
for cx in (-3.352, 3.352):
    block(iron, (cx, 1.149, 5.62), (5.905, 5.96, .89))
    block(sage, (cx, 1.149, 6.103), (6.161, 6.239, .221))
    for side in (-1, 1):
        x = cx+side*1.95
        if lod == 2:
            block(alloy, (x, -2.932, 5.58), (.414, 2.496, .414))
            block(blue, (x, -4.085, 5.386), (.436, .552, .424))
        else:
            for dx, mat, radius in ((0, alloy, .255), (.617, blue, .162)):
                u = x-side*dx
                pipe(mat, [(u, -1.68, 5.709), (u, -3.608, 5.709), (u, -3.822, 5.661),
                           (u, -3.932, 5.518), (u, -3.97, 5.331), (u, -3.97, 5.121)], radius)
                if not lod:
                    for y in (-2.017, -2.622, -3.378):
                        rod(iron, (u, y, 5.709), (u, y+.118, 5.709), radius+.046)
                    rod(alloy, (u, -3.97, 5.176), (u, -3.97, 5.304), radius+.052)
            if not lod:
                # Catwalk brackets and yellow-painted safety handrails.
                block(iron, (cx+side*3.02, 1.119, 5.55), (.205, 5.764, 1.051))
                for y in (-1.826, .126, 2.079, 4.039):
                    rod(gold, (cx+side*3, y, 6.19), (cx+side*3, y, 6.779), .029, n=5)
                for z in (6.48, 6.786):
                    rod(gold, (cx+side*3, -1.857, z), (cx+side*3, 4.083, z), .029, n=5)
            if not lod:
                for k in range(4):
                    block(olive, (cx+side*(.32+k*.684), -1.875, 5.61), (.566, .169, .657))
                rod(iron, (cx+side*2.929, -1.913, 5.165), (cx+side*2.929, .097, 6.081), .061)
        # Low meshes represent each longitudinal pair with a single larger impeller.
        for y in ((1.123,) if lod == 2 else (-.346, 2.654)):
            x = cx+side*1.476
            n = (28, 12, 8)[lod]
            if lod < 2:
                rod(iron, (x, y, 6.197), (x, y, 6.477), 1.366, n=n)
            rod(rubber, (x, y, 6.211), (x, y, 6.485), 1.257, n=n)
            rotor = pivot(f"Impeller{len(fans)}", root, (x, y, 6.559))
            fans.append(rotor)
            blades = (7, 5, 4)[lod]
            for j in range(blades):
                a = j*2*pi/blades
                block(sage, (.636*math.cos(a), .636*math.sin(a), 0), (1.039, .276, .068),
                      rotor, a+.247, "Z")
            if lod < 2:
                rod(sage, (0, 0, -.058), (0, 0, .085), .264, rotor)
                if not lod:
                    for i in range(-4, 5):
                        h = math.sqrt(1.259**2 - (.259*i)**2)
                        rod(iron, (x-h, y+.259*i, 6.712), (x+h, y+.259*i, 6.712), .018, n=5)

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
            if mat == light:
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
    if not lod and parent == root:
        panel_group = obj.vertex_groups.new(name="Outer panels")
        panel_group.add(sorted(rounded), 1, "REPLACE")
        bevel = obj.modifiers.new("Folded edges", "BEVEL")
        bevel.width, bevel.segments, bevel.harden_normals = .027, 1, True
        bevel.limit_method, bevel.vertex_group = "VGROUP", panel_group.name
        obj.modifiers.new("Flat panels", "WEIGHTED_NORMAL")

# Eighth turns with linear quaternion interpolation avoid a reversal at 180°.
for i, fan in enumerate(fans):
    fan.rotation_mode = "QUATERNION"
    for frame in range(1, 26, 3):
        angle = pi*(frame-1)/24 + i*.271
        fan.rotation_quaternion = (math.cos(angle), 0, 0, math.sin(angle))
        fan.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    fan.animation_data.action.name = "work"
    for curve in fan.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animation_mode="SCENE", export_anim_scene_split_object=False,
                          export_nla_strips_merged_animation_name="work", export_anim_slide_to_zero=True,
                          export_force_sampling=False)
