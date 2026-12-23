"""Outpost tank and APC. Blender 4.5. Front -Y, wheel contact Z=0, War Room scale."""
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
name = opts.out.stem.split("-")[0]
if name not in ("apc", "tank"):
    parser.error("Use tank or apc as the output basename")
tank = name == "tank"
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


paint = material("Hull", (.159, .174, .086))
team = material("Team", (.047, .58, .57), .23)
head = material("Headlamp", (1, .83, .53), .19, .18, 2.75)
tail = material("Taillamp", (.89, .03, .007), .24, .32, .94)
dark = material("Blackened iron", (.045, .055, .059), .67, .42)
alloy = material("Bright zinc", (.39, .415, .42), .82, .25)
rubber = material("All terrain rubber", (.018, .021, .024), .07, .76)
tread = material("Wear ribs", (.027, .031, .032), .12, .71)
glass = material("Ballistic glass", (.017, .063, .099), .51, .13)
olive = material("Field drab", (.091, .104, .053), .23, .63)
sand = material("Field pack", (.28, .213, .11), .1, .77)
gold = material("Tow points", (.94, .31, .031), .52)
mark = material("Stencil", (.76, .74, .596), .23)
packed = material("Armour detail", (1, 1, 1), .32)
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
turret = pivot("Turret", (0, .08, .56 if tank else .8), body)
gun = pivot("Gun", (0, -.48, .12) if tank else (0, -.27, .09), turret)
muzzle = pivot("Muzzle", (0, -1 if tank else -.67, 0), gun)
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


def station(at, shape, height, material, parent):
    # Shoulder corners recede into sloped front cheeks.
    x,y,z = at
    extrusion(material, [(x+u*k,y+v*k,z+h) for k,h in ((1,0),(.83,height)) for u,v in shape], parent)


def bolts(x,y,z):
    sign = 1 if x>0 else -1
    rod(alloy,(x,y,z),(x+.007*sign,y,z),.009,n=6)


# Contact patches and rotating hubs. Tracked road wheels turn inside the fixed armour skirts.
for s, side in [(-1,"L"),(1,"R")]:
    stations = [-.522,-.261,0,.261,.522] if tank else [-.62,-.22,.22,.62]
    r = .105 if tank else .17
    for i,y in enumerate(stations):
        w = pivot("Wheel"+side+str(i+1),(s*(.397 if tank else .38),y,r+(.021 if tank else 0)))
        rod(rubber,(-.065,0,0),(.065,0,0),r-(.007 if not lod and not tank else 0),w,(24,12,8)[lod])
        if lod == 2:
            mesh(olive, [(s*.066, r*.66*cos(i*pi/4), r*.66*sin(i*pi/4)) for i in range(8)],
                 [tuple(range(8)) if s>0 else tuple(reversed(range(8)))], w)
            panel(dark, [(s*.067,a*.045,b*.018) for a,b in ((-1,-1),(1,-1),(1,1),(-1,1))],s,w)
            continue
        rod(olive,(s*.063,0,0),(s*.071,0,0),r*.76,w)
        rod(dark,(s*.07,0,0),(s*.074,0,0),r*.54,w)
        box(olive,(s*.075,0,0),(.013,r*.88,.027),w)
        if lod:
            continue
        rod(olive,(s*.075,0,0),(s*.083,0,0),r*.28,w,n=8)
        for j in range(8):
            a=j*pi/4
            u,v=r*.642*cos(a),r*.642*sin(a)
            rod(alloy,(s*.069,u,v),(s*.079,u,v),.006,w,n=6)
        if not tank:
            for j in range(20):
                a=j*pi/10
                box(tread,(0,-.163*sin(a),.163*cos(a)),(.132,.032,.014),w,a)

