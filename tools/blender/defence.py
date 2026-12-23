"""Gate interlock and wall-mounted repair carriage. Blender 4.5, map units.

The portal is installed at half scale. These accessories use the same centre
and face -Y, with the rail repositioned to the adjacent panel on each wall.
The War Room drives the pivots and lamps from sanitised feed events.
"""
import argparse
import math
from math import sin, cos
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
parser.add_argument("--still", type=Path, help="Optional local studio render after export")
opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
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


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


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


def block(mat, pos, size, parent, angle=0, axis="X"):
    if not lod and min(size) > .025:
        start = len(parts[parent][0])
        rounded[parent].extend(range(start, start + 8))
    rot = Matrix.Rotation(angle, 3, axis)
    verts = [Vector(pos) + rot @ Vector((x * size[0] / 2, y * size[1] / 2, z * size[2] / 2))
             for z in (-1, 1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mesh(parent, mat, verts, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])


def rod(mat, a, b, r, parent, n=None):
    n = n or (12, 8, 6)[lod]
    direction = Vector(b) - Vector(a)
    rot = Vector((0, 0, 1)).rotation_difference(direction.normalized())
    verts = [Vector(p) + rot @ Vector((r * math.cos(i * 2 * pi / n), r * math.sin(i * 2 * pi / n), 0))
             for p in (a, b) for i in range(n)]
    mesh(parent, mat, verts, [tuple(reversed(range(n))), tuple(range(n, n * 2))] +
         [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])


rounded = defaultdict(list)
olive = material("Field olive", (.168, .189, .098), .38)
sage = material("Sage", (.265, .28, .17), .36)
iron = material("Forged steel", (.052, .061, .067), .61)
black = material("Rubber", (.012, .016, .019), .12, .63)
steel = material("Galvanised", (.36, .413, .43), .7, .34)
gold = material("Safety ochre", (.978, .419, .024), .32)
glass = material("Glazing", (.021, .071, .102), .42, .13)
team = material("Coalition", (.025, .61, .7), .18)
concrete = material("Precast", (.251, .262, .261), .055, .84)
white = material("Markings", (.83, .815, .686), .17)
copper = material("Copper return", (.65, .225, .079), .73, .36)
warning = material("Interlock lamp", (1, .048, .028), .13, .26, 3)
breach = material("Fault lens", (1, .056, .018), .21, .22, 2)
arc = material("Weld", (.32, .87, 1), .08, .19, 7)
heat = material("Hot seam", (.91, .21, .025), .23, .26, 2)
burn = material("Scored metal", (.085, .036, .016), .41, .73)

# The pedestal spans two roof ribs. A paired interdiction turret has a
# separately pivoted cradle, visor and recessed retracting emitters.
gate = pivot("Interlock", pos=(0, .218, 2.659))
yaw = pivot("Traverse", gate, (0, 0, .202))
pitch = pivot("Cradle", yaw, (0, -.014, .205))
slide = pivot("Slide", pitch)
block(iron, (0, 0, .041), (.893, .591, .082), gate)
rod(steel, (0, 0, .075), (0, 0, .151), .334, gate)
rod(iron, (0, 0, .134), (0, 0, .21), .349, gate)
rod(olive, (0, 0, -.013), (0, 0, .087), .371, yaw)
block(olive, (0, 0, 0), (.463, .454, .273), pitch)
block(black, (0, -.235, .038), (.372, .043, .139), pitch)
block(warning, (0, -.264, .044), (.289, .019, .071), pitch)
block(sage, (0, -.131, .139), (.497, .347, .046), pitch)
for s in (-1, 1):
    x = s*.29
    block(olive, (x, 0, .162), (.119, .306, .319), yaw)
    rod(iron, (.223*s, 0, .206), (.378*s, 0, .206), .121, yaw)
    rod(gold, (.376*s, 0, .206), (.392*s, 0, .206), .081, yaw)
    rod(iron, (.154*s, -.173, -.07), (.154*s, -.601, -.07), .065, slide)
    rod(steel, (.154*s, -.533, -.07), (.154*s, -.633, -.07), .078, slide)
    rod(warning, (.154*s, -.641, -.07), (.154*s, -.633, -.07), .047, slide)
    if lod < 2:
        rod(iron, (.377*s, 0, .206), (.404*s, 0, .206), .039, yaw)
        block(white, (x, -.161, .236), (.079, .025, .118), yaw)
        block(team, (x, -.161, .115), (.079, .025, .036), yaw)
        for i in range(3):
            rod(black, (.154*s, -.305-i*.066, -.07), (.154*s, -.328-i*.066, -.07), .072, slide)
        if not lod:
            for i in range(4):
                block(iron, (x, .159, .089+i*.052), (.082, .033, .022), yaw, -.264)
            for y in (-.222, .222):
                rod(steel, (s*.37, y, .069), (s*.37, y, .107), .029, gate, 6)
if lod < 2:
    block(iron, (0, .223, .039), (.407, .107, .144), pitch)
    for j in range(5):
        block(black, (-.149+j*.075, .284, .043), (.032, .024, .114), pitch)
    block(iron, (0, .084, .16), (.173, .184, .067), pitch)
    rod(glass, (0, .014, .169), (0, -.026, .169), .051, pitch)

# A repair rail straddles the wall coping. The service panel follows the
# exposed outer face rather than standing on the steep slope outside the base.
wall = pivot("WallRail", pos=(-4.16, 0, 0))
scar = pivot("Damage", wall)
car = pivot("Carriage", wall, (-.457, -.359, 1.162))
ram = pivot("Ram", car)
torch = pivot("Torch", car, (0, 0, -.174))
spark = pivot("Arc", torch)
block(iron, (0, 0, 1.137), (1.34, .275, .088), wall)
block(steel, (0, -.184, 1.143), (1.33, .221, .061), wall)
block(iron, (0, -.229, .701), (.846, .097, .634), wall)
block(concrete, (0, -.279, .701), (.769, .032, .538), wall)
for s in (-1, 1):
    block(gold, (s*.611, -.068, 1.19), (.081, .346, .082), wall)
    block(breach, (s*.52, -.136, 1.237), (.103, .122, .11), scar)
    if lod < 2:
        for z in (.463, .923):
            rod(iron, (s*.349, -.288, z), (s*.349, -.311, z), .019, wall, 6)
        block(gold, (.407*s, -.282, .72), (.032, .019, .267), wall)
        block(iron, (.537*s, 0, 1.226), (.183, .211, .105), wall)
        if not lod:
            for i in range(4):
                block(black, (.407*s, -.295, .631+i*.055), (.032, .012, .022), wall)
# Irregular metal fracture with radiating cracks and a hot seam.
outline = [(-.321, .768), (-.139, .785), (-.193, .939), (-.025, .849),
           (.092, .943), (.081, .829), (.281, .799), (.17, .711), (.317, .579),
           (.078, .626), (.023, .469), (-.059, .608), (-.232, .503), (-.166, .674)]
for k, (x, z) in enumerate(outline):
    u, v = outline[(k+1) % len(outline)]
    mesh(scar, burn if k % 3 else black, [(0, -.305, .707), (u, -.301, v), (x, -.301, z)], [(0, 1, 2)])
for j, (a, b) in enumerate([(-.224, -.098), (-.098, .061), (.061, .223)]):
    h = (-1)**j * .061
    mesh(scar, heat, [(a, -.31, .7+h), (b, -.31, .7-h), (b, -.31, .73-h), (a, -.31, .73+h)], [(0, 1, 2, 3)])

block(olive, (0, .164, .098), (.237, .399, .137), car)
block(gold, (0, 0, .011), (.206, .127, .242), car)
block(team, (0, -.069, .019), (.144, .016, .033), car)
rod(steel, (0, 0, 0), (0, 0, -1), .041, ram)
block(iron, (0, 0, 0), (.131, .097, .118), torch)
block(copper, (0, -.053, 0), (.075, .044, .069), torch)
rod(copper, (0, .029, 0), (0, .056, 0), .021, torch)
rod(arc, (0, -.067, 0), (0, -.084, 0), .037, spark)
if lod < 2:
    for s in (-1, 1):
        rod(iron, (.144*s, .044, .088), (.144*s, .249, .088), .044, car)
        rod(steel, (.063*s, -.044, .017), (.063*s, -.059, .017), .013, torch)
for j in range(5 if lod < 2 else 2):
    a = j*2.399
    rod(arc, (.048*cos(a), -.077, .048*sin(a)),
        (.108*cos(a), -.098, .108*sin(a)), .009, spark, 4)

# Batch the non-emissive surfaces in each moving part on TV. Keep the four
# instruments independent so another gate never changes this one.
paint = material("Equipment", (1, 1, 1), .263)
nodes = paint.node_tree.nodes
vertex = nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
paint.node_tree.links.new(vertex.outputs[0], nodes.get("Principled BSDF").inputs["Base Color"])
for parent, (verts, faces, slots, indices) in parts.items():
    data = bpy.data.meshes.new(parent.name)
    data.from_pydata(verts, [], faces)
    colors = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER") if lod else None
    for face, i in zip(data.polygons, indices):
        mat = slots[i]
        if lod and mat not in (warning, breach, heat, arc):
            color = mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value
            for loop in face.loop_indices:
                colors.data[loop].color = color
            mat = paint
        if mat.name not in data.materials:
            data.materials.append(mat)
        face.material_index = data.materials.find(mat.name)
    obj = bpy.data.objects.new(parent.name + " shell", data)
    scene.collection.objects.link(obj)
    obj.parent = parent
    if rounded[parent]:
        panels = obj.vertex_groups.new(name="Folded edges")
        panels.add(rounded[parent], 1, "REPLACE")
        bevel = obj.modifiers.new("Edge catch", "BEVEL")
        bevel.width, bevel.segments, bevel.harden_normals = .005, 1, True
        bevel.limit_method, bevel.vertex_group = "VGROUP", panels.name
        obj.modifiers.new("Flat panels", "WEIGHTED_NORMAL")


ram.scale.z = .174
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animations=False)
if opts.still:
    yaw.rotation_euler.z = .273
    pitch.rotation_euler.x = .176
    car.location.x = -.09
    torch.location.z = -.464
    ram.scale.z = .464
    assets = Path(__file__).resolve().parents[2] / "shipops/web/static/models"
    for name, x in (("checkpoint", 0), ("perimeter", -4.15), ("perimeter", 2.85)):
        bpy.ops.object.select_all(action="DESELECT")
        bpy.ops.import_scene.gltf(filepath=str(assets / (name + ".glb")))
        for obj in bpy.context.selected_objects:
            if not obj.parent:
                obj.location.x = x
                if name == "checkpoint":
                    obj.scale = (.5, .5, .5)
    bpy.ops.mesh.primitive_plane_add(size=2000, location=(0, 0, -.003))
    bpy.context.object.data.materials.append(material("Studio", (.027, .034, .047), .28, .43))
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.26, .37, .54, 1)
    aim = Vector((-1.24, -.02, 1.52))
    for xyz, color, power, size in [((6, -8, 10), (1, .831, .61), 2400, 5),
                                   ((-6, -4, 7), (.57, .746, 1), 1100, 6),
                                   ((-8, 7, 10), (.99, .656, .36), 4300, 4),
                                   ((6, 5, 4), (.56, .73, 1), 1120, 4)]:
        bpy.ops.object.light_add(type="AREA", location=xyz)
        lamp = bpy.context.object
        lamp.rotation_euler = (aim-lamp.location).to_track_quat("-Z", "Y").to_euler()
        lamp.data.color, lamp.data.energy, lamp.data.size = color, power, size
    bpy.ops.object.camera_add(location=(4.34, -13, 5.38))
    cam = scene.camera = bpy.context.object
    cam.rotation_euler = (aim-cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 77
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 9
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1584, 1080
    scene.render.filepath = str(opts.still.resolve())
    bpy.ops.render.render(write_still=True)
