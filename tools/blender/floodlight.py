"""Floodlight mast, lamp frame and switchgear for the project compounds.
Blender 4.5, one unit is one map unit, ground Z=0. Game +Z is Blender -Y.
The roots form a catalogue. The game places instances of each, and turns the
lamp frame on its own pivot when the mast is hit.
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
rng = Random(2811)

concrete, olive, steel, dark = (.27, .27, .25), (.1, .115, .06), (.17, .18, .18), (.03, .032, .034)
amber = (.62, .33, .03)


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


PAINT = material("Floodlight")
LAMPS = {"Flood lamp": material("Flood lamp", (1, .84, .6))}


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


# The mast stands 1.1 m from two perimeter walls, so nothing at its foot is wider than .6 m.
mast = Kit("Floodmast")
mast.box((0, 0, .07), (.6, .6, .18), concrete, taper=.9)
foot, neck, top = .17, .085, 3.42
for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
    mast.rod((a*foot, b*foot, .12), (a*neck, b*neck, top), .026, steel, 5)
bays = 4 if low else 7
for i in range(bays):
    lo, hi = .2+(top-.25)*i/bays, .2+(top-.25)*(i+1)/bays
    p, q = (foot+(neck-foot)*(z-.12)/(top-.12) for z in (lo, hi))
    s = 1 if i % 2 else -1
    for a, b, c, d in ((-p*s, -p, q*s, -q), (p*s, p, -q*s, q), (-p, p*s, -q, -q*s), (p, -p*s, q, q*s)):
        mast.rod((a, b, lo), (c, d, hi), .013, steel, 4)
for z in (.5, .74):                               # hazard bands at eye height
    k = 2*(foot+(neck-foot)*(z-.12)/(top-.12))+.07
    mast.box((0, 0, z), (k, k, .12), amber if z < .6 else dark)
mast.box((0, 0, top), (.3, .3, .06), olive)
mast.rod((0, 0, top), (0, 0, 3.72), .05, steel, 7)
mast.rod((0, 0, 3.72), (0, 0, 4.06), .022, steel, 5)

# Two rows of lamps in one frame. They shine along +X from a pivot at the frame centre.
head = Kit("Floodhead")
for s in (-1, 1):
    head.box((.02, 0, s*.3), (.12, 1.5, .05), olive)
    head.box((.02, s*.74, 0), (.12, .05, .6), olive)
head.box((-.02, 0, 0), (.07, 1.44, .05), steel)
for row in (-1, 1):
    for i in range(4):
        y, z = -.54+.36*i, row*.145
        head.box((.05, y, z), (.16, .3, .235), dark)
        head.box((.137, y, z), (.02, .25, .19), "Flood lamp")
        if not low:
            for k in (-1, 0, 1):
                head.box((-.05, y+.08*k, z), (.05, .02, .2), steel)

# The switchgear that feeds the mast. The door faces +X.
cabinet = Kit("Switchgear")
cabinet.box((0, 0, .04), (.38, .5, .1), concrete)
cabinet.box((0, 0, .4), (.3, .42, .64), olive)
cabinet.box((0, 0, .74), (.36, .48, .05), dark)
cabinet.box((.155, 0, .57), (.012, .3, .1), amber)
for i in range(2 if low else 4):
    cabinet.box((.155, 0, .2+(.18 if low else .075)*i), (.014, .3, .03), dark)
cabinet.rod((-.02, .1, .74), (-.02, .1, .9), .03, steel, 6)

for i, kit in enumerate((mast, head, cabinet)):
    kit.build(i*4)
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
print({m.name: sum(len(p.vertices)-2 for p in m.polygons) for m in bpy.data.meshes})
