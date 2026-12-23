"""H-28 Bison. Blender 4.5, metres, front along -Y, wheels on Z=0. No external assets."""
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
hazard = material("Hazard lamp", (.35, .072, .002), .12, .24, 3)
reverse = material("Reverse lamp", (.18, .22, .25), .08, .18, 4)
red = material("Stop lamp", (.83, .024, .009), .1, .3, 1.8)


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


root = pivot("H-28 Bison")
lift = pivot("Carriage", root)
cargo = pivot("Cargo", root)
tracks = []
rollers = []
belts = []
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


# The two straight runs and semicircular ends form one continuous track.
# One pitch moves each shoe to exactly the starting pose of the next.
SHOES = (36, 24, 0)[lod]
HALF = 1.68 + pi * .61


def shoe_pose(index):
    distance = index * 2 * HALF / SHOES
    second = distance >= HALF
    run = distance - HALF if second else distance
    turn = max(0, run - 1.68) / .61
    y = .84 - min(run, 1.68) - .61 * math.sin(turn)
    z = .61 * math.cos(turn)
    return Vector((0, -y, -z) if second else (0, y, z)), turn + (pi if second else 0)


def animate_belt(obj):
    obj["shoePitch"] = 2 * HALF / SHOES
    obj.shape_key_add(name="Basis")
    for label, step in (("HalfPitch", .5), ("FullPitch", 1)):
        key = obj.shape_key_add(name=label)
        for i in range(SHOES):
            center, a = shoe_pose(i)
            target, b = shoe_pose(i + step)
            rotate = Matrix.Rotation(b - a, 3, "X")
            for j in range(i * 8, i * 8 + 8):
                pt = key.data[j]
                pt.co = target + rotate @ (pt.co - center)


# Four individually suspended track bogies.
for side in (-1, 1):
    x = side * 1.37
    for mid in (-1.61, 1.61):
        track = pivot(("Left" if side < 0 else "Right") + (" front" if mid < 0 else " rear"), root, (x, mid, .66))
        tracks.append(track)
        k = (9, 6, 4)[lod]
        profile = []
        for end in (1, -1):
            for i in range(k + 1):
                a = (i / k - .5) * pi + (0 if end == 1 else pi)
                profile.append((end * .84 + .6 * math.cos(a), .6 * math.sin(a)))
        hull(rubber, 0, .76, profile, track)
        if SHOES:
            belt = pivot("Treads", track)
            belts.append(belt)
            for i in range(SHOES):
                center, angle = shoe_pose(i)
                block(iron, center, (.82, 1.68 * HALF / SHOES, .10), belt, angle)
        for dy in (-.84, .84, -.29, .29):
            large = abs(dy) > .5
            if lod == 2 and not large:
                continue
            r, z = (.425, .005) if large else (.24, -.24)
            hub = pivot("Roller", track, (0, dy, z))
            hub["rollerRadius"] = r
            rollers.append(hub)
            rod(olive, (0, 0, 0), (side*.408, 0, 0), r, hub)
            if lod == 0:
                rod(iron, (side*.408, 0, 0), (side*.44, 0, 0), .76*r, hub)
            rod(alloy, (side*.405, 0, 0), (side*.47, 0, 0), .39*r, hub, 8)
            # An ochre inspection mark makes rotation readable on both flanks.
            face = .44 if not lod else .408
            block(gold, (side*(face+.009), 0, .56*r), (.018, .21*r, .40*r), hub)
        block(olive, (side*.4, 0, .21), (.1, 1.52, .33), track)
        block(cyan, (side*.46, 0, .23), (.026, .3, .058), track)
        block(iron, (x, mid, 1.36), (.92, 2.86, .13))
        block(olive, (x, mid, 1.45), (.91, 2.81, .10))

# Armoured keel, boxed power train, rear bumper, side access panels.
hull(iron, 0, 2.16, [(-3.2, 1.15), (-2.59, .59), (2.6, .59), (3.19, 1.12), (3.19, 1.66), (-3.2, 1.66)])
hull(olive, 0, 3.39, [(-3.22, 1.64), (-3.04, 1.51), (3.18, 1.51), (3.18, 2.04),
                      (2.96, 2.24), (-2.88, 2.24), (-3.22, 2.03)])
