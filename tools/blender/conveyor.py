"""The end of a build line: a short conveyor out of the hall, a small overhead
crane, a scrap skip and a goods lift, plus one finished piece per platform and
the scorched piece a failed build leaves behind.
Blender 4.5, one unit is one map unit, ground at 0. Everything here is written
in game axes (X across, Y up, Z out of the hall wall) and turned on export.
The roots form a catalogue. The game places and moves them (conveyor.js).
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
rng = Random(417)

olive, dark_olive, steel, bright = (.13, .145, .075), (.07, .078, .042), (.16, .17, .175), (.36, .38, .39)
black, belt, ochre, concrete = (.018, .02, .022), (.03, .031, .033), (.62, .28, .025), (.24, .24, .22)
alloy, mint, blue, pane, amber, rust = (.52, .54, .55), (.12, .5, .37), (.05, .16, .36), (.2, .42, .66), (.68, .34, .05), (.2, .075, .03)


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


PAINT = material("Conveyor steel", .62, .3)
FLAT = {"Platform": material("Platform", .6, .2, (1, 1, 1)), "Conveyor shaft": material("Conveyor shaft", 1, 0, (.002, .002, .002)),
        "Conveyor lamp": material("Conveyor lamp", .5, 0, (.05, .05, .05), (1, .6, .15)),
        "Bay lamp": material("Bay lamp", .5, 0, (.4, .4, .36), (1, .8, .5))}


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

    def scorch(self):
        """Bend and burn everything built so far. One corner has caved in."""
        v, _, c = self.parts[None]
        for i, (x, y, z) in enumerate(v):
            key = Random(round(x*200)*7919 + round(y*200)*104729 + round(z*200))
            k = max(0, x+z)*y*6
            v[i] = (.92*x*(1-.55*k)+key.uniform(-.016, .016), max(0, y*(1-.95*k)+(key.uniform(-.012, .012) if y > .03 else 0)),
                    .92*z*(1-.45*k)+key.uniform(-.016, .016))
        for i, tint in enumerate(c):
            char, k = rng.choice(((.012, .011, .01),)*3 + ((.03, .026, .023), (.1, .04, .018))), .07
            c[i] = tuple(t*k + s*(1-k) for t, s in zip(tint, char))
        return self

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


# --- what stands still. Keep these in step with conveyor.js -------------------------------------------------------
BELT, END, MOUTH, RAIL = .40, 2.06, .5, 1.44            # belt height, belt end, tunnel mouth, crane rail
LIFT, PLATE = 3.0, (1.36, .94)                          # centre and size of the goods lift
BIN = (.84, 1.72)
line = Kit("Line")
# Two rows of worn concrete slabs under it all.
for x in (-.67, .67):
    for i in range(3):
        line.box((x, -.008, .64+1.275*i), (1.325, .044, 1.26), concrete)
# An armoured tunnel carries the belt through the wall.
line.box((0, .19, .22), (.84, .38, .56), concrete)
for s in (-1, 1):
    line.box((s*.37, .62, .22), (.1, .5, .56), olive)
    line.box((s*.37, .62, .51), (.12, .5, .03), ochre)
line.box((0, .91, .22), (.86, .1, .6), olive)
line.box((0, .62, -.01), (.64, .48, .02), black)
line.box((0, .905, .53), (.62, .07, .03), "Platform")
line.box((0, .5, -.17), (.66, .76, .3), dark_olive)        # reaches back to the hall wall
if not low:
    for i in range(4):
        line.box((-.27+.18*i, .97, .22), (.05, .03, .56), dark_olive)
    for s in (-1, 1):
        for y in (.46, .62, .78):
            line.rod((s*.42, y, .1), (s*.435, y, .1), .02, bright, 6)
            line.rod((s*.42, y, .38), (s*.435, y, .38), .02, bright, 6)
# The conveyor: side channels on trestles, a dark belt and a drum at the end.
line.box((0, BELT-.015, (END+.05)/2), (.46, .03, END-.05), belt)
for s in (-1, 1):
    line.box((s*.265, BELT-.03, (MOUTH+END)/2), (.05, .13, END-MOUTH), steel)
    line.box((s*.265, BELT+.045, (MOUTH+END)/2), (.03, .02, END-MOUTH), ochre)
    for z in (.95, 1.9) if low else (.72, 1.3, 1.9):
        line.box((s*.265, (BELT-.08)/2, z), (.05, BELT-.08, .06), steel)
        line.box((s*.265, .012, z), (.13, .03, .13), steel)
for z in (.95, 1.9) if low else (.72, 1.3, 1.9):
    line.box((0, .14, z), (.5, .035, .035), steel)
line.rod((-.24, BELT-.06, END), (.24, BELT-.06, END), .058, bright, 9)
line.box((-.36, .27, 1.86), (.15, .15, .24), olive)           # drive motor
line.rod((-.36, .27, 1.98), (-.36, .27, 2.08), .055, dark_olive, 8)
if not low:
    for i in range(9):
        line.rod((-.235, BELT-.1, .66+.155*i), (.235, BELT-.1, .66+.155*i), .022, bright, 6)
    line.box((-.36, .13, 1.86), (.1, .16, .14), steel)
# Four posts and two rails for the crane.
for s in (-1, 1):
    for z in (1.42, 3.7):
        line.box((s*1.2, RAIL/2-.03, z), (.075, RAIL-.06, .075), olive)
        line.box((s*1.2, .015, z), (.2, .035, .2), steel)
        if not low:
            line.box((s*1.2, .2, z), (.09, .22, .09), ochre)
            line.box((s*1.2, RAIL-.2, z+(.16 if z < 2 else -.16)), (.04, .42, .04), olive, (.75 if z < 2 else -.75, 0, 0))
    line.box((s*1.2, RAIL-.05, 2.56), (.1, .1, 2.42), ochre)
    line.box((s*1.2, RAIL+.006, 2.56), (.035, .02, 2.42), bright)
line.box((0, RAIL-.05, 3.74), (2.4, .08, .06), olive)
line.box((-1.2, RAIL+.12, 3.7), (.03, .22, .03), steel)
line.rod((-1.2, RAIL+.2, 3.7), (-1.2, RAIL+.3, 3.7), .05, "Conveyor lamp", 9)
for s in (-1, 1):
    line.box((s*1.11, RAIL-.13, 2.56), (.06, .035, .3), "Bay lamp")
line.box((1.29, .62, 3.66), (.1, .3, .2), olive)              # switch box, facing the yard
line.box((1.345, .68, 3.66), (.012, .06, .1), "Conveyor lamp")
# The goods lift: a curb around a dark shaft.
line.add([(x*PLATE[0]/2*1.02, .028, LIFT+z*PLATE[1]/2*1.02) for x, z in ((-1, -1), (-1, 1), (1, 1), (1, -1))], [(0, 1, 2, 3)], "Conveyor shaft")
for s in (-1, 1):
    line.box((s*(PLATE[0]/2+.06), .03, LIFT), (.1, .1, PLATE[1]+.22), concrete)
    line.box((0, .03, LIFT+s*(PLATE[1]/2+.06)), (PLATE[0]+.02, .1, .1), concrete)
    for i in range(3 if low else 7):
        w = (PLATE[0]-.1)/(3 if low else 7)
        line.box((-PLATE[0]/2+.05+w*(i+.5), .083, LIFT+s*(PLATE[1]/2+.06)), (w*.5, .008, .08), ochre)
# The scrap skip: open on top, sloped ends, ribs.
bx, bz = BIN
line.box((bx, .035, bz), (.4, .03, .54), dark_olive)
for s in (-1, 1):
    line.box((bx+s*.215, .22, bz), (.025, .4, .6), rust, (0, 0, -s*.08))
    line.box((bx, .22, bz+s*.29), (.42, .4, .025), rust, (s*.08, 0, 0))
    line.box((bx+s*.232, .42, bz), (.045, .035, .67), steel)
    line.box((bx, .42, bz+s*.312), (.5, .035, .045), steel)
    if not low:
        for z in (-.18, 0, .18):
            line.box((bx+s*.236, .22, bz+z), (.022, .36, .04), dark_olive, (0, 0, -s*.08))

# --- what moves ---------------------------------------------------------------------------------------------------
door = Kit("Door")                                       # hangs from the lintel
for i in range(3 if low else 6):
    h = .46/(3 if low else 6)
    door.box((0, -h*(i+.5), 0), (.64, h*.94, .02), steel)
cleats = Kit("Cleats")
for i in range(12):
    z = .12+.16*i
    if low:
        cleats.add([(-.215, .012, z+.015), (.215, .012, z+.015), (.215, .012, z-.015), (-.215, .012, z-.015)], [(0, 1, 2, 3)], (.07, .072, .075))
    else:
        cleats.box((0, .006, z), (.43, .014, .03), (.07, .072, .075))
bridge = Kit("Bridge")                                   # origin on top of the rails
for s in (-1, 1):
    bridge.box((0, .07, s*.075), (2.4, .09, .035), ochre)
    bridge.box((s*1.2, .055, 0), (.09, .08, .34), steel)
    if not low:
        for z in (-.12, .12):
            bridge.rod((s*1.165, .035, z), (s*1.235, .035, z), .035, bright, 8)
trolley = Kit("Trolley")
trolley.box((0, .14, 0), (.24, .07, .24), olive)
trolley.rod((-.1, .22, 0), (.1, .22, 0), .06, steel, 9)
if not low:
    trolley.box((.15, .2, 0), (.08, .12, .12), dark_olive)
rope = Kit("Rope")                                       # one unit long, the game sets its length
for s in (-1, 1):
    rope.box((s*.07, -.5, 0), (.012, 1, .012), black)
grab = Kit("Grab")                                       # origin where the top of the piece will be
grab.box((0, .075, 0), (.4, .05, .16), ochre)
grab.box((0, .035, 0), (.22, .04, .22), steel)
grab.box((0, .115, 0), (.2, .04, .08), steel)
for s in (-1, 1):
    grab.box((s*.2, -.02, 0), (.022, .2, .15), steel)
    if not low:
        grab.box((s*.215, -.06, 0), (.014, .07, .11), black)
plate = Kit("Plate")
plate.box((0, -.018, 0), (PLATE[0], .036, PLATE[1]), steel)
for x in (-.42, 0, .42):
    for z in (-.21, .21):
        plate.box((x, .001, z), (.38, .006, .38), (.1, .105, .108))
leaf = Kit("Leaf")                                       # closes half the shaft, grows from the curb
leaf.box((PLATE[0]/4, 0, 0), (PLATE[0]/2, .018, PLATE[1]), steel)
for i in range(2 if low else 4):
    leaf.box((PLATE[0]/2*(i+.5)/(2 if low else 4), .011, 0), (.05, .008, PLATE[1]*.94), ochre if i % 2 else dark_olive)
heap = Kit("Heap")                                       # broken pieces in the skip
for i in range(9 if low else 16):
    a, r = i*2.4, .115*((i+.5)/(9 if low else 16))**.5
    heap.box((r*cos(a), -.02+.02*(i % 3), 1.5*r*sin(a)), (rng.uniform(.09, .15), rng.uniform(.05, .1), rng.uniform(.09, .15)),
             rng.choice(((.02, .018, .017), (.045, .04, .036), (.1, .04, .018))), (rng.uniform(-.5, .5), a, rng.uniform(-.5, .5)))
heap.box((0, -.09, 0), (.36, .08, .5), (.02, .018, .016))


# --- one piece per platform, .36 square and .30 high ---------------------------------------------------------------
def mac(name):
    """A machined alloy tower in a round-bar frame, with a drilled front."""
    k = Kit(name)
    w, c = .15, .045
    ring = [(w, w-c), (w-c, w), (c-w, w), (-w, w-c), (-w, c-w), (c-w, -w), (w-c, -w), (w, c-w)]
    k.add([(x, y, z) for y in (.03, .25) for x, z in ring], [tuple(range(8)), tuple(range(15, 7, -1))] +
          [(i+8, (i+1) % 8+8, (i+1) % 8, i) for i in range(8)], alloy, .05)
    for a in (-1, 1):
        for b in (-1, 1):
            k.rod((a*.15, 0, b*.15), (a*.15, .3, b*.15), .021, bright, 7)
        k.rod((a*.15, .285, -.15), (a*.15, .285, .15), .018, bright, 7)
        k.box((0, .14, a*.152), (.2, .16, .008), (.06, .063, .066))
        k.box((a*.152, .14, 0), (.008, .035, .2), mint)
        if not low:
            for i in range(5):
                for j in range(4):
                    k.box((-.08+.04*i, .08+.04*j, a*.157), (.022, .022, .006), alloy)
    k.box((0, .252, 0), (.19, .012, .19), mint)
    return k


def windows(name):
    """A square blue crate. Heavy bars split every face in four."""
    k = Kit(name)
    if low:                                              # the same crate as one block with painted panes
        k.box((0, .15, 0), (.36, .3, .36), blue)
        for a in (-.079, .079):
            for b in (-.0645, .0645):
                for s in (-1, 1):
                    k.add([(s*(a+x), .15+b+y, s*.182) for x, y in ((-.061, -.047), (.061, -.047), (.061, .047), (-.061, .047))], [(0, 1, 2, 3)], pane)
                    k.add([(s*.182, .15+b+y, -s*(a+x)) for x, y in ((-.061, -.047), (.061, -.047), (.061, .047), (-.061, .047))], [(0, 1, 2, 3)], pane)
            for b in (-.079, .079):
                k.add([(a+x, .302, b+z) for x, z in ((-.061, .061), (.061, .061), (.061, -.061), (-.061, -.061))], [(0, 1, 2, 3)], pane)
        return k
    k.box((0, .15, 0), (.31, .27, .31), pane)
    for a in (-1, 1):
        for b in (-1, 1):
            k.box((a*.16, .15, b*.16), (.04, .3, .04), blue)
            k.box((0, .15+a*.13, b*.16), (.3, .04, .04), blue)
            k.box((a*.16, .15+b*.13, 0), (.04, .04, .3), blue)
        k.box((0, .15, a*.16), (.035, .24, .02), blue)
        k.box((0, .15, a*.16), (.29, .035, .021), blue)
        k.box((a*.16, .15, 0), (.02, .24, .035), blue)
        k.box((a*.16, .15, 0), (.021, .035, .29), blue)
    k.box((0, .288, 0), (.035, .02, .3), blue)
    k.box((0, .288, 0), (.3, .02, .035), blue)
    return k


def linux(name):
    """A pressure drum, strapped upright in a square skid."""
    k, n = Kit(name), 10 if low else 14
    k.rod((0, .03, 0), (0, .24, 0), .155, amber, n)
    k.rod((0, .24, 0), (0, .275, 0), .15, amber, n, .1)
    k.rod((0, .1, 0), (0, .15, 0), .161, black, n)
    k.rod((0, .27, 0), (0, .295, 0), .035, bright, 8)
    for a in (-1, 1):
        for b in (-1, 1):
            k.box((a*.16, .15, b*.16), (.03, .3, .03), steel)
        k.box((a*.16, .285, 0), (.03, .03, .3), steel)
        k.box((0, .02, a*.16), (.3, .04, .03), steel)
        if not low:
            k.box((a*.16, .02, 0), (.03, .04, .3), steel)
            k.box((0, .285, a*.16), (.3, .02, .02), steel)
    return k


kits = [line, door, cleats, bridge, trolley, rope, grab, plate, leaf, heap]
for make, name in ((mac, "macos"), (windows, "windows"), (linux, "linux")):
    kits += [make("Good " + name), make("Bad " + name).scorch()]
for i, kit in enumerate(kits):
    kit.build(i*5)
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
print({m.name: sum(len(p.vertices)-2 for p in m.polygons) for m in bpy.data.meshes})
