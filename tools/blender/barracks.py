"""Portable field barracks with an arched shelter and six dispatch stations.
Blender 4.5, metres, ground Z=0. The open end faces -Y (game +Z).
"""
from math import cos, sin, pi
import argparse
from pathlib import Path
from random import Random
import sys

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = args.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
rng = Random(2028)
points, faces, colours, slots = [], [], [], []
tar = (.045, .059, .065)
rubber = (.013, .017, .022)
iron = (.101, .121, .123)
steel = (.299, .324, .341)
concrete = (.237, .236, .206)
amber = (.896, .392, .039)
white = (.754, .739, .595)
olive = (.197, .205, .096)
jade = (.021, .444, .409)
pv = (.013, .056, .098)


def face(c, verts, material=0):
    offset = len(points)
    points.extend(verts)
    faces.append(tuple(range(offset, len(points))))
    slots.append(material)
    colours.extend([(*c, 1)]*len(verts))


def plate(x, y, z, w, d, tint, skew=0, pitch=0):
    face(tint, [(x+i*w/2+j*skew/2, y+j*d/2, z+j*d*pitch/2)
                for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def box(x, y, z, w, d, h, tint, material=0, pitch=0):
    verts = [(x+i*w/2, y+j*d/2, z+k*h/2 + j*d*pitch/2)
             for k in (-1, 1) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for indexes, value in (((0, 3, 2, 1), .53), ((4, 5, 6, 7), 1), ((0, 1, 5, 4), .88),
                           ((1, 2, 6, 5), .77), ((2, 3, 7, 6), .67), ((3, 0, 4, 7), .77)):
        face(tuple(v*value for v in tint), [verts[k] for k in indexes], material)


slate = (.109,.129,.089)
canvas = (.247,.263,.169)
panel = (.105,.141,.156)
glass = (.013,.041,.06)


def arch(front, back, extent, tint):
    """Bent sheet with outward normals. -Y is the open gable."""
    steps = (20, 12, 8)[lod]
    def point(i, y):
        theta = i*pi/steps
        return (extent*cos(theta),y,1.11+extent*.584*sin(theta))
    for i in range(steps):
        face(tint, [point(i,front), point(i,back), point(i+1,back), point(i+1,front)])
    face(tint, [point(i,front) for i in range(steps+1)])
    face(slate, [point(i,back) for i in reversed(range(steps+1))])


# Skid, perimeter channels and cement board. Inlaid lane marks match the six positions in barracks.js.
box(0,0,-.098,4.56,7.55,.184,iron)
for i in range(4):
    for j in range(5):
        age = rng.uniform(.76,1)
        plate((i-1.5)*1.14,(j-2)*1.51,0,1.134,1.505,tuple(v*age for v in concrete))
box(0,1.88,.545,3.89,3.05,1.09,slate)
box(0,.35,.556,3.2,.051,1.111,rubber)
arch(-.046,3.45,1.997,canvas)
for i in range((9,5,2)[lod]):
    y = -.066+3.529*i/((9,5,2)[lod]-1)
    arch(y,y+.059,2.018,slate)
if not lod:
    for i in range(25):
        y=.051+.137*i
        arch(y,y+.013,2.002,olive)

# Shaded loading vestibule, signal strip and shielded observation slit.
box(0,.116,1.082,3.74,.52,.104,olive)
box(0,-.16,1.093,3.697,.034,.065,white,material=2)
box(0,-.113,1.436,2.474,.152,.36,iron)
box(0,-.205,1.435,2.396,.041,.293,glass)
box(0,-.225,1.616,2.589,.424,.05,slate)
box(0,-.136,1.837,.654,.168,.134,iron)
box(0,-.228,1.837,.582,.026,.071,white,material=1)
if lod<2:
    for i in range(6):
        box((i-2.5)*.46,-.231,1.425,.038,.015,.306,steel)
    for i in range(11):
        box((i-5)*.283,.314,.486,.043,.072,.932,iron)
    for c in (-1,1):
        box(c*1.314,-.015,1.323,.078,.08,.35,slate)
        box(c*1.386,-.06,1.28,.235,.08,.135,iron)
        box(c*1.386,-.107,1.28,.214,.033,.077,white,material=3)

for s in (-1,1):
    x = 1.78*s
    box(x,.066,.536,.412,.664,1.072,olive)
    box(x,-.284,.291,.382,.044,.582,slate)
    box(x,-.295,.728,.206,.058,.186,iron)
    box(x,-.327,.728,.136,.02,.127,white,material=2)
    box(x,.944,.461,.956,.93,.921,panel)
    box(x,.944,.966,1.005,1.008,.075,steel)
    box(s*2.165,.947,.49,.211,.783,.669,iron)
    if lod<2:
        for y in (.672,.939,1.205):
            box(x,y,1.011,.88,.181,.032,iron)
        for i in range(7):
            box(s*2.269,.947,.284+.063*i,.03,.676,.025,steel)
        for i in range(4):
            box(x,-.309,.111+i*.106,.25,.025,.043,iron)
        for i in range(3):
            box(s*1.977,1.722+i*.664,.499,.096,.607,.91,olive)
            box(s*2.028,1.722+i*.664,.647,.045,.415,.253,glass)
        if not lod:
            for i in range(9):
                box(s*2.09,1.606+i*.203,.135,.141,.131,.27,iron)
            for i in range(6):
                box(x,-.308,.857+i*.035,.27,.032,.021,steel)
    plate(s*1.842,-1.931,.006,.052,3.507,amber)
    for y in (-1.857,-3.488):
        box(x,y,.157,.083,.083,.317,iron)
        box(x,y,.31,.088,.088,.068,amber)
    if not lod:
        for i in range(12):
            plate(s*2.04,-.356-i*.281,.006,.213,.067,white,.066)
        for i in range(5):
            plate(s*1.935,-3.302+i*.302,.005,.299,.143,tar,.072)

# Ruggedised work terminals with a protective sill. Queue musters on the road side.
box(0,-1.719,.135,3.21,.218,.271,iron)
box(0,-1.719,.277,3.272,.267,.039,steel)
box(0,-1.842,.184,3.164,.039,.05,amber)
plate(0,-2.121,.007,3.32,.079,amber)
plate(0,-3.519,.007,3.32,.047,white)
for i in range(6):
    x=(i-2.5)*.511
    box(x,-1.714,.37,.389,.119,.17,panel)
    box(x,-1.649,.375,.32,.019,.112,glass)
    plate(x,-2.29,.007,.297,.056,white)
    plate(x,-.562,.007,.26,.048,white)
    if lod<2:
        box(x,-1.578,.291,.298,.113,.04,rubber)
        box(x,-1.842,.096,.388,.074,.112,slate)
        box(x,-1.711,.467,.409,.13,.03,iron)
        if not lod:
            for j in range(4):
                box(x-.093+j*.066,-1.58,.313,.043,.069,.008,steel)
                box(x-.114+j*.072,-1.883,.112,.033,.015,.063,iron)
            for j in range(3):
                plate(x,-2.563-j*.335,.01,.055,.14,amber)
    if i != 5:
        plate(x+.2555,-.813,.004,.029,1.155,white)
        plate(x+.2555,-2.841,.004,.029,1.031,amber)

# Field communications mast, sectional whip and a paired microwave link.
box(1.873,2.95,1.564,.09,.094,3.128,iron)
box(1.873,2.95,3.356,.022,.028,.839,steel)
box(1.873,2.95,2.77,.47,.042,.043,steel)
box(1.684,2.95,2.77,.094,.118,.506,white)
box(2.061,2.95,2.77,.094,.118,.505,white)
if lod<2:
    for j in range(5):
        box(1.868,2.95,1.133+j*.34,.135,.126,.066,steel)
    box(1.71,2.85,2.483,.38,.077,.052,slate)
    box(1.554,2.85,2.55,.058,.136,.297,iron)
    for i in range(12):
        a,b=i*pi/6,(i+1)*pi/6
        face(steel,[(1.539,2.837,2.556),(1.543+.227*cos(a),2.724,2.557+.227*sin(a)),
                    (1.543+.227*cos(b),2.724,2.557+.227*sin(b))])
    box(1.54,2.711,2.556,.046,.223,.048,iron)

mesh = bpy.data.meshes.new("Barracks")
mesh.from_pydata(points, [], faces)
attr = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
for field, rgb in zip(attr.data, colours):
    field.color = rgb
for name in ("Barracks", "Signal", "Platform", "Bay lamp"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    bs = tree.nodes["Principled BSDF"]
    colour = tree.nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "Color"
    tree.links.new(colour.outputs["Color"], bs.inputs["Base Color"])
    bs.inputs["Metallic"].default_value = .34
    bs.inputs["Roughness"].default_value = .57
    if name == "Bay lamp":
        bs.inputs["Emission Color"].default_value = (1, .72, .41, 1)
        bs.inputs["Emission Strength"].default_value = 2
    mesh.materials.append(mat)
for poly, index in zip(mesh.polygons, slots):
    poly.material_index = index
scene.collection.objects.link(bpy.data.objects.new("Barracks", mesh))
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
