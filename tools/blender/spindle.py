"""Spindle, a six-legged field machine. Run in Blender 4.5. Front is -Y, dimensions in metres."""
import argparse
from math import acos, atan2, cos, hypot, pi, sin
from pathlib import Path
import sys

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
lod = args.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.render.fps = 24
scene.frame_start = 1
scene.frame_end = 25
parts = {}


def pivot(name, at, parent=None):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = at
    return obj


def surface(name, rgb, metallic=.65, roughness=.35, glow=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    if glow:
        shader.inputs["Emission Color"].default_value = (*rgb, 1)
        shader.inputs["Emission Strength"].default_value = glow
    return mat


oxide = surface("Black oxide", (.042,.05,.055))
alloy = surface("Extrusion", (.28,.312,.32), .78)
nickel = surface("Nickel", (.57,.61,.66), .92, .23)
braid = surface("Conduit", (.012,.016,.021), .1,.62)
copper = surface("Busbar", (.55,.2,.081), .84)
optic = surface("Rangefinder", (.38,.014,.92), .27,.13,2)
# Magpie shares this linkage, scaled to the width of a salvaged motherboard.
desktop = globals().get("desktop")
scale = .52 if desktop else 1
main = pivot("Magpie" if desktop else "Spindle", (0,0,.88*scale))
main.scale = (scale,)*3
fans = []
# The recycled PC needs clearance above the hip and behind the slide.
recoil = pivot("Slide", (.32,-.59,.27 if desktop else .22), main)


def mesh(parent, mat, points, faces):
    verts, polygons, slots, indices = parts.setdefault(parent, ([],[],[],[]))
    if mat not in slots:
        slots.append(mat)
    offset = len(verts)
    verts.extend(points)
    polygons.extend(tuple(offset+i for i in f) for f in faces)
    indices.extend([slots.index(mat)]*len(faces))


def box(mat, pos, dims, parent=main):
    points = [Vector(pos)+Vector((x*dims[0]/2,y*dims[1]/2,z*dims[2]/2))
              for z in (-1,1) for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    mesh(parent, mat, points, [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)])


def pipe(mat, a, b, r, parent=main):
    n = (10,6,4)[lod]
    q = Vector((0,0,1)).rotation_difference((Vector(b)-Vector(a)).normalized())
    pts = [Vector(p)+q @ Vector((r*cos(i*2*pi/n),r*sin(i*2*pi/n),0)) for p in (a,b) for i in range(n)]
    mesh(parent,mat,pts,[tuple(reversed(range(n))),tuple(range(n,n*2))]
         + [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)])


# Open chassis, no shell. Two unmatched compute trays bolt to the runners.
box(oxide,(0,0,.015),(.83,1.64,.255))
for side in (-1,1):
    box(alloy,(side*.423,0,.02),(.09,1.84,.148))
    box(copper,(side*.415,.05,-.105),(.055,1.56,.056))
if desktop:
    fans = desktop(main, lod, pivot, box, pipe, mesh, surface, oxide, alloy, nickel, braid, copper)
else:
    box(braid,(-.16,.09,.25),(.59,1.35,.26))
    box(oxide,(.28,.38,.28),(.27,.94,.38))
    box(alloy,(.28,.38,.473),(.29,.98,.03))
    for j in range((19,10,4)[lod]):
        y = -.49 + j*1.11/((19,10,4)[lod]-1)
        box(alloy,(-.167,y,.465),(.55,.027,.234))
    for i in range(3):
        x = -.35+.182*i
        pipe(copper,(x,-.61,.5),(x,.79,.5),.021)
        pipe(copper,(x,.79,.5),(x,.79,.005),.023)
# A single sensor on a repurposed linear axis. No face, cockpit or headlamps.
box(oxide,(-.16,-.795,.245),(.48,.35,.27))
pipe(alloy,(-.25,-.915,.255),(-.25,-1.084,.255),.144)
pipe(braid,(-.25,-1.08,.255),(-.25,-1.106,.255),.119)
pipe(optic,(-.25,-1.105,.255),(-.25,-1.117,.255),.053)
box(oxide,(0,-.33,0),(.21,.875,.215),recoil)
for x in (-.062,.062):
    pipe(nickel,(x,-.32,0),(x,-1.005,0),.039,recoil)
    pipe(braid,(x,-.98,0),(x,-1.041,0),.027,recoil)
if lod < 2:
    for i in range(5):
        box(alloy,(0,-.28-i*.096,.106),(.23,.024,.045),recoil)
    if not desktop:
        # Unequal loops connect the backplane and the linear drive.
        for i in range(4):
            x = -.39+i*.071
            points = [(x,.31,.51),(x,.53,.665+i*.035),(.23,.66+i*.041,.698),(.368,.64+i*.039,.461)]
            for a,b in zip(points,points[1:]):
                pipe(braid,a,b,.021)
        for y in (-.58,.31,.68):
            box(nickel,(-.161,y,.594),(.61,.032,.022))
            for x in (-.46,.135):
                box(nickel,(x,y,.368),(.021,.032,.46))
        pipe(alloy,(.39,.59,.49),(.43,.78,1.003),.014)