block(iron, (0, 3.23, 1.32), (3.53, .23, .29))
for s in (-1, 1):
    for y in (-2.25, -.98, .58, 2.04):
        block(sage if y < 0 else olive, (1.712*s, y, 1.86), (.09, 1.17, .57))
        if lod == 0:
            for b in (-.48, .48):
                rod(alloy, (1.755*s, y+b, 2.05), (1.785*s, y+b, 2.05), .041, n=6)
    block(cyan, (s*1.771, -2.3, 1.88), (.038, .53, .074))
    # Separate lenses in a common steel housing above the rear bumper.
    block(iron, (s*1.27, 3.19, 1.84), (.78, .09, .27))
    block(red, (s*1.43, 3.25, 1.84), (.36, .065, .17))
    block(reverse, (s*1.06, 3.25, 1.84), (.23, .065, .17))
    block(iron, (s*1.32, -3.19, 1.85), (.64, .16, .31))
    block(white, (s*1.32, -3.28, 1.88), (.45, .05, .12))
    if lod < 2:
        for j in range(7):
            block(iron, (s*1.77, 1.64 + j*.126, 1.86), (.034, .075, .3), angle=-.25)
        for y in (-.36, -.02):
            rod(gold, (s*1.825, y, .85), (s*1.825, y, 2.27), .037)
        for j in range(5):
            rod(gold, (s*1.825, -.36, .9+j*.295), (s*1.825, -.02, .9+j*.295), .032)

# Faceted laminated cab offset to starboard. Screen pillars line up with windscreen rake.
cab = .53
hull(iron, cab, 1.94, [(-2.94, 2.18), (-.32, 2.18), (-.32, 3.55), (-2.1, 3.55), (-2.94, 2.57)])
hull(glass, cab, 1.98, [(-2.97, 2.54), (-.58, 2.54), (-.58, 3.46), (-2.19, 3.46)])
block(sage, (cab, -1.35, 3.57), (2.16, 1.97, .19))
block(olive, (cab, -1.75, 2.36), (2.04, 2.49, .34))
for s in (-1, 1):
    x = cab + s*.99
    rod(olive, (x, -3, 2.51), (x, -2.17, 3.52), .091)
    block(olive, (x, -.61, 3.01), (.14, .17, 1.02))
    block(iron, (x, -1.9, 3.01), (.085, .075, 1.01))
    block(iron, (cab+s*.72, -2.23, 3.73), (.56, .27, .18))
    block(white, (cab+s*.72, -2.38, 3.74), (.41, .034, .092))
    if lod < 2:
        rod(iron, (x, -2.26, 3.4), (x+s*.23, -2.51, 3.35), .038)
        block(iron, (x+s*.23, -2.53, 3.22), (.16, .115, .35))
rod(iron, (cab, -3, 2.51), (cab, -2.17, 3.51), .049)
block(olive, (-1.075, -1.56, 2.52), (1.11, 2.43, .61))
if lod < 2:
    for j in range(10):
        block(iron, (-1.08, -2.33+j*.135, 2.845), (.86, .081, .04))
    rod(iron, (-1.37, -.53, 2.64), (-1.37, -.53, 3.39), .127)
    rod(alloy, (-1.37, -.53, 3.39), (-1.37, -.53, 3.49), .145)
    rod(iron, (.15, -.8, 3.65), (.15, -.69, 4.02), .022)

# Low-profile light bar inside the cab footprint, below the antenna tip.
# Keep the amber circuit separate from both the cargo and the work lights.
block(iron, (cab, -1.31, 3.71), (1.98, .44, .10))
block(olive, (cab, -1.31, 3.84), (.32, .43, .16))
for s in (-1, 1):
    block(hazard, (cab+s*.545, -1.31, 3.84), (.75, .37, .16))
    block(iron, (cab+s*.95, -1.31, 3.84), (.06, .42, .16))
    if lod < 2:
        for dx in (.39, .69):
            block(iron, (cab+s*dx, -1.31, 3.85), (.038, .41, .18))


# Four removable inference cassettes. The steel cage remains on the truck when empty.
block(iron, (0, 1.43, 2.26), (3.24, 3.17, .09))
for j in range(4):
    y = .276 + j*.765
    block(iron, (0, y, 2.81), (2.83, .69, 1), cargo)
    block(amber, (0, y, 2.83), (2.88, .595, .79), cargo)
    block(gold, (0, y, 3.32), (2.79, .61, .078), cargo)
    if lod < 2:
        for s in (-1, 1):
            for z in (2.62, 2.83, 3.04):
                block(iron, (s*1.45, y, z), (.045, .63, .046), cargo)
            block(iron, (s*.91, y, 3.365), (.19, .67, .055), cargo)
for s in (-1, 1):
    block(iron, (s*1.56, 1.43, 3.42), (.13, 3.28, .13))
    for j in range(5):
        y = -.106+j*.765
        block(sage, (s*1.56, y, 2.86), (.145, .112, 1.19))
        if s == 1 and j != 2:
            block(iron, (0, y, 3.425), (3.12, .054, .09))
    if lod < 2:
        block(iron, (s*1.55, 1.43, 2.8), (.09, 3.23, .075))

