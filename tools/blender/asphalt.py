"""Token Wars asphalt and grade kit. Blender 4.5. Metres, Y up after export.

blender -b -P tools/blender/asphalt.py -- --out shipops/web/static/models/asphalt.glb
"""
import argparse
from math import exp, sin
from pathlib import Path
from random import Random
import sys

import bpy
import numpy as np

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
opts = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"


def aggregate():
    """Bake an isotropic repeat tile. Periodic interpolation keeps all four edges continuous."""
    size = 128
    rng = np.random.default_rng(2028)
    y, x = np.indices((size, size)) / size
    grey = rng.normal(.87, .093, (size, size))
    for n, strength in [(3, .05), (11, .054), (43, .07)]:
        grit = rng.normal(0, strength, (n, n))
        i, j = (x*n).astype(int), (y*n).astype(int)
        u, v = x*n-i, y*n-j
        grey += sum(grit[(j+b)%n, (i+a)%n]*(u if a else 1-u)*(v if b else 1-v)
                    for a in (0,1) for b in (0,1))
    tile = bpy.data.images.new("Crushed stone", size, size, alpha=False)
    tile.file_format = "PNG"
    rgba = np.ones((size,size,4), dtype=np.float32)
    rgba[:,:,:3] = np.clip(grey[:,:,None], .34, 1.)
    tile.pixels.foreach_set(rgba.ravel())
    tile.pack()
    return tile


finish = bpy.data.materials.new("Rolled aggregate")
finish.use_nodes = True
tree = finish.node_tree
bsdf = tree.nodes["Principled BSDF"]
bsdf.inputs["Roughness"].default_value = .91
tile = tree.nodes.new("ShaderNodeTexImage")
tile.image = aggregate()
tree.links.new(tile.outputs["Color"], bsdf.inputs["Base Color"])
seed = Random(2028)
vertices, colors, faces = [], [], []
lookup = {}
tar = (.095,.104,.109)
seal = (.029,.033,.036)
steel = (.239,.251,.242)
concrete = (.251,.252,.228)
amber = (.86,.422,.063)
bone = (.631,.571,.419)


def quad(points, rgb, fade=None):
    indices = []
    for x,z,h in points:
        k = fade(x,z) if fade else 1
        color = tuple(round(c*k,5) for c in rgb)+(1,)
        vertex = (round(x,6),round(-z,6),h)
        key = (vertex,color)
        if key not in lookup:
            lookup[key] = len(vertices)
            vertices.append(vertex)
            colors.append(color)
        indices.append(lookup[key])
    faces.append(tuple(indices))


def patch(x0,x1,z0,z1,rgb,fade=None,h=0):
    quad([(x0,z0,h),(x0,z1,h),(x1,z1,h),(x1,z0,h)],rgb,fade)


def output(name):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices,[],faces)
    if data.validate(verbose=True):
        raise ValueError(f"Invalid surfaces in {name}")
    attr = data.color_attributes.new(name="Color", type="BYTE_COLOR", domain="POINT")
    for c,rgb in zip(attr.data,colors):
        c.color = rgb
    uv = data.uv_layers.new(name="Aggregate")
    for slot,loop in zip(uv.data,data.loops):
        x,y,h = vertices[loop.vertex_index]
        slot.uv = ((x+.6*h)/1.38,(y+.8*h)/1.38)
    data.materials.append(finish)
    scene.collection.objects.link(bpy.data.objects.new(name,data))
    for seq in vertices,colors,faces,lookup:
        seq.clear()


def stain(x,z):
    # Use the same exposure wherever two polygons meet. Blender can then
    # weld their vertices, keeping the offline mesh compact.
    return 1+.071*sin(13*x+5*z)+.053*sin(21*z-26*x)+.046*sin(71*x+83*z)


