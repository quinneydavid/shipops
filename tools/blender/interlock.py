"""Blender source for a service interlock. Origin at the operator’s boots, controls face +Y."""
import argparse
from pathlib import Path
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



def box(x, y, z, w, d, h, tint, material=0, pitch=0):
    verts = [(x+i*w/2, y+j*d/2, z+k*h/2 + j*d*pitch/2)
             for k in (-1, 1) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for indexes, value in (((0, 3, 2, 1), .53), ((4, 5, 6, 7), 1), ((0, 1, 5, 4), .88),
                           ((1, 2, 6, 5), .77), ((2, 3, 7, 6), .67), ((3, 0, 4, 7), .77)):
        face(tuple(v*value for v in tint), [verts[k] for k in indexes], material)


# The handle and engineer share a metre frame. Blender -Y is glTF +Z.
body = (.183, .223, .198)
ochre = (.804, .295, .029)
seal = (.046, .068, .07)
materials = []
for name, metal, rough in (("Interlock paint", .36, .55), ("Lever steel", .79, .28),
                           ("Supply status", .03, .21)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    bs = tree.nodes["Principled BSDF"]
    colour = tree.nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "Color"
    tree.links.new(colour.outputs["Color"], bs.inputs["Base Color"])
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
    materials.append(mat)


def part(name, origin=(0,0,0)):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    attr = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for entry, rgba in zip(attr.data, colours):
        entry.color = rgba
    for mat in materials:
        mesh.materials.append(mat)
    for poly, index in zip(mesh.polygons, slots):
        poly.material_index = index
    obj = bpy.data.objects.new(name, mesh)
    obj.location = origin
    scene.collection.objects.link(obj)
    for data in (points, faces, colours, slots):
        data.clear()


# Cast foot, conduit, lockable breaker enclosure and one guarded toggle.
box(-.11,-.75,.04,.59,.31,.08,iron)
box(-.11,-.75,.47,.221,.155,.828,body)
box(-.11,-.75,.142,.254,.177,.086,amber)
box(-.11,-.75,.827,.317,.189,.13,seal)
box(-.11,-.783,1.054,.554,.228,.416,body)
box(-.11,-.663,1.054,.502,.033,.368,iron)
box(-.21,-.636,1.121,.208,.032,.229,rubber)
box(-.209,-.641,1.17,.162,.086,.08,steel,1)
box(.029,-.641,1.122,.182,.026,.175,pv)
box(.029,-.622,1.128,.121,.016,.069,white,2)
box(.067,-.766,1.308,.165,.167,.099,seal)
box(.067,-.766,1.376,.128,.135,.077,white,2)
box(.067,-.766,1.425,.164,.164,.026,iron)
if lod < 2:
    for x in (-.321,.101):
        for y in (-.642,-.86):
            box(x,y,.094,.044,.047,.036,steel,1)
    for x in (-.176,-.142,-.108,-.074,-.04):
        box(x,-.669,.377,.014,.018,.274,seal)
    for k in range(5):
        box(.029,-.633,.924+k*.021,.141,.025,.009,tar)
    for k in range(7):
        box(-.30+.031*k,-.643,.959,.016,.012,.049,ochre if k%2 else seal)
    box(-.217,-.641,.909,.172,.011,.023,white)
    for side in (-1,1):
        box(-.111+side*.273,-.77,1.07,.03,.206,.081,amber)
        box(-.111+side*.203,-.682,1.26,.045,.051,.055,steel,1)
    box(-.249,-.765,.49,.042,.043,.779,iron)
    box(-.249,-.765,.332,.062,.061,.056,steel,1)
part("Interlock")
box(0,0,.13,.039,.035,.253,steel,1)
box(0,0,.261,.153,.064,.059,ochre)
if lod < 2:
    for x in (-.083,.083):
        box(x,0,.261,.021,.068,.066,rubber)
part("Lever",(-.209,-.64,1.17))
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
