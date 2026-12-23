"""C-28 Mule, human 6x6 logistics carrier. Blender 4.5, metres, forward -Y.

The map scales this vehicle by 0.30. Wheel pivots are driven by travelled distance.
All cargo modules share the harbour deck datum. No external resources.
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
parser.add_argument("--still", type=Path, help="Optional local studio render after export")
parser.add_argument("--cargo", choices=("canvas", "crates", "fuel", "flat"), default="canvas")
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


hull_paint = material("Hull", (.14, .17, .083), .32)
trim = material("Deep olive", (.069, .09, .045), .37)
iron = material("Chassis", (.042, .05, .057), .6)
rubber = material("Rubber", (.013, .016, .019), .02, .72)
alloy = material("Brushed alloy", (.4, .445, .475), .84, .29)
ochre = material("Recovery points", (.93, .38, .018), .31)
glass = material("Glazing", (.018, .065, .094), .38, .105)
team = material("Team", (.025, .57, .65), .16)
head = material("Headlamp", (1, .92, .73), .11, .23, 3)
tail = material("Taillamp", (.85, .032, .01), .14, .22, 1.4)
cloth = material("Waxed canvas", (.24, .215, .134), .01, .83)
webbing = material("Webbing", (.089, .093, .057), .05, .75)
sand = material("Sand", (.48, .386, .2), .17)
white = material("Stencil", (.84, .81, .65), .14)


def pivot(name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


root = pivot("Mule")
body = pivot("Body", root)
deck = .455 / .30
canvas, crates, fuel = [pivot(name, body, (0, 1.2, deck)) for name in ("Canvas", "Crates", "Fuel")]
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
    # Counterclockwise outline in the YZ plane, extruded across the vehicle.
    n = len(profile)
    mesh(parent, mat, [(x + side * width / 2, y, z) for side in (-1, 1) for y, z in profile],
         [tuple(reversed(range(n))), tuple(range(n, n * 2))] +
         [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])


def panel(mat, points, parent=body):
    mesh(parent, mat, points, [tuple(range(len(points)))])


# Backbone, bunker cab and nose. A raked split windscreen sits under a deep visor.
block(iron, (0, 0, .94), (1.56, 6.52, .4))
block(trim, (0, 1.2, deck-.105), (2.58, 4.08, .21))
hull(hull_paint, 0, 2.23, [(-2.93, 1.21), (-.99, 1.21), (-.99, 2.82), (-2.64, 2.82),
                         (-2.93, 2.04)])
hull(hull_paint, 0, 1.99, [(-3.73, 1.17), (-2.8, 1.17), (-2.8, 2.02), (-3.73, 1.85)])
block(trim, (0, -1.89, 2.855), (2.37, 1.96, .12))
block(iron, (0, -3.78, .985), (2.55, .30, .33))
panel(iron, [(-.7,-3.74,1.21),(.7,-3.74,1.21),(.7,-3.74,1.79),(-.7,-3.74,1.79)])
for s in (-1, 1):
    x = 1.119*s
    pane = [(x,-2.81,2.10), (x,-1.32,2.10), (x,-1.32,2.69), (x,-2.59,2.69)]
    panel(glass, pane if s>0 else pane[::-1])
    windshield = [(.04*s,-2.918,2.09),(1.032*s,-2.918,2.09),(1.032*s,-2.69,2.71),(.04*s,-2.69,2.71)]
    panel(glass, windshield if s>0 else windshield[::-1])
    badge = [(1.132*s,-2.40,1.42),(1.132*s,-2.15,1.42),(1.132*s,-1.87,1.98),(1.132*s,-2.12,1.98)]
    panel(team, badge if s>0 else badge[::-1])
    block(trim, (1.085*s,-2.56,1.199), (.5, 1.53, .114))
    block(hull_paint, (1.246*s,1.2,1.727), (.09,4.08,.418))
    block(head, (.921*s,-3.75,1.373), (.34,.057,.17))
    block(tail, (1.06*s,3.248,1.414), (.24,.054,.083))
    if lod < 2:
        block(iron, (1.119*s,-1.7,2.395), (.025,.051,.615))
        block(iron, (1.122*s,-1.89,2.046), (.045,1.58,.054))
        block(iron, (1.12*s,-1.50,1.886), (.056,.28,.067))
        block(iron, (.93*s,-3.727,1.38), (.45,.055,.277))
        block(ochre, (.815*s,-3.93,.958), (.185,.14,.21))
        rod(iron, (1.107*s,-2.47,2.27), (1.326*s,-2.61,2.335), .027)
        block(iron, (1.318*s,-2.61,2.36), (.124,.135,.339))
        block(iron, (1.106*s,2.971,.851), (.491,.048,.761))
        block(trim, (1.04*s,-.01,.925), (.514,1.23,.6))
        for y in (-.74,.23,1.2,2.17,3.14):
            block(iron, (1.299*s,y,1.69), (.048,.073,.50))
        if not lod:
            block(alloy, (1.318*s,-2.537,2.36), (.101,.014,.297))
            for y in (-2.75,-1.23):
                block(trim, (1.12*s,y,1.67), (.045,.046,.76))
            for y in (-.646,.30,1.26,2.21,3.10):
                block(alloy, (1.327*s,y,1.475), (.023,.092,.052))
            for y in (-.36,.34):
                block(iron, (1.04*s,y,.925), (.541,.065,.627))
            for step in range(2):
                block(iron, (1.065*s,-1.453,.72+step*.25), (.447,.55,.077))
                block(ochre, (1.287*s,-1.453,.72+step*.25), (.029,.48,.047))
            for x in (.864,.985):
                block(iron,(x*s,-3.791,1.373),(.022,.016,.223))
            rod(iron, (.16*s,-2.918,2.111),(.75*s,-2.874,2.245),.019)
            block(iron, (.63*s,-1.69,2.957), (.609,.68,.095))
            for i in range(6):
                block(iron,(.63*s,-1.94+i*.098,3.012),(.471,.046,.024))
            for y in (-2.55,-1.39):
                rod(iron,(1.056*s,y,2.89),(1.056*s,y,3.031),.027)
            rod(iron,(1.056*s,-2.55,3.026),(1.056*s,-1.39,3.026),.026)
            for y in (-2.54,-1.30):
                block(ochre,(1.184*s,y,2.847),(.032,.128,.038))
            for i in range(3):
                block(white,(1.134*s,-1.502-i*.074,1.438),(.026,.042,.027))
            block(head, (.815*s,-2.877,2.90), (.38,.029,.066))
            for i in range(3):
                block(ochre, ((.27+i*.18)*s,-3.939,1.007),(.088,.024,.2), angle=.33*s,axis="Y")
            for y in (-3.39,-3.245,-3.10):
                block(iron, (s,y,1.608),(.023,.054,.26), angle=.19)
            for y in (-.41,1.05,2.61):
                block(alloy,(1.295*s,y,1.865),(.017,.36,.061))
            rod(iron, (.91*s,-3.50,1.987),(.91*s,-2.9,2.10),.031)
            for y in (-3.50,-2.94):
                rod(iron,(.91*s,y,1.86),(.91*s,y,1.99+(y+3.5)*.18),.03)
if lod < 2:
    for i in range(6 if not lod else 3):
        block(trim, (0,-3.77,1.267+i*(.09 if not lod else .20)), (1.36,.051,.044))
    rod(iron, (1.032,-.91,1.25),(1.032,-.91,3.18),.073)
    block(iron,(0,3.175,.787),(2.32,.214,.18))
    for y in (-2.53,.933,2.333):
        rod(iron,(-1.1,y,.55),(1.1,y,.55),.115)
if not lod:
    block(iron, (0,-3.941,.998), (.56,.075,.134))
    block(alloy, (0,-3.988,.998), (.462,.024,.05))
    rod(iron, (0,-3.984,1.015),(0,-4.022,.887),.032)
    rod(alloy,(1.032,-.91,1.65),(1.032,-.91,2.715),.101)
    rod(iron,(1.032,-.91,3.168),(1.032,-.791,3.25),.073)
    rod(iron,(-.97,-1.206,2.93),(-.97,-1.14,3.67),.014)
    for i in range(9):
        block(iron, (0,-3.324+.045*i,1.937+.0083*i), (.824,.023,.034),angle=.18)
    for i in range(12):
        block(iron,(0,-.73+.35*i,deck-.003),(2.35,.042,.006))

# Six independently driven pivots, linked wheel meshes shared by axle.
wheels = []
for ax, y in zip("FMR", (-2.533,.933,2.333)):
    for side, s in (("L",-1),("R",1)):
        wheel = pivot("Wheel"+ax+side,root,(1.121*s,y,.55))
        wheels.append(wheel)
        if ax != "F":
            continue
        rod(rubber,(-.207,0,0),(.207,0,0),.55 if lod else .512,wheel,(28,12,8)[lod])
        if lod == 2:
            ring=[(s*.21,.303*math.cos(s*i*pi/4),.303*math.sin(s*i*pi/4)) for i in range(8)]
            panel(trim,ring,wheel)
            spoke=[(s*.212,-.061,-.23),(s*.212,.061,-.23),(s*.212,.061,.23),(s*.212,-.061,.23)]
            panel(alloy,spoke if s>0 else spoke[::-1],wheel)
        else:
            rod(trim,(s*.206,0,0),(s*.223,0,0),.314,wheel,16)
            rod(iron,(s*.22,0,0),(s*.235,0,0),.21,wheel,12)
            rod(alloy,(s*.232,0,0),(s*.249,0,0),.106,wheel)
            if not lod:
                for i in range(24):
                    a=pi*i/12
                    block(rubber,(0,-.528*math.sin(a),.528*math.cos(a)),(.432,.091,.044),wheel,a)
                for i in range(8):
                    yb, zb=.158*math.sin(i*pi/4),.158*math.cos(i*pi/4)
                    rod(alloy,(s*.229,yb,zb),(s*.251,yb,zb),.025,wheel,6)
            else:
                block(alloy,(s*.241,0,0),(.027,.43,.054),wheel)

# A tensioned cover sags between hoops. Each seam is a separate webbing strip.
def tilt(parent, mat, sections, segments):
    width = segments+3
    points, faces = [], []
    for y, ro in sections:
        points.append((-ro, y,.36))
        for i in range(segments+1):
            a = pi*(1-i/segments)
            points.append((ro*math.cos(a),y,1.31+.69*ro*math.sin(a)))
        points.append((ro,y,.36))
    for i in range(len(sections)-1):
        base = i*width
        for j in range(width-1):
            a = base+j
            faces.append((a,a+1,a+width+1,a+width))
    if mat == cloth:
        faces += [tuple(reversed(range(width))),tuple(range(len(points)-width,len(points)))]
    mesh(parent,mat,points,faces)


hoops = [-1.94,-.97,0,.97,1.94]
sections = [(-1.978,1.175),(1.978,1.175)]
if not lod:
    sections = [(y,d) for y,d in zip([i*.485 for i in range(-4,5)], [1.18,1.139]*4+[1.18])]
tilt(canvas,cloth,sections,(14,8,4)[lod])
if lod < 2:
    for y in hoops:
        tilt(canvas,webbing,[(y-.035,1.192),(y+.035,1.192)],(14,8)[lod])
        for s in (-1,1):
            block(iron,(s*1.186,y,.53),(.033,.109,.151),canvas)
            if not lod:
                block(ochre,(s*1.21,y,.537),(.024,.048,.045),canvas)
    block(webbing,(0,1.976,.946),(1.947,.055,1.164),canvas)
    block(cloth,(0,2.007,.937),(1.881,.028,1.115),canvas)
    if not lod:
        for s in (-1,1):
            block(white,(s*.746,2.025,.712),(.293,.03,.065),canvas)
        rod(webbing,(-1.072,1.972,1.546),(1.072,1.972,1.546),.063,canvas)

# Stack two paired cases on the nose end and a single secured pallet aft.
for x,y,z,w,d,h in [(-.57,-.95,0,1.03,1.735,.88),(.57,-.95,0,1.03,1.735,1.23),
                    (0,1.01,0,2.17,1.782,.871),(0,1.01,.871,1.52,1.277,.682)]:
    block(sand,(x,y,z+h/2),(w,d,h),crates)
    if lod < 2:
        for k in (-1,1):
            block(trim,(x+k*w*.336,y,z+h/2),(.079,d+.026,h+.027),crates)
            if not lod:
                block(iron,(x,y,z+h*.485+k*h*.387),(w+.022,d+.012,.055),crates)
                block(white,(x+k*(w*.5+.013),y,z+h*.565),(.012,.391,.148),crates)
if not lod:
    for s in (-1,1):
        for y in (.674,1.324):
            rod(ochre,(s*1.164,y,.41),(s*.735,y,1.58),.027,crates,6)
            block(ochre,(0,y,1.58),(1.485,.051,.04),crates)

# Fluid pod with saddle, fixed baffles, guarded fill port and rear discharge.
rod(sand,(0,-1.886,.981),(0,1.886,.981),.977,fuel,(32,16,8)[lod])
block(iron,(0,0,.153),(1.642,3.274,.3),fuel)
for s in (-1,1):
    stripe=[(.978*s,-1.482,.921),(.978*s,1.482,.921),(.978*s,1.482,1.151),(.978*s,-1.482,1.151)]
    panel(ochre,stripe if s>0 else stripe[::-1],fuel)
    if lod < 2:
        y = 1.294*s
        rod(trim,(0,y-.062,.981),(0,y+.062,.981),1.003,fuel,(32,12)[lod])
        block(iron,(s*.39,0,1.908),(.075,2.304,.107),fuel)
if lod < 2:
    rod(iron,(0,0,1.88),(0,0,2.046),.328,fuel)
    rod(ochre,(0,0,2.04),(0,0,2.09),.233,fuel)
if not lod:
    rod(iron,(0,1.862,.669),(0,2.009,.669),.153,fuel)
    rod(ochre,(0,1.987,.669),(0,2.029,.669),.091,fuel)
    for s in (-1,1):
        rod(iron,(s*.339,1.918,.214),(s*.339,1.918,1.84),.034,fuel,8)
    for i in range(6):
        rod(alloy,(-.339,1.918,.32+i*.279),(.339,1.918,.32+i*.279),.029,fuel,8)

# Keep only the lights and repaintable panels as separate draws on TV.
baked = material("Equipment", (1,1,1), .23)
vertex = baked.node_tree.nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
baked.node_tree.links.new(vertex.outputs[0],baked.node_tree.nodes.get("Principled BSDF").inputs["Base Color"])
objects = {}
for parent,(verts,faces,slots,indices) in parts.items():
    data=bpy.data.meshes.new(parent.name)
    data.from_pydata(verts,[],faces)
    colors=data.color_attributes.new(name="Color",type="FLOAT_COLOR",domain="CORNER") if lod else None
    for face,i in zip(data.polygons,indices):
        mat=slots[i]
        if lod and mat not in (head,tail,team,hull_paint):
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
    objects[parent]=obj
    if not lod and parent not in wheels and parent!=canvas:
        bevel=obj.modifiers.new("Panel edges","BEVEL")
        bevel.width,bevel.segments,bevel.harden_normals=.013,1,True
        obj.modifiers.new("Panel normals","WEIGHTED_NORMAL")
for idx,wheel in enumerate(wheels[2:]):
    instance=objects[wheels[idx%2]].copy()
    instance.parent=wheel
    scene.collection.objects.link(instance)
if not lod:
    for s in (-1,1):
        font=bpy.data.curves.new("Vehicle ID","FONT")
        font.body,font.align_x,font.align_y,font.size="C-28","CENTER","CENTER",.192
        font.materials.append(white)
        obj=bpy.data.objects.new("ID",font)
        scene.collection.objects.link(obj)
        obj.parent=body
        obj.location=(s*1.135,-1.597,1.62)
        obj.rotation_euler=(pi/2,0,s*pi/2)
        bpy.context.view_layer.objects.active=obj
        obj.select_set(True)
        bpy.ops.object.convert(target="MESH")
        obj.select_set(False)


def cargo(kind):
    for obj in (canvas,crates,fuel):
        obj.scale=(1.,)*3 if obj.name.lower()==kind else (.0001,)*3


cargo("canvas")
opts.out.parent.mkdir(exist_ok=True,parents=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()),export_format="GLB",export_apply=True,
                          export_yup=True,export_animations=False)

if opts.still:
    cargo(opts.cargo)
    bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-.003))
    bpy.context.object.data.materials.append(material("Studio",(.027,.034,.047),.28,.43))
    scene.world=bpy.data.worlds.new("Sky")
    scene.world.use_nodes=True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value=(.38,.49,.69,1)
    aim=Vector((0,-.16,1.52))
    for xyz,kelvin,power,size in [((4,-6,8),(1,.84,.6),1700,5),((-3,-1,6),(.6,.77,1),1100,5),
                                  ((-4,5,7),(.99,.72,.41),2800,4),((6,5,4),(.56,.73,1),650,3)]:
        bpy.ops.object.light_add(type="AREA",location=xyz)
        lamp=bpy.context.object
        lamp.rotation_euler=(aim-lamp.location).to_track_quat("-Z","Y").to_euler()
        lamp.data.color,lamp.data.energy,lamp.data.size=kelvin,power,size
    bpy.ops.object.camera_add(location=(10,-10,5.76))
    cam=scene.camera=bpy.context.object
    cam.rotation_euler=(aim-cam.location).to_track_quat("-Z","Y").to_euler()
    cam.data.lens=53
    scene.render.engine="CYCLES"
    scene.cycles.samples=6
    scene.cycles.max_bounces=3
    scene.cycles.use_denoising=True
    scene.render.resolution_x,scene.render.resolution_y=1440,900
    scene.render.filepath=str(opts.still.resolve())
    bpy.ops.render.render(write_still=True)