def lane(a,b,c,w=2.2,north=False,junction=False,edge=(-1,1),stop=None):
    """One disjoint section in map coordinates. Paint and tyre paths are part of the surface."""
    def point(s,t,h=0):
        return (c+t,s,h) if north else (s,c+t,h)

    r = w/2
    half = [0,.032,.22,.42,.69,.82,.93,.98,1]
    cuts = sorted({sign*d*r for sign in (-1,1) for d in half})
    # Both faces of the sloping east turn must have the same subdivisions.
    # A T vertex on the interpolated grade could otherwise open a narrow crack.
    east = {round(14+sign*d*.9,6) for sign in (-1,1) for d in half}
    east.update(11.8+i*2.2/16 for i in range(17) if 11.8+i*2.2/16 > 13.1)
    # Keep the bridge landing flat across the T. Sample both graded banks at
    # 137.5 mm intervals, right through the turn into the east checkpoint.
    stations = {a,b}
    stride = 1.71
    if not junction:
        for i in range(int((b-a)/stride)+1):
            s = a+i*stride
            if abs(s) < 39:
                stations.update([s+.32,s+1.05])
    elif a!=13.1:
        stations.update(a+(b-a)*i/6 for i in range(1,6))
    if stop is not None:
        stations.update([stop-.043,stop+.043])
    if north and c==14:
        cuts = sorted(x-14 for x in east)
        stations.update([-3.5,-3.4,-3.3,-3.2])
    if north and c==10.7:
        stations.update(-.9+i*2.2/16 for i in range(17))
    if not north and c==-2:
        stations.update(east)
        for start in (-2.4,11.8):
            stations.update(start+i*2.2/16 for i in range(17))
    stations = sorted({round(s,5) for s in stations if a-1e-6 <= s <= b+1e-6})
    for s0,s1 in zip(stations,stations[1:]):
        s = (s0+s1)/2
        for t0,t1 in zip(cuts,cuts[1:]):
            t = (t0+t1)/2
            side = -1 if t<0 else 1
            d = abs(t)/r
            key = tar
            if stop is not None and abs(stop-s)<.043 and d<.93:
                key = bone
            elif .93<d<.98 and side in edge:
                key = bone
            elif not junction and d<.032 and .32<(s-a)%stride<1.05 and abs(s)<39:
                key = amber
            elif .98<d and side in edge:
                key = (.126,.116,.094)
            # A few sawn-out repair patches in the wheel tracks.
            elif not junction and .22<d<.82 and side==1 and abs(s)<30 and (s+2)%6.84 < .86:
                key = (.068,.075,.076)

            def exposure(x,z):
                u = abs((x if north else z)-c)/r
                wheel = exp(-((u-.22)/.128)**2)+exp(-((u-.69)/.15)**2)
                shade = stain(x,z)
                if key == tar:
                    shade *= 1-.36*wheel
                    if junction:
                        v = abs((x if not north else z)-(a+b)/2)
                        shade *= 1-.25*exp(-((v-.46)/.19)**2)
                return shade
            p = [point(s0,t0),point(s0,t1),point(s1,t1),point(s1,t0)]
            quad(list(reversed(p)) if north else p,key,exposure)
        for sign in edge:
            t = sign*r
            p = [point(s0,t,-.26),point(s0,t),point(s1,t),point(s1,t,-.26)]
            quad(p if (sign>0)==north else list(reversed(p)),seal)


# Disjoint runs. The bridge and checkpoint portals define the cut planes.
# Unlike stacked slabs, each junction owns its entire footprint at one grade.
lane(-120,-16.6,3)
lane(-16.6,-14.4,3,junction=True,edge=(1,))
lane(-14.4,-7.1,3,stop=-7.33)
lane(-7.1,-4.9,3,junction=True,edge=())
lane(-2.35,1.9,-15.5,north=True,stop=1.61)
lane(4.1,5.1,-6,north=True,stop=4.32)
lane(-.9,1.9,-6,north=True)
lane(-7.1,-4.9,-2,junction=True,edge=(-1,))
lane(-4.9,-.2,-2)
lane(9.2,9.6,-2)
lane(9.6,11.8,-2,junction=True,edge=(-1,))
lane(11.8,13.1,-2)
lane(13.1,14.9,-2,junction=True,edge=(1,))
lane(14.9,120,-2)
lane(-3.6,-3.1,14,1.8,north=True,stop=-3.34)
lane(-.9,4.8,10.7,north=True,stop=4.56)
lane(9.2,11.8,5.6,1.6,junction=True,edge=())
lane(8.1,9.2,5.9,1,junction=True,edge=(-1,))
lane(11.8,12.96,5.6,1.6,stop=12.7)
# The lab gate used to land half in the dirt. Finish its turning apron under
# the full width of the ramp without widening the road leading to it.
lane(12.96,15.04,5.2,.8,junction=True,edge=(-1,))
lane(6.4,19.6,9.2,north=True,stop=6.65)
output("Carriageway")