if tank:
    profile(paint,0,.654,[(-.788,.27),(-.571,.16),(.702,.163),(.777,.247),(.777,.452),
                          (.621,.56),(-.315,.56),(-.788,.367)])
    box(olive,(0,0,.35),(.962,1.55,.072))
    box(dark,(0,.633,.548),(.497,.267,.039))
    for s in (-1,1):
        x = s*.397
        # Chamfered track runs wrap the front idler and the rear drive sprocket.
        profile(tread,x,.168,[(-.804,.179),(-.611,0),(.611,0),(.804,.179),
                               (.804,.241),(.582,.021),(-.582,.021),(-.804,.241)])
        box(rubber,(x,0,.304),(.159,1.59,.049))
        box(paint,(s*.459,.012,.288),(.051,1.378,.161))
        box(paint,(x,.434,.436),(.166,.513,.106))
        box(dark,(s*.391,-.68,.403),(.165,.154,.069))
        face(head,s*.39,-.759,.401,.11,.04)
        face(tail,s*.261,.78,.345,.072,.039,-1)
        if lod == 2:
            for end in (-1, 1):
                rod(olive,(x-.071,end*.685,.219),(x+.071,end*.685,.219),.095,n=6)
            continue
        for j in range(6):
            y = -.556+j*.228
            box(olive if j in (2,5) else paint,(s*.485,y,.289),(.015,.216,.148))
            if lod == 0:
                for dy in (-.079,.079):
                    bolts(s*.492,y+dy,.329)
                box(olive,(s*.477,y,.383),(.026,.152,.027))
        for end in (-1,1):
            y=end*.685
            rod(dark,(x-.069,y,.219),(x+.069,y,.219),.097,n=14)
            rod(olive,(x,y,.219),(x+s*.078,y,.219),.069,n=12)
            box(dark,(s*.216,end*.702,.241),(.091,.13,.059))
            box(gold,(s*.216,end*.764,.237),(.061,.067,.038))
            if lod == 0:
                for i in range(6):
                    q=(i+.5)/6
                    box(dark,(x,end*(.611+.192*q),.004+.18*q),(.179,.038,.018),angle=end*.752)
        if lod == 0:
            for j in range(5):
                box(olive,(s*.387,-.45+j*.159,.395),(.116,.142,.022))
                for dx in (-.036,.036):
                    rod(alloy,(s*.387+dx,-.461+j*.159,.405),(s*.387+dx,-.461+j*.159,.412),.007,n=6)
            box(mark,(s*.39,-.693,.439),(.087,.018,.007))
            for j in range(23):
                box(dark,(x,-.581+j*.053,.013),(.18,.029,.022))
            for y in (.242,.428,.609):
                box(sand,(x,y,.498),(.129,.145,.03))
                box(dark,(x,y,.513),(.14,.022,.016))
            for i in range(3):
                box(olive,(s*.159,-.704+i*.135,.409+i*.055),(.281,.123,.028),angle=.388)
    if lod < 2:
        for j in range(10):
            box(olive,(0,.527+.023*j,.573),(.433,.011,.018))
        box(dark,(0,.781,.355),(.359,.058,.107))
        rod(olive,(-.262,.777,.437),(.262,.777,.437),.028)
    shape = [(-.184,-.417),(.184,-.417),(.344,-.17),(.36,.228),(.253,.395),
             (-.253,.395),(-.36,.228),(-.344,-.17)]
    station((0,0,.012),shape,.219,paint,turret)
    box(olive,(0,.406,.123),(.539,.245,.163),turret)
    box(paint,(0,-.403,.121),(.231,.211,.185),turret)
    for s in (-1,1):
        box(team,(s*.271,.431,.124),(.012,.17,.064),turret)
        if lod < 2:
            for j in range(3):
                box(olive,(s*.334,-.118+j*.132,.127),(.062,.121,.143),turret,s*.23,"Y")
            box(dark,(s*.222,-.215,.223),(.097,.087,.036),turret)
            box(glass,(s*.222,-.26,.225),(.069,.014,.021),turret)
            if lod == 0:
                for j in range(4):
                    x=s*(.31+.012*j)
                    y=-.207+.048*j
                    rod(dark,(x,y,.151),(x+s*.041,y-.085,.202),.023,turret,n=8)
                box(sand,(s*.186,.418,.222),(.132,.168,.053),turret)
                box(dark,(s*.186,.418,.247),(.021,.171,.027),turret)
    rod(olive,(-.121,.082,.228),(-.121,.082,.283),.104,turret,n=(18,10,6)[lod])
    rod(dark,(.207,.395,.165),(.242,.479,.866),.005,turret,n=4)
    if lod < 2:
        rod(olive,(.125,.081,.228),(.125,.081,.259),.086,turret)
        box(olive,(-.119,-.013,.313),(.085,.135,.064),turret)
        rod(dark,(-.119,-.056,.327),(-.119,-.312,.327),.011,turret)
        box(dark,(.098,-.177,.273),(.108,.108,.095),turret)
        box(glass,(.098,-.234,.273),(.084,.016,.05),turret)
        if lod==0:
            for j in range(3):
                box(mark,(-.058+.043*j,-.206,.232),(.024,.136,.009),turret)
            for j in range(7):
                box(olive,(0,.397+.019*j,.208),(.207,.011,.015),turret)
            for j in range(8):
                a=j*pi/4
                x,y=-.121+.083*cos(a),.082+.083*sin(a)
                rod(alloy,(x,y,.281),(x,y,.292),.007,turret,n=6)
    rod(olive,(0,0,0),(0,-.91,0),.04,gun)
    rod(paint,(0,-.397,0),(0,-.577,0),.058,gun)
    rod(dark,(0,-.885,0),(0,-1,0),.055,gun)
    if lod<2:
        for a in (.026,.072,.118,.165,.338,.632,.851):
            rod(dark,(0,-a,0),(0,-a-.022,0),.049,gun)
        rod(rubber,(0,-.999,0),(0,-1.001,0),.031,gun)
