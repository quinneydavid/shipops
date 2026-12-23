"""Bound maintenance drone. Blender 4.5 headless export in metres, front along -Y."""
import argparse
from math import cos, pi, sin
from pathlib import Path
import sys

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24
scene.frame_start, scene.frame_end = 1, 25
lod = opts.lod
N = (24,12,8)[lod]
blades = 3 if lod == 2 else 5


def material(name, rgb, metal, glow=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    node = m.node_tree.nodes.get("Principled BSDF")
    node.inputs["Base Color"].default_value = (*rgb, 1)
    node.inputs["Metallic"].default_value = metal
    if glow:
        node.inputs["Emission Color"].default_value = (*rgb, 1)
        node.inputs["Emission Strength"].default_value = glow
    return m


alloy = material("Zinc", (.53,.58,.59), .69)
olive = material("Field green", (.217,.225,.123), .31)
black = material("Elastomer", (.025,.031,.038), .14)
safety = material("Lifting yellow", (.92,.39,.028), .39)
signal = material("Bound IFF", (.012,.72,.92), .22, 2)
status = material("Supply status", (.019,.035,.038), .14)
parts = {}


def pivot(name, pos, parent=None):
    obj = bpy.data.objects.new(name,None)
    scene.collection.objects.link(obj)
    obj.location = pos
    obj.parent = parent
    return obj


body = pivot("Courier",(0,0,.64))
tool = pivot("Clamp",(0,-.15,-.125),body)
rotors = []


def prism(mat, points, z, depth, parent=body):
    verts,faces,mats,indices = parts.setdefault(parent, ([],[],[],[]))
    if mat not in mats:
        mats.append(mat)
    index = mats.index(mat)
    start,n = len(verts),len(points)
    for sign in (-1,1):
        verts.extend((x,y,z+sign*depth/2) for x,y in points)
    polys = [tuple(reversed(range(n))),tuple(range(n,2*n))]
    polys.extend((i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n))
    for f in polys:
        faces.append(tuple(start+i for i in f))
        indices.append(index)


def box(mat, x,y,z, w,d,h, parent=body,angle=0):
    c,s=cos(angle),sin(angle)
    prism(mat,[(x+i*w*c/2-j*d*s/2,y+i*w*s/2+j*d*c/2) for i,j in ((-1,-1),(1,-1),(1,1),(-1,1))],z,h,parent)


def disc(mat,x,y,z,r,h,parent=body):
    prism(mat,[(x+r*cos(i*2*pi/N),y+r*sin(i*2*pi/N)) for i in range(N)],z,h,parent)


prism(olive,[(-.146,-.344),(.146,-.344),(.227,-.23),(.227,.28),(.16,.39),(-.16,.39),(-.227,.28),(-.227,-.23)],0,.205)
box(black,0,-.329,.022,.305,.106,.112)
box(signal,0,-.389,.025,.21,.018,.048)
# A recessed pair of status strips above the clamp. The separate nose
# and side lamps always identify an allied drone.
box(black,0,-.217,.112,.297,.197,.022)
for side in (-1,1):
    box(status,side*.065,-.217,.13,.066,.148,.018)
box(alloy,0,.077,.114,.34,.36,.032)
box(safety,0,.311,.109,.28,.066,.019)
box(black,0,0,-.023,.211,.19,.091,tool)
for side in (-1,1):
    box(safety,side*.118,-.024,-.093,.045,.15,.176,tool)
    box(black,side*.094,-.024,-.18,.073,.139,.031,tool)
    box(signal,side*.239,.02,.006,.021,.238,.044)
    box(black,side*.16,.012,-.242,.038,.58,.04)
    for y in (-.18,.22):
        box(alloy,side*.16,y,-.16,.028,.028,.17)
    for end in (-1,1):
        x,y = side*.424,end*.296
        rotor = pivot("Impeller"+str(len(rotors)),(x,y,.042),body)
        rotors.append(rotor)
        box(black,side*.287,end*.222,.03,.37,.079,.074,angle=side*end*.47)
        disc(black,x,y,.022,.232,.065)
        disc(alloy,x,y,.057,.213,.012)
        disc(black,x,y,.064,.196,.01)
        for k in range(blades):
            a=k*2*pi/blades
            box(olive,.102*cos(a),.102*sin(a),.033,.176,.046,.011,rotor,a)
        disc(safety,0,0,.049,.048,.041,rotor)
        if lod<2:
            for k in (-1,1):
                box(alloy,x,y,.129,.446,.012,.013,angle=k*.74)
                for tip in (-1,1):
                    box(alloy,x+tip*.214*cos(.74),y+tip*k*.214*sin(.74),.09,.018,.018,.081)
vents = 4 if lod == 2 else 8
for i in range(vents):
    box(black,0,-.071+.288*(i+.5)/vents,.134,.25,.152/vents,.014)
for parent,(verts,faces,mats,indices) in parts.items():
    mesh=bpy.data.meshes.new(parent.name)
    mesh.from_pydata(verts,[],faces)
    for m in mats:
        mesh.materials.append(m)
    for f,i in zip(mesh.polygons,indices):
        f.material_index=i
    obj=bpy.data.objects.new(parent.name+" hull",mesh)
    obj.parent=parent
    scene.collection.objects.link(obj)
    if not lod:
        mod=obj.modifiers.new("Folded edges","BEVEL")
        mod.width,mod.segments=.006,1
        obj.modifiers.new("Service panel normals","WEIGHTED_NORMAL")

for action in ("idle","walk","work","carry","attack","hit","celebrate","retreat","land"):
    for frame in range(1,26):
        t=(frame-1)/24
        pulse=sin(pi*t)**2
        body.location.z=.76+.035*sin(2*pi*t)+{"work":-.18,"hit":-.2,"celebrate":.24}.get(action,0)*pulse
        body.rotation_euler.x=.13 if action in ("walk","carry") else -.13 if action=="retreat" else 0
        tool.location.z=-.125-(.12*pulse if action=="work" else 0)
        turns = 4*t
        if action == "land":
            # Stow the jaws above the skid plane and level off before
            # contact at frame 19. The four impellers then coast to rest.
            tool.location.z = -.038 - .087*max(0,1-4*t)**2
            body.location.z = .76 + .018*max(0,1-2*t)**2
            body.rotation_euler.x = .035*max(0,1-3*t)
            turns -= 8*max(0,t-.75)**2
        body.keyframe_insert(data_path="location",frame=frame)
        body.keyframe_insert(data_path="rotation_euler",frame=frame)
        tool.keyframe_insert(data_path="location",frame=frame)
        for i,rotor in enumerate(rotors):
            rotor.rotation_euler.z=(1 if i in (0,3) else -1)*2*pi*turns
            rotor.keyframe_insert(data_path="rotation_euler",frame=frame)
    for obj in (body,tool,*rotors):
        anim=obj.animation_data
        clip=anim.action
        anim.action=None
        track=anim.nla_tracks.new()
        track.name=action
        track.strips.new(action,1,clip)
        track.mute=True
scene.frame_set(1)
opts.out.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()),export_format="GLB",export_yup=True,
                          export_animation_mode="NLA_TRACKS",export_apply=True,export_force_sampling=True)
