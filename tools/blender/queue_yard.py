"""Waiting yards for queued build work: paving, roller door and lane board.
Blender 4.5, metres at map scale. Helpers take game axes (x, up, +Z south).
The measurements match shipops/web/static/js/queues.js.
"""
import argparse
from pathlib import Path
from random import Random
import sys

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
low = args.lod == 2
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
rng = Random(1944)
concrete = (.215, .213, .187)
kerb = (.33, .325, .28)
iron = (.09, .105, .108)
slate = (.109, .129, .089)
olive = (.197, .205, .096)
white = (.72, .70, .56)
amber = (.85, .37, .04)
tar = (.05, .055, .055)
PAINT = (.75, .75, .75)      # tinted per platform on the map
names = ["Yard", "Paint macos", "Paint windows", "Paint linux", "Lane paint", "Queue signal", "Bay lamp", "Doorway"]
materials = {}
for name in names:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    shader = tree.nodes["Principled BSDF"]
    colour = tree.nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "Color"
    tree.links.new(colour.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Metallic"].default_value = .12
    shader.inputs["Roughness"].default_value = .8
    if name in ("Bay lamp", "Queue signal"):
        shader.inputs["Emission Color"].default_value = (1, .72, .41, 1)
        shader.inputs["Emission Strength"].default_value = 1
    materials[name] = mat


class Part:
    def __init__(self, name):
        self.name, self.points, self.faces, self.colours, self.slots = name, [], [], [], []

    def face(self, verts, tint, mat="Yard"):
        start = len(self.points)
        self.points += [(x, -z, y) for x, y, z in verts]
        self.faces.append(tuple(range(start, len(self.points))))
        self.colours += [(*tint, 1)]*len(verts)
        self.slots.append(names.index(mat))

    def plate(self, x, y, z, w, d, tint, mat="Yard"):
        self.face([(x-w/2, y, z+d/2), (x+w/2, y, z+d/2), (x+w/2, y, z-d/2), (x-w/2, y, z-d/2)], tint, mat)

    def box(self, x, y, z, w, h, d, tint, mat="Yard", taper=1):
        """Base at y. The underside is never seen."""
        a, b = w/2, d/2
        lower = [(x-a, y, z+b), (x+a, y, z+b), (x+a, y, z-b), (x-a, y, z-b)]
        upper = [(x+(px-x)*taper, y+h, z+(pz-z)*taper) for px, _, pz in lower]
        self.face(upper, tint, mat)
        for i, shade in enumerate((.88, .74, .66, .74)):
            j = (i+1) % 4
            self.face([lower[i], lower[j], upper[j], upper[i]], tuple(v*shade for v in tint), mat)

    def save(self, at=(0, 0, 0)):
        mesh = bpy.data.meshes.new(self.name)
        mesh.from_pydata(self.points, [], self.faces)
        layer = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
        for field, rgb in zip(layer.data, self.colours):
            field.color = rgb
        used = sorted(set(self.slots))
        for index in used:
            mesh.materials.append(materials[names[index]])
        for poly, index in zip(mesh.polygons, self.slots):
            poly.material_index = used.index(index)
        obj = bpy.data.objects.new(self.name, mesh)
        obj.location = (at[0], -at[2], at[1])
        scene.collection.objects.link(obj)


def paving(part, x0, x1, z0, z1, nx, nz):
    """Cast panels with a buried skirt, so uneven soil never shows a gap."""
    w, d = (x1-x0)/nx, (z1-z0)/nz
    part.plate((x0+x1)/2, -.006, (z0+z1)/2, x1-x0, z1-z0, tar)
    for i in range(nx):
        for j in range(nz):
            age = rng.uniform(.8, 1.04)
            part.plate(x0+(i+.5)*w, 0, z0+(j+.5)*d, w-.035, d-.035, tuple(v*age for v in concrete))
    for (ax, az), (bx, bz) in (((x0, z1), (x1, z1)), ((x1, z1), (x1, z0)), ((x1, z0), (x0, z0)), ((x0, z0), (x0, z1))):
        part.face([(ax, -.35, az), (bx, -.35, bz), (bx, 0, bz), (ax, 0, az)], tuple(v*.7 for v in concrete))


def lane(part, x, head, slots, pitch, mat):
    """Coloured guide lines, one stop line and a mark for each waiting place."""
    tail = head-.68-slots*pitch
    for side in (-1, 1):
        part.plate(x+side*.4, .004, (head+tail)/2, .085, head-tail, PAINT, mat)
    part.plate(x, .004, head+.04, .885, .1, white)
    for i in range(1, slots):
        part.plate(x, .004, head-i*pitch+.2, .5, .045, white)


def barrier(part, x, z0, z1):
    count = max(1, round((z1-z0)/(5.2 if low else 2.6)))
    length = (z1-z0)/count
    for i in range(count):
        z = z0+(i+.5)*length
        part.box(x, 0, z, .3, .07, length-.05, kerb)
        part.box(x, .07, z, .2, .17, length-.05, kerb, taper=.62 if low else .7)
        if not low:
            part.box(x, .1, z, .215, .035, .12, amber)


def mast(part, x, z, reach):
    part.box(x, 0, z, .2, .24, .2, kerb)
    part.box(x, .24, z, .055, 1.7, .055, iron)
    part.box(x+reach/2, 1.92, z, abs(reach)+.055, .045, .055, iron)
    part.box(x+reach, 1.87, z, .22, .05, .13, white, "Bay lamp")


# Behind the barracks. Z=0 is the edge of its skid and the line runs north.
yard = Part("Barracks yard")
paving(yard, -5, 5, -71.2, 0, *((3, 17) if low else (5, 35)))
for i, platform in enumerate(("macos", "windows", "linux")):
    centre = (i-1)*3.22
    lane(yard, centre-.55, -1.2, 30, 2.1, "Paint "+platform)
    for j in range(10 if low else 60):         # the passing lane keeps clear
        step = 63/(10 if low else 60)
        yard.plate(centre+.98, .004, -1.2-(j+.5)*step, .04, step*.5, amber)
for x in (-1.61, 1.61, -4.55, 4.55):
    barrier(yard, x, -64.2, -1.1)
for x, reach in ((-4.55, .5), (4.55, -.5), (1.61, -.45), (-1.61, .45)):
    for z in (-6.6, -22, -38, -54):
        mast(yard, x, z, reach)
yard.save()

# East flank of the workshops. The map mirrors it for the Mac side.
flank = Part("Workshop yard")
paving(flank, 4.18, 5.55, -14.6, -.78, 1, 8)
paving(flank, 3.28, 4.18, -2.3, -.78, 1, 1)
lane(flank, 4.9, -2.92, 5, 2.1, "Lane paint")
flank.save()

portal = Part("Portal")
for side in (-1, 1):
    portal.box(side*.51, 0, .08, .11, 1.0, .18, iron)
    portal.box(side*.51, .1, .176, .07, .62, .02, PAINT, "Lane paint")
    portal.box(side*.51, 0, .3, .1, .26, .1, amber)
portal.box(0, .9, .09, 1.13, .19, .22, slate)
portal.box(0, 1.09, .06, 1.2, .035, .3, olive)
portal.box(0, .955, .2, .5, .06, .03, white, "Queue signal")
portal.face([(-.46, 0, .1), (.46, 0, .1), (.46, .9, .1), (-.46, .9, .1)], (.006, .007, .008), "Doorway")
if not low:
    for side in (-1, 1):
        for j in range(4):
            portal.box(side*.51, .13+.15*j, .19, .072, .05, .012, tar)
portal.save()

# The curtain hangs from its own pivot and rolls into the hood.
shutter = Part("Shutter")
slats = 4 if low else 9
for i in range(slats):
    h = .9/slats
    shade = .9 if i % 2 else 1.08
    tint = tuple(v*shade for v in (.19, .205, .2))
    y = -.9+i*h
    shutter.face([(-.46, y, .13), (.46, y, .13), (.46, y+h, .13), (-.46, y+h, .13)], tint)
    if not low:
        shutter.face([(-.46, y+h-.02, .135), (.46, y+h-.02, .135), (.46, y+h, .135), (-.46, y+h, .135)], iron)
shutter.save(at=(0, .9, 0))

board = Part("Board")
for side in (-1, 1):
    board.box(side*.34, 0, 0, .05, 1.0, .05, iron)
board.box(0, .55, 0, .86, .46, .05, slate)
board.box(0, .6, .03, .76, .36, .012, PAINT, "Lane paint")
board.box(0, .6, -.03, .76, .36, .012, PAINT, "Lane paint")
board.save()

args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
