"""Machine territory: the Foundry, Heap, Cortex and Stripper on one slab.
Blender 4.5, one unit is one map unit, ground Z=0. Game +Z is Blender -Y.
Everything is bare metal, stolen plant and desktop parts. Named nodes move:
FoundryArm, FoundryPress, CortexRing, DrumA, DrumB.
"""
from math import cos, sin, pi
import argparse
from pathlib import Path
from random import Random
import sys

import bpy
from mathutils import Euler, Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
low = args.lod == 1
bpy.ops.wm.read_factory_settings(use_empty=True)
rng = Random(2028)

PAINT = {
    "Slab": ((.105, .1, .092), .05, .93), "Aluminium": ((.46, .48, .5), .72, .4),
    "Iron": ((.075, .082, .09), .5, .6), "Board": ((.02, .1, .07), .1, .62),
    "Beige case": ((.45, .41, .31), .05, .7), "Stolen ochre": ((.6, .3, .04), .3, .56),
    "Cable": ((.028, .024, .034), .05, .7), "Copper": ((.52, .2, .08), .8, .38),
}
LIGHTS = ("Foundry light", "Heap light", "Cortex light", "Stripper light")
materials = {}
for name, (tint, metal, rough) in PAINT.items():
    m = materials[name] = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (*tint, 1)
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
for name in LIGHTS:
    m = materials[name] = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (.05, .03, .08, 1)
    bs.inputs["Emission Color"].default_value = (.61, .23, 1, 1)
    bs.inputs["Emission Strength"].default_value = 1


