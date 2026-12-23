"""A field kitchen, brazier, card table and seats for a quiet evening, and the
work lamp of the night mechanic. Blender 4.5, metres, ground Z=0. Game +Z is
Blender -Y. The seats and the fire match SPOTS in evening.js. The roots form a
catalogue. The game places instances of each part.
"""
from math import cos, sin, pi
import argparse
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
rng = Random(77)

sack, olive, steel, timber = (.33, .27, .165), (.085, .095, .05), (.2, .21, .21), (.19, .12, .065)
rust, soot, white, dark = (.2, .085, .04), (.03, .028, .026), (.7, .7, .62), (.03, .032, .034)
drab, red, ochre = (.14, .13, .075), (.38, .03, .02), (.55, .3, .03)


def material(name, glow=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes["Principled BSDF"]
    if glow:
        bs.inputs["Base Color"].default_value = (.05, .05, .05, 1)
        bs.inputs["Emission Color"].default_value = (*glow, 1)
        bs.inputs["Emission Strength"].default_value = 1
        return m
    colour = m.node_tree.nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "Color"
    m.node_tree.links.new(colour.outputs["Color"], bs.inputs["Base Color"])
    bs.inputs["Metallic"].default_value = .12
    bs.inputs["Roughness"].default_value = .8
    return m


PAINT = material("Frontline")
LAMPS = {"Ember": material("Ember", (1, .32, .05)), "Work light": material("Work light", (1, .82, .5))}


class Kit:
    def __init__(self, name):
        self.name, self.parts = name, {}

    def add(self, verts, faces, tint, wear=.16):
        lamp = tint if isinstance(tint, str) else None
        v, f, c = self.parts.setdefault(lamp, ([], [], []))
        n = len(v)
        v += [tuple(p) for p in verts]
        for face in faces:
            k = 1 + rng.uniform(-wear, wear)
            f.append(tuple(i+n for i in face))
            c.append((1, 1, 1) if lamp else tuple(min(1, x*k) for x in tint))

    def box(self, at, size, tint, turn=(0, 0, 0), taper=1):
        r, (sx, sy, sz) = Euler(turn).to_matrix(), size
        pts = [Vector(at) + r @ Vector((a*sx/2*(taper if c > 0 else 1), b*sy/2*(taper if c > 0 else 1), c*sz/2))
               for c in (-1, 1) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        self.add(pts, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], tint)

    def rod(self, a, b, r, tint, n=7, top=None):
        a, b = Vector(a), Vector(b)
        q, top = (b-a).to_track_quat("Z", "Y").to_matrix(), r if top is None else top
        n = max(4, n-2) if low else n
        ring = lambda c, k: [c + q @ Vector((k*cos(2*pi*i/n), k*sin(2*pi*i/n), 0)) for i in range(n)]
        self.add(ring(a, r)+ring(b, top), [tuple(range(n))[::-1], tuple(range(n, 2*n))] +
                 [(i, (i+1) % n, n+(i+1) % n, n+i) for i in range(n)], tint)

    def build(self, x):
        root = bpy.data.objects.new(self.name, None)
        root.location.x = x
        bpy.context.scene.collection.objects.link(root)
        for lamp, (v, f, c) in self.parts.items():
            mesh = bpy.data.meshes.new(self.name + (" lamp" if lamp else " body"))
            mesh.from_pydata(v, [], f)
            if not lamp:
                layer = mesh.color_attributes.new("Color", "FLOAT_COLOR", "CORNER")
                for poly, tint in zip(mesh.polygons, c):
                    for i in poly.loop_indices:
                        layer.data[i].color = (*tint, 1)
            mesh.materials.append(LAMPS[lamp] if lamp else PAINT)
            obj = bpy.data.objects.new(mesh.name, mesh)
            obj.parent = root
            bpy.context.scene.collection.objects.link(obj)



camp = Kit("Camp")


def crate(x, z, w, d, h, tint=olive, turn=0, base=0):
    camp.box((x, -z, base+h/2), (w, d, h), tint, (0, 0, turn))
    if not low:
        for s in (-1, 1):
            camp.box((x, -z, base+h*(.5+.3*s)), (w+.03, d+.03, .05), timber, (0, 0, turn))


# The fire: a cut drum on bricks, its firewood and two seats.
FIRE = (-1.6, -.4)
for a, b in ((-.17, -.17), (.17, -.17), (.17, .17), (-.17, .17)):
    camp.box((FIRE[0]+a, -FIRE[1]+b, .07), (.13, .2, .14), rust)
n = 7 if low else 14
sides = 6 if low else 12
for z0, z1, r in ((.14, .5, .33), (.5, .86, .335)):
    camp.rod((FIRE[0], -FIRE[1], z0), (FIRE[0], -FIRE[1], z1), r, rust, n)
if not low:
    for z in (.16, .5, .85):
        camp.rod((FIRE[0], -FIRE[1], z-.02), (FIRE[0], -FIRE[1], z+.02), .352, soot, n)
for i in range(2 if low else 9):
    camp.rod((-3.75+.16*(i % 3), 1.75, .08+.15*(i//3)), (-3.75+.16*(i % 3), 2.75, .08+.15*(i//3)), .075, timber, 5)
crate(-.33, -.4, .46, .62, .42)
crate(-1.6, -2.28, .66, .4, .42, drab, .06)

# Field kitchen on its trailer: two boilers, a hot plate and a flue.
camp.box((-6.4, .55, .62), (2.3, .78, .55), olive)
camp.box((-6.4, .55, .92), (2.42, .88, .05), steel)
camp.box((-6.4, .15, .36), (2.5, .09, .1), dark)
for s in (-1, 1):
    camp.rod((-6.4+.75*s, .1, .32), (-6.4+.75*s, .2, .32), .32, dark, sides)
    camp.rod((-6.4+.75*s, .9, .32), (-6.4+.75*s, 1, .32), .32, dark, sides)
for x, r, h in ((-7.05, .3, .3), (-6.3, .26, .36)):
    camp.rod((x, .55, .94), (x, .55, .94+h), r, steel, sides)
    camp.rod((x, .55, .94+h), (x, .55, .98+h), r*1.05, dark, sides, r*.7)
camp.rod((-5.5, .8, .9), (-5.5, .8, 2.3), .07, soot, 7)
camp.rod((-5.5, .8, 2.3), (-5.5, .8, 2.42), .13, soot, 7, .05)
if not low:
    for i in range(4):
        camp.rod((-5.8+.02*i, .42-.01*i, .95+.06*i), (-5.8+.02*i, .42-.01*i, 1+.06*i), .1, white, 9)
    camp.rod((-7.05, .3, 1.24), (-7.25, .1, 1.62), .018, steel, 5)
for i in range(1 if low else 3):
    camp.box((-8.15, .3+.42*i, .24), (.2, .34, .48), drab if i else ochre)
crate(-4.75, -2.3, .7, .46, .34, drab)
crate(-4.8, -2.28, .5, .4, .28, olive, .2, .34)

# Card table: an ammunition stack with a board, two seats and the hand in play.
crate(2.6, -.3, .74, .7, .5, drab)
camp.box((2.6, .3, .57), (.92, .86, .05), timber)
crate(1.33, -.3, .44, .56, .42)
crate(3.87, -.3, .44, .56, .42, drab)
for x, z, t in ((2.42, -.12, .3), (2.55, -.42, -.2), (2.7, -.2, .1), (2.82, -.48, .7), (2.6, -.3, -.5)):
    camp.box((x, -z, .605), (.13, .19, .012), white, (0, 0, t))
camp.rod((2.95, .02, .59), (2.95, .02, .7), .045, steel, 7)
camp.rod((2.28, .6, .59), (2.28, .6, .7), .045, red, 7)

# The rifle bench, a rack and the kit of whoever is off duty.
crate(6.3, -.9, .7, .46, .42)
crate(7.15, -.8, .5, .5, .3, drab, .1)
camp.box((7.15, .8, .31), (.34, .3, .02), white)
for i in range(1 if low else 2):
    camp.box((5.15, 1.72+.1*i, .32+.62*i), (1.1, .07, .07), timber)
for s in (-1, 1):
    camp.box((5.15+.5*s, 1.76, .5), (.07, .3, 1), timber)
for i in range(2 if low else 4):
    x = 4.82+(.44 if low else .22)*i
    camp.rod((x, 1.5, .02), (x, 1.68, 1.02), .026, dark, 5)
    camp.box((x, 1.52, .16), (.05, .12, .26), drab)
for x, z, r in ((.45, -2.2, .2), (4.0, -2.2, .22), (4.45, -2.25, .18)):
    camp.rod((x-.38, -z, r), (x+.38, -z, r), r, olive if x < 4.2 else sack, 6 if low else 9)
# Duckboards keep the feet out of the wet round the fire.
for i in range(3 if low else 10):
    step = 2.7/(3 if low else 10)
    camp.box((-1.6, -(.42+step*(i+.5)*.5), .025), (2.2, step*.36, .05), timber, (0, 0, rng.uniform(-.015, .015)))

ember = Kit("Ember")          # lit only while somebody keeps the fire
for i in range(4 if low else 9):
    a = 2.4*i
    ember.box((FIRE[0]+.17*cos(a), -FIRE[1]+.17*sin(a), .84+.03*(i % 3)), (.15, .13, .1), "Ember", (.3, .2, a))
for i in range(4 if low else 8):
    a = 2*pi*(i+.5)/(4 if low else 8)
    ember.box((FIRE[0]+.335*cos(a), -FIRE[1]+.335*sin(a), .33), (.05, .09, .09), "Ember", (0, 0, a))
ember.box((-6.4, .135, .62), (.5, .03, .1), "Ember")

flame = Kit("Flame")          # its base is on the coals, so it can stretch
for x, y, r, h, lean in ((0, 0, .15, .62, .02), (.1, .07, .09, .4, .07), (-.11, .03, .1, .46, -.06), (.01, -.12, .085, .36, .02)):
    flame.rod((x, y, 0), (x*1.1, y*1.1, h*.35), r*.7, "Ember", 6, r)
    flame.rod((x*1.1, y*1.1, h*.35), (x+lean, y, h), r, "Ember", 6, .008)

work = Kit("Worklight")       # a tripod lamp and an open tool chest
for i in range(3):
    a = 2*pi*i/3+.5
    work.rod((.42*cos(a), .42*sin(a), 0), (0, 0, 1.1), .022, steel, 4)
work.rod((0, 0, 1), (0, 0, 1.75), .025, steel, 5)
work.box((0, 0, 1.82), (.2, .46, .3), dark, (0, .35, 0))
work.box((.15, 0, 1.76), (.03, .38, .22), "Work light", (0, .35, 0))
work.box((.2, .75, .17), (.36, .62, .3), red)
work.box((.03, .75, .42), (.05, .62, .3), red, (0, -.25, 0))
if not low:
    for i in range(4):
        work.box((.2, .55+.13*i, .33), (.26, .04, .03), steel)

for i, kit in enumerate((camp, ember, flame, work)):
    kit.build(i*20)
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
print({m.name: sum(len(p.vertices)-2 for p in m.polygons) for m in bpy.data.meshes})
