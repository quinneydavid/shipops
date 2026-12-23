"""Three-second Rover patrol past the checkpoint. Blender 4.5 Cycles, local GLBs, no external assets."""
import argparse
from math import cos, sin
from pathlib import Path
import sys

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--width", type=int, default=896)
parser.add_argument("--samples", type=int, default=1)
parser.add_argument("--still", type=int)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.fps = 30
s.frame_start, s.frame_end = 1, 90


def material(name, color, rough=.55, glow=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bs = mat.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (*color, 1)
    bs.inputs["Roughness"].default_value = rough
    if glow:
        bs.inputs["Emission Color"].default_value = (*color, 1)
        bs.inputs["Emission Strength"].default_value = glow
    return mat


def block(at, size, mat):
    geom = bpy.data.meshes.new("Paving")
    x, y, z = (v/2 for v in size)
    points = [(i*x, j*y, k*z) for k in (-1, 1) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    geom.from_pydata(points, [], [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4),
                                 (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    geom.materials.append(mat)
    obj = bpy.data.objects.new("Paving", geom)
    obj.location = at
    s.collection.objects.link(obj)


def aim(obj, at):
    obj.rotation_euler = (Vector(at)-obj.location).to_track_quat('-Z','Y').to_euler()


s.world = bpy.data.worlds.new("Night")
s.world.use_nodes = True
s.world.node_tree.nodes["Background"].inputs[0].default_value = (.024, .048, .106, 1)
s.view_settings.look = "AgX - Medium High Contrast"
models = Path(__file__).resolve().parents[2]/"shipops/web/static/models"


def load(name):
    bpy.ops.import_scene.gltf(filepath=str(models/(name+".glb")))
    return [o for o in bpy.context.selected_objects if o.parent is None]


def repeat(obj, pos, scale=1):
    clone = obj.copy()
    clone.location = pos
    clone.scale = (scale,)*3
    s.collection.objects.link(clone)
    return clone


def lamp(pos, at, energy, color, size, parent=None):
    bpy.ops.object.light_add(type="AREA", location=pos)
    o = bpy.context.object
    o.parent = parent
    o.data.energy, o.data.size, o.data.color = energy, size, color
    aim(o, at)


# Defence line. Beyond the gates, a second bank of trees makes a dark skyline.
load("checkpoint")
wall, = load("perimeter")
for i in range(4):
    repeat(wall, (4.45+i*2.5, .17, 0))
    repeat(wall, (-7.05-i*2.5, .17, 0))
bpy.data.objects.remove(wall, do_unlink=True)
tower, = load("watchtower")
tower.location = (-11.82, .045, 0)
repeat(tower, (9.256, .045, 0))
fir, = load("fir-mid")
for j in range(2):
    for k in range(14):
        x = k*3.91-35+j*1.61
        tree = repeat(fir, (x, 17+5*j+1.83*sin(k), -.03), (9+2*sin(k*8+j*6))/fir.dimensions.z)
        tree.rotation_euler.z = 2.75*k
bpy.data.objects.remove(fir, do_unlink=True)
hall, = load("hall-mid")
hall.location = (-11.5, 8.4, 0)
# Damp paving under the lights. The tyres stay on a continuous road plane.
slab = material("Wet asphalt", (.042, .051, .061), .247)
verge = material("Rain-dark concrete", (.095, .112, .129), .36)
iron = material("Drain", (.018, .021, .025), .327)
paint = material("Edge paint", (.841, .405, .039), .321)
guide = material("Embedded reflectors", (1, .402, .063), glow=2.7)
block((0, 0, -.174), (140, 100, .31), iron)
block((0, -5, -.046), (4.02, 45, .092), slab)
for side in (-1, 1):
    block((side*1.816, -5, -.004), (.059, 45, .014), paint)
    for i in range(-10, 7):
        y = i*1.87
        block((side*1.61, y, -.003), (.081, .96, .012), paint)
        block((side*7.277, y, -.058), (10.11, 1.851, .11), verge)
        block((side*2.269, y, 0), (.056, .292, .022), guide)
        for j in range(13):
            block((side*2.116, y-.86+j*.143, -.018), (.195, .055, .029), iron)

# Bronze gate spill, blue moonlight and a restrained cool rim on wet armour.
lamp((-5, 3.2, 7.3), (0, -2, 1), 2124, (.246, .574, 1), 4)
lamp((6, -4, 7.8), (0, -3, 1), 1580, (.42, .622, 1), 5)
lamp((-3, -9, 4.1), (0, -.95, 1.1), 368, (.491, .72, 1), 3.6)
lamp((0, .41, 4.32), (0, -.51, 0), 288, (1, .603, .264), 2.8)
lamp((-5.4, -1.21, 2.62), (-.45, -3, .1), 545, (1, .331, .081), 2.4)
lamp((-5.1, -9.41, 4.5), (0, -8, 1), 1120, (.259, .53, 1), 3)
for side in (-1, 1):
    lamp((side*2.66, -.636, 5.58), (side*1.35, -3.87, 0), 528, (1, .657, .283), 1.17)

# Restore the Rover from map scale to the full-size gate and road.
scale = 3.1
roots = load("rover")
wheels = [o for o in roots if o.name.startswith("Wheel")]
assert len(wheels) == 4
for wheel in wheels:
    # Imported pivots default to quaternion mode. Spin continuously about local X.
    wheel.rotation_mode = "XYZ"
bpy.ops.object.empty_add(type="PLAIN_AXES")
cart = bpy.context.object
cart.scale = (scale,)*3
for o in roots:
    o.parent = cart
for side in (-1, 1):
    lamp((side*.235, -.654, .402), (side*.35, -1.772, 0), 98, (1, .74, .42), .125, cart)
bpy.data.materials["RoverHead"].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 12
bpy.ops.object.camera_add()
cam = s.camera = bpy.context.object
cam.data.lens = 40
cam.rotation_mode = "XYZ"
for frame in range(1, 92):
    u = (frame-1)/90
    ease = u*u*(3-2*u)
    # Start at 2 m/s. Roll without slip as the patrol clears the sensor frame.
    distance = 6*u+4.41*u*u
    y = 1.927-distance
    cart.location.y = y
    cart.keyframe_insert(data_path="location", frame=frame)
    for wheel in wheels:
        wheel.rotation_euler.x = distance/(.15*scale)
        wheel.keyframe_insert(data_path="rotation_euler", frame=frame)
    # Crane down to the near-side wheel as the patrol passes the checkpoint.
    angle = .247+.687*ease
    radius = 14.81-7.59*ease
    cam.location = (radius*sin(angle), y-radius*cos(angle), 3.93-2.41*ease)
    aim(cam, (-.676*(1-ease), y-.355, 2.531-.986*ease))
    cam.keyframe_insert(data_path="location", frame=frame)
    cam.keyframe_insert(data_path="rotation_euler", frame=frame)

s.use_nodes = True
nodes = s.node_tree.nodes
nodes.clear()
layers = nodes.new("CompositorNodeRLayers")
glow = nodes.new("CompositorNodeGlare")
glow.glare_type = "FOG_GLOW"
glow.quality = "MEDIUM"
glow.inputs["Threshold"].default_value = 1.45
glow.inputs["Size"].default_value = .398
output = nodes.new("CompositorNodeComposite")
s.node_tree.links.new(layers.outputs["Image"], glow.inputs["Image"])
s.node_tree.links.new(glow.outputs["Image"], output.inputs["Image"])
s.render.engine = "CYCLES"
s.cycles.samples = args.samples
s.cycles.max_bounces = 2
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