# Twin forks, carriage guides and exposed lift cylinders.
for s in (-1, 1):
    x = s*.81
    block(iron, (x, -3.28, 1.53), (.23, .29, 1.91))
    rod(alloy, (x, -3.48, .56), (x, -3.48, 2.45), .08)
    block(gold, (x, -3.53, 1.2), (.34, .32, .97), lift)
    hull(gold, x, .29, [(-5.03, .66), (-3.42, .66), (-3.42, .87), (-4.77, .87), (-5.03, .75)], lift)
    block(iron, (x, -4.4, .89), (.22, .68, .04), lift)
    if lod < 2:
        rod(gold, (s*1.5, -2.76, 1.61), (s*1.05, -3.12, 2.02), .132)
        rod(alloy, (s*1.05, -3.12, 2.02), (x, -3.3, 2.22), .081)
        rod(iron, (x-.24, -3.53, 1.27), (x+.24, -3.53, 1.27), .14, lift)
block(gold, (0, -3.53, 1.11), (1.84, .18, .36), lift)
if lod < 2:
    for j in range(-3, 4):
        block(iron, (.175*j, -3.633, 1.11), (.086, .02, .32), lift, .42, "Y")

# Grille protects the central radiator. The dark panel also keeps the carriage readable at map scale.
block(rubber, (0, -3.236, 1.77), (1.36, .06, .55))
if lod < 2:
    for j in range(6):
        block(iron, (0, -3.28, 1.555 + j*.084), (1.32, .055, .043), angle=.24)
    for side in (-1, 1):
        block(iron, (side*.48, -3.325, 1.77), (.046, .042, .54))
        block(iron, (side*1.37, -3.31, 1.88), (.04, .044, .16))
        rod(olive, (side*1.58, -3.1, 1.55), (side*1.58, -3.31, 1.55), .086, n=8)
        for i in range(3):
            block(iron, (side*1.777, .29+i*.29, 1.87), (.03, .16, .085))
        # Two thin wiper arms run along the lower edge of the glazing.
        rod(iron, (cab + side*.12, -2.968, 2.574), (cab + side*.77, -2.906, 2.65), .02, n=6)
        for i in range(3):
            ry = -.91 + i*.126
            block(iron, (cab+side*1.06, ry, 3.08), (.06, .065, .52))
        for i in range(4):
            block(iron, (side*1.19, -3.24, 1.636+i*.029), (.29, .04, .013))
    # Guard rail around the engine service cover.
    rod(gold, (-1.56, -2.54, 3.06), (-1.56, -.76, 3.06), .034, n=8)
    for y in (-2.54, -.76):
        rod(gold, (-1.56, y, 2.78), (-1.56, y, 3.06), .034, n=8)
    for i in range(3):
        block(iron, (-1.08, -2.79, 2.41+i*.113), (.79, .065, .062))
if lod == 0:
    for s in (-1, 1):
        for j in range(4):
            y = .276 + j*.765
            for offset in (-.19, .19):
                block(iron, (s*1.46, y+offset, 2.83), (.024, .025, .81), cargo)
            for z in (2.49, 3.135):
                block(alloy, (s*1.46, y, z), (.024, .57, .022), cargo)
    # Slender hoses along the deck, ending at the rear power bus.
    for i in range(3):
        rod(rubber, (-1.32+i*.188, -.58, 2.96), (-1.32+i*.188, -.24, 2.55), .055, n=8)

paint = material("Panel paint", (1, 1, 1), .31)
nodes = paint.node_tree.nodes
vertex = nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
paint.node_tree.links.new(vertex.outputs["Color"], nodes.get("Principled BSDF").inputs["Base Color"])

for parent, (vertices, faces, slots, indices) in parts.items():
    data = bpy.data.meshes.new(parent.name)
    data.from_pydata(vertices, [], faces)
    if lod or parent in rollers:
        # Collapse opaque surfaces into a single vertex-coloured draw per assembly.
        data.materials.append(paint)
        colors = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
        for f, i in zip(data.polygons, indices):
            mat = slots[i]
            if mat in (cyan, white, amber, red, hazard, reverse):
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
    if parent in belts:
        animate_belt(obj)
    elif not lod and parent not in tracks and parent not in rollers and parent != cargo:
        bevel = obj.modifiers.new("Edge catches", "BEVEL")
        bevel.width, bevel.segments, bevel.harden_normals = .024, 1, True
        obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")

if not lod:
    for s in (-1, 1):
        font = bpy.data.curves.new("Fleet ID", "FONT")
        font.body, font.align_x, font.align_y, font.size = "H-28", "CENTER", "CENTER", .32
        font.materials.append(stencil)
        obj = bpy.data.objects.new("Fleet ID", font)
        scene.collection.objects.link(obj)
        obj.parent = root
        obj.location = (s*1.766, -.98, 1.84)
        obj.rotation_euler = (pi/2, 0, s*pi/2)
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.convert(target="MESH")
        obj.select_set(False)

for frame, z in ((1, 0), (18, -.34), (32, -.34), (62, .75), (78, .75), (96, 0)):
    lift.location.z = z
    lift.keyframe_insert(data_path="location", frame=frame)
lift.animation_data.action.name = "work"
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_extras=True, export_morph=True, export_morph_normal=True,
                          export_animation_mode="ACTIONS", export_force_sampling=False)
