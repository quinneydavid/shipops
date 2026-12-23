"""The old front line: wrecks, craters, tank traps, trench and burnt trees.
Blender 4.5, one unit is one map unit, ground Z=0. The roots sit side by side
as a catalogue. The game places instances of each. Everything here is still:
scenery tells what happened before, never what a reading says now.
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
rng = Random(2028)

# One vertex-coloured material, so an instance costs one draw call.
char, rust, olive = (.022, .02, .019), (.17, .066, .026), (.072, .078, .042)
bare, concrete, earth = (.3, .31, .32), (.105, .1, .09), (.105, .076, .052)
ash, sack, cable, glass = (.055, .05, .046), (.29, .235, .14), (.02, .018, .024), (.03, .04, .046)
mat = bpy.data.materials.new("Battlefield")
mat.use_nodes = True
bs = mat.node_tree.nodes["Principled BSDF"]
colour = mat.node_tree.nodes.new("ShaderNodeVertexColor")
colour.layer_name = "Color"
mat.node_tree.links.new(colour.outputs["Color"], bs.inputs["Base Color"])
bs.inputs["Metallic"].default_value = .12
bs.inputs["Roughness"].default_value = .86


class Kit:
    def __init__(self, name):
        self.name, self.v, self.f, self.c = name, [], [], []

    def add(self, verts, faces, tint, wear=.16):
        n = len(self.v)
        self.v += [tuple(p) for p in verts]
        for face in faces:
            k = 1 + rng.uniform(-wear, wear)
            self.f.append(tuple(i+n for i in face))
            self.c.append(tuple(min(1, x*k) for x in tint))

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
        mesh = bpy.data.meshes.new(self.name)
        mesh.from_pydata(self.v, [], self.f)
        layer = mesh.color_attributes.new("Color", "FLOAT_COLOR", "CORNER")
        for poly, tint in zip(mesh.polygons, self.c):
            for i in poly.loop_indices:
                layer.data[i].color = (*tint, 1)
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(self.name, mesh)
        obj.location.x = x
        bpy.context.scene.collection.objects.link(obj)


tank = Kit("WreckTank")       # burnt out, one track shed, turret knocked askew
tank.box((0, 0, .3), (1.9, .74, .34), char, (0, .05, 0), .88)
tank.box((-.12, 0, .5), (1.4, .82, .12), rust, (0, .05, 0))
for y in (-.47, .47):
    tank.box((0, y, .21), (1.86, .2, .3), char, (0, .05, 0), .92)
    for i in range(3 if low else 6):
        tank.rod((-.75+i*1.5/(2 if low else 5), y-.12, .16), (-.75+i*1.5/(2 if low else 5), y+.12, .16), .14, rust, 8)
tank.box((.12, .16, .74), (.82, .62, .28), olive, (.2, .16, .6), .74)
tank.rod((.4, .38, .78), (1.3, 1, .5), .05, char)
for i in range(3 if low else 7):
    tank.box((-1+i*.27, -.86-.08*(i % 2), .05), (.22, .26, .06), rust, (0, 0, rng.uniform(-.2, .2)))

spider = Kit("WreckSpindle")  # a fallen machine: rack body, legs folded
spider.box((0, 0, .27), (1.12, .52, .28), bare, (.24, -.1, 0))
spider.box((.1, -.03, .44), (.72, .42, .07), (.02, .085, .06), (.24, -.1, 0))
for s in (-1, 1):
    for i in range(3):
        x = -.42+.42*i
        knee = Vector((x*1.35+rng.uniform(-.1, .1), s*rng.uniform(.6, .76), rng.uniform(.16, .5)))
        spider.rod((x, s*.24, .3), knee, .045, char)
        spider.rod(knee, (knee.x+rng.uniform(-.15, .2), knee.y+s*.34, .03), .035, bare)
for i in range(2 if low else 5):
    spider.rod((-.5, -.1+.06*i, .3), (-.9-.05*i, -.4+.2*i, .03), .018, cable, 4)

crater = Kit("Crater")        # raised lip round a dark floor
n, rings = (9 if low else 14), ((.12, .3), (.62, .31), (1, .5), (1.34, .28), (1.8, -.3))
pts = []
for r, z in rings:
    for i in range(n):
        k = r*(1+rng.uniform(-.1, .1))
        pts.append((k*cos(2*pi*i/n), k*sin(2*pi*i/n), z+(rng.uniform(-.05, .06) if r > .8 else 0)))
crater.add(pts[:n], [tuple(range(n))], char)
for j in range(len(rings)-1):
    crater.add(pts[j*n:(j+2)*n], [(i, n+i, n+(i+1) % n, (i+1) % n) for i in range(n)], (char, ash, earth, earth)[j])

trap = Kit("TankTrap")        # welded steel hedgehog
for d in ((1, .5, .82), (-1, .55, .8), (.05, -1.1, .82)):
    e = Vector(d)*.47
    c = Vector((0, 0, .42))
    trap.rod(c-e, c+e, .065, rust, 5)

trench = Kit("Trench")        # sandbag breastwork with duckboards
for row in range(3):
    for i in range((5 if low else 8) - row % 2):
        step = 3/(5 if low else 8)
        trench.box((-1.5+step*(i+.5+.5*(row % 2)), .02*row, .1+.15*row), (step*.95, .34, .16), sack, (0, 0, rng.uniform(-.1, .1)), .82)
trench.box((0, -.55, .03), (2.9, .5, .05), earth)
for i in range(3 if low else 7):
    trench.box((-1.3+i*2.6/(2 if low else 6), -.55, .07), (.14, .56, .04), rust)
trench.rod((1.1, -.2, 0), (1.12, -.22, .95), .025, char, 5)

snag = Kit("BurntTree")
snag.rod((0, 0, -.1), (.08, .03, 1.5), .13, char, 7, .075)
snag.rod((.08, .03, 1.5), (.02, .14, 2.45), .075, char, 6, .015)
for z, a, l in ((.95, .5, .62), (1.35, 2.7, .55), (1.7, 4.4, .42), (1.95, 1.4, .3)):
    snag.rod((.05, .03, z), (.05+l*cos(a), .03+l*sin(a), z+l*.55), .04, char, 5, .01)

car = Kit("BurntCar")         # civilian estate, left where the road was cut
car.box((0, 0, .24), (1.24, .54, .2), rust, (0, 0, 0), .95)
car.box((-.08, 0, .42), (.7, .48, .2), char, (0, 0, 0), .78)
car.box((-.08, 0, .43), (.56, .5, .13), glass, (0, 0, 0), .82)
for x in (-.4, .4):
    for y in (-.27, .27):
        car.rod((x, y-.04, .12), (x, y+.04, .12), .12, char, 8)

pylon = Kit("Pylon")          # toppled transmission tower
for s in (-1, 1):
    for t in (-1, 1):
        pylon.rod((-2.6, s*.55, .5+t*.48), (2.4, s*.1, .22+t*.08), .035, bare, 4)
for i in range(4 if low else 8):
    k = i/(3 if low else 7)
    x, w = -2.6+5*k, .55-.45*k
    pylon.rod((x, -w, .5-.28*k-w*.85), (x+.35, w, .5-.28*k+w*.85), .022, bare, 4)
    pylon.rod((x, w, .5-.28*k-w*.85), (x+.35, -w, .5-.28*k+w*.85), .022, bare, 4)
pylon.rod((1.2, -1.1, .3), (1.3, 1.1, .42), .04, bare, 4)

for name, w, d, floors in (("RuinTower", 5, 4.4, 9), ("RuinBlock", 8, 4.8, 5), ("RuinStub", 5.6, 5, 3)):
    ruin = Kit(name)          # skyline: open floors, broken frame, no glass
    cols = 4 if name != "RuinBlock" else 5
    for i in range(floors):
        k = 1 if i < floors-2 else (.72 if i == floors-2 else .4)
        ruin.box((-w*(1-k)/2, 0, 1.3*i+.1), (w*k, d, .2), concrete, (0, .02*(i == floors-1), 0))
        for a in range(cols):
            x = -w/2+.2+a*(w-.4)/(cols-1)
            if x > w*(k-.5) or (i > 1 and rng.random() < .1):
                continue
            for y in (-d/2+.2, d/2-.2):
                ruin.box((x, y, 1.3*i+.75), (.28, .28, 1.12), concrete)
            if rng.random() < (.2 if low else .45):
                ruin.box((x+.5, -d/2+.12, 1.3*i+.6), (.8, .08, .82), ash)
    for i in range(3 if low else 8):
        ruin.box((rng.uniform(-w/2, w/2), -d/2-rng.uniform(.2, 1.1), .16), (.7, .5, .34), concrete, (rng.uniform(-.5, .5), rng.uniform(-.5, .5), rng.uniform(0, 3)))
    globals()[name] = ruin

for i, kit in enumerate((tank, spider, crater, trap, trench, snag, car, pylon, RuinTower, RuinBlock, RuinStub)):
    kit.build(i*9)
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
print({m.name: sum(len(p.vertices)-2 for p in m.polygons) for m in bpy.data.meshes})
