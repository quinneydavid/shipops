"""Kestrel H-28 and octagonal landing deck. Blender 4.5, -Y forward.

Export helicopter.glb or helipad.glb. --lod 1 and 2 give mid and TV meshes.
--still renders the pair together using the War Room's relative scale.
"""
import argparse
import math
from math import sin, cos
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
parser.add_argument("--still", type=Path, help="Optional local studio render after export")
opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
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


hull_paint = material("Hull", (.14, .17, .083), .32)
trim = material("Deep olive", (.069, .09, .045), .37)
iron = material("Chassis", (.042, .05, .057), .6)
rubber = material("Rubber", (.013, .016, .019), .02, .72)
alloy = material("Brushed alloy", (.4, .445, .475), .84, .29)
ochre = material("Recovery points", (.93, .38, .018), .31)
glass = material("Glazing", (.018, .065, .094), .38, .105)
team = material("Team", (.025, .57, .65), .16)
optic = material("IFF", (.017, .72, 1), .14, .19, 3.2)
strobe = material("Strobe", (1, .014, .008), .04, .21, 1)
pad_light = material("PadLight", (1, .76, .255), .04, .21, 2.7)
deck = material("Deck", (.115, .125, .113), .18, .73)
white = material("Stencil", (.84, .81, .65), .14)


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj

body = pivot("Body")
rotor = pivot("Rotor", body, (0, .05, 1.33))
tail = pivot("TailRotor", body, (.09, 2.33, 1.22))
beacon = pivot("Beacon", body, (0, .2, .2))
pad = pivot("Helipad")
lenses = pivot("Lenses", pad)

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


