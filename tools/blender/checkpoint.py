"""Scan portal and sentry cabin. Blender 4.5, metres, front along -Y, slab on Z=0. No external assets."""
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
light = material("Checkpoint light", (.94, .65, .34), .1)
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


# The portal is centred on the road rather than the combined silhouette.
# A 4.24 m clear span includes both kerbs. No parts cross the active lane
# below the scanner, so a refusal never blocks unrelated physical traffic.
for sign in (-1, 1):
    x = sign*2.66
    box(concrete, (x, .484, .657), (1.08, 1.874, 1.314))
    box(iron, (x, .435, 2.921), (.944, 1.477, 3.416))
    box(olive, (x, .466, 4.832), (1.054, 1.685, .757))
    box(sage, (x, .466, 5.273), (1.019, 1.673, .131))
    # Lens stack on the road side of the fixed armoured pier.
    box(rubber, (sign*2.174, .427, 2.763), (.082, .943, 2.62))
    for i in range(3 if lod < 2 else 1):
        box(light, (sign*2.127, .268+.167*i, 2.763), (.014, .061, 2.414))
    for y in (-.334, 1.205):
        box(sage, (x, y, 2.888), (.744, .07, 3.148))
        box(rubber, (x, y, 1.782), (.53, .128, .692))
        box(alloy, (x, y, 1.81), (.201, .16, .476))
        box(iron, (x, y, 3.146), (.56, .108, 1.584))
        box(gold, (x, y, 3.13), (.079, .146, 1.283))
    # Diagonal high-visibility wrap on both approach faces.
    for start, direction in ((-.461, -1), (1.429, 1)):
        face(rubber, x-.47, start, .438, .94, .459)
        for k in range(3):
            face(gold, x-.459+k*.257, start+.01*direction, .452, .125, .429, .253)
    # Floodlights point down the ramp, with a shorter lamp facing the lift.
    box(iron, (x, -.055, 5.487), (.385, .311, .448))
    box(sage, (x, -.174, 5.764), (.873, .506, .501), .29)
    box(light, (x, -.427, 5.688), (.748, .041, .346), .29)
    box(light, (x, 1.316, 4.905), (.658, .067, .143))
    if lod < 2:
        for dx in (-.427, .427):
            box(alloy, (x+dx, -.398, 2.784), (.057, .072, 2.887))
        for j in range(5):
            box(iron, (x, -.193+j*.308, 5.353), (.724, .177, .096))
        for dx in (-.25, 0, .25):
            box(rubber, (x+dx, -.466, 5.694), (.04, .037, .36), .29)
        box(iron, (x, -.424, 4.846), (.767, .124, .604))
        for i in range(4):
            box(alloy, (x, -.498, 4.627+.137*i), (.658, .08, .052), .33)
        if not lod:
            for u in (-.365, .365):
                for z in (.184, 1.137):
                    rod(alloy, (x+u, -.482, z), (x+u, -.447, z), .042, n=6)
            for z in (2.187, 4.082):
                for j in range(4):
                    box(iron, (x, -.402, z+j*.087), (.566, .064, .035))
            for d in (-.33, .33):
                box(iron, (x+d, -.172, 5.486), (.074, .145, .523))
            box(iron, (x, -.324, 6.044), (.936, .59, .065), .29)

# Armoured scanner under a weather hood. Both faces are legible in the
# reverse camera used when a convoy is leaving its compound.
box(iron, (0, .436, 4.877), (4.577, 1.413, .638))
box(olive, (0, .444, 5.216), (4.413, 1.522, .162))
box(rubber, (0, .436, 4.514), (3.809, 1.08, .143))
for y in (-.316, 1.186):
    box(sage, (0, y, 4.92), (4.284, .122, .538))
    box(iron, (0, y, 4.868), (1.184, .186, .348))
    box(glass, (0, y, 4.885), (.959, .22, .194))
    for sign in (-1, 1):
        box(light, (sign*1.392, y, 4.751), (.995, .184, .096))
    if lod < 2:
        for x in (-1.99, -.727, .727, 1.99):
            box(iron, (x, y, 4.92), (.084, .175, .564))
        for x in (-.331, .331):
            rod(alloy, (x, y-.139, 4.885), (x, y+.139, 4.885), .072)
            rod(glass, (x, y-.151, 4.885), (x, y+.151, 4.885), .051)
if lod < 2:
    for i in range(7):
        box(iron, (i*.57-1.71, .447, 5.308), (.491, 1.308, .054))
    for y in (.181, .566):
        box(light, (0, y, 4.419), (3.635, .063, .068))
    if not lod:
        for i in range(2):
            y = .23+i*.45
            rod(alloy, (-2.204, y, 5.401), (2.204, y, 5.401), .077)
            for j in range(9):
                box(iron, (-1.926+j*.48, y, 5.387), (.081, .234, .147))

# Left-hand sentry cabin. Reinforced wraparound glass faces the approach,
# while a recessed service door opens into the compound.
hx = -4.5
box(concrete, (hx, .54, .638), (2.6, 1.992, 1.276))
box(olive, (hx, .555, 1.377), (2.562, 1.967, .24))
box(glass, (hx, .566, 2.007), (2.438, 1.85, 1.02))
box(sage, (hx, .502, 2.648), (2.652, 2.115, .267))
box(iron, (hx, .548, 2.815), (2.56, 1.948, .083))
for x in (-5.683, -4.385, -3.316):
    box(iron, (x, .571, 1.98), (.089, 1.947, 1.094))
box(light, (hx, -.571, 2.614), (1.232, .054, .104))
box(iron, (hx, 1.552, 1.317), (1.238, .088, 2.407))
box(olive, (hx, 1.621, 1.284), (1.122, .066, 2.292))
for k in range(2):
    face(stripe, -5.479+k*.417, -.465, .294, .314, .785, .414)
box(olive, (-4.865, .67, 3.036), (1.233, 1.289, .364))
box(iron, (-3.7, .951, 3.086), (.428, .458, .484))
box(alloy, (-3.7, .951, 3.857), (.064, .067, 1.147))
if lod < 2:
    box(iron, (-3.958, 1.669, 1.236), (.074, .047, .287))
    box(light, (hx, 1.583, 2.641), (.641, .085, .103))
    box(glass, (hx, 1.662, 1.85), (.882, .03, .602))
    for j in range(6):
        box(iron, (-4.865, .187+.184*j, 3.241), (1.08, .102, .048))
    for j in range(4):
        box(iron, (-3.762, -.462, .441+j*.139), (.678, .059, .083))
    box(iron, (-3.7, .951, 3.654), (.143, .144, .453))
    for x in (-5.601, -3.443):
        box(iron, (x, -.47, .666), (.127, .074, 1.225))
    if not lod:
        rod(alloy, (-4.16, .842, 2.853), (-4.16, .842, 3.818), .028)
        for side in (-1, 1):
            for j in range(4):
                box(iron, (hx+side*1.078, -.496, .326+j*.21), (.165, .075, .037))

data = bpy.data.meshes.new("Portal")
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
obj = bpy.data.objects.new("Checkpoint", data)
scene.collection.objects.link(obj)
if not lod:
    bevel = obj.modifiers.new("Edge catches", "BEVEL")
    bevel.width, bevel.segments, bevel.harden_normals = .014, 1, True
    obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True, export_yup=True)
