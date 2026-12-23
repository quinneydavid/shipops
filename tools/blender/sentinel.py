"""Sentinel D-28, a human dock loader fitted with a guard ram.

Blender 4.5. Dimensions in metres, forward along -Y. The legs use an analytic
two-link solve so planted feet remain level under a moving load.
"""
import argparse
import math
from math import sin, cos, atan2, acos
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
parser.add_argument("--still", type=Path, help="Optional local studio render after export")
parser.add_argument("--pose", default="idle")
opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.render.fps = 24
scene.frame_start = 0
scene.frame_end = 24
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
amber = material("Beacon", (1, .222, .009), .04, .21, 1.9)
white = material("Stencil", (.84, .81, .65), .14)


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj



pelvis = pivot("Chassis", pos=(0, 0, 1.64))
body = pivot("House", pelvis, (0, 0, .23))
head = pivot("Scanner", body, (0, -.225, 1.012))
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


def axle(parent, width, r, x=0, y=0, z=0, mat=iron):
    rod(mat, (x-width/2,y,z), (x+width/2,y,z), r, parent, (16,8,6)[lod])


def bearing(parent, side, radius, length, y=0, z=0):
    axle(parent, length, radius, y=y, z=z)
    if lod < 2:
        axle(parent, .05, radius*.76, side*(length/2+.012), y, z, ochre)
        if not lod:
            axle(parent, .034, radius*.43, side*(length/2+.04), y, z, iron)
            for j in range(6):
                a = j*pi/3
                axle(parent, .017, .012, side*(length/2+.041), y+radius*.588*cos(a), z+radius*.588*sin(a), alloy)


# Short fifth-wheel coupling between chassis and upper structure.
block(trim,(0,0,0),(1.023,.544,.326),pelvis)
rod(iron,(0,0,.097),(0,0,.362),.344,pelvis)
if lod < 2:
    for z in (.17,.243,.313):
        rod(alloy,(0,0,z),(0,0,z+.032),.358,pelvis)
    block(hull_paint,(0,-.276,.01),(.428,.125,.305),pelvis)
    for s in (-1,1):
        block(ochre,(s*.145,-.344,.01),(.08,.036,.182),pelvis,.29,'Y')

# Faceted armoured nacelle, ventilated counterweight, roof beacon and lidar.
hull(hull_paint,0,1.24,[(-.34,.042),(.45,.042),(.51,.317),(.468,.948),
                         (-.385,.948),(-.58,.725),(-.58,.323)])
block(trim,(0,.583,.513),(.962,.353,.798))
block(iron,(0,-.59,.56),(.78,.035,.263))
block(team,(0,-.604,.355),(.516,.047,.075))
block(iron,(0,0,.197),(.82,.581,.343),head)
block(trim,(0,.015,.374),(.898,.706,.112),head)
block(glass,(0,-.291,.201),(.726,.06,.218),head)
block(optic,(0,-.334,.209),(.574,.032,.091),head)
if lod < 2:
    rod(iron,(0,-.225,.943),(0,-.225,1.075),.242)
    for i in range(4):
        block(trim,(0,-.624,.46+.062*i),(.708,.045,.025))
    for i in range(6):
        block(iron,(0,.776,.269+.098*i),(.846,.051,.049))
    for s in (-1,1):
        block(trim,(s*.514,-.574,.549),(.157,.128,.473))
        block(white,(s*.507,-.645,.59),(.076,.02,.213))
        block(iron,(s*.438,.012,.188),(.106,.34,.304),head)
        block(ochre,(s*.497,.016,.216),(.026,.203,.109),head)
        rod(iron,(s*.471,.371,.131),(s*.471,.377,1.016),.081)
        rod(iron,(s*.287,.398,.974),(s*.287,.398,1.136),.044)
    rod(iron,(-.287,.398,1.127),(.287,.398,1.127),.04)
    rod(iron,(.495,.209,.927),(.495,.209,1.05),.111)
    rod(amber,(.495,.209,1.05),(.495,.209,1.19),.08)
rod(iron,(-.531,.201,.926),(-.531,.201,1.174),.044)
rod(alloy,(-.531,.201,1.11),(-.549,.237,1.702),.014)
if not lod:
    for i in range(6):
        block(iron,(0,i*.048-.062,.443),(.577,.024,.022),head)
    for s in (-1,1):
        for y in (-.21,.12):
            rod(iron,(s*.29,y,.436),(s*.29,y,.493),.014,head)
        rod(iron,(s*.29,-.21,.493),(s*.29,.12,.493),.015,head)
        rod(alloy,(s*.306,-.321,.21),(s*.306,-.344,.21),.055,head)
        for z in (.221,.876):
            rod(alloy,(s*.319,-.543 if z<.3 else -.46,z),(s*.319,-.557 if z<.3 else -.483,z),.024)
        for i in range(4):
            block(iron,(s*.615,-.404,.323+i*.1),(.037,.152,.04))
        for j in range(4):
            x=s*(.219+.055*j)
            rod(rubber,(x,.442,.227),(x,.452,-.083),.021)
            rod(rubber,(x,.452,-.083),(x,.23,-.209),.021)