def block(mat, pos, size, parent=body, angle=0, axis="X"):
    rot = Matrix.Rotation(angle, 3, axis)
    verts = [Vector(pos) + rot @ Vector((x * size[0] / 2, y * size[1] / 2, z * size[2] / 2))
             for z in (-1, 1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mesh(parent, mat, verts, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])


def rod(mat, a, b, r, parent=body, n=None):
    n = n or (12, 8, 6)[lod]
    direction = Vector(b) - Vector(a)
    rot = Vector((0, 0, 1)).rotation_difference(direction.normalized())
    verts = [Vector(p) + rot @ Vector((r * math.cos(i * 2 * pi / n), r * math.sin(i * 2 * pi / n), 0))
             for p in (a, b) for i in range(n)]
    mesh(parent, mat, verts, [tuple(reversed(range(n))), tuple(range(n, n * 2))] +
         [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])


def hull(mat, x, width, profile, parent=body):
    # Counterclockwise outline in the YZ plane, extruded along X.
    n = len(profile)
    mesh(parent, mat, [(x + side * width / 2, y, z) for side in (-1, 1) for y, z in profile],
         [tuple(reversed(range(n))), tuple(range(n, n * 2))] +
         [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])


# A faceted pressure shell. Frames are longitudinal station, half beam, keel,
# lower and upper corners of the glazing, and crown. Shared edge vertices
# give the wraparound windshield and cheek panels a continuous contour.
stations = [
    (-.90,.116,.431,.469,.544,.563), (-.765,.257,.305,.395,.687,.715),
    (-.51,.308,.243,.353,.822,.893), (-.308,.314,.234,.345,.871,.983),
    (.38,.314,.234,.345,.871,.983), (.597,.25,.337,.427,.822,.907),
    (.778,.127,.558,.619,.794,.829),
]
frames = []
for y,w,b,l,h,t in stations:
    frames.append([(x*w,y,z) for x,z in ((-.65,b),(.65,b),(1,l),(1,h),
                                         (.72,t),(-.72,t),(-1,h),(-1,l))])
mesh(body,trim,frames[0],[tuple(range(8))])
mesh(body,trim,frames[-1],[tuple(reversed(range(8)))])
for j,(a,b) in enumerate(zip(frames,frames[1:])):
    for i in range(8):
        k = (i+1)%8
        paint = glass if j<3 and i in (3,4,5) else hull_paint if i else trim
        mesh(body,paint,[a[k],a[i],b[i],b[k]],[(0,1,2),(0,2,3)])
    if j<3 and lod<2:
        rod(iron,(0,*a[4][1:]),(0,*b[4][1:]),.013,n=5)
        if not lod:
            for i in (3,6):
                rod(iron,a[i],b[i],.01)

# Chin sensor mount, dorsal transmission and twin screened turbine pods.
rod(iron,(0,-.611,.305),(0,-.611,.194),.092)
rod(white,(0,-.611,.204),(0,-.611,.183),.067)
block(trim,(0,.085,.952),(.4,.661,.158))
for s in (-1,1):
    x = s*.185
    rod(trim,(x,-.112,1.023),(x,.473,1.023),.122)
    rod(rubber,(x,-.135,1.023),(x,-.109,1.023),.092)
    rod(iron,(x,.412,1.023),(x,.584,.993),.078)
    if lod<2:
        rod(rubber,(x,.57,.993),(x,.589,.989),.063)
        rod(alloy,(x,-.11,1.023),(x,-.126,1.023),.107)
        for j in range(5):
            block(iron,(x+j*.032-.064,-.136,1.023),(.009,.009,.179-.018*abs(j-2)))
        for j in range(4):
            block(iron,(s*.306,.262+j*.048,1.027),(.011,.027,.095),angle=-.32)
    # Sliding rear doors, hard points, rescue step and pilot glazing.
    hull(trim,s*.315,.018,[(-.061,.306),(.354,.306),(.354,.884),(-.061,.884)])
    block(hull_paint,(s*.327,.146,.593),(.014,.396,.545))
    block(glass,(s*.338,.139,.719),(.016,.326,.201))
    block(team,(s*.338,.138,.541),(.015,.403,.064))
    hull(glass,.316*s,.015,[(-.525,.505),(-.105,.505),(-.105,.865),(-.302,.865),(-.525,.808)])
    if lod<2:
        for z in (.345,.89):
            block(iron,(s*.33,.183,z),(.02,.52,.015))
        block(iron,(s*.345,.288,.458),(.017,.067,.021))
        block(ochre,(s*.325,-.193,.452),(.018,.075,.022))
        rod(iron,(s*.429,-.177,.177),(s*.429,.332,.177),.012)
        for y in (-.177,.332):
            rod(alloy,(s*.429,y,.177),(s*.24,y,.284),.012)
        for y in (-.489,-.314,.306):
            block(iron,(s*.318,y,.392),(.017,.048,.022))
        hull(trim,.325*s,.033,[(-.062,.367),(.201,.367),(.172,.454),(-.062,.454)])
        block(white,(s*.343,.064,.409),(.008,.147,.031))
    # Tubular skids with upswept toes. Lowest point is the deck plane.
    x=s*.36
    rod(iron,(x,-.573,.028),(x,.62,.028),.028,n=(12,8,4)[lod])
    rod(iron,(x,-.571,.028),(x,-.684,.078),.028,n=(12,8,4)[lod])
    for y in (-.39,.306):
        rod(iron,(x,y,.03),(s*.217,y,.318),.028,n=(12,8,4)[lod])
        if lod<2:
            rod(alloy,(x,y-.051,.033),(x,y+.051,.033),.031)
    if not lod:
        for y in (-.439,-.382,-.325,-.267):
            block(iron,(s*.314,y,.423),(.014,.026,.056),angle=.28)
        rod(iron,(s*.286,-.501,.596),(s*.399,-.579,.65),.011)
        block(iron,(s*.399,-.579,.65),(.049,.023,.089),angle=-s*.51,axis="Z")
        for y in (-.092,.365):
            for z in (.47,.6,.81):
                rod(alloy,(s*.314,y,z),(s*.329,y,z),.008,n=6)
rod(strobe,(0,0,-.043),(0,0,.042),.045,beacon)
rod(iron,(0,.2,.219),(0,.2,.25),.063)

# Tapered tail boom, swept fin and low horizontal stabilizer.
n = (16,8,6)[lod]
def section(y,r):
    return [(cos(2*pi*i/n)*r,y,.73+.054*(y-.637)+sin(2*pi*i/n)*r) for i in range(n)]


rings = [(.623,.158),(1.729,.087),(1.819,.081),(2.263,.052)]
for mat,((a,r),(b,t)) in zip([hull_paint,team,hull_paint],zip(rings,rings[1:])):
    mesh(body,mat,section(a,r)+section(b,t),[((i+1)%n,i,i+n,(i+1)%n+n) for i in range(n)])
hull(hull_paint,0,.054,[(1.974,.815),(2.276,.761),(2.457,1.398),(2.283,1.398)])
hull(ochre,0,.058,[(2.24,1.324),(2.436,1.324),(2.457,1.398),(2.283,1.398)])
block(trim,(0,1.85,.833),(.743,.176,.033))
if lod<2:
    for s in (-1,1):
        block(ochre,(s*.358,1.85,.834),(.042,.178,.036))
    rod(iron,(0,2.23,.77),(0,2.393,.581),.014)
    rod(iron,(0,.465,.346),(0,.552,.147),.008)
    rod(iron,(0,1.28,.799),(0,1.334,.971),.009)
    rod(optic,(0,2.393,1.39),(0,2.393,1.432),.024)

# Separate hubs. The main rotor clears the swept volume of the tail rotor.
rod(iron,(0,.05,1.001),(0,.05,1.33),.047)
rod(iron,(-.046,2.33,1.22),(.092,2.33,1.22),.034)
rod(iron,(0,0,-.041),(0,0,.048),.096,rotor)
rod(alloy,(-.011,0,0),(.026,0,0),.046,tail)
if lod<2:
    rod(alloy,(0,.05,1.143),(0,.05,1.26),.061)
    rod(iron,(0,.05,1.208),(0,.05,1.237),.113)
    rod(trim,(0,0,.041),(0,0,.078),.082,rotor)
for i in range(4):
    a=i*pi/2
    def blade(mat,start,end,width):
        r = (start+end)/2
        block(mat,(r*cos(a),r*sin(a),0),(end-start,width,.024 if mat==alloy else .017),rotor,a,"Z")
    blade(iron,.061,1.816,.101)
    blade(ochre,1.816,1.92,.101)
    block(iron,(0,.156*cos(a),.156*sin(a)),(.014,.279,.048),tail,a)
    if lod<2:
        block(white,(0,.289*cos(a),.289*sin(a)),(.016,.034,.05),tail,a)
        blade(alloy,.082,.235,.113)
        r=.081
        rod(alloy,(r*cos(a),r*sin(a),-.113),(r*cos(a+.67),r*sin(a+.67),0),.01,rotor)

# Precast lifting deck with flush paint, landing marks and recessed perimeter lamps.
rod(iron,(0,0,0),(0,0,.099),1.6,pad,8)
rod(deck,(0,0,.099),(0,0,.147),1.543,pad,8)
def arc(r,a,z=.149):
    return (r*cos(a),r*sin(a),z)


def stripe(mat,r,a,b,t):
    mesh(pad,mat,[arc(r,a),arc(t,a),arc(t,b),arc(r,b)],[(0,1,2,3)])


count=(80,48,32)[lod]
for i in range(count):
    stripe(white,1,i*2*pi/count,(i+1)*2*pi/count,1.096)
for x,y,w,d in ((-.26,0,.1,.8),(.26,0,.1,.8),(0,0,.42,.1)):
    mesh(pad,white,[(x+u*w/2,y+v*d/2,.149) for u,v in [(-1,-1),(1,-1),(1,1),(-1,1)]],[(0,1,2,3)])
for i in range(8):
    a=(i+.5)*pi/4
    block(pad_light,arc(1.342,a,.176),(.067,.149,.043),lenses,a,"Z")
    block(iron,arc(1.342,a,.149),(.126,.219,.027),pad,a,"Z")
    if lod<2:
        for s in (-1,1):
            for j in range(4):
                b=a+s*(.119+.061*j)
                block(ochre,arc(1.31/cos(b-a),b,.149),(.11,.048,.005),pad,a+s*.333,"Z")
        block(iron,arc(.662,a-pi/8,.147),(1.27,.007,.002),pad,a-pi/8,"Z")
        if not lod:
            for s in (-1,1):
                b=a+s*.244
                rod(iron,arc(1.193,b),arc(1.193,b,.154),.043,pad)
                rod(alloy,arc(1.193,b,.154),arc(1.193,b,.16),.023,pad,6)
            for j in range(-6,7):
                b=a+j*.043
                block(rubber,arc(1.347/cos(b-a),b,.069),(.29,.037,.037),pad,a,"Z")

# Keep only the lights as separate draws on TV.
baked = material("Equipment", (1,1,1), .23)
vertex = baked.node_tree.nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
baked.node_tree.links.new(vertex.outputs[0],baked.node_tree.nodes.get("Principled BSDF").inputs["Base Color"])
for parent,(verts,faces,slots,indices) in parts.items():
    data=bpy.data.meshes.new(parent.name)
    data.from_pydata(verts,[],faces)
    colors=data.color_attributes.new(name="Color",type="FLOAT_COLOR",domain="CORNER") if lod and parent not in (lenses,beacon) else None
    for face,i in zip(data.polygons,indices):
        mat=slots[i]
        if colors is not None:
            color=mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value
            for loop in face.loop_indices:
                colors.data[loop].color=color
            mat=baked
        if mat.name not in data.materials:
            data.materials.append(mat)
        face.material_index=data.materials.find(mat.name)
    obj=bpy.data.objects.new({beacon:"Strobe",lenses:"PadLight"}.get(parent,parent.name+" shell"),data)
    scene.collection.objects.link(obj)
    obj.parent=parent
    if not lod:
        bevel=obj.modifiers.new("Panel edges","BEVEL")
        bevel.width,bevel.segments,bevel.harden_normals=.002,1,True
        obj.modifiers.new("Panel normals","WEIGHTED_NORMAL")


root = pad if opts.out.stem.startswith("helipad") else body
bpy.ops.object.select_all(action="DESELECT")
for obj in [root, *root.children_recursive]:
    obj.select_set(True)
opts.out.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()),export_format="GLB",export_yup=True,
                          use_selection=True,export_apply=True,export_animations=False)
