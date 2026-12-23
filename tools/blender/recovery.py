"""The recovery crane that turns a flatbed into a salvage truck, and a bundle
of cut scrap. Blender 4.5, in the metres of carrier.py, ground Z=0, forward -Y.
The mast stands between cab and bed. Boom points forward and is one metre long,
so the game can stretch it. Every root is at its own pivot.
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
rng = Random(91)

ochre, olive, steel, dark = (.5, .27, .025), (.085, .095, .05), (.2, .21, .21), (.03, .032, .034)
rust, char, bare, copper = (.17, .07, .035), (.035, .03, .028), (.33, .34, .35), (.4, .15, .06)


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
LAMPS = {"Beacon": material("Beacon", (1, .42, .02))}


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



mast = Kit("Mast")            # origin on the deck, on the turning axis
mast.rod((0, 0, 0), (0, 0, .28), .42, dark, 12)
mast.box((0, 0, .95), (.42, .5, 1.4), ochre, (0, 0, 0), .8)
mast.box((0, .36, .7), (.55, .3, .5), dark)
mast.rod((-.34, .4, .72), (.34, .4, .72), .17, bare, 9)
for s in (-1, 1):
    mast.box((.24*s, 0, 1.7), (.07, .4, .36), ochre)
    if not low:
        mast.rod((.3*s, .1, .4), (.3*s, .1, 1.4), .03, bare, 5)
mast.box((0, 0, .45), (.46, .54, .1), dark)

boom = Kit("Boom")            # one metre of box girder, forward from the pin
boom.box((0, -.5, 0), (.24, 1, .28), ochre)
boom.box((0, -.5, -.16), (.16, 1, .05), dark)
if not low:
    for i in range(5):
        boom.box((0, -.1-.2*i, .145), (.25, .05, .012), dark)

tip = Kit("Tip")              # sheave head, keeps its size when the boom stretches
tip.box((0, -.05, 0), (.32, .34, .36), dark)
tip.rod((-.12, -.18, -.04), (.12, -.18, -.04), .17, bare, 10)

hook = Kit("Hook")            # hangs below its origin
hook.box((0, 0, -.12), (.24, .2, .24), ochre)
hook.rod((0, 0, -.24), (0, 0, -.42), .05, bare, 6)
hook.box((0, -.08, -.46), (.08, .26, .08), bare)
hook.box((0, -.18, -.36), (.08, .07, .2), bare)

kit = Kit("Rack")             # fixed to the truck: bottles, side racks, beacon bar
for s in (-1, 1):
    kit.box((1.12*s, 1.3, 1.75), (.06, 3.7, .06), ochre)
    for i in range(2 if low else 4):
        kit.box((1.12*s, -.4+3.4*i/(1 if low else 3), 1.62), (.07, .09, .3), steel)
for i in range(2):
    kit.rod((-.92+.24*i, -.62, 1.5), (-.92+.24*i, -.62, 2.75), .11, (.05, .12, .2) if i else rust, 8)
kit.box((0, -1.35, 3.3), (1.5, .16, .08), dark)
for s in (-1, 1):
    kit.rod((.56*s, -1.35, 3.34), (.56*s, -1.35, 3.52), .11, "Beacon", 7, .08)

scrap = Kit("Scrap")          # half of a burned truck, cut and strapped
scrap.box((0, 0, .12), (1.7, 2.1, .16), char, (0, 0, .04))
for i in range(6 if low else 15):
    x, y = rng.uniform(-.6, .6), rng.uniform(-.75, .75)
    scrap.box((x, y, .3+.45*rng.random()), (rng.uniform(.3, 1.1), rng.uniform(.25, 1), rng.uniform(.05, .22)),
              rng.choice((char, char, rust, rust, bare)), (rng.uniform(-.5, .5), rng.uniform(-.5, .5), rng.uniform(-1.5, 1.5)))
for i in range(2 if low else 4):
    x = rng.uniform(-.5, .5)
    scrap.rod((x, -.9, .35), (x+rng.uniform(-.4, .4), .9, .6), .05, rust, 5)
scrap.rod((-.5, -.6, .55), (-.28, -.62, .55), .42, dark, 7 if low else 12)
scrap.rod((.3, .6, .5), (.54, .56, .56), .42, dark, 7 if low else 12)

for i, k in enumerate((mast, boom, tip, hook, kit, scrap)):
    k.build(i*8)
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
print({m.name: sum(len(p.vertices)-2 for p in m.polygons) for m in bpy.data.meshes})