legs, arms, jaws = [], [], []
upper, lower, sole = .769, .828, .227
for s, side in [(-1,"L"),(1,"R")]:
    hip = pivot("Hip"+side,pelvis,(s*.411,0,0))
    knee = pivot("Knee"+side,hip,(0,0,-upper))
    ankle = pivot("Ankle"+side,knee,(0,0,-lower))
    legs.append((s,hip,knee,ankle))
    bearing(hip,s,.239,.459)
    block(trim,(0,0,-.386),(.31,.306,.711),hip)
    block(hull_paint,(0,-.134,-.373),(.385,.192,.426),hip)
    bearing(knee,s,.21,.503)
    hull(hull_paint,0,.41,[(-.144,-.749),(.109,-.749),(.196,-.134),(.01,.019),(-.261,-.108)],knee)
    block(iron,(0,0,-.749),(.246,.209,.164),knee)
    block(ochre,(0,-.219,-.258),(.415,.064,.081),knee,.177)
    block(rubber,(0,-.081,-.17),(.584,.878,.114),ankle)
    hull(trim,0,.524,[(-.504,-.128),(.31,-.128),(.245,.057),(-.143,.057),(-.478,-.034)],ankle)
    if lod < 2:
        axle(ankle,.521,.146)
        axle(ankle,.054,.106,s*.275,mat=alloy)
        block(hull_paint,(0,-.411,-.079),(.546,.228,.118),ankle,.208)
        block(ochre,(0,-.525,-.075),(.39,.013,.064),ankle)
        block(trim,(0,-.227,.015),(.335,.119,.301),knee)
        rod(iron,(s*.178,.26,-.103),(s*.178,.136,-.614),.069,knee)
        rod(alloy,(s*.178,.136,-.614),(s*.178,.035,-.818),.042,knee)
        block(trim,(0,-.213,-.156),(.285,.079,.11),knee)
        if not lod:
            for sign_ in (-1,1):
                rod(iron,(sign_*.195,-.122,-.565),(sign_*.195,-.01,-.826),.035,knee)
                rod(alloy,(sign_*.21,-.171,-.264),(sign_*.21,-.11,-.543),.025,knee)
            for j in range(6):
                block(rubber,(0,-.461+j*.151,-.189),(.601,.069,.059),ankle)
            for j in range(3):
                block(iron,(s*.211,-.103,-.385-j*.087),(.019,.143,.039),knee)
            for sign in (-1,1):
                rod(alloy,(sign*.124,.12,-.646),(sign*.124,.171,-.131),.028,hip)
            for y in (.18,.227):
                rod(rubber,(s*.21,y,-.219),(s*.247,y+.034,-.512),.018,hip)
                rod(rubber,(s*.247,y+.034,-.512),(s*.179,y,-.775),.018,hip)

    # Yellow fenders protect hoist motors. A hydraulic ram and opposed
    # gripper both mount on the same quick-change forearm coupling.
    shoulder = pivot("Shoulder"+side,body,(s*.856,.009,.674))
    elbow = pivot("Elbow"+side,shoulder,(0,0,-.716))
    arms.append((s,shoulder,elbow))
    bearing(shoulder,s,.242,.555)
    hull(hull_paint,0,.532,[(-.354,-.128),(-.226,.183),(-.135,.326),(.255,.326),(.331,-.083)][::-1],shoulder)
    block(ochre,(0,-.311,.01),(.537,.063,.14),shoulder,-.374)
    block(iron,(0,0,-.438),(.31,.281,.537),shoulder)
    bearing(elbow,s,.204,.439)
    block(trim,(0,-.347,0),(.39,.59,.344),elbow)
    block(ochre,(0,-.607,.01),(.449,.213,.414),elbow)
    if lod < 2:
        block(team,(0,-.244,.19),(.422,.038,.071),shoulder,-.376)
        block(iron,(0,-.492,.169),(.337,.055,.039),elbow)
        rod(alloy,(0,.203,-.168),(0,.201,-.626),.057,shoulder)
        block(hull_paint,(s*.159,.012,-.395),(.094,.34,.341),shoulder)
        if not lod:
            for sign_ in (-1,1):
                for i in range(4):
                    block(alloy,(sign_*.173,-.132+i*.072,-.437),(.083,.033,.049),shoulder)
                rod(iron,(sign_*.139,-.058,.185),(sign_*.139,-.557,.184),.029,elbow)
            for y in (-.247,-.335,-.423):
                block(iron,(s*.2,y,.032),(.033,.035,.169),elbow)
            for j in range(3):
                block(iron,((j-1)*.126,-.61,.22),(.066,.203,.02),elbow,.304,"Z")
            for y in (-.105,.236):
                rod(iron,(s*.198,y,.319),(s*.198,y,.38),.022,shoulder)
            rod(iron,(s*.198,-.105,.38),(s*.198,.236,.38),.022,shoulder)
            for x in (-.117,.117):
                rod(rubber,(x,.252,-.117),(x,.264,-.623),.031,shoulder)
                rod(rubber,(x,.264,-.623),(x,.081,-.812),.031,shoulder)
    if s>0:
        ram = pivot("Ram",elbow,(0,-.7,0))
        muzzle = pivot("Muzzle",ram,(0,-.561,0))
        rod(iron,(0,.132,0),(0,-.527,0),.141,ram)
        rod(optic,(0,-.527,0),(0,-.564,0),.078,ram)
        if lod < 2:
            rod(alloy,(0,-.153,0),(0,-.239,0),.153,ram)
            rod(iron,(0,-.427,0),(0,-.55,0),.168,ram)
            for h in (-1,1):
                rod(alloy,(h*.136,.041,0),(h*.136,-.394,0),.032,ram)
    else:
        block(iron,(0,-.724,0),(.313,.18,.36),elbow)
        for k in (-1,1):
            finger = pivot("Jaw"+("Top" if k>0 else "Bottom"),elbow,(0,-.69,k*.118))
            jaws.append((k,finger))
            block(iron,(0,-.253,0),(.298,.522,.112),finger)
            block(ochre,(0,-.517,-k*.055),(.308,.086,.206),finger)
            if lod < 2:
                axle(finger,.391,.083,mat=alloy)
                if not lod:
                    for j in range(4):
                        block(alloy,(0,-.16-j*.087,-k*.061),(.278,.033,.036),finger)
                    for x in (-.129,.129):
                        block(ochre,(x,-.216,k*.078),(.031,.288,.047),finger)

