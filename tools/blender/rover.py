"""R-28 recon rover. Blender 4.5. Front -Y, wheel contact Z=0, War Room scale."""
import argparse
from collections import defaultdict
from math import pi, cos, sin
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"


def material(name, rgb, metal=.4, rough=.5, glow=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (*rgb, 1)
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
    if glow:
        bs.inputs["Emission Color"].default_value = (*rgb, 1)
        bs.inputs["Emission Strength"].default_value = glow
    return m


paint = material("RoverPaint", (.159, .174, .086))
team = material("RoverTeam", (.047, .58, .57), .23)
head = material("RoverHead", (1, .83, .53), .19, .18, 2.75)
tail = material("RoverTail", (.89, .03, .007), .24, .32, .94)
dark = material("Blackened iron", (.045, .055, .059), .67, .42)
alloy = material("Bright zinc", (.39, .415, .42), .82, .25)
rubber = material("All terrain rubber", (.018, .021, .024), .07, .76)
tread = material("Wear ribs", (.027, .031, .032), .12, .71)
glass = material("Ballistic glass", (.017, .063, .099), .51, .13)
olive = material("Field drab", (.091, .104, .053), .23, .63)
sand = material("Field pack", (.28, .213, .11), .1, .77)
gold = material("Tow points", (.94, .31, .031), .52)
mark = material("Stencil", (.76, .74, .596), .23)
packed = material("Rover detail", (1, 1, 1), .32)
vertex = packed.node_tree.nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
packed.node_tree.links.new(vertex.outputs["Color"], packed.node_tree.nodes["Principled BSDF"].inputs["Base Color"])


def pivot(name, pos=(0, 0, 0), parent=None):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


body = pivot("Body")
gun = pivot("Gun", (0, .164, .777), body)
parts = defaultdict(lambda: ([], [], []))


def mesh(mat, vertices, polygons, parent=body):
    vs, fs, mats = parts[parent]
    offset = len(vs)
    vs.extend(vertices)
    fs.extend(tuple(offset+i for i in face) for face in polygons)
    mats.extend([mat]*len(polygons))


def extrusion(mat, vertices, parent=body):
    n = len(vertices)//2
    mesh(mat, vertices, [tuple(reversed(range(n))), tuple(range(n, n*2))] +
         [(i, (i+1)%n, (i+1)%n+n, i+n) for i in range(n)], parent)


def box(mat, at, size, parent=body, angle=0, axis="X"):
    q = Matrix.Rotation(angle, 3, axis)
    w, d, h = [s/2 for s in size]
    extrusion(mat, [Vector(at)+q@Vector((x, y, z)) for z in (-h, h)
                    for x, y in ((-w, -d), (w, -d), (w, d), (-w, d))], parent)


def rod(mat, a, b, r, parent=body, n=None):
    n = n or (14, 8, 5)[lod]
    q = Vector((0, 0, 1)).rotation_difference((Vector(b)-Vector(a)).normalized())
    extrusion(mat, [Vector(p)+q@Vector((r*cos(i*2*pi/n), r*sin(i*2*pi/n), 0))
                    for p in (a, b) for i in range(n)], parent)


def profile(mat, x, width, yz, parent=body):
    extrusion(mat, [(x+side*width/2, y, z) for side in (-1, 1) for y, z in yz], parent)


def panel(mat, pts, sign=1, parent=body):
    mesh(mat, pts, [(0, 1, 2, 3) if sign > 0 else (3, 2, 1, 0)], parent)


def face(mat, x, y, z, width, height, sign=1):
    panel(mat, [(x+a*width/2, y, z+b*height/2) for a, b in ((-1,-1), (1,-1), (1,1), (-1,1))], sign)


# Independent wheel pivots spin around local X. Split tread blocks on the hero tyres.
for s, label in ((-1, "L"), (1, "R")):
    for y, axle in ((-.42, "F"), (.4, "R")):
        w = pivot("Wheel"+axle+label, (s*.31, y, .15))
        rod(rubber, (-.06, 0, 0), (.06, 0, 0), .143 if not lod else .15, w, (28, 12, 8)[lod])
        if lod == 2:
            mesh(olive, [(s*.061, .084*cos(i*pi/4), .084*sin(i*pi/4)) for i in range(8)],
                 [tuple(range(8)) if s>0 else tuple(reversed(range(8)))], w)
            panel(dark, [(s*.062, a*.058, b*.018) for a,b in ((-1,-1),(1,-1),(1,1),(-1,1))], s, w)
            continue
        rod(tread, (s*.054,0,0), (s*.064,0,0), .121, w)
        rod(olive, (s*.06,0,0), (s*.068,0,0), .09, w)
        rod(dark, (s*.066,0,0), (s*.07,0,0), .067, w)
        box(olive, (s*.072, 0, 0), (.014, .115, .032), w)
        if lod:
            continue
        for i in range(20):
            a = i*pi/10
            for side in (-1, 1):
                box(tread, (side*.03, -.144*sin(a), .144*cos(a)), (.06, .029, .012), w, a)
        for i in range(8):
            a = i*pi/4
            py, pz = .076*cos(a), .076*sin(a)
            rod(alloy, (s*.066, py, pz), (s*.073, py, pz), .006, w, 6)
        rod(olive, (s*.07, 0, 0), (s*.086, 0, 0), .038, w, 8)
        rod(alloy, (s*.085, 0, 0), (s*.087, 0, 0), .016, w, 6)

# Narrow armoured keel clears full tyre diameter. Wider sill and flared mudguards above.
profile(paint, 0, .49, [(-.615,.25),(-.5,.156),(.51,.156),(.609,.24),(.609,.475),
                         (.24,.519),(-.192,.515),(-.615,.448)])
box(paint, (0, .005, .383), (.606, 1.19, .121))
box(dark, (0, -.633, .265), (.68, .084, .069))
box(dark, (0, .614, .257), (.667, .074, .065))
face(rubber, 0, -.616, .37, .414, .126)
for s in (-1, 1):
    for y in (-.42, .4):
        box(paint, (s*.323, y, .353), (.126, .374, .046))
    face(head, s*.235, -.617, .404, .113, .044)
    face(tail, s*.235, .611, .39, .092, .039, -1)
    panel(team, [(s*.307,y,z) for y,z in ((-.169,.359),(.041,.359),(.041,.409),(-.169,.409))],s)
    if lod == 2:
        continue
    box(paint, (s*.271, .006, .325), (.068,.414,.238))
    box(dark, (s*.322,.003,.183), (.108,.446,.037))
    box(olive, (s*.281, .006,.465), (.055,.415,.075))
    box(dark, (s*.239,-.605,.402), (.134,.022,.075))
    box(dark, (s*.243,.602,.39), (.123,.015,.069))
    box(gold, (s*.204,-.681,.255), (.048,.023,.029))
    for y in (-.42,.4):
        for end in (-1,1):
            box(paint, (s*.32,y+end*.187,.309), (.119,.073,.027), angle=-end*.87)
    if not lod:
        for y in (-.15,-.071,.008,.087,.166):
            box(olive,(s*.328,y,.202),(.076,.019,.008))
        for y in (-.17,.175):
            for z in (.246,.421):
                rod(alloy,(s*.3,y,z),(s*.309,y,z),.007,n=6)
        box(dark,(s*.307,.147,.466),(.017,.064,.012))
        box(dark,(s*.225,-.624,.443),(.141,.054,.013))
        box(olive,(s*.223,-.531,.471),(.028,.063,.031),angle=.15)
        rod(dark,(s*.172,-.665,.276),(s*.172,-.646,.445),.012)
        box(mark,(s*.234,-.674,.276),(.073,.005,.016))

# Sloped ceramic bonnet, protected split intake and recovery winch.
if lod < 2:
    box(olive, (0,-.415,.494), (.328,.27,.032), angle=.151)
    for j in range(7):
        box(dark, ((j-3)*.047,-.62,.374), (.017,.021,.114))
    box(dark, (0,-.666,.288), (.22,.056,.078))
    box(alloy, (0,-.694,.29), (.137,.013,.028))
    if lod == 0:
        rod(dark,(-.174,-.646,.445),(.174,-.646,.445),.012)
        for j in range(7):
            box(dark, (0,-.466+.022*j,.505+.0034*j), (.202,.011,.012),angle=.27)
        for x in (-.068,.068):
            rod(alloy,(x,-.697,.315),(x,-.697,.265),.008,n=8)

# Enclosed two-seat cab with raked windscreen, clear side panels and rain gutters.
profile(glass, 0, .536, [(-.226,.499),(.335,.499),(.293,.727),(-.106,.727)])
box(paint, (0,.095,.75), (.576,.469,.05))
for s in (-1,1):
    box(paint, (s*.266,-.163,.616), (.032,.035,.269),angle=-.481)
    if lod < 2:
        box(olive,(s*.265,.314,.618),(.046,.045,.254),angle=.185)
        box(dark,(s*.271,.18,.618),(.018,.02,.234))
        box(dark,(s*.273,.065,.511),(.041,.546,.024))
        rod(dark,(s*.269,-.125,.58),(s*.341,-.159,.607),.009,n=5)
        box(paint,(s*.351,-.156,.628),(.049,.038,.08))
        box(glass,(s*.351,-.135,.628),(.043,.009,.073))
        if lod == 0:
            rod(olive,(s*.249,-.123,.794),(s*.249,.304,.794),.014)
            for y in (-.098,.072,.285):
                box(dark,(s*.248,y,.779),(.029,.025,.025))
            rod(dark,(s*.107,-.226,.523),(s*.193,-.181,.604),.006,n=6)
            rod(dark,(s*.091,-.193,.591),(s*.226,-.172,.628),.005,n=6)
if lod < 2:
    box(dark, (0,-.17,.617),(.018,.013,.259),angle=-.482)
    box(dark,(0,-.131,.764),(.414,.047,.05))
    for x in (-.14,-.046,.046,.14):
        face(head,x,-.156,.766,.067,.023)
    if lod == 0:
        for y in (-.053,.038,.129,.22):
            box(olive,(0,y,.777),(.469,.037,.01))
        for i in range(3):
            box(mark,(-.176+.031*i,-.026,.785),(.018,.097,.009))

# Rear-mounted spare tyre, stowed bags, radio whip and jerry can.
rod(rubber, (0,.575,.467),(0,.692,.467),.139,n=(24,12,8)[lod])
rod(dark, (-.227,.487,.422),(-.248,.551,1.102),.004,n=4)
if lod < 2:
    rod(olive,(0,.687,.467),(0,.704,.467),.079)
    rod(olive,(-.227,.487,.455),(-.234,.51,.672),.019)
    box(sand, (.16,.473,.55),(.223,.201,.158))
    box(olive, (-.135,.453,.543),(.168,.152,.117))
    box(olive,(.205,.621,.514),(.121,.084,.179))
    if lod == 0:
        for x in (.101,.212):
            box(dark,(x,.473,.55),(.019,.207,.165))
        for i in range(18):
            a = i*pi/9
            box(tread,(.14*cos(a),.635,.467+.14*sin(a)),(.014,.108,.029),angle=-a,axis="Y")
        for sign in (-1,1):
            box(paint,(.205,.666,.514),(.012,.014,.161),angle=sign*.595,axis="Y")
        box(olive,(.205,.621,.613),(.086,.051,.028))

# Detachable, independently slewing sensor and gun pod. Keep its base clear of the rack.
box(olive,(0,0,.031),(.207,.216,.061),gun)
box(dark,(0,-.069,.116),(.095,.302,.096),gun)
rod(dark,(0,-.193,.128),(0,-.582,.128),.014,gun,n=(12,8,4)[lod])
box(olive,(.093,.004,.102),(.098,.146,.113),gun)
if lod < 2:
    rod(dark,(0,0,.012),(0,0,.079),.108,gun)
    box(paint,(-.078,-.041,.138),(.059,.147,.114),gun)
    box(glass,(-.078,-.118,.139),(.044,.012,.076),gun)
    box(olive,(0,-.102,.172),(.062,.156,.037),gun)
    rod(olive,(0,-.219,.128),(0,-.396,.128),.023,gun)
    rod(dark,(0,-.55,.128),(0,-.623,.128),.024,gun)
    if lod == 0:
        for j in range(6):
            box(rubber,(.022,-.241-j*.023,.128),(.005,.012,.013),gun)
        for k in (-1,1):
            box(olive,(k*.052,-.102,.112),(.011,.172,.074),gun)
            rod(alloy,(k*.05,-.061,.115),(k*.065,-.061,.115),.018,gun,n=8)
        box(olive,(.093,.004,.161),(.108,.153,.02),gun)
        box(dark,(.093,.004,.174),(.037,.088,.014),gun)
        rod(rubber,(0,-.622,.128),(0,-.626,.128),.015,gun,n=8)

# Merge permanent finishes per pivot for the lighter meshes. Preserve paint, markings and
# lamps as independent slots so parked and moving units can share the same geometry.
for parent, (points, faces, finishes) in parts.items():
    data = bpy.data.meshes.new(parent.name)
    data.from_pydata(points, [], faces)
    if lod:
        colors = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for f, mat in zip(data.polygons, finishes):
        target = mat
        if lod:
            rgb = (1, 1, 1, 1)
            if mat not in (paint, head, tail, team):
                target = packed
                rgb = mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value
            for idx in f.loop_indices:
                colors.data[idx].color = rgb
        if target.name not in data.materials:
            data.materials.append(target)
        f.material_index = data.materials.find(target.name)
    obj = bpy.data.objects.new(parent.name+"Skin", data)
    scene.collection.objects.link(obj)
    obj.parent = parent
    if not lod:
        mod = obj.modifiers.new("Panel radii","BEVEL")
        mod.width, mod.segments, mod.harden_normals = .0025, 1, True
        obj.modifiers.new("Broad faces","WEIGHTED_NORMAL")
opts.out.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()),export_apply=True,export_yup=True,export_format="GLB")