def wear(x,z):
    track = exp(-((abs(x)-.358)/.113)**2)
    edge = exp(-((abs(x)-.91)/.09)**2)
    return stain(x,z)*(1-.49*track-.43*edge)


# The flat ramp starts at the road. World.js grades each copy to its gate.
# Expansion seams and drain bars share edges with the pours. No decal planes.
cuts = [-.9,-.81,-.765,-.62,-.487,-.39,-.307,-.216,0,.216,.307,.39,.487,.62,.765,.81,.9]
for a,b in [(.0,.123),(.26,.765),(.782,1.346),(1.363,1.924),(1.941,2.4)]:
    age = seed.uniform(.84,1)
    arrow = a in (.26,.782)
    if arrow:
        # Inlaid approach chevrons. No raised paint, shadow or duplicate face.
        for sign in (-1,1):
            for x,y in [(0,.052),(.052,.123),(.123,.216)]:
                p = (a,a+.32-x*.77,a+.407-x*.77,b)
                q = (a,a+.32-y*.77,a+.407-y*.77,b)
                for k in range(3):
                    points = [(sign*x,p[k],0),(sign*x,p[k+1],0),
                              (sign*y,q[k+1],0),(sign*y,q[k],0)]
                    quad(points if sign>0 else list(reversed(points)),bone if k==1 else concrete,
                         lambda u,v: wear(u,v)*age)
    for i in range(4):
        z = a+(b-a)*i/4
        for x,y in zip(cuts,cuts[1:]):
            if arrow and abs((x+y)/2)<.216:
                continue
            color = amber if .765<abs((x+y)*.5)<.81 else concrete
            patch(x,y,z,a+(b-a)*(i+1)/4,color,lambda u,v: wear(u,v)*age)
for z in (.765,1.346,1.924):
    patch(-.9,.9,z,z+.017,seal)
# Slotted steel trench at the foot of the ramp.
for z in (.123,.242):
    patch(-.9,.9,z,z+.018,steel)
for i in range(36):
    x=-.9+i*.05
    patch(x,x+.026,.141,.242,seal)
    patch(x+.026,x+.05,.141,.242,steel)
# Retroreflective kerbs.
for s in (-1,1):
    for i in range(12):
        a,b = i*.2,(i+1)*.2
        outside,inside = s*1.04,s*.9
        # Faceted raised kerbs with cast chamfers.
        color = amber if i%3==0 else (.115,.121,.113)
        for x,y,h,k,rgb in [(.90,.90,0,.092,color),(.90,.929,.092,.121,color),
                            (.929,1.04,.121,.121,color),(1.04,1.04,.121,-.26,concrete)]:
            p = [(s*x,a,h),(s*x,b,h),(s*y,b,k),(s*y,a,k)]
            quad(p if s==1 else list(reversed(p)),rgb,
                 lambda u,v: (.80+.17*seed.random())*(.4 if v==a and i%3==0 else 1))
    p = [(inside,0,0),(outside,0,-.26),(outside,0,.121),(inside,0,.121)]
    quad(p if s<0 else list(reversed(p)),steel)
output("Grade")
opts.out.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()),export_format="GLB",export_yup=True,
                          export_vertex_color="ACTIVE")
