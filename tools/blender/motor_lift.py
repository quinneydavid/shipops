"""Flush hauler lift. Blender 4.5, metres. Blender -Y becomes road +Z in glTF."""
import argparse
from math import cos, pi, sin
from pathlib import Path
import sys

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", choices=(0, 2), type=int, default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
low = args.lod == 2
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
verts, faces, colours, slots = [], [], [], []
coal = (.014, .021, .023)
seal = (.037, .045, .046)
olive = (.134, .156, .125)
slate = (.128, .156, .161)
zinc = (.347, .391, .383)
paint = (.97, .505, .031)
chrome = (.503, .522, .474)
materials = []
for name, metal, rough in (("LiftPowdercoat", .33, .54), ("LiftGuide", .72, .35),
                           ("LiftGrip", .08, .74), ("LiftSignal", .06, .25)):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    shader = tree.nodes["Principled BSDF"]
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = rough
    colour = tree.nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "Color"
    tree.links.new(colour.outputs["Color"], shader.inputs["Base Color"])
    if name == "LiftSignal":
        shader.inputs["Emission Color"].default_value = (.025, 1., .33, 1.)
        shader.inputs["Emission Strength"].default_value = 1.8
    materials.append(m)


def tone(c, gain):
    return tuple(v*gain for v in c)


def face(c, points, slot=0):
    start = len(verts)
    verts.extend(points)
    faces.append(tuple(range(start, len(verts))))
    colours.extend([(*c, 1)]*len(points))
    slots.append(0 if low and slot != 3 else slot)


def pad(x, y, z, width, length, colour, shift=0, slot=0):
    face(colour, [(x+i*width/2, y+j*length/2+i*shift/2, z)
                  for i, j in ((-1,-1), (1,-1), (1,1), (-1,1))], slot)


def slab(x, y, bottom, top, width, length, colour, bevel=0, slot=0):
    """Open underside, anchored to the road or bed. Bake rim and corner shadow into the return."""
    rings = [(0, bottom), (0, top-bevel)]
    if bevel:
        rings.append((bevel, top))
    last = None
    for inset, z in rings:
        rim = [(x+i*(width/2-inset), y+j*(length/2-inset), z)
               for i, j in ((-1,-1), (1,-1), (1,1), (-1,1))]
        if last:
            for k, gain in enumerate((.77, .65, .51, .72)):
                face(tone(colour, gain + (.48 if inset else 0)),
                     [last[k-1], last[k], rim[k], rim[k-1]], slot)
        last = rim
    face(colour, rim, slot)


def bolt(x, y, z, radius):
    for r, h, shade in ((radius, z, coal), (.68*radius, z+.0015, chrome)):
        face(shade, [(x+r*cos(k*pi/3), y+r*sin(k*pi/3), h) for k in range(6)], 1)
    pad(x, y, z+.003, radius*.84, radius*.29, slate, .005)