# Keep only the lights and repaintable panels as separate draws on TV.
baked = material("Equipment", (1,1,1), .23)
vertex = baked.node_tree.nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
baked.node_tree.links.new(vertex.outputs[0],baked.node_tree.nodes.get("Principled BSDF").inputs["Base Color"])
for parent,(verts,faces,slots,indices) in parts.items():
    data=bpy.data.meshes.new(parent.name)
    data.from_pydata(verts,[],faces)
    colors=data.color_attributes.new(name="Color",type="FLOAT_COLOR",domain="CORNER") if lod else None
    for face,i in zip(data.polygons,indices):
        mat=slots[i]
        if lod and mat not in (optic,amber,team):
            color=mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value
            for loop in face.loop_indices:
                colors.data[loop].color=color
            mat=baked
        elif lod:
            for loop in face.loop_indices:
                colors.data[loop].color=(1,1,1,1)
        if mat.name not in data.materials:
            data.materials.append(mat)
        face.material_index=data.materials.find(mat.name)
    obj=bpy.data.objects.new(parent.name+" shell",data)
    scene.collection.objects.link(obj)
    obj.parent=parent
    if not lod:
        bevel=obj.modifiers.new("Panel edges","BEVEL")
        bevel.width,bevel.segments,bevel.harden_normals=.0085,1,True
        obj.modifiers.new("Panel normals","WEIGHTED_NORMAL")

if not lod:
    for s in (-1,1):
        font = bpy.data.curves.new("Dock ID","FONT")
        font.body,font.align_x,font.align_y,font.size = "D-28","CENTER","CENTER",.113
        font.materials.append(white)
        obj = bpy.data.objects.new("Dock ID",font)
        scene.collection.objects.link(obj)
        obj.parent = arms[0 if s<0 else 1][1]
        obj.location = (s*.269,.029,.25)
        obj.rotation_euler = (pi/2,0,s*pi/2)
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.convert(target="MESH")
        obj.select_set(False)


# Key identical channels for each action so blending never leaves an old
# posture on an unloaded joint. Retraction and impact use separate curves.
actions = ("idle","walk","work","carry","attack","hit","celebrate","retreat")
moving = [body,head,ram,pelvis] + [o for group in legs+arms+jaws for o in group[1:]]


