"""Reinforced perimeter module. Blender 4.5, metres, front -Y, contiguous at X ±1.25."""
import argparse
from math import cos, sin, tau
from pathlib import Path
import sys

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = args.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
verts, faces, tint, lamps = [], [], [], []
cast = (.275, .281, .253)
face = (.223, .232, .214)
edge = (.348, .354, .319)
dark = (.051, .057, .056)
steel = (.124, .138, .137)
yellow = (.629, .349, .055)
lens = (.967, .643, .266)


def panel(color, points, shading=None):
    faces.append(tuple(range(len(verts), len(verts)+len(points))))
    verts.extend(points)
    for i in range(len(points)):
        k = shading[i] if shading else 1
        tint.append(tuple(v*k for v in color)+(1,))
    lamps.append(color == lens)


# Sweep an eight-sided section along the wall. Shoulders project ahead of
# the centre panel. At both ends a short bevel leaves a narrow joint in shadow.
cross = [(-.34, 0), (.34, 0), (.21, 1.019), (.156, 1.1 if lod == 2 else 1.091),
         (-.152, 1.1 if lod == 2 else 1.091), (-.226, 1.02), (-.226, .587), (-.34, .175)]
stations = [(-1.25, .88), (-1.205, 1), (-1.046, 1), (-.962, .795), (.962, .795),
            (1.046, 1), (1.205, 1), (1.25, .88)]
if lod == 2:
    # One bevel per joint plus the inset across the front.
    stations = [(-1.25, 1), (-1.031, 1), (-.945, .795), (.945, .795), (1.031, 1), (1.25, 1)]


def section(x, taper):
    return [(x, y*taper if y < 0 else y, z) for y, z in cross]


a = section(*stations[0])
panel(dark, list(reversed(a)))
for i, station in enumerate(stations[1:]):
    b = section(*station)
    for j, color in enumerate((dark, cast, edge, cast, edge, face, cast, steel)):
        k = (j+1)%len(cross)
        if j in (1, 2):  # straight runs along the inner surface
            if i == 0:
                end = section(*stations[-1])
                panel(color, (a[j], a[k], end[k], end[j]))
            continue
        if j >= 5 and i != len(stations)//2-1:
            color = cast if i%2 else face
        if lod < 2 and i in (0, len(stations)-2):
            color = steel
        panel(color, (a[j], a[k], b[k], b[j]), (.78, .984, .924, .735))
    a = b
panel(dark, a)


def front(color, x, y, z, w, h, slant=0):
    panel(color, [(x, y, z), (x+w, y, z), (x+w+slant, y, z+h), (x+slant, y, z+h)])


def box(color, x, y, z, w, d, h):
    bottom = [(x, y, z), (x+w, y, z), (x+w, y+d, z), (x, y+d, z)]
    top = [(a, b, z+h) for a, b, _ in bottom]
    panel(color, bottom[::-1])
    panel(color, top)
    for j in range(4):
        k = (j+1)%4
        panel(color, [bottom[j], bottom[k], top[k], top[j]])


# Lamp recessed beneath a steel hood. Its lens is the only emissive surface.
front(dark, -.287, -.186, .772, .574, .173)
front(lens, -.227, -.199, .819, .454, .069)
for i in range(2):
    front(yellow, .602+i*.12, -.186, .611, .071, .139, .082)
if lod < 2:
    box(steel, -.292, -.238, .937, .584, .064, .047)
    box(steel, -.278, -.209, .744, .556, .043, .049)
    box(steel, -.912, -.192, .731, .369, .046, .194)
    for side in (-1, 1):
        x = side*1.116
        box(dark, x-.054, -.237, .673, .108, .024, .303)
        box(steel, x-.036, -.245, .71, .072, .019, .226)
        box(steel, x-.04, -.15, 1.09, .08, .30, .007)
        for y in (-.101, .101):
            panel(dark, [(x+.024*cos(i*tau/6), y+.024*sin(i*tau/6), 1.1) for i in range(6)])
        # Upper cap drainage slots and embedded alignment sockets.
        for i in range(3):
            u = side*(.668+i*.093)
            panel(steel, [(u, -.081, 1.1), (u+.047, -.081, 1.1),
                          (u+.047, .081, 1.1), (u, .081, 1.1)])
    for i in range(3):
        front(dark, -.891, -.199, .748+i*.053, .322, .035)
if not lod:
    for x in (-.948, -.519, -.334, .334, .519, .932):
        for z in (.636, .981):
            panel(steel, [(x+.022*cos(i*tau/8), -.186, z+.022*sin(i*tau/8)) for i in range(8)])
    for j in range(9):
        box(steel, -.207+j*.05, -.209, .801, .009, .016, .115)
    for side in (-1, 1):
        box(steel, side*.25-.017, -.208, .784, .034, .032, .166)
        for z in (.767, .879):
            panel(edge, [(side*1.116+.018*cos(i*tau/6), -.249, z+.018*sin(i*tau/6)) for i in range(6)])
        box(face, side*.895-.027, .196, .24, .054, .094, .611)
    for j in range(7):
        front(dark, -.891+j*.047, -.204, .744, .01, .151)

data = bpy.data.meshes.new("Blast barrier")
data.from_pydata(verts, [], faces)
colors = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
for slot, color in zip(colors.data, tint):
    slot.color = color
for i, name in enumerate(("Reinforced concrete", "Wall light")):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = .29 if i else .716
    if i:
        bsdf.inputs["Base Color"].default_value = (*lens, 1)
        bsdf.inputs["Emission Color"].default_value = (1, .567, .206, 1)
        bsdf.inputs["Emission Strength"].default_value = 2.6
    else:
        vertex = nodes.new("ShaderNodeVertexColor")
        vertex.layer_name = "Color"
        mat.node_tree.links.new(vertex.outputs["Color"], bsdf.inputs["Base Color"])
    data.materials.append(mat)
for polygon, lit in zip(data.polygons, lamps):
    polygon.material_index = int(lit)
scene.collection.objects.link(bpy.data.objects.new("Perimeter", data))
args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