def part(name, parent=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    palette = sorted(set(slots))
    for index in palette:
        mesh.materials.append(materials[index])
    for f, index in zip(mesh.polygons, slots):
        f.material_index = palette.index(index)
    attr = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for entry, rgba in zip(attr.data, colours):
        entry.color = rgba
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.parent = parent
    if parent:
        obj.location.y = -parent.location.y
    mesh.calc_loop_triangles()
    print(name, len(mesh.loop_triangles), "triangles")
    for buf in (verts, faces, colours, slots):
        buf.clear()
    return len(mesh.loop_triangles)


# Recessed bed. Shaded rams, two sets of pantograph arms and the end buffers
# show through the hatch while the hauler changes height. The road stays intact.
slab(0, 0, 0, .006, 1.26, 2.76, (.006, .009, .012))
for end in (-1, 1):
    for travel in (.256, 1.019):
        pad(0, travel*end, .012, 1.13, .082, tone(slate, .55), slot=1)
        if not low:
            for x in (-.448, -.118, .118, .448):
                pad(x, travel*end, .014, .087, .073, tone(olive, .56))
                bolt(x, travel*end, .015, .019)
    # Hydraulic actuator between the head and foot of each scissor pair.
    pad(0, .483*end, .010, .041, .392, tone(chrome, .36), slot=1)
    pad(0, .822*end, .011, .086, .354, tone(paint, .26))
    if not low:
        for i in range(4):
            pad(0, (.662+.091*i)*end, .013, .098, .026, seal, slot=2)
        pad(0, .82*end, .014, .021, .312, tone(paint, .45))
for side in (-1, 1):
    pad(.557*side, 0, .008, .087, 2.70, seal)
    pad(.551*side, 0, .011, .024, 2.55, tone(zinc, .32), slot=1)
    for end in (-1, 1):
        pad(.282*side, .636*end, .009, .336, .098, seal, side*end*.765)
        pad(.282*side, .636*end, .011, .336, .074, tone(slate, .61), -side*end*.765)
        pad(.31*side, 1.221*end, .009, .475, .136, tone(olive, .45))
        if not low:
            for i in range(5):
                pad((.151+i*.078)*side, 1.221*end, .012, .031, .124, tone(paint, .39), .013*side)
            pad(.305*side, .639*end, .013, .082, .082, tone(zinc, .35), slot=1)
            bolt(.305*side, .639*end, .015, .022)

    # Captive wear rails and flush proximity strips. All fixed hardware
    # above the pit lies outside the 1.26 m clear channel.
    x = .69*side
    slab(x, 0, 0, .027, .12, 2.76, olive, 0 if low else .006)
    pad(x, 0, .029, .086, 2.134, coal, slot=2)
    pad(.641*side, 0, .029, .01, 2.695, zinc, slot=1)
    for k in range(12):
        pos = (k-5.5)*.172
        pad(x, pos, .031, .082, .085, paint, -.063*side)
        if not low:
            bolt(.738*side, pos, .03, .008)
            pad(.652*side, pos+.047*side, .032, .007, .052, tone(paint, .46))
    for end in (-1, 1):
        pos = end*1.224
        slab(x, pos, .027, .035, .107, .293, seal, 0 if low else .005)
        pad(x, pos, .0365, .082, .171, zinc, slot=1)
        if not low:
            for delta in (-.109, .109):
                bolt(x, pos+delta, .036, .014)
            for i in range(4):
                pad(x, pos+(i-1.5)*.042, .039, .063, .032, (.08, .64, .24), slot=3)
        else:
            pad(x, pos, .039, .067, .146, (.08, .64, .24), slot=3)
assert all(abs(x) >= .63-1e-6 or z <= .0181 for x, y, z in verts)
assert all(abs(x) <= .75001 and abs(y) <= 1.38001 and 0 <= z <= .04 for x, y, z in verts)
triangles = part("LiftFrame")

# Roller shutter pulled into the negative-Z cassette. Scale this empty's
# glTF Z axis from 1 to .001. Its children's entire stroke stays inside the frame.
pivot = bpy.data.objects.new("Shutter", None)
pivot.location.y = 1.38
scene.collection.objects.link(pivot)
slab(0, 0, .019, .021, 1.26, 2.76, coal, slot=2)
for i in range(12):
    y = (i-5.5)*.23
    wear = (1, .93, .96, .88, 1.09, .96, .91)[i % 7]
    slab(0, y, .021, .027, 1.252, .218, tone(slate, wear), 0 if low else .004, 1)
    pad(0, y+.093, .029, 1.204, .012, tone(zinc, wear), slot=1)
    for side in (-1, 1):
        # Twin wheel paths, end locks and service fasteners.
        x = side*.374
        pad(x, y-.008, .029, .284, .18, tone(seal, wear*.94), slot=2)
        pad(side*.574, y-.007, .029, .058, .131, seal, slot=2)
        if not low:
            for j in range(6):
                pad(x+(j-2.5)*.044, y-.009, .031, .021, .132,
                    tone(slate, wear), .022*side*(-1 if j%2 else 1), 1)
            slab(side*.574, y-.007, .029, .034, .048, .078, zinc, .004, 1)
            for dy in (-.067, .067):
                bolt(.188*side, y+dy, .029, .012)
            for j in range(3):
                pad(.574*side, y-.026+j*.019, .036, .039, .007, slate)
        if i in (4, 5, 6):
            pad(side*.074, y, .029, .148, .139, coal, side*.074, 2)
            pad(side*.074, y, .031, .148, .084, tone(paint, wear), side*.074)
    if i in (0, 11):
        # The leading and trailing bumper lips have opposing traffic chevrons.
        pad(0, y, .033, 1.076, .148, coal, slot=2)
        for j in range(10):
            pad((j-4.5)*.104, y, .035, .052, .129, paint, -.047 if j < 5 else .047)
assert all(abs(x) <= .63001 and abs(y) <= 1.38001 and .019 <= z <= .04 for x, y, z in verts)
triangles += part("ShutterPlates", pivot)
print("Motor lift total", triangles)
assert triangles <= (650 if low else 4500)
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
