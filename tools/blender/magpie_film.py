"""Offline insert for the TV desk. Import the real GLB and film three strides at 30 fps."""
import argparse
from math import cos, sin, pi
from pathlib import Path
import sys

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--width", type=int, default=1920)
parser.add_argument("--samples", type=int, default=16)
parser.add_argument("--still", type=int)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
args.out.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.fps = 30
s.frame_start, s.frame_end = 1,90
asset = Path(__file__).resolve().parents[2]/"shipops/web/static/models/magpie.glb"
bpy.ops.import_scene.gltf(filepath=str(asset))
for obj in list(s.objects):
    data = obj.animation_data
    if not data:
        continue
    data.action = None
    for track in data.nla_tracks:
        track.mute = track.name != "walk"
        if not track.mute:
            strip = track.strips[0]
            strip.scale = 30 / (strip.action_frame_end - strip.action_frame_start)
            strip.repeat = 3

def material(name, color, rough=.55, glow=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bs = mat.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (*color,1)
    bs.inputs["Roughness"].default_value = rough
    if glow:
        bs.inputs["Emission Color"].default_value = (*color,1)
        bs.inputs["Emission Strength"].default_value = glow
    return mat

def block(at, size, mat):
    geom = bpy.data.meshes.new("Paving")
    x,y,z = (v/2 for v in size)
    geom.from_pydata([(i*x,j*y,k*z) for k in (-1,1) for i,j in ((-1,-1),(1,-1),(1,1),(-1,1))],
                     [],[(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)])
    geom.materials.append(mat)
    obj = bpy.data.objects.new("Paving",geom)
    obj.location = at
    s.collection.objects.link(obj)

def aim(obj, at):
    obj.rotation_euler = (Vector(at)-obj.location).to_track_quat('-Z','Y').to_euler()

s.world = bpy.data.worlds.new("Night")
s.world.use_nodes = True
s.world.node_tree.nodes["Background"].inputs[0].default_value = (.074,.093,.136,1)
slab = material("Service road",(.062,.071,.078),.38)
iron = material("Drain",(.014,.019,.026),.43)
mark = material("Lane marker",(.76,.395,.051))
guide = material("Guide lamps",(.97,.32,.05),glow=3)
block((0,0,-.09),(30,30,.12),iron)
for i in range(-7,8):
    y = i*.85
    block((0,y,-.031),(2.28,.843,.055),slab)
    block((-.949,y,-.002),(.063,.843,.002),mark)
    block((.982,y,-.002),(.082,.42,.002),mark)
    for side in (-1,1):
        block((side*2.89,y,-.031),(3.08,.843,.055),slab)
        for j in range(12):
            block((side*1.243,y-.395+.071*j,-.012),(.195,.035,.017),iron)
        if i%2==0:
            block((side*1.401,y,.002),(.032,.16,.01),guide)
for pos, power, size, color in [
        ((2.3,-2.4,4.9),210,2.4,(.76,.87,1)),
        ((-3.2,-3,3.4),100,2,(.62,.8,1)),
        ((-2.1,2.2,2.7),550,2,(.41,.18,1)),
        ((2.5,2.8,1.1),130,1.8,(1,.41,.16))]:
    bpy.ops.object.light_add(type="AREA", location=pos)
    o = bpy.context.object
    o.data.energy, o.data.size, o.data.color = power,size,color
    aim(o,(0,0,.4))
bpy.ops.object.empty_add(type="PLAIN_AXES")
cart = bpy.context.object
bpy.data.objects["Magpie"].parent = cart
bpy.ops.object.camera_add()
cam = s.camera = bpy.context.object
cam.data.lens = 46
for f in range(1,92):
    u = (f-1)/90
    # The supporting foot sweeps .72 chassis units during half a cycle.
    y = .56 - .72*.52*2*(f-1)/30
    cart.location.y = y
    cart.keyframe_insert(data_path="location",frame=f)
    ease = u*u*(3-2*u)
    az = .39+.99*ease
    distance = 4.12-.36*ease
    cam.location = (distance*sin(az), y-distance*cos(az), 2.39-.99*ease)
    aim(cam,(0,y-.025,.296+.024*ease))
    cam.keyframe_insert(data_path="location",frame=f)
    cam.keyframe_insert(data_path="rotation_euler",frame=f)
s.render.engine = "CYCLES"
s.cycles.samples = args.samples
s.cycles.max_bounces = 3
s.cycles.use_denoising = True
s.render.use_persistent_data = True
s.render.resolution_x = args.width
s.render.resolution_y = args.width*9//16
s.render.resolution_percentage = 100
s.render.filepath = str(args.out.resolve())
if args.still:
    s.frame_set(args.still)
    bpy.ops.render.render(write_still=True)
else:
    s.render.image_settings.file_format = "FFMPEG"
    s.render.ffmpeg.format = "MPEG4"
    s.render.ffmpeg.codec = "H264"
    s.render.ffmpeg.constant_rate_factor = "HIGH"
    s.render.ffmpeg.gopsize = 30
    bpy.ops.render.render(animation=True)