class Part:
    """One node. Its faces are grouped by material, relative to its pivot."""
    def __init__(self, name, pivot=(0, 0, 0)):
        self.name, self.pivot, self.batches = name, Vector(pivot), {}

    def solid(self, mat, verts, faces):
        v, f = self.batches.setdefault(mat, ([], []))
        n = len(v)
        v.extend(Vector(p) - self.pivot for p in verts)
        f.extend(tuple(i + n for i in face) for face in faces)

    def box(self, mat, at, size, turn=(0, 0, 0)):
        r = Euler(turn).to_matrix()
        x, y, z = (s/2 for s in size)
        pts = [Vector(at) + r @ Vector((a*x, b*y, c*z)) for c in (-1, 1) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        self.solid(mat, pts, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])

    def rod(self, mat, a, b, r, n=8, top=None):
        a, b = Vector(a), Vector(b)
        q = (b - a).to_track_quat("Z", "Y").to_matrix()
        n = max(5, n*2//3) if low else n
        ring = lambda c, k: [c + q @ Vector((k*cos(2*pi*i/n), k*sin(2*pi*i/n), 0)) for i in range(n)]
        self.solid(mat, ring(a, r) + ring(b, r if top is None else top),
                   [tuple(range(n))[::-1], tuple(range(n, 2*n))] + [(i, (i+1) % n, n+(i+1) % n, n+i) for i in range(n)])

    def cable(self, points, r=.05, mat="Cable"):
        for a, b in zip(points, points[1:]):
            self.rod(mat, a, b, r, 5)

    def build(self):
        node = bpy.data.objects.new(self.name, None)
        node.location = self.pivot
        bpy.context.scene.collection.objects.link(node)
        for mat, (verts, faces) in self.batches.items():
            mesh = bpy.data.meshes.new(self.name + " " + mat)
            mesh.from_pydata(verts, [], faces)
            mesh.materials.append(materials[mat])
            mesh.validate()
            obj = bpy.data.objects.new(mesh.name, mesh)
            obj.parent = node
            bpy.context.scene.collection.objects.link(obj)


def tower_pc(p, at, turn, scale=1):
    # A desktop case with its side off: the board and one card are showing.
    r, at = Euler(turn).to_matrix(), Vector(at)
    put = lambda mat, o, s: p.box(mat, at + r @ (Vector(o)*scale), [k*scale for k in s], turn)
    put(rng.choice(("Beige case", "Iron", "Aluminium")), (0, 0, 0), (.3, .62, .62))
    if not low:
        put("Board", (.155, .02, .02), (.02, .5, .5))
        put("Copper", (.18, .05, -.08), (.05, .36, .07))


ground = Part("Compound")
ground.box("Slab", (0, 0, .03), (15, 11.6, .14))
for x in (-7.2, 7.2):
    for i in range(3 if low else 6):
        y = -5.3 + i*10.6/(2 if low else 5)
        ground.rod("Iron", (x, y, .1), (x, y, 1.25), .055, 6)
    for z in (.62, 1.16):
        ground.cable([(x, -5.3, z), (x, 5.3, z)], .025)

# The Foundry: a stolen gantry over a belt of unfinished Spindles.
f = Part("Foundry")
fx, fy = -3.9, -2.7
for x in (-2.5, 2.5):
    for y in (-1.3, 1.3):
        f.box("Stolen ochre", (fx+x, fy+y, 1.65), (.24, .24, 3.1))
    f.box("Stolen ochre", (fx+x, fy, 3.25), (.3, 3, .28))
for y in (-1.3, 1.3):
    f.box("Iron", (fx, fy+y, 3.42), (5.6, .22, .24))
for x in (-1.6, -.4, .8, 2):
    f.box("Aluminium", (fx+x, fy, 3.58), (.9, 2.9, .05), (0, .07 if x > 0 else -.05, 0))
f.box("Iron", (fx, fy, .46), (6.2, 1.1, .2))
for i in range(5 if low else 13):
    x = fx - 2.9 + i*5.8/(4 if low else 12)
    f.rod("Aluminium", (x, fy-.5, .58), (x, fy+.5, .58), .06, 6)
for i, x in enumerate((-2.2, -.2, 2.1)):
    f.box("Aluminium", (fx+x, fy, .86), (.8, .42, .22))
    for leg in range(2 + 2*i):
        a = (-1 if leg % 2 else 1)
        k = fx + x - .28 + .56*(leg//2 % 2)
        f.rod("Iron", (k, fy+a*.2, .9), (k + (.12 if leg > 3 else 0), fy+a*.46, 1.12), .045, 5)
for x in (-1.9, 0, 1.9):
    f.box("Foundry light", (fx+x, fy-1.44, 3.3), (.7, .05, .12))
f.cable([(fx+2.6, fy+1.3, 3.3), (fx+3, fy+2, 1.4), (fx+3.1, fy+3, .2)], .07)
arm = Part("FoundryArm", (fx-1.2, fy+1.02, .1))
ax, ay, az = arm.pivot
arm.rod("Stolen ochre", (ax, ay, az), (ax, ay, az+.75), .3, 10, .2)
arm.box("Stolen ochre", (ax+.05, ay-.12, az+1.2), (.24, .24, 1.1), (.24, 0, 0))
arm.box("Iron", (ax+.05, ay-.6, az+1.62), (.19, 1, .19), (.38, 0, 0))
arm.rod("Copper", (ax+.05, ay-1, az+1.4), (ax+.05, ay-1.02, az+1.02), .06, 6, .02)
press = Part("FoundryPress", (fx+.9, fy, 2.7))
press.rod("Aluminium", (fx+.9, fy, 2.2), (fx+.9, fy, 3.35), .11, 8)
press.box("Iron", (fx+.9, fy, 2.12), (.95, .8, .3))

# The Heap: a mound of running desktops. The outline narrows as it rises.
h = Part("Heap")
hx, hy = -3.9, 2.9
layers = ((2.5, 1.75, 0), (1.9, 1.25, .62), (1.2, .8, 1.22), (.5, .4, 1.8))
for rx, ry, z in layers:
    h.box("Iron", (hx, hy, z+.3), (rx*1.45, ry*1.35, .6))
    n = int((9 if low else 19)*rx/2.5)
    for i in range(n):
        a = 2*pi*(i + rng.random()*.5)/n
        tower_pc(h, (hx+rx*cos(a), hy+ry*sin(a), z+.42), (rng.uniform(-.25, .25), rng.uniform(-.25, .25), a+rng.uniform(-.4, .4)), rng.uniform(.95, 1.25))
heap_lights = []
for i in range(6):
    a = -pi*(i+.5)/6
    heap_lights.append((hx+2.25*cos(a), hy+1.62*sin(a), 1.16))
for x in (-.8, .9):
    h.cable([(hx+x, hy-.4, 2.1), (hx+x*2.4, hy-1.9, .8), (hx+x*3, hy-2.5, .14)], .05)

# The Cortex: one mind in a tower of stacked racks, fed by thick bundles.
c = Part("Cortex")
cx, cy = 3.8, 2.5
for i in range(4):
    r, z = 1.55 - .26*i, .1 + 1.28*i
    c.rod("Iron", (cx, cy, z), (cx, cy, z+1.12), r, 9, r-.1)
    c.rod("Cortex light", (cx, cy, z+1.12), (cx, cy, z+1.28), r-.16, 9)
    for k in range(5 if low else 9):
        a = 2*pi*k/(5 if low else 9) + i*.3
        c.box("Aluminium", (cx+(r+.02)*cos(a), cy+(r+.02)*sin(a), z+.58), (.12, .5, .92), (0, -.09, a))
c.rod("Aluminium", (cx, cy, 5.22), (cx, cy, 6.5), .09, 6, .03)
c.rod("Copper", (cx, cy, 5.8), (cx, cy, 5.88), .42, 9)
for k in range(5 if low else 8):
    a = 2*pi*k/(5 if low else 8) + .2
    d = Vector((cos(a), sin(a), 0))
    c.cable([Vector((cx, cy, 2.5)) + d*1.1, Vector((cx, cy, .9)) + d*2, Vector((cx, cy, .13)) + d*2.45], .09)
ring = Part("CortexRing", (cx, cy, 4.35))
for k in range(6):
    a = 2*pi*k/6
    ring.box("Aluminium", (cx+1.42*cos(a), cy+1.42*sin(a), 4.35), (.2, 1.42, .13), (0, 0, a))
    if k % 2 == 0:
        ring.box("Iron", (cx+1.56*cos(a), cy+1.56*sin(a), 4.35), (.34, .5, .44), (0, 0, a))
        ring.box("Cortex light", (cx+1.75*cos(a), cy+1.75*sin(a), 4.35), (.04, .3, .18), (0, 0, a))

# The Stripper: two toothed drums under a hopper cut from a car carrier.
s = Part("Stripper")
sx, sy = 3.8, -2.9
for y in (-1.05, 1.05):
    s.box("Stolen ochre", (sx, sy+y, .95), (2.7, .2, 1.7))
for x, t in ((-1.45, -.5), (1.45, .5)):
    s.box("Aluminium", (sx+x, sy, 2.28), (.09, 2.3, 1.25), (0, t, 0))
s.box("Iron", (sx+2.3, sy, .72), (2.3, .8, .12), (0, -.32, 0))
s.box("Iron", (sx-1.75, sy+.3, .6), (.7, 1.1, .95))
s.rod("Iron", (sx-1.75, sy+.3, 1.05), (sx-1.75, sy+.3, 2.5), .1, 7)
s.box("Stripper light", (sx, sy-1.17, 1.52), (1.9, .05, .12))
for i in range(6 if low else 16):
    a, r = rng.random()*2*pi, rng.random()*.72
    s.box(rng.choice(("Board", "Copper", "Aluminium", "Beige case")), (sx-1.1+r*cos(a)*1.5, sy-1.95+r*sin(a)*.8, .17+.12*rng.random()),
          (.4, .28, .08), (rng.uniform(-.4, .4), rng.uniform(-.4, .4), a))
drums = []
for name, x in (("DrumA", -.46), ("DrumB", .46)):
    d = Part(name, (sx+x, sy, 1.72))
    d.rod("Iron", (sx+x, sy-.92, 1.72), (sx+x, sy+.92, 1.72), .27, 9)
    for i in range(4 if low else 8):
        a, y = i*2.4, -.8 + 1.6*i/(3 if low else 7)
        d.box("Aluminium", (sx+x+.3*cos(a), sy+y, 1.72+.3*sin(a)), (.2, .13, .13), (0, -a, 0))
    drums.append(d)

parts = [ground, f, arm, press, h, c, ring, s, *drums]
for i, at in enumerate(heap_lights):
    p = Part(f"HeapLight_{i}", at)
    p.box("Heap light", at, (.3, .3, .1))
    p.box("Iron", (at[0], at[1], at[2]-.12), (.36, .36, .14))
    parts.append(p)
for p in parts:
    p.build()
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
print("triangles", sum(len(m.polygons) and sum(len(q.vertices)-2 for q in m.polygons) for m in bpy.data.meshes), "meshes", len(bpy.data.meshes))