else:
    # High rear troop bay, wedge nose and independently armoured wheel arches.
    profile(paint,0,.587,[(-.95,.405),(-.754,.225),(.818,.225),(.95,.299),(.95,.65),
                          (.821,.8),(-.304,.8),(-.921,.551)])
    profile(paint,0,.849,[(-.861,.368),(.874,.368),(.874,.61),(-.502,.61),(-.861,.496)])
    box(olive,(0,.952,.486),(.395,.031,.405))
    for s in (-1,1):
        box(olive,(s*.309,.515,.656),(.15,.569,.09))
        box(team,(s*.431,.534,.473),(.019,.294,.079))
        box(dark,(s*.293,-.877,.463),(.119,.092,.084))
        face(head,s*.293,-.925,.463,.095,.044)
        face(tail,s*.247,.954,.563,.069,.039,-1)
        box(olive,(s*.149,.53,.803),(.225,.268,.035))
        box(glass,(s*.121,-.428,.751),(.207,.141,.031),angle=.377)
        if lod == 2:
            continue
        for j in range(4):
            y=-.633+j*.423
            box(olive,(s*.433,y,.383),(.069,.361,.052))
            if lod == 0:
                for dy in (-.136,.136):
                    bolts(s*.468,y+dy,.386)
        box(olive,(s*.258,-.616,.617),(.111,.226,.079),angle=.383)
        box(dark,(s*.249,.942,.556),(.112,.021,.094))
        box(gold,(s*.222,-.901,.341),(.051,.055,.041))
        box(paint,(s*.121,-.365,.796),(.228,.037,.041))
        if lod==0:
            for i in range(2):
                box(olive,(s*.367,-.291+i*.246,.621),(.096,.221,.035))
                for j in range(4):
                    box(dark,(s*.367,-.362+i*.246+j*.044,.639),(.073,.011,.009))
            box(mark,(s*.396,-.777,.532),(.054,.058,.009),angle=.307)
            for i in range(3):
                y=.323+i*.177
                box(sand,(s*.322,y,.711),(.139,.155,.061))
                box(dark,(s*.322,y,.745),(.151,.022,.021))
            for i in range(4):
                box(olive,(s*.43,-.485+i*.194,.504),(.022,.181,.157))
                bolts(s*.441,-.472+i*.194,.552)
            box(dark,(s*.184,.978,.507),(.031,.023,.196))
            for dx in (-.069,.069):
                box(dark,(s*.149+dx,.431,.827),(.034,.06,.019))
    if lod < 2:
        if lod==0:
            for x in (-.104,0,.104):
                box(olive,(x,-.947,.51),(.077,.016,.049))
            for i in range(2):
                box(mark,(.031-i*.062,-.221,.803),(.032,.106,.008))
            for i in range(6):
                a=i*pi/3
                x,y=-.061+.057*cos(a),.04+.057*sin(a)
                rod(alloy,(x,y,.21),(x,y,.217),.006,turret,n=6)
        for i in range(7):
            box(dark,(0,-.82+.036*i,.598+.0147*i),(.276,.018,.022),angle=.39)
        box(dark,(0,-.948,.399),(.275,.039,.046))
    station((0,0,.012),[(.239*cos(i*pi/4),.246*sin(i*pi/4)) for i in range(8)],.16,paint,turret)
    box(olive,(0,-.176,.099),(.104,.211,.103),turret)
    rod(dark,(0,0,0),(0,-.622,0),.021,gun)
    rod(olive,(0,-.591,0),(0,-.67,0),.036,gun)
    # Route the radio whip through the rotating station, clear of the barrel sweep.
    rod(dark,(-.126,.111,.137),(-.155,.184,.52),.005,turret,n=4)
    if lod < 2:
        rod(olive,(-.061,.04,.166),(-.061,.04,.212),.08,turret)
        box(dark,(.097,-.04,.178),(.077,.105,.074),turret)
        box(glass,(.097,-.099,.181),(.061,.015,.05),turret)
        rod(olive,(0,-.012,0),(0,-.229,0),.034,gun)
        rod(rubber,(0,-.669,0),(0,-.672,0),.02,gun)
        for side in (-1,1):
            box(olive,(side*.218,-.028,.108),(.072,.184,.064),turret)
            if lod==0:
                for i in range(3):
                    rod(dark,(side*.224,-.023+i*.042,.113),(side*.256,-.063+i*.042,.166),.015,turret,n=6)

rod(dark,(0,0,-.009),(0,0,.024),.298 if tank else .204,turret,n=(18,10,6)[lod])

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
