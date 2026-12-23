"""The coalition's scout drone and its pad: a painted, ducted quadcopter with
position lights, a camera ball and skids. Built to look nothing like the
machines' bare circuit boards. Blender 4.5, one unit is one map unit.
Written in game axes (X across, Y up, the drone flies along +Z) and turned on
export. The roots form a catalogue. The game places instances (skywatch.js).
"""
import argparse
from math import cos, sin, pi
from pathlib import Path
from random import Random
import sys

import bpy
from mathutils import Euler, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
low = args.lod == 1
bpy.ops.wm.read_factory_settings(use_empty=True)
rng = Random(88)

olive, dark_olive, steel, bright = (.13, .15, .08), (.06, .07, .04), (.16, .17, .175), (.36, .38, .39)
black, sand, teal, white, ochre = (.018, .02, .022), (.36, .31, .19), (.02, .46, .38), (.75, .77, .72), (.62, .28, .025)
sack = (.33, .27, .165)


def material(name, rough=.8, metal=.12, colour=None, glow=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes["Principled BSDF"]
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
    if colour:
        bs.inputs["Base Color"].default_value = (*colour, 1)
        if glow:
            bs.inputs["Emission Color"].default_value = (*glow, 1)
            bs.inputs["Emission Strength"].default_value = 1
        return m
    layer = m.node_tree.nodes.new("ShaderNodeVertexColor")
    layer.layer_name = "Color"
    m.node_tree.links.new(layer.outputs["Color"], bs.inputs["Base Color"])
    return m


PAINT = material("Recon paint", .55, .25)
FLAT = {"Concrete": material("Concrete", .9, 0, (.2, .205, .19)),
        "Port lamp": material("Port lamp", .4, 0, (.05, .01, .01), (1, .05, .03)),
        "Starboard lamp": material("Starboard lamp", .4, 0, (.01, .05, .02), (.05, 1, .25)),
        "Tail lamp": material("Tail lamp", .4, 0, (.05, .05, .05), (1, 1, 1)),
        "Recon lamp": material("Recon lamp", .3, 0, (.05, .06, .06), (.75, .92, 1)),
        "PadLight": material("PadLight", .4, 0, (.05, .05, .03), (.45, 1, .75))}


class Kit:
    def __init__(self, name):
        self.name, self.parts = name, {}

    def add(self, verts, faces, tint, wear=.12):
        flat = tint if isinstance(tint, str) else None
        v, f, c = self.parts.setdefault(flat, ([], [], []))
        n = len(v)
        v += [tuple(p) for p in verts]
        for face in faces:
            k = 1 + rng.uniform(-wear, wear)
            f.append(tuple(i+n for i in face))
            c.append((1, 1, 1) if flat else tuple(min(1, x*k) for x in tint))

    def box(self, at, size, tint, turn=(0, 0, 0), taper=1):
        r, (sx, sy, sz) = Euler(turn).to_matrix(), size
        pts = [Vector(at) + r @ Vector((a*sx/2*(taper if c > 0 else 1), c*sy/2, b*sz/2*(taper if c > 0 else 1)))
               for c in (-1, 1) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        self.add(pts, [(0, 1, 2, 3), (7, 6, 5, 4), (4, 5, 1, 0), (5, 6, 2, 1), (6, 7, 3, 2), (7, 4, 0, 3)], tint)

    def rod(self, a, b, r, tint, n=8, top=None):
        a, b = Vector(a), Vector(b)
        q, top = (b-a).to_track_quat("Z", "Y").to_matrix(), r if top is None else top
        n = max(4, n-3) if low else n
        ring = lambda c, k: [c + q @ Vector((k*cos(2*pi*(i+.5)/n), k*sin(2*pi*(i+.5)/n), 0)) for i in range(n)]
        self.add(ring(a, r)+ring(b, top), [tuple(range(n))[::-1], tuple(range(n, 2*n))] +
                 [(i, (i+1) % n, n+(i+1) % n, n+i) for i in range(n)], tint)

    def build(self, x):
        root = bpy.data.objects.new(self.name, None)
        root.location.x = x
        bpy.context.scene.collection.objects.link(root)
        for flat, (v, f, c) in self.parts.items():
            mesh = bpy.data.meshes.new(self.name + (" " + flat.lower() if flat else " body"))
            mesh.from_pydata([(a, -z, y) for a, y, z in v], [], f)
            if not flat:
                layer = mesh.color_attributes.new("Color", "FLOAT_COLOR", "CORNER")
                for poly, tint in zip(mesh.polygons, c):
                    for i in poly.loop_indices:
                        layer.data[i].color = (*tint, 1)
            mesh.materials.append(FLAT[flat] if flat else PAINT)
            obj = bpy.data.objects.new(mesh.name, mesh)
            obj.parent = root
            bpy.context.scene.collection.objects.link(obj)


DUCT = (.27, .05, .235)                                  # rotor centres, mirrored to all four corners
air = Kit("Airframe")
# Hull: a flat armoured body with a raised spine and a sloped nose.
def hull(sections, tint):
    pts = [(a*w, y, z) for z, w, y0, y1 in sections for a, y in ((-1, y0), (1, y0), (.72, y1), (-.72, y1))]
    n = len(sections)
    air.add(pts, [(3, 2, 1, 0), tuple(range(4*n-4, 4*n))] +
            [(4*i+j, 4*i+(j+1) % 4, 4*i+4+(j+1) % 4, 4*i+4+j) for i in range(n-1) for j in range(4)], tint)
hull(((-.3, .06, .01, .07), (-.2, .105, -.03, .11), (.14, .105, -.035, .11), (.3, .06, -.02, .045)), olive)
hull(((-.22, .05, .1, .135), (.05, .06, .1, .15), (.14, .04, .1, .115)), dark_olive)
air.box((0, .113, -.12), (.158, .012, .05), teal)
air.box((0, .113, -.075), (.158, .012, .02), white)
for s in (-1, 1):
    air.box((s*.1, .035, -.02), (.02, .05, .15), sand)
    for e in (-1, 1):
        x, y, z = s*DUCT[0], DUCT[1], e*DUCT[2]
        air.box((s*.165, y+.005, z*.82), (.21, .028, .05), olive, (0, -s*e*.36, 0))
        n = 8 if low else 14
        ring = [(cos(2*pi*(i+.5)/n), sin(2*pi*(i+.5)/n)) for i in range(n)]
        pts = [(x+r*a, y+h, z+r*b) for r, h in ((.158, -.028), (.158, .028), (.138, .028), (.138, -.028)) for a, b in ring]
        air.add(pts, [(k*n+i, ((k+1) % 4)*n+i, ((k+1) % 4)*n+(i+1) % n, k*n+(i+1) % n) for k in range(3 if low else 4) for i in range(n)],
                teal)
        air.box((x, y-.012, z), (.29, .014, .022), steel)
        air.rod((x, y-.02, z), (x, y+.012, z), .028, black, 8)
    # Skids on splayed legs.
    air.rod((s*.15, -.135, -.2), (s*.15, -.135, .22), .012, steel, 6)
    for z in (-.12, .13):
        air.rod((s*.075, -.03, z), (s*.15, -.135, z), .01, steel, 5)
    air.box((s*.432, .055, DUCT[2]), (.018, .03, .05), "Port lamp" if s > 0 else "Starboard lamp")
air.box((0, .055, -.305), (.045, .03, .02), "Tail lamp")
# The camera ball under the nose, with its lamp.
air.rod((0, -.03, .2), (0, -.05, .2), .04, steel, 8)
air.rod((0, -.115, .2), (0, -.05, .2), .05, black, 10, .05)
air.rod((0, -.087, .235), (0, -.095, .262), .026, "Recon lamp", 8)
if not low:
    air.rod((.03, .12, -.2), (.045, .27, -.25), .005, black, 4)
    air.rod((-.03, .12, -.2), (-.045, .27, -.25), .005, black, 4)
    for s in (-1, 1):
        for z in (-.12, 0, .1):
            air.box((s*.03, .143 if z > -.1 else .13, z*.7), (.03, .012, .04), steel)
        air.box((s*.055, -.045, .02), (.05, .035, .16), dark_olive)

rotor = Kit("Rotor")                                     # origin on the hub
for turn in (0, pi/2):
    if low:                                              # one bar for each pair of blades
        rotor.box((0, .012, 0), (.265, .005, .026), black, (0, turn, 0))
        continue
    for s in (-1, 1):
        c, q = cos(turn), sin(turn)
        rotor.box((s*.07*c, .012, -s*.07*q), (.125, .005, .024), black, (.25*s, turn, 0))
if not low:
    rotor.rod((0, 0, 0), (0, .024, 0), .02, bright, 6)

pad = Kit("Pad")                                         # six places in two rows
pad.box((0, -.09, 0), (2.8, .3, 4.1), "Concrete")
for x in (-.64, .64):
    for z in (-1.28, 0, 1.28):
        n = 10 if low else 20
        for r, w, tint in ((.52, .05, white), (.17, .17, teal)):
            pts = [(x+k*cos(2*pi*i/n), .063+(.001 if r < .3 else 0), z+k*sin(2*pi*i/n)) for k in (r-w, r) for i in range(n)]
            pad.add(pts, [(i, i+n, (i+1) % n+n, (i+1) % n)[::-1] for i in range(n)], tint, .06)
for s in (-1, 1):
    for z in (-1.95, -.64, .64, 1.95):
        pad.rod((s*1.3, .06, z), (s*1.3, .1, z), .04, "PadLight", 6)
    pad.box((0, .064, s*1.98), (2.3, .004, .05), ochre)
# Charging cabinets behind the pad and sandbags around them.
for z in (-.9, .1):
    pad.box((1.62, .26, z), (.3, .64, .62), olive)
    pad.box((1.62, .6, z), (.36, .05, .7), dark_olive)
    pad.box((1.462, .3, z), (.02, .4, .5), sand)
    pad.box((1.45, .44, z+.12), (.012, .05, .16), "PadLight")
    pad.box((1.42, .03, z), (.1, .07, .06), black)
for row in range(1 if low else 3):
    count = 4 if low else 8
    for i in range(count):
        h, step = (.42 if low else .14), 2.3/count
        pad.box((1.93+rng.uniform(-.01, .01), -.03+h*(row+.5), -1.55+step*(i+.5)+(0 if low or row % 2 else .05)), (.24, h*1.05, step*.97), sack, (0, rng.uniform(-.06, .06), 0), .86)
pad.rod((1.62, -.1, 1.2), (1.62, 1.35, 1.2), .022, steel, 6)
sock = (((0, .055), (.3, .045), (.58, .03)))
for i, tint in enumerate((ochre, white)):
    (a, ra), (b, rb) = sock[i], sock[i+1]
    pad.rod((1.62-a, 1.3-a*.18, 1.2), (1.62-b, 1.3-b*.18, 1.2), ra, tint, 8, rb)

for i, kit in enumerate((air, rotor, pad)):
    kit.build(i*6)
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
print({m.name: sum(len(p.vertices)-2 for p in m.polygons) for m in bpy.data.meshes})
