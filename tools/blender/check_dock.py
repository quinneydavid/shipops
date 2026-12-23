"""Check the exported docking poses. Run with Blender Python, passing truck GLB, PNG path and width."""
import math
import sys
from pathlib import Path

import bpy
from mathutils.bvhtree import BVHTree
from mathutils import Vector
bpy.ops.wm.read_factory_settings(use_empty=True)
s=bpy.context.scene
def load(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(Path(path).resolve()))
    return [o for o in bpy.data.objects if o not in before]
station = load('shipops/web/static/models/exchange.glb')
truck = load(sys.argv[1])
for obj in truck:
    if not obj.parent:
        obj.rotation_mode = "XYZ"
        obj.rotation_euler.z = math.pi
        truck_root = obj
    if obj.parent and obj.parent.name == "Cargo":
        obj.hide_render = True
def bvh(objects):
    verts, polys=[], []
    for o in objects:
        if o.type != 'MESH' or o.hide_render: continue
        offset=len(verts)
        verts.extend([o.matrix_world @ v.co for v in o.data.vertices])
        polys.extend([tuple(i+offset for i in p.vertices) for p in o.data.polygons])
    return BVHTree.FromPolygons(verts,polys)
# Synchronise the approach and overhead transfer with the exported station animation.
def motion(obj, keyframes):
    obj.animation_data_clear()
    for frame, location in keyframes:
        obj.location = location
        obj.keyframe_insert(data_path="location", frame=frame)
motion(truck_root, [(1,(0,-9.85,0)), (22,(0,-9.85,0)), (60,(0,-7.62,0)), (240,(0,-7.62,0))])
motion(bpy.data.objects["Carriage"], [(1,(0,0,0)), (22,(0,0,-.22)), (60,(0,0,-.22)), (96,(0,0,.395)), (138,(0,0,0))])
for obj in station:
    if obj.name in ("Transfer","Bridge","Cartridge","CableL","CableR"):
        action = next(a for a in bpy.data.actions if a.name.startswith(obj.name))
        obj.animation_data_create().action=action
collisions=[]
for frame in range(1,241):
    s.frame_set(frame)
    if frame in (1,96,138,208,240):
        print(frame,bpy.data.objects["Cartridge"].location[:],flush=True)
    count = len(bvh(station).overlap(bvh(truck)))
    if count: collisions.append((frame,count))
print("collisions",collisions,flush=True)
if collisions:
    raise SystemExit("The loading rig intersects the truck")
s.frame_set(189)
s.world=bpy.data.worlds.new("World")
s.world.use_nodes=True
s.world.node_tree.nodes['Background'].inputs[0].default_value=(0.27,0.34,0.46,1)
bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-.015))
m=bpy.data.materials.new('ground');m.diffuse_color=(.095,.11,.123,1)
bpy.context.object.data.materials.append(m)
def aim(o,at=(0,-3.8,2.4)):
 o.rotation_euler=(Vector(at)-o.location).to_track_quat('-Z','Y').to_euler()
for loc,pow,size,col in [((4,-4,9),2900,6,(1,.89,.72)),((-5,-8,6),1650,5,(.72,.84,1)),((-2,6,7),2500,5,(1,.78,.53)),((6,-10,6),1500,5,(.5,.7,1))]:
 bpy.ops.object.light_add(type='AREA', location=loc);o=bpy.context.object;o.data.energy=pow;o.data.size=size;o.data.color=col;aim(o)
bpy.ops.object.camera_add(location=(23,-15,13.5))
s.camera=bpy.context.object;aim(s.camera);s.camera.data.lens=52
s.render.engine='CYCLES';s.cycles.samples=10;s.cycles.max_bounces=4;s.cycles.use_denoising=True
s.render.resolution_x=int(sys.argv[3]);s.render.resolution_y=s.render.resolution_x*9//16;s.render.resolution_percentage=100
s.render.filepath=sys.argv[2]
bpy.ops.render.render(write_still=True)