legs=[]
A,B=.77,1.14
for row in (-1,0,1):
    for side in (-1,1):
        name = ("L" if side<0 else "R")+str(row+1)
        hip = pivot(name+"Pivot",(side*.415,row*.661,0),main)
        arm = pivot(name+"Upper",(0,0,0),hip)
        shin = pivot(name+"Lower",(A,0,0),arm)
        legs.append((side,row,hip,arm,shin))
        pipe(oxide,(0,-.125,0),(0,.125,0),.144,arm)
        box(alloy,(A*.5,0,0),(A,.129,.137),arm)
        pipe(oxide,(A,-.12,0),(A,.12,0),.133,arm)
        box(oxide,(B*.33,0,0),(B*.67,.128,.155),shin)
        pipe(nickel,(B*.61,0,0),(B,0,0),.048,shin)
        pipe(braid,(B-.109,0,0),(B,0,0),.087,shin)
        if lod < 2:
            pipe(nickel,(A,-.136,0),(A,.136,0),.062,arm)
            pipe(copper,(.117,0,.104),(.61,0,.104),.034,arm)
            pipe(alloy,(.075,0,.099),(.51,0,.099),.043,shin)
            pipe(nickel,(.51,0,.099),(.87,0,.035),.021,shin)
            for k in (.141,.362,.6):
                box(alloy,(k,0,0),(.035,.153,.189),shin)
        if not lod:
            for y in (-.09,.09):
                pipe(braid,(.056,y,0),(.24,y,-.136),.019,arm)
                pipe(braid,(.24,y,-.136),(.63,y,-.097),.019,arm)
                pipe(braid,(.63,y,-.097),(.763,y,0),.019,arm)
                pipe(nickel,(.12,y,.022),(.61,y,.022),.016,arm)

for parent,(verts,polygons,slots,indices) in parts.items():
    geo = bpy.data.meshes.new(parent.name)
    geo.from_pydata(verts,[],polygons)
    for mat in slots:
        geo.materials.append(mat)
    for face,idx in zip(geo.polygons,indices):
        face.material_index=idx
    obj=bpy.data.objects.new(parent.name+"Metal",geo)
    scene.collection.objects.link(obj)
    obj.parent=parent
    if not lod and parent not in fans and parent.name not in ("GraphicsCard", "Radiator", "Harness"):
        bevel=obj.modifiers.new("Chamfer","BEVEL")
        bevel.width=.007
        bevel.segments=1
        obj.modifiers.new("Normals","WEIGHTED_NORMAL")

# Two alternating tripods. Solve each knee so the supporting foot stays on the ground.
def key(obj,attr,frame):
    obj.keyframe_insert(data_path=attr,frame=frame)


moving = [main,recoil]+fans+[o for _,_,*group in legs for o in group]
for action in ("idle","walk","work","carry","attack","hit","celebrate","retreat"):
    for frame in range(1,26,2):
        t=(frame-1)/24
        walk=action in ("walk","carry","retreat")
        impact=sin(pi*t)**6
        height=.88 + (.032 if walk else .009)*sin(4*pi*t)
        if action=="hit": height-=.29*impact
        if action=="work": height-=.145*impact
        if action=="celebrate": height+=.137*impact
        main.location.z=height*scale
        for fan in fans:
            fan.rotation_euler.z=2*pi*fan.get("turns",2)*t
            key(fan,"rotation_euler",frame)
        recoil.location.y=-.59+((.113 if desktop else .24)*impact if action=="attack" else .014*sin(t*2*pi))
        key(main,"location",frame)
        key(recoil,"location",frame)
        for side,row,hip,arm,shin in legs:
            phase=(t+(.5 if side*(-1 if row else 1)>0 else 0))%1
            h=.17*sin(phase*2*pi) if walk and phase<.5 else 0
            step=.36*(abs(phase-.5)*4-1) if walk else 0
            dx=side*(.84 if row else 1.12)
            dy=row*.57+(-step if action=="retreat" else step)
            drop=height-h-.055
            span=hypot(dx,dy)
            knee=acos(max(-1,min(1,(span*span+drop*drop-A*A-B*B)/(2*A*B))))
            # Keep the left middle limb on the same side of the atan2 seam.
            hip.rotation_euler.z=pi-atan2(dy,-dx) if side < 0 else atan2(dy,dx)
            arm.rotation_euler.y=atan2(drop,span)-atan2(B*sin(knee),A+B*cos(knee))
            shin.rotation_euler.y=knee
            for obj in (hip,arm,shin):
                key(obj,"rotation_euler",frame)
    for obj in moving:
        data=obj.animation_data
        clip=data.action
        data.action=None
        track=data.nla_tracks.new()
        track.name=action
        track.strips.new(action,1,clip)
        track.mute=True
scene.frame_set(1)
args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()),export_format="GLB",export_yup=True,
                          export_animation_mode="NLA_TRACKS",export_apply=True,export_force_sampling=True)