def pose(name, t):
    walking = name in ("walk","carry","retreat")
    sign = -1 if name=="retreat" else 1
    breathing = sin(2*pi*t)
    impact = sin(pi*t)**4
    contact = sin(4*pi*t)**8 if name=="attack" else 0
    moving_load = name=="carry"
    reach = sin(pi*t)**2 if name=="work" else 0
    lift = impact if name=="celebrate" else 0
    stagger = impact if name=="hit" else 0
    twist = .042 * breathing if walking else .013 * breathing
    height = 1.64 + (.048*sin(4*pi*t) if walking else .01*breathing)
    height += -.11*reach + .115*lift - .281*stagger - .067*moving_load
    pelvis.location.z = height
    body.rotation_euler.x = -.055*walking + .074*reach - .17*stagger - .058*lift
    body.rotation_euler.z = twist - .18*stagger
    head.rotation_euler.z = .23*breathing if name=="idle" else -twist
    head.rotation_euler.x = reach*.166 + .071*contact - .082*lift
    ram.location.y = -.701 + .154*contact
    for s,hip,knee,ankle in legs:
        phase = (t + (.5 if s>0 else 0))%1
        gap = .196*sin(2*pi*phase)**2 if walking and phase<.5 else 0
        stride = .44*(4*abs(phase-.5)-1) if walking else .123*s
        offset = sign*stride
        drop = height-sole-gap
        angle = acos(min(1,max(-1,(drop**2+offset**2-upper**2-lower**2)/(2*upper*lower))))
        hip.rotation_euler.x = atan2(offset,drop)-atan2(lower*sin(angle),upper+lower*cos(angle))
        knee.rotation_euler.x = angle
        ankle.rotation_euler.x = -(hip.rotation_euler.x+angle)
    for s,shoulder,elbow in arms:
        swing = -s*.264*sign*cos(2*pi*t) if walking and not moving_load else 0
        arm = .022+s*.077+swing-.527*reach-.557*moving_load-.711*lift+.372*stagger
        pitch = .29+.103*s+.127*swing+.021*breathing+.285*reach-.405*moving_load-.835*lift+.331*stagger
        if name=="attack":
            arm, pitch = (-.254+.137*contact,-.043*contact) if s>0 else (-.48,.028)
        shoulder.rotation_euler.x = arm
        elbow.rotation_euler.x = pitch-arm
    for k,jaw in jaws:
        jaw.rotation_euler.x = -k*(.032 if moving_load else .337+.038*breathing-.318*reach+.227*lift)


for action in actions:
    for frame in range(25):
        pose(action,frame/24)
        for obj in moving:
            obj.keyframe_insert(data_path="location" if obj in (pelvis,ram) else "rotation_euler",frame=frame)
    for obj in moving:
        data=obj.animation_data
        clip=data.action
        data.action=None
        track=data.nla_tracks.new()
        track.name=action
        track.strips.new(action,0,clip)
        track.mute=True
scene.frame_set(0)
pose("idle",0)
opts.out.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()),export_format="GLB",export_yup=True,
                          export_animation_mode="NLA_TRACKS",export_apply=True,export_force_sampling=True)

if opts.still:
    if opts.pose not in actions:
        raise ValueError("Unknown action")
    pose(opts.pose,.18)
    bpy.ops.mesh.primitive_plane_add(size=2000,location=(0,0,-.003))
    bpy.context.object.data.materials.append(material("Studio",(.027,.034,.047),.28,.43))
    scene.world=bpy.data.worlds.new("Sky")
    scene.world.use_nodes=True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value=(.38,.49,.69,1)
    aim=Vector((0,-.12,1.755))
    for xyz,kelvin,power,size in [((4,-6,8),(1,.84,.6),1700,5),((-3,-1,6),(.6,.77,1),1100,5),
                                  ((-4,5,7),(.99,.72,.41),2800,4),((6,5,4),(.56,.73,1),650,3)]:
        bpy.ops.object.light_add(type="AREA",location=xyz)
        lamp=bpy.context.object
        lamp.rotation_euler=(aim-lamp.location).to_track_quat("-Z","Y").to_euler()
        lamp.data.color,lamp.data.energy,lamp.data.size=kelvin,power,size
    bpy.ops.object.camera_add(location=(5.3,-9.5,4.69))
    cam=scene.camera=bpy.context.object
    cam.rotation_euler=(aim-cam.location).to_track_quat("-Z","Y").to_euler()
    cam.data.lens=80
    scene.render.engine="CYCLES"
    scene.cycles.samples=6
    scene.cycles.max_bounces=3
    scene.cycles.use_denoising=True
    scene.render.resolution_x,scene.render.resolution_y=1140,1216
    scene.render.filepath=str(opts.still.resolve())
    bpy.ops.render.render(write_still=True)