if opts.still:
    body.scale = (.8,.8,.8)
    body.location.z = .15
    rotor.rotation_euler.z = -.155
    tail.rotation_euler.x = .477
    bpy.ops.mesh.primitive_plane_add(size=2000,location=(0,0,-.003))
    bpy.context.object.data.materials.append(material("Studio",(.027,.034,.047),.28,.43))
    scene.world=bpy.data.worlds.new("Sky")
    scene.world.use_nodes=True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value=(.38,.49,.69,1)
    aim=Vector((0,.1,.617))
    for xyz,kelvin,power,size in [((4,-6,8),(1,.84,.6),1700,5),((-3,-1,6),(.6,.77,1),1100,5),
                                  ((-4,5,7),(.99,.72,.41),2800,4),((6,5,4),(.56,.73,1),650,3)]:
        bpy.ops.object.light_add(type="AREA",location=xyz)
        lamp=bpy.context.object
        lamp.rotation_euler=(aim-lamp.location).to_track_quat("-Z","Y").to_euler()
        lamp.data.color,lamp.data.energy,lamp.data.size=kelvin,power,size
    bpy.ops.object.camera_add(location=(5.72,-4.9,3.7))
    cam=scene.camera=bpy.context.object
    cam.rotation_euler=(aim-cam.location).to_track_quat("-Z","Y").to_euler()
    cam.data.lens=80
    scene.render.engine="CYCLES"
    scene.cycles.samples=6
    scene.cycles.max_bounces=3
    scene.cycles.use_denoising=True
    scene.render.resolution_x,scene.render.resolution_y=1320,912
    scene.render.filepath=str(opts.still.resolve())
    bpy.ops.render.render(write_still=True)
