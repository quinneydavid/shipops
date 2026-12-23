"""The moving front line: sandbag bays, searchlight mast, machine barricade,
relay spire, contested ground, drone and drone roost.
Blender 4.5, one unit is one map unit, ground Z=0. Game +Z is Blender -Y.
Human parts face -X and machine parts face +X. Both barricades leave a gap at
Y=0, where the defenders walk through. The roots form a catalogue. The game
places instances of each, so every kit is at most a painted and a lit mesh.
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
rng = Random(612)

sack, olive, steel, timber = (.33, .27, .165), (.085, .095, .05), (.2, .21, .21), (.17, .11, .06)
cloth, white, dark = (.03, .42, .36), (.7, .72, .68), (.03, .032, .034)
bare, iron, board, beige, copper = (.4, .41, .43), (.07, .075, .085), (.02, .11, .07), (.42, .38, .28), (.45, .18, .08)
violet, amber = (.2, .07, .36), (.62, .3, .03)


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
LAMPS = {"Search lamp": material("Search lamp", (.86, .94, 1)), "Machine lamp": material("Machine lamp", (.61, .23, 1)),
         "Contest lamp": material("Contest lamp", (1, .5, .06)), "Drone lamp": material("Drone lamp", (.61, .23, 1))}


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


works = Kit("Works")          # two sandbag bays with a firing step
for s in (-1, 1):
    count, rows = (2, 2) if low else (4, 4)
    for row in range(rows):
        step, h = .78/count, .46/rows
        for i in range(count):
            works.box((-.02+.02*row, s*(.52+step*(i+.5)), h*(row+.5)-.02), (.34-.03*row, step*.97, h*1.04), sack,
                      (0, 0, rng.uniform(-.08, .08)), .86)
    works.box((.36, s*.9, .025), (.34, .76, .07), timber)
    works.box((-.02, s*.9, .47), (.3, .36, .05), olive)
    works.rod((-.02, s*1.22, .3), (-.02, s*1.22, .78), .022, steel, 5)
for i in range(0 if low else 5):
    works.box((.3+.03*(i % 2), .62+.12*i, .1), (.1, .09, .09), olive)

mast = Kit("Mast")            # searchlight tower that also carries the colours
for a, b in ((-.2, -.2), (.2, -.2), (.2, .2), (-.2, .2)):
    mast.rod((a, b, -.1), (a*.42, b*.42, 1.95), .03, steel, 5)
for i in range(1 if low else 4):
    z = .35+.42*i
    k = 1-.58*(z+.1)/2.05
    for s in (-1, 1):
        mast.rod((-.2*k, s*.2*k, z), (.2*k, s*.2*k, z+.36), .014, steel, 4)
        mast.rod((s*.2*k, -.2*k, z), (s*.2*k, .2*k, z+.36), .014, steel, 4)
mast.box((0, 0, 1.97), (.36, .36, .05), olive)
mast.box((.02, 0, .1), (.5, .5, .16), sack, (0, 0, .1), .85)
mast.rod((.14, .14, 1.95), (.14, .14, 3.35), .02, steel, 5)
wave = 2 if low else 6        # both sides of the cloth, so it reads from anywhere
pts = [(.14, .16+.92*i/wave, z+.03*sin(2.6*i/wave*pi)) for z in (2.72, 3.3) for i in range(wave+1)]
pts = [(x+.05*sin(3*(y-.16)*pi), y, z) for x, y, z in pts]
n = wave+1
faces = [(i, i+1, n+i+1, n+i) for i in range(wave)]
mast.add(pts, faces, cloth, .05)
mast.add([(x+.012, y, z) for x, y, z in pts], [f[::-1] for f in faces], cloth, .05)
stripe = [(x+d, y, 2.95+.12*(k-.5)*2) for d in (-.008, .02) for k in (0, 1) for x, y, z in pts[:n]]
mast.add(stripe, [(i, i+1, n+i+1, n+i) for i in range(wave)] + [(2*n+n+i, 2*n+n+i+1, 2*n+i+1, 2*n+i) for i in range(wave)], white, .04)

head = Kit("SearchHead")      # pivots on the mast. The beam leaves along -X
head.rod((.14, 0, .2), (-.14, 0, .2), .13, olive, 10, .16)
head.rod((-.14, 0, .2), (-.15, 0, .2), .145, "Search lamp", 10)
head.rod((0, 0, 0), (0, 0, .1), .05, steel, 6)
for s in (-1, 1):
    head.box((0, s*.17, .13), (.06, .025, .24), steel)

scrap = Kit("Scrap")          # machine barricade: racks, dead PCs and cable
for s in (-1, 1):
    scrap.box((0, s*.9, .2), (.24, .74, .42), iron, (0, .1, 0))
    for i in range(2 if low else 4):
        y = s*(.62+(.5 if low else .19)*i)
        scrap.box((.15, y, .22+.05*(i % 2)), (.1, .15, .3), rng.choice((beige, bare, board)), (rng.uniform(-.2, .2), .16, 0))
    scrap.box((-.03, s*.9, .47), (.3, .5, .12), bare, (.06*s, .12, .1*s))
    for i in range(1 if low else 3):
        scrap.rod((.05, s*(.66+.22*i), .42), (.42, s*(.6+.26*i), .72), .018, iron, 4, .004)
    scrap.box((.135, s*.9, .4), (.03, .42, .05), "Machine lamp")
    if not low:
        scrap.rod((-.1, s*.7, .5), (-.42, s*.84, .02), .025, dark, 5)
        scrap.rod((-.1, s*1.05, .5), (-.36, s*1.12, .02), .025, copper, 5)

spire = Kit("Spire")          # stacked server racks with a stolen antenna
for i in range(3):
    spire.box((0, 0, .3+.56*i), (.42-.07*i, .42-.07*i, .58), (iron, bare, iron)[i], (0, 0, .2*i))
    spire.box((.2-.032*i, .04*i, .34+.56*i), (.05, .2, .07), "Machine lamp", (0, 0, .2*i))
spire.rod((0, 0, 1.7), (.03, 0, 3.1), .035, bare, 5, .012)
for i in range(2 if low else 4):
    z = 2.05+.95*i/(1 if low else 3)
    spire.box((.01, 0, z), (.03, .9-.42*(z-2.05), .03), copper)
spire.rod((.03, 0, 3.02), (.03, 0, 3.16), .06, "Machine lamp", 6)
for s in (-1, 1):
    spire.rod((0, s*.12, 1.2), (-.1, s*.42, .02), .03, dark, 5)
# A torn violet pennant answers the colours on the human mast.
rag = [(.03, .02, 2.98), (.03, .74, 2.86), (.05, .55, 2.66), (.03, .7, 2.5), (.03, .02, 2.52)]
spire.add(rag, [(0, 1, 2, 3, 4)], violet, .05)
spire.add([(x+.012, y, z) for x, y, z in rag], [(4, 3, 2, 1, 0)], violet, .05)

contest = Kit("Contest")      # the same ground, wanted by both sides
for sx, tint in ((1, sack), (-1, iron)):
    for sy in (-1, 1):
        for i in range(1 if low else 3):
            w = .54 if low else .19
            contest.box((sx*.86, sy*(.79 if low else .6+.19*i), .13), (.24, w, .28), tint, (0, 0, rng.uniform(-.12, .12)), .84)
contest.rod((0, -1.12, -.1), (0, -1.12, 1.7), .035, steel, 6)
contest.box((0, -1.12, .05), (.3, .3, .2), dark, (0, 0, .4), .8)
for z, tint in ((1.42, amber), (1.18, dark), (.94, amber)):
    contest.box((0, -1.12, z), (.1, .1, .22), tint)
contest.rod((0, -1.12, 1.68), (0, -1.12, 1.86), .1, "Contest lamp", 8, .07)

drone = Kit("Drone")          # four case fans bolted to a graphics card
drone.box((0, 0, .09), (.32, .13, .05), iron)
if not low:
    drone.box((.02, 0, .125), (.24, .1, .025), board)
for a in (-1, 1):
    drone.box((.14*a, 0, .1), (.03, .3, .018), bare)
    for b in (-1, 1):
        x, y = .15*a, .14*b
        drone.rod((x, y, .085), (x, y, .115), .082, dark, 6 if low else 10)
        if not low:
            drone.box((x, y, .122), (.145, .022, .006), bare, (.12, 0, .6*a*b))
            drone.box((x, y, .122), (.022, .145, .006), bare, (0, .12, .6*a*b))
drone.box((-.17, 0, .085), (.02, .08, .035), "Drone lamp")
if not low:
    for b in (-1, 1):
        drone.box((0, .07*b, .035), (.26, .012, .012), bare)
        for a in (-1, 1):
            drone.rod((.09*a, .05*b, .07), (.11*a, .07*b, .035), .008, bare, 4)

roost = Kit("Roost")          # landing rails above the Foundry roof
for y in (-1.16, -.58, 0, .58, 1.16):
    roost.box((0, y, .32), (5.1, .2, .04), iron)
for x in (-2.4, 0, 2.4):
    roost.box((x, 0, .275), (.1, 2.7, .06), bare)
    for s in (-1, 1):
        roost.rod((x, s*1.28, 0), (x, s*1.28, .28), .045, bare, 5)

for i, kit in enumerate((works, mast, head, scrap, spire, contest, drone, roost)):
    kit.build(i*7)
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
print({m.name: sum(len(p.vertices)-2 for p in m.polygons) for m in bpy.data.meshes})
