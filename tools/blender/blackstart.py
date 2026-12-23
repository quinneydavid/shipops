"""Blackstart. Bare-metal genset, recycled PC bank and rail-mounted extractor.
Standalone 4.5 source in metres. Shaft and rail pivots driven by exchange activity.
"""
import argparse
import math
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.render.fps = 24
scene.frame_end = 96
pi = math.pi


def material(name, rgb, metal=0.5, rough=0.42, glow=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = rough
    if glow:
        shader.inputs["Emission Color"].default_value = (*rgb, 1)
        shader.inputs["Emission Strength"].default_value = glow
    return m


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


root = pivot("Blackstart")
# Batch pieces into one mesh per moving assembly. Local-space dimensions keep pivots usable in Three.js.
parts = defaultdict(lambda: ([], [], [], []))


def mesh(parent, mat, points, faces):
    vs, fs, slots, indices = parts[parent]
    if mat not in slots:
        slots.append(mat)
    offset = len(vs)
    vs.extend(points)
    fs.extend(tuple(offset + i for i in f) for f in faces)
    indices.extend([slots.index(mat)] * len(faces))


def block(mat, pos, size, parent=root, angle=0, axis="X"):
    rot = Matrix.Rotation(angle, 3, axis)
    verts = [Vector(pos) + rot @ Vector((x * size[0] / 2, y * size[1] / 2, z * size[2] / 2))
             for z in (-1, 1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mesh(parent, mat, verts, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])


def rod(mat, a, b, r, parent=root, n=None):
    n = n or (12, 8, 6)[lod]
    direction = Vector(b) - Vector(a)
    rot = Vector((0, 0, 1)).rotation_difference(direction.normalized())
    verts = [Vector(p) + rot @ Vector((r * math.cos(i * 2 * pi / n), r * math.sin(i * 2 * pi / n), 0))
             for p in (a, b) for i in range(n)]
    mesh(parent, mat, verts, [tuple(reversed(range(n))), tuple(range(n, n * 2))] +
         [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])


steel = material("Oxide-black steel", (.068, .082, .097), .74, .37)
shell = material("Zinc", (.33, .37, .38), .68, .36)
alloy = material("Machined alloy", (.58, .61, .62), .86, .24)
copper = material("Bare copper", (.72, .265, .095), .72, .34)
rubber = material("EPDM", (.012, .018, .019), .08, .78)
ceramic = material("Ceramic", (.62, .63, .59), .14, .36)
slab = material("Concrete", (.23, .221, .21), .05, .79)
violet = material("Extractor activity", (.32, .045, 1), .18, .3, 1.8)
board = material("PCB", (.018, .097, .076), .28, .49)
fans = []


def vertical(m, x, y, z, r, h, parent=root, n=None):
    rod(m, (x,y,z), (x,y,z+h), r, parent, n)


def rotor(x, y, z, r):
    parent = pivot("Impeller_" + str(len(fans)), root, (x, y, z))
    fans.append(parent)
    vertical(rubber, x, y, z-.15, r, .09)
    vertical(alloy, 0, 0, -.02, .19*r, .13, parent)
    for i in range(6):
        a = i * pi/3
        block(shell, (.55*r*math.cos(a), .55*r*math.sin(a), 0), (.77*r,.21*r,.048), parent, a+.24, "Z")


# A dismantled generator trailer on concrete sleepers, no decorative cladding.
block(slab, (0,0,.16), (16,10,.36))
for y in [-4.7, 0, 4.7]:
    block(steel,(0,y,.41),(15.9,.26,.17))
for j in range(3):
    x = -6.35 + 2.85*j
    block(steel, (x, 1.58, 2.08), (2.73, 5.6, 3.36))
    block(shell, (x, 1.58, 3.84), (2.78, 5.68, .21))
    for y in [.15, 2.97]:
        rotor(x,y,4.13,1.21)
    for side in [-1,1]:
        block(alloy, (x+side*1.23,-1.25,2.05), (.12,.24,3.3))
    for i in range([12,7,3][lod]):
        block(shell, (x,-1.28,.87+2.5*i/[12,7,3][lod]), (2.25,.2,.10), angle=-.32)
    # Exposed feed and return pipes terminate at the header.
    rod(copper,(x-.81,-1.46,1.08),(x-.81,-1.46,3.52),.09)
    rod(copper,(x-.81,-1.46,3.52),(x+.54,-1.46,3.52),.09)
    vertical(steel,x-.94,4,3.97,.33,3.9+.52*j)
    vertical(alloy,x-.94,4,6.3,.41,1.3+.51*j)
    vertical(rubber,x-.94,4,7.88+.52*j,.24,.03)
# Salvaged transformer and live bus links.
block(steel,(3.45,2.37,2.26),(4.8,3.72,3.78))
for i in range([14,9,4][lod]):
    x = 1.17 + i*4.62/([14,9,4][lod]-1)
    block(shell,(x,2.3,2.36),(.13,4.35,3.14))
for i in range(3):
    x = 1.67+i*1.76
    vertical(copper,x,2.41,4,.122,2.4)
    for j in range(3 if lod==2 else 6):
        vertical(ceramic,x,2.41,4.35+j*(.52 if lod==2 else .29),.29,.135)
    # Three separate high-side feedthroughs. No common bare junction.
    end_x = -.05 - i*2.85
    edge = 4.75 + .24*i
    z = 6.4 + .32*i
    rod(copper,(x,2.41,6.4),(x,edge,z),.08)
    rod(copper,(x,edge,z),(end_x,edge,z-.25),.08)
    rod(copper,(end_x,edge,z-.25),(end_x,4,z-.25),.08)
    vertical(ceramic,end_x,4,3.945,.17,.48)
    vertical(copper,end_x,4,4.38,.083,z-4.63)
# A broken telehandler provides the shoulder. The counterweight and tyres
# survive, the seat has been replaced with two power supplies and an NVR.
ochre = material("Recovered fork carriage", (.64,.32,.045), .32,.55)
graphite = material("Unpainted die casting", (.17,.18,.19), .68,.43)
loom = material("Cable jacket", (.032,.029,.037), .11,.57)


def cable(mat, points, r, parent=root):
    for a,b in zip(points,points[1:]):
        rod(mat,a,b,r,parent,6)


def beam(mat, a, b, width, depth):
    d = Vector(b)-Vector(a)
    block(mat,(Vector(b)+Vector(a))*.5,(width,depth,d.length),angle=math.atan2(d.x,d.z),axis="Y")


def pin(x,z,r):
    rod(steel,(x,-4.26,z),(x,-2.60,z),r)
    rod(alloy,(x,-4.34,z),(x,-4.24,z),r*.66)
    if lod != 2:
        rod(rubber,(x,-4.38,z),(x,-4.34,z),r*.29,n=6)


block(steel,(-6.04,-3.28,1.45),(3.63,2.56,1.54))
block(ochre,(-6.15,-3.28,2.23),(3.34,2.64,.49))
for x in (-7.01,-5.05):
    rod(rubber,(x,-4.93,1.12),(x,-4.38,1.12),.78,n=14)
    rod(graphite,(x,-4.95,1.12),(x,-4.93,1.12),.49)
    rod(ochre,(x,-4.99,1.12),(x,-4.95,1.12),.31)
    if lod < 2:
        for i in range(8):
            a=i*pi/4
            block(steel,(x+.25*math.cos(a),-5.02,1.12+.25*math.sin(a)),(.07,.085,.07))
block(steel,(-7.18,-3.07,3.06),(1.14,1.59,1.22))
for i in range(3):
    block(shell,(-7.18,-3.94,2.71+i*.37),(.97,.26,.29))
    block(rubber,(-7.32,-4.09,2.71+i*.37),(.51,.05,.15))
vertical(graphite,-5.69,-3.34,2.47,1.02,.63)
vertical(alloy,-5.69,-3.34,3.1,.94,.13)
block(steel,(-5.69,-3.34,3.67),(1.54,1.34,.97))
# Two plates, a telescopic hydraulic ram and a mismatched excavator stick.
for y in (-3.94,-2.84):
    beam(ochre,(-5.69,y,4.04),(-3.11,y,8.81),.84,.29)
    beam(graphite,(-3.11,y,8.81),(.44,y,6.87),.51,.28)
    beam(steel,(-3.41,y,9.26),(.50,y,7.28),.14,.22)
    rod(steel,(-4.97,y,3.88),(-3.75,y,5.35),.22)
    rod(alloy,(-3.75,y,5.35),(-2.65,y,6.69),.115)
    beam(steel,(-2.65,y,6.69),(-3.89,y,7.41),.35,.23)
    if not lod:
        for i in range(4):
            beam(steel,(-5.12+.43*i,y,5.48+.795*i),(-4.78+.43*i,y,5.30+.795*i),.078,.32)
for x,z,r in [(-5.69,4.04,.51),(-3.11,8.81,.58),(.44,6.87,.40)]:
    pin(x,z,r)
for i in range(1 if lod==2 else 3):
    y=-3.38-i*.24
    cable(loom if i!=1 else copper,[(-7.1,y,3.6),(-7.29,y,5.12),(-6.1,y,5.82),
          (-4.42,y,8.84),(-3.54,y,9.64+i*.22),(-2.73,y,9.66+i*.18),
          (-1.41,y,8.81),(.36,y,7.42)],.093)
    cable(loom,[(-3,y,8.41),(-2.26,y,6.79-.31*i),(-1.04,y,6.19-.32*i),(.35,y,6.56)],.068)
# A telescoping inspection head made from an outdoor camera and opposing
# jaws. The browser samples its stroke from the exchange's existing rail.
block(steel,(.44,-3.39,6.29),(.98,1.02,1.12))
head=pivot("RecoveryHead",root,(.44,-3.39,5.2))
block(alloy,(0,0,.79),(.47,.53,1.52),head)
block(graphite,(0,0,-.15),(1.39,1.16,.54),head)
block(ceramic,(.04,-.57,.02),(.82,.48,.53),head)
rod(rubber,(.04,-.8,.02),(.04,-.91,.02),.224,head)
rod(violet,(.04,-.92,.02),(.04,-.96,.02),.159,head)
for sign in (-1,1):
    block(steel,(sign*.62,0,-.68),(.16,.95,.65),head)
    block(alloy,(sign*.51,0,-1.01),(.37,.95,.11),head)
# Open appliance crates, a stack of office PCs, then an exposed graphics
# board in an inverted case. Different tray heights break the rack silhouette.
for i,(x,h) in enumerate([(-3.58,2.39),(-2.48,3.36),(-1.39,1.86),(-.30,2.46),(.79,2.03)]):
    top=.52+h
    block((ceramic,steel,graphite,shell,steel)[i],(x,-3.14,.52+h/2),(.99,2.49,h))
    block(rubber,(x,-4.42,.5+h/2),(.91,.073,h-.1))
    block(board,(x,-4.47,.5+h/2),(.83,.041,h-.26))
    count=3 if h>2.5 else 2
    for j in range(count):
        z=1.1+j*.87
        rod(steel,(x,-4.5,z),(x,-4.56,z),.392,n=10)
        rod(graphite,(x,-4.57,z),(x,-4.59,z),.31,n=10)
        if lod!=2:
            for k in range(4):
                block(shell,(x,-4.62,z),(.58,.042,.092),angle=k*pi/4+.18*i,axis="Y")
            rod(rubber,(x,-4.65,z),(x,-4.68,z),.112)
    block(violet,(x-.17,-4.51,top-.2),(.24,.06,.05))
    block(steel,(x,-3.09,top+.04),(.14,2.69,.09))
    if lod!=2:
        cable(loom,[(x-.26,-2.8,top),(x-.39,-2.29,top+.42),(x-.26,-1.8,top+.34),(x,-1.24,2.36)],.057)
        for j in range(4):
            block(alloy,(x+.39,-4.54,.91+.15*j),(.051,.06,.07))
# Cable droop below the cases. A stock cabinet would have a door here.
for i in range(1 if lod==2 else 3):
    y=-4.74-i*.099
    cable(loom if i!=1 else copper,[(-4.78,-4.18,2.31),(-4.09,y,1.44+i*.12),
          (-3.16,y,.70+i*.13),(-2.26,y,.58+i*.14),(-1.43,y,.87+i*.14),(-.46,-4.47,1.8)],.065)
# Linear rail on the far side of the shared exchange. Pins stay outside the forks.
for y in [-2.93,-.89]:
    block(steel,(9.6,y,.62),(15.7,.29,.39))
    block(alloy,(9.6,y,.845),(15.7,.12,.065))
    for x in (8.72,12.8,16.94):
        block(slab,(x,y,.17),(.78,.81,.53))
sled = pivot("Sled",root,(3.6,-1.91,.88))
block(steel,(0,0,.34),(3.47,2.76,.66),sled)
for side in [-1,1]:
    block(shell,(.13,side*1.22,.73),(3.09,.26,.4),sled)
    block(copper,(-.74,side*.92,1.53),(.38,.34,1.86),sled)
    block(alloy,(.58,side*.89,2.34),(3.12,.23,.32),sled)
    block(steel,(2,side*.89,2),(.32,.34,.88),sled)
    block(violet,(.17,side*1.355,.73),(1.45,.04,.15),sled)
block(rubber,(-1.17,0,1.18),(.82,1.93,1.02),sled)
block(violet,(-1.61,0,1.16),(.04,1.49,.15),sled)
load = pivot("RecoveredBoard",sled,(.56,0,.68))
block(board,(0,0,.51),(1.95,1.48,1.04),load)
for i in range(3):
    block(alloy,(0,0,.23+i*.31),(2,1.55,.15),load)
    block(violet,(0,-.788,.23+i*.31),(.91,.022,.049),load)
paint = material("Raw metal", (1, 1, 1), .31)
nodes = paint.node_tree.nodes
vertex = nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
paint.node_tree.links.new(vertex.outputs["Color"], nodes.get("Principled BSDF").inputs["Base Color"])

for parent, (vertices, faces, slots, indices) in parts.items():
    data = bpy.data.meshes.new(parent.name)
    data.from_pydata(vertices, [], faces)
    if lod:
        # Collapse opaque surfaces into a single vertex-coloured draw per assembly.
        data.materials.append(paint)
        colors = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
        for f, i in zip(data.polygons, indices):
            mat = slots[i]
            if mat == violet:
                if mat.name not in data.materials:
                    data.materials.append(mat)
                f.material_index = data.materials.find(mat.name)
            else:
                color = mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value
                for idx in f.loop_indices:
                    colors.data[idx].color = color
    else:
        for mat in slots:
            data.materials.append(mat)
        for f, i in zip(data.polygons, indices):
            f.material_index = i
    obj = bpy.data.objects.new(parent.name + " shell", data)
    scene.collection.objects.link(obj)
    obj.parent = parent
    if not lod and parent not in fans:
        bevel = obj.modifiers.new("Edge catches", "BEVEL")
        bevel.width, bevel.segments, bevel.harden_normals = .024, 1, True
        obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")

opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True, export_yup=True)
