"""Coalition field standard. Blender 4.5, metre scale, +Z up, -Y toward the apron.

The carriage slides on the mast. Two quadrature shape keys travel along
the fly, a third adds slack. The luff stays pinned to the running tackle.
"""
import argparse
from math import cos, sin, tau
from pathlib import Path
import sys

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
low = bool(args.lod)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"


def material(name, metallic, roughness, painted=True):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    node = m.node_tree.nodes.get("Principled BSDF")
    node.inputs["Metallic"].default_value = metallic
    node.inputs["Roughness"].default_value = roughness
    if painted:
        attr = m.node_tree.nodes.new("ShaderNodeVertexColor")
        attr.layer_name = "Color"
        m.node_tree.links.new(attr.outputs["Color"], node.inputs["Base Color"])
    return m


def make(name, parent=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    color = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for face, tint in zip(mesh.polygons, colors):
        for index in face.loop_indices:
            color.data[index].color = (*tint, 1)
    verts.clear()
    faces.clear()
    colors.clear()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.parent = parent
    return obj


def post(tint, x, y, bottom, top, radius, sides=8):
    k = len(verts)
    for z in (bottom, top):
        for i in range(sides):
            a = tau*(i+.5)/sides
            verts.append((x+radius*cos(a), y+radius*sin(a), z))
    faces.extend([tuple(reversed(range(k, k+sides))), tuple(range(k+sides, k+2*sides))])
    colors.extend([dark, tint])
    for i in range(sides):
        a, b = k+i, k+(i+1) % sides
        faces.append((a, b, b+sides, a+sides))
        colors.append(tint)


def box(tint, x, y, z, w, d, h):
    k = len(verts)
    for t in (-1, 1):
        for u, v in ((-1,-1),(1,-1),(1,1),(-1,1)):
            verts.append((x+u*w/2, y+v*d/2, z+t*h/2))
    for f in ((3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)):
        faces.append(tuple(k+i for i in f))
        colors.append(tint)


verts, faces, colors = [], [], []
dark, iron = (.014,.024,.035), (.076,.093,.109)
silver, ochre = (.43,.48,.49), (.96,.472,.047)
ivory = (.926,.883,.71)
metal = material("Winch steel", .55, .36)
n = 6 if low else 12
post(iron, 0, 0, 0, .086, .174, n)
post(dark, 0, 0, .086, .32, .097, n)
post(silver, 0, 0, .32, 2.548, .032, n)
post(ochre, 0, 0, .32, .374, .064, n)
post(iron, 0, 0, 2.548, 2.595, .079, n)
post(dark, 0, 0, 2.686, 2.72, .076, n)
box(iron, -.086, 0, .207, .118, .178, .179)
if not low:
    for z in (.117,.29):
        post(silver, 0, 0, z, z+.021, .102)
    for i in range(6):
        a = tau*i/6
        post(silver, .136*cos(a), .136*sin(a), .086, .114, .013, 6)
    for z in (.156,.19,.224):
        box(dark, -.099, -.092, z, .067, .01, .016)
    post(dark, -.064, 0, .28, 2.55, .007, 6)
    box(iron, -.038, 0, 2.53, .084, .036, .038)
    post(ochre, 0, 0, 2.719, 2.737, .04)
make("Standard").data.materials.append(metal)
post(silver, 0, 0, 2.595, 2.686, .061, n)
make("Beacon").data.materials.append(material("Standard lens", .13, .25, False))

carrier = bpy.data.objects.new("Carriage", None)
scene.collection.objects.link(carrier)
carrier.location.z = .75
for s in (-1, 1):
    post(iron, 0, 0, s*.225-.024, s*.225+.024, .048, n)
    box(ochre, .057, 0, s*.225, .045, .035, .03)
    if not low:
        post(silver, 0, 0, s*.225-.007, s*.225+.007, .051)
box(iron, .078, 0, 0, .018, .018, .526)
make("Cleats", carrier).data.materials.append(metal)

# Tail notch, double chevron and binding share vertices along every seam.
# Dye is the owner's colour. All other marks remain readable on every team.
dye = (1,1,1)
rows = [-1,-.89,-.63,0,.63,.89,1]
if not low:
    rows = sorted(rows + [-.32,.32,-.77,.77])
for row, v in enumerate(rows):
    tip = .131*(1-abs(v)/.63) if abs(v) <= .63 else 0
    end = .814+.232*abs(v)
    edges = [.083,.119,.166,.231,.267+tip,.35+tip,.403+tip,.486+tip,.561+tip,
             .731, end-.039, end]
    width = len(edges)
    stripe = [dark, ochre, dye, dye, ivory, dark, ivory, dye, dye, dye, dark]
    for col, x in enumerate(edges):
        verts.append((x, 0, v*.255))
        if not row or not col:
            continue
        k = len(verts)-1
        faces.append((k-width-1,k-width,k,k-1))
        if row in (1,len(rows)-1):
            colors.append(dark)
        elif abs(v+rows[row-1]) > 1.26 and 4 <= col-1 <= 6:
            colors.append(dye)
        else:
            colors.append(stripe[col-1])

cloth = make("Swallowtail", carrier)
for name in ("Binding", "Guidon"):
    m = material(name, 0, .84)
    m.use_backface_culling = False
    cloth.data.materials.append(m)
color = cloth.data.color_attributes["Color"]
for poly in cloth.data.polygons:
    poly.use_smooth = True
    poly.material_index = int(color.data[poly.loop_start].color[0] == 1)
cloth.shape_key_add(name="Basis")
for name in ("Swell", "Roll", "Slack"):
    key = cloth.shape_key_add(name=name)
    key.slider_min = -1
    for pt in key.data:
        x, _, h = pt.co
        u = max(0, x-.083)
        phase = u*8.4 + h*(1.8+2*u)
        if name == "Slack":
            pt.co.x -= .092*u*u
            pt.co.z -= .174*u*u
        else:
            angle = phase + (tau/4 if name == "Roll" else 0)
            pt.co.y = .109*u*sin(angle)
            pt.co.z += .031*u*u*cos(angle)

args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True,
                          export_morph=True, export_morph_normal=True, export_animations=False)
