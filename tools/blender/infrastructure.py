"""H-28 construction equipment, project instruments and retractable signal mast.

Blender 4.5, metre-scale map coordinates. +Z up, -Y towards the rally lane.
The exported origins are measured from the centre of the service apron. The
crane lift is a looping action. The site controller positions the other pivots
from each project's real state. --still includes the hall and paving for scale.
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
    if not lod and min(size) > .025 and parent not in decks:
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
decks = []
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
gauge = material("Use", (1, .407, .083), .08, .26, 2)
pause = material("Attention", (1, .421, .03), .08, .25, 3)
alarm = material("Alarm", (1, .055, .028), .05, .25, 2.6)
marker = material("Obstacle", (1, .025, .016), .06, .23, 2.5)


def beam(mat, start, end, width, parent):
    # Open-ended square tubes, capped where the end is exposed.
    direction = Vector(end) - Vector(start)
    rot = Vector((0, 0, 1)).rotation_difference(direction.normalized())
    w = width / 2
    verts = [Vector(p) + rot @ Vector((x, y, 0)) for p in (start, end)
             for x, y in ((-w, -w), (w, -w), (w, w), (-w, w))]
    mesh(parent, mat, verts, [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])


def column(parent, mat, x, y, a, b, r, n=None):
    rod(mat, (x, y, a), (x, y, b), r, parent, n)


# A cache tower encased in armour, with a recessed illuminated meter. Meter
# vertices start at local zero so scaling never moves the bottom of the column.
silo = pivot("Silo", pos=(3.08, 1.5, .045))
fill = pivot("Fill", silo, (.334, -.424, .36))
fill.rotation_euler.z = .667
block(gauge, (0, 0, .81), (.137, .022, 1.62), fill)
column(silo, concrete, 0, 0, 0, .143, .588, 8)
column(silo, iron, 0, 0, .143, .244, .513, 8)
n = (32, 16, 8)[lod]
column(silo, sage, 0, 0, .242, 2.173, .439, n)
column(silo, olive, 0, 0, 2.172, 2.318, .448, n)
column(silo, iron, 0, 0, 2.318, 2.419, .285, n)
for z in (.278, 1.104, 2.145):
    column(silo, iron, 0, 0, z, z + .058, .471, n)
for r, w, d, h, mat in ((.477, .262, .074, 1.81, iron), (.514, .178, .028, 1.69, black)):
    block(mat, (r*sin(.667), -r*cos(.667), 1.17), (w, d, h), silo, .667, "Z")
for i in range(1, 4 if lod else 12):
    r = .546
    x = .111
    width = .067 if lod or i % 3 == 0 else .036
    block(white, (r*sin(.667)+x*cos(.667), -r*cos(.667)+x*sin(.667), .36 + 1.62*i/(4 if lod else 12)),
          (width, .015, .016), silo, .667, "Z")
# Insulated return line, junction box, vertical heat sinks and service ladder.
column(silo, copper, 0, .511, .085, 2.585, .047)
rod(copper, (0, .538, 2.56), (0, -.039, 2.56), .047, silo)
column(silo, iron, 0, 0, 2.413, 2.584, .093)
block(olive, (.45, .066, .582), (.167, .375, .619), silo)
block(team, (.536, .066, .768), (.014, .302, .065), silo)
if lod < 2:
    for i in range(12):
        a = i*pi/6
        if i in (10, 11):
            continue
        for z in (.721, 1.653):
            block(olive, (.43*cos(a), .43*sin(a), z), (.062, .056, .705), silo, a, "Z")
    for y in (-.097, .097):
        column(silo, steel, -.518, y, .162, 2.38, .017)
        for z in (.31, 1.124, 2.225):
            rod(iron, (-.523, y, z), (-.41, y, z), .016, silo)
    for i in range(10):
        rod(steel, (-.519, -.106, .334+i*.206), (-.519, .106, .334+i*.206), .014, silo)
    for z in (.226, 1.109, 2.209, 2.459):
        column(silo, iron, 0, .511, z, z+.057, .062)
    for j in range(5):
        block(iron, (.54, .066, .389+j*.066), (.024, .278, .034), silo, .42, "Y")
    if not lod:
        for i in range(16):
            a = i*pi/8
            if i % 2 == 0:
                column(silo, steel, .421*cos(a), .421*sin(a), 2.3, 2.467, .013, 6)
            rod(steel, (.421*cos(a), .421*sin(a), 2.466),
                (.421*cos(a+pi/8), .421*sin(a+pi/8), 2.466), .011, silo, 6)
            column(silo, steel, .383*cos(a), .383*sin(a), 2.314, 2.336, .023, 6)
        for a in (-pi/2, 0, pi):
            for j in range(6):
                block(iron, (.439*cos(a), .439*sin(a), 1.411+j*.072), (.029, .309, .036), silo, a, "Z")

# Folding dispatch console. A raised hinge clears the keyboard at full closure.
terminal = pivot("Terminal", pos=(-3.07, -1.82, .045))
terminal.rotation_euler.z = .2
lid = pivot("Lid", terminal, (0, .205, .827))
block(iron, (0, 0, .045), (.847, .572, .09), terminal)
block(olive, (0, 0, .368), (.578, .412, .574), terminal)
block(iron, (0, -.208, .365), (.431, .028, .365), terminal)
block(sage, (0, 0, .681), (.851, .557, .13), terminal)
block(black, (0, -.093, .755), (.597, .213, .021), terminal)
rod(iron, (-.422, .205, .822), (.422, .205, .822), .049, terminal)
block(iron, (0, 0, .251), (.815, .067, .482), lid)
block(glass, (0, -.038, .253), (.729, .023, .376), lid)
for s in (-1, 1):
    block(pause, (s*.086, -.056, .251), (.085, .014, .235), lid)
    block(gold, (s*.373, -.285, .688), (.089, .023, .08), terminal)
block(pause, (0, 0, .501), (.738, .075, .024), lid)
if lod < 2:
    block(white, (0, .036, .254), (.516, .015, .21), lid)
    for s in (-1, 1):
        block(olive, (s*.393, 0, .252), (.056, .091, .488), lid)
        block(iron, (s*.343, .19, .781), (.094, .108, .108), terminal)
        block(team, (s*.293, -.003, .481), (.021, .345, .067), terminal)
        for j in range(4):
            block(iron, (s*.294, 0, .189+j*.057), (.023, .246, .025), terminal, s*.41, "Y")
    for j in range(4):
        block(black, (0, -.225, .251+j*.05), (.36, .02, .029), terminal)
    if not lod:
        for row in range(3):
            for i in range(10):
                block(steel, (-.254+.056*i, -.145+.055*row, .773), (.043, .042, .014), terminal)
        for i in range(3):
            column(terminal, gold if not i else iron, .353, -.146+i*.083, .736, .772, .031)

# The collar stows in a permanent socket. Its height and colour are entirely
# controlled by login and provider pressure, separately from project power.
beacon = pivot("Beacon", pos=(3.28, -1.4, .045))
mast = pivot("Mast", beacon, (0, 0, .281))
lens = pivot("Lens", beacon, (0, 0, 1.967))
column(beacon, iron, 0, 0, 0, .077, .212, 8)
column(beacon, olive, 0, 0, .075, .309, .149, 8)
column(beacon, gold, 0, 0, .26, .316, .152, 8)
column(mast, steel, 0, 0, 0, 1.69, .046, 6)
column(lens, iron, 0, 0, -.084, .003, .113, 8)
column(lens, alarm, 0, 0, .002, .181, .102, 8)
column(lens, iron, 0, 0, .18, .221, .115, 8)
if lod < 2:
    for z in (.382, .911, 1.51):
        column(mast, iron, 0, 0, z, z+.067, .063)
    for i in range(4):
        a = (.25 + i)*pi/2
        column(lens, steel, .106*cos(a), .106*sin(a), -.023, .207, .009, 6)
    if not lod:
        for i in range(8):
            column(beacon, steel, .183*cos(i*pi/4), .183*sin(i*pi/4), .068, .093, .016, 6)

# Three lifts with clear access across the loading bay at ground level. The
# inner edge begins 50 mm outside the largest 4.06 x 2.90 hall foundation.
scaffold = pivot("Scaffold", pos=(0, .44, .045))
for level in range(3):
    deck = pivot(f"Deck{level}", scaffold, (0, 0, level*.8))
    decks.append(deck)
    for side in range(4):
        a = side*pi/2
        w, d = (2.3, 1.72) if side % 2 == 0 else (1.72, 2.3)

        def xyz(x, y, z):
            return (x*cos(a)-y*sin(a), x*sin(a)+y*cos(a), z)

        # Corner posts belong to one face only. Front rails begin one lift
        # up to keep the ground-floor loading lane open.
        if not (level == 0 and side == 0):
            block(steel, xyz(0, -d+.102, .058), (2*w-(.425 if side%2 else 0), .209, .048), deck, a, "Z")
            block(steel, xyz(0, -d, .773), (2*w, .038, .039), deck, a, "Z")
            if lod < 2:
                block(iron, xyz(0, -d, .453), (2*w, .028, .028), deck, a, "Z")
                block(gold, xyz(0, -d-.016, .093), (2*w, .022, .082), deck, a, "Z")
        count = (4 if side%2 == 0 else 3) if lod < 2 else 2
        for i in range(count):
            x = -w+2*w*i/count
            if side == 0 and level == 0 and i:
                continue
            block(steel, xyz(x, -d, .4), (.045, .045, .8), deck)
            if not (level == 0 and side == 0):
                b = x+2*w/count
                if (i+level+side)%2:
                    x, b = b, x
                beam(steel, xyz(x, -d, .083), xyz(b, -d, .749), .032, deck)
                if lod < 2 and (i+level+side)%4 == 0:
                    width = abs(b-x)-.086
                    center = (x+b)*.5
                    block(olive, xyz(center, -d-.032, .555), (width, .023, .406), deck, a, "Z")
                    block(team, xyz(center, -d-.047, .571), (width*.72, .014, .067), deck, a, "Z")
            if not lod:
                for z in (.09, .736):
                    column(deck, iron, *xyz(-w+2*w*i/count, -d, z), z+.052, .038, 6)
    if not level:
        # Header and king post over the pier between the two hall openings.
        block(steel, (.597, -1.72, .404), (.047, .047, .808), deck)
        block(iron, (0, -1.72, .789), (4.62, .068, .064), deck)
        block(gold, (.597, -1.72, .123), (.082, .083, .246), deck)
    if lod < 2:
        for x in (-.126, .126):
            beam(iron, (x, 1.754, 0), (x, 1.754, .8), .034, deck)
        for j in range(4):
            block(gold, (0, 1.754, .134+.184*j), (.269, .029, .031), deck)

# Lattice tower, slewing ring, counterweight, glazed operator gondola and
# travelling hoist. The entire sweep stays inside this project's lot.
crane = pivot("Crane", pos=(-2.95, 1.44, .045))
slew = pivot("Slew", crane, (0, 0, 4.10))
trolley = pivot("Trolley", slew, (1.31, 0, 0))
cable = pivot("Cable", trolley)
hook = pivot("Hook", trolley, (0, 0, -1.14))
block(concrete, (0, 0, .079), (.753, .753, .158), crane)
block(iron, (0, 0, .195), (.518, .518, .093), crane)
for i in range(4):
    x, y = [(-.129, -.129), (.129, -.129), (.129, .129), (-.129, .129)][i]
    block(gold, (x, y, 2.129), (.041, .041, 3.862), crane)
    count = (13, 11, 7)[lod]
    for j in range(count):
        a, b = .214+j*3.786/count, .214+(j+1)*3.786/count
        u, v = (x, y) if j%2 else (-y, x)
        beam(gold, (u, v, a), (-v, u, b) if j%2 else (x, y, b), .026, crane)
        if lod < 2:
            beam(gold, (x, y, b), (-y, x, b), .024, crane)
    if lod < 2:
        beam(iron, (2.36*x, 2.36*y, .158), (x, y, .726), .049, crane)
        column(crane, steel, x*2.36, y*2.36, .151, .212, .041, 6)
column(crane, iron, 0, 0, 3.984, 4.119, .217)
block(gold, (0, 0, .064), (.49, .463, .103), slew)
block(gold, (-.383, 0, .091), (.673, .286, .081), slew)
block(concrete, (-.545, 0, -.125), (.329, .342, .361), slew)
block(white, (.223, -.232, -.107), (.264, .214, .289), slew)
block(glass, (.228, -.241, -.074), (.273, .221, .162), slew)
block(gold, (.22, -.231, .035), (.313, .252, .045), slew)
for s in (-1, 1):
    beam(gold, (.063, .089*s, .096), (3.354, .089*s, .096), .041, slew)
    beam(gold, (-.035, .139*s, .11), (0, 0, .681), .042, slew)
    beam(iron, (0, 0, .67), (s*1.389+.781, 0, .253 if s>0 else .122), .017, slew)
    bays = (10, 8, 5)[lod]
    for j in range(bays):
        a, b = .109+j*3.245/bays, .109+(j+1)*3.245/bays
        m = ((a+b)/2, 0, .267)
        beam(gold, (a, .089*s, .096), m, .024, slew)
        beam(gold, (b, .089*s, .096), m, .024, slew)
beam(gold, (.062, 0, .267), (3.225, 0, .267), .034, slew)
block(iron, (3.346, 0, .092), (.062, .217, .082), slew)
column(slew, marker, 0, 0, .664, .753, .049, 8)
block(iron, (0, 0, .036), (.222, .221, .078), trolley)
for s in (-1, 1):
    beam(iron, (0, .044*s, .012), (0, .044*s, -1), .014, cable)
block(gold, (0, 0, 0), (.156, .12, .138), hook)
for x in (-.211, .211):
    for y in (-.161, .161):
        beam(iron, (0, 0, -.052), (x, y, -.331), .013, hook)
block(iron, (0, 0, -.353), (.493, .376, .057), hook)
block(olive, (0, 0, -.246), (.397, .287, .157), hook)
if lod < 2:
    for s in (-1, 1):
        block(gold, (s*.132, 0, -.25), (.032, .29, .172), hook)
        block(iron, (s*.109-.542, 0, -.107), (.035, .355, .468), slew)
        rod(steel, (s*.072, -.134, .066), (s*.072, .134, .066), .041, trolley)
        block(iron, (.221+s*.115, -.349, -.065), (.022, .018, .21), slew)
    rod(iron, (0, -.074, 0), (0, .074, 0), .046, hook)
    if not lod:
        for s in (-1, 1):
            block(gold, (-.501, .183*s, -.135), (.242, .016, .159), slew)
            for j in range(3):
                block(iron, (-.571+.071*j, .195*s, -.135), (.036, .011, .144), slew, .318, "Y")
        for j in range(22):
            beam(steel, (-.105, .017, .273+j*.17), (.104, .017, .273+j*.17), .018, crane)
        for x in (-.348, -.686):
            column(slew, gold, x, -.129, .11, .313, .014)
        beam(gold, (-.348, -.129, .312), (-.686, -.129, .312), .021, slew)

# Batch the non-emissive surfaces in each moving part on TV. Keep the four
# instruments independent so another project's values never change a lamp.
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
        if lod and mat not in (gauge, alarm, marker, pause):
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

# Raise the pallet before crossing the roof. Cable scale and hook position
# share key times and interpolation so the two remain coupled at any speed.
scene.name = "lift"
scene.render.fps = 24
scene.frame_start, scene.frame_end = 1, 385
for second, angle, reach, drop in [(0, -.155, 1.36, 1.156), (2, -.155, 1.36, .415),
                                   (6, -.844, 2.82, .415), (8, -.844, 2.82, 1.164),
                                   (10, -.844, 2.82, .415), (14, -.155, 1.36, .415),
                                   (16, -.155, 1.36, 1.156)]:
    slew.rotation_euler.z = angle
    trolley.location.x = reach
    cable.scale.z = drop
    hook.location.z = -drop
    for obj, path in [(slew, "rotation_euler"), (trolley, "location"), (cable, "scale"), (hook, "location")]:
        obj.keyframe_insert(data_path=path, frame=1+24*second)
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animation_mode="SCENE", export_anim_scene_split_object=False,
                          export_nla_strips_merged_animation_name="lift", export_anim_slide_to_zero=True,
                          export_force_sampling=True)

if opts.still:
    scene.frame_set(88)
    lid.rotation_euler.x = -.259
    fill.scale.z = .72
    assets = Path(__file__).resolve().parents[2] / "shipops/web/static/models"
    for name in ("hall", "apron"):
        bpy.ops.object.select_all(action="DESELECT")
        bpy.ops.import_scene.gltf(filepath=str(assets / (name + ".glb")))
        if name == "hall":
            for item in bpy.context.selected_objects:
                if not item.parent:
                    item.scale = (.29, .29, .29)
                    item.location = (0, .44, .045)
    bpy.ops.mesh.primitive_plane_add(size=2000, location=(0, 0, -.003))
    bpy.context.object.data.materials.append(material("Studio", (.027, .034, .047), .28, .43))
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.26, .37, .54, 1)
    aim = Vector((0, -.4, 1.94))
    for xyz, color, power, size in [((6, -8, 10), (1, .831, .61), 2400, 5),
                                   ((-6, -4, 7), (.57, .746, 1), 1100, 6),
                                   ((-8, 7, 10), (.99, .656, .36), 4300, 4),
                                   ((6, 5, 4), (.56, .73, 1), 1120, 4)]:
        bpy.ops.object.light_add(type="AREA", location=xyz)
        lamp = bpy.context.object
        lamp.rotation_euler = (aim-lamp.location).to_track_quat("-Z", "Y").to_euler()
        lamp.data.color, lamp.data.energy, lamp.data.size = color, power, size
    bpy.ops.object.camera_add(location=(7, -16, 8.18))
    cam = scene.camera = bpy.context.object
    cam.rotation_euler = (aim-cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 60
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 9
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1584, 1080
    scene.render.filepath = str(opts.still.resolve())
    bpy.ops.render.render(write_still=True)
