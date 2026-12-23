"""2028 field radio station. Blender 4.5. Front -Y, metre units, Z up before export."""
import argparse
from math import cos, pi, sin
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", choices=(0,2), type=int, default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
low = args.lod == 2
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
tar = (.041,.054,.062)
black = (.013,.018,.022)
concrete = (.224,.224,.207)
jade = (.019,.425,.398)
deep = (.024,.121,.119)
steel = (.262,.31,.319)
brass = (.541,.266,.056)
olive = (.158,.167,.101)
amber = (.964,.419,.037)
white = (.834,.814,.689)
glass = (.055,.142,.179)
paint = (.416,.462,.415)
tau = 2*pi
vertices, faces, colors, slots = [], [], [], []
counts = {}


def material(name, metal, rough):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    tree = m.node_tree
    node = tree.nodes["Principled BSDF"]
    node.inputs["Metallic"].default_value = metal
    node.inputs["Roughness"].default_value = rough
    v = tree.nodes.new("ShaderNodeVertexColor")
    v.layer_name = "Color"
    tree.links.new(v.outputs["Color"], node.inputs["Base Color"])
    return m


finishes = [material("Signal corps", .24,.57), material("Works lamp", .08,.41),
            material("On air", .11,.29), material("Galvanized", .68,.4)]


def save(name, parent=None, pivot=(0,0,0)):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices,[],faces)
    if data.validate(verbose=True):
        raise ValueError(name)
    for m in finishes:
        data.materials.append(m)
    # Bake contact darkening within each independently moving assembly.
    bvh = BVHTree.FromPolygons(vertices,faces)
    count = 6 if low else 14
    rays = []
    for i in range(count):
        u, a = (i+.5)/count, i*2.399963
        rays.append(Vector((u**.5*cos(a),u**.5*sin(a),(1-u)**.5)))
    attr = data.color_attributes.new(name="Color", type="BYTE_COLOR", domain="CORNER")
    for poly, slot, color in zip(data.polygons,slots,colors):
        poly.material_index = slot
        rot = poly.normal.to_track_quat("Z","Y")
        probes = [rot @ ray for ray in rays]
        for k in poly.loop_indices:
            p = data.vertices[data.loops[k].vertex_index].co.lerp(poly.center,.049)+poly.normal*.004
            shade = 0
            if slot not in (1,2):
                for direction in probes:
                    distance = bvh.ray_cast(p,direction,.58)[3]
                    if distance is not None:
                        shade += 1-distance/.58
            attr.data[k].color = (*(c*(1-.78*shade/count) for c in color),1)
    data.calc_loop_triangles()
    counts[name] = len(data.loop_triangles)
    obj = bpy.data.objects.new(name,data)
    obj.parent = parent
    obj.location = pivot
    scene.collection.objects.link(obj)
    for batch in vertices,faces,colors,slots:
        batch.clear()
    return obj


def face(rgb, points, slot=0):
    start = len(vertices)
    vertices.extend(points)
    faces.append(tuple(range(start,len(vertices))))
    colors.append(rgb)
    slots.append(0 if slot==3 and low else slot)


def plate(rgb,x,y,z,w,d,skew=0):
    face(rgb,[(x+i*w+j*skew,y+j*d,z) for i,j in ((-.5,-.5),(.5,-.5),(.5,.5),(-.5,.5))])


def box(rgb,x,y,z,w,d,h,slot=0):
    v = [(x+i*w/2,y+j*d/2,z+k*h/2) for k in (-1,1)
         for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]]
    for f in [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]:
        face(rgb,[v[i] for i in f],slot)


def pipe(rgb,start,end,r,n=None,slot=0):
    a,b = Vector(start),Vector(end)
    rot = (b-a).to_track_quat("Z","Y")
    n = n or (4 if low else 8)
    ring = [rot @ Vector((r*cos(tau*i/n),r*sin(tau*i/n),0)) for i in range(n)]
    for i in range(n):
        p,q = ring[i-1],ring[i]
        face(rgb,[a+p,a+q,b+q,b+p],slot)
    face(rgb,[b+p for p in ring],slot)
    face(rgb,[a+p for p in reversed(ring)],slot)


# Concrete access apron, two perimeter stripes and a fenced cable raceway.
box(tar,0,0,.012,7.6,5.98,.024)
for i in range(6):
    for j in range(4):
        tint = .7+.055*((3*i+7*j)%5)
        plate(tuple(v*tint for v in concrete), (i-2.5)*1.26,(j-1.5)*1.49,.025,1.245,1.467)
for s in (-1,1):
    plate(amber,s*3.57,0,.027,.079,5.58)
for j in range(16):
    plate(white,-3.33+.44*j,-2.76,.029,.24,.245,-.117)
box(tar,-.29,.66,.107,1.741,.415,.144)
# Mobile shelter on a steel skid, tinted ribbon windows, vent banks and desk lamps.
box(black,1.572,.386,.17,3.53,3.31,.284)
box(deep,1.572,.386,1.22,3.51,3.204,1.847)
box(steel,1.572,.386,2.148,3.64,3.35,.139)
box(glass,2.031,-1.228,1.341,2.372,.064,.687)
box(tar,2.031,-1.326,1.786,2.588,.304,.101)
box(olive,.377,-1.238,1.148,.804,.086,1.585)
box(white,.377,-1.309,1.717,.62,.074,.089,1)
box(black,2.034,-1.259,.679,2.24,.099,.279)
box(white,2.032,-1.484,1.785,2.082,.038,.086,2)
box(jade,3.335,.381,1.233,.047,3.156,.296)
box(tar,.39,-1.574,.178,.97,.618,.29)
for i in range(4):
    box(tar,.833+.79*i,-1.274,1.34,.046,.077,.741)
for i in (0,1):
    x = .641+1.021*i
    box(paint,x,1.018,2.387,.893,1.353,.366)
    pipe(black,(x,1.018,2.569),(x,1.018,2.605),.379,8 if low else 18)
    if not low:
        for j in range(8):
            box(steel,x,.722+j*.083,2.618,.56,.029,.029,3)
        for j in range(6):
            box(tar,x,.33,2.286+.041*j,.61,.016,.014)
if not low:
    for x in (-.178,3.326):
        for y in (-1.197,1.969):
            box(jade,x,y,1.176,.109,.105,1.876)
    for i in range(3):
        box(white,1.221+i*.79,-1.267,1.596,.605,.026,.065,1)
    for x in (1.188,2.806):
        box(amber,x,-1.505,1.785,.045,.009,.091)
    for i in range(24):
        box(tar,3.345,-1.013+.118*i,1.738,.054,.055,.362)
        box(steel,3.345,-1.013+.118*i,.752,.054,.052,.627)
    box(black,.366,-1.302,1.364,.537,.053,.336)
    box(glass,.366,-1.341,1.364,.448,.04,.251)
    box(steel,.648,-1.331,.998,.075,.089,.184,3)
    for j in range(6):
        plate(amber,.403,-1.817+j*.074,.326,.887,.025)
    # A painted broadcast symbol is visible from a passing aircraft.
    plate(deep,1.519,-.539,2.222,1.637,1.203)
    pipe(white,(1.519,-.849,2.223),(1.519,-.849,2.229),.091,12)
    for r in (.226,.429,.644):
        def marking(i, radius):
            angle = (i/12-.5)*1.985
            return (1.519+radius*sin(angle),-.849+radius*cos(angle),2.229)
        for j in range(12):
            face(white,[marking(j,r),marking(j+1,r),marking(j+1,r+.083),marking(j,r+.083)])
    for x in (.563,2.475):
        for y in (-1.076,-.011):
            plate(amber,x,y,2.224,.112,.112)
    # Twin coax runs between the cabin and the VHF antenna.
    for i in range(2):
        y = .525+i*.235
        path = [(3.414,y,.416),(3.548,y,.459),(3.548,y,2.25),
                (3.292,y,2.337),(2.894,y,2.337)]
        for a,b in zip(path,path[1:]):
            pipe(black,a,b,.041)
    for j in range(10):
        box(steel,-.976+.093*j,.661,.172,.035,.432,.037)
    # Cases with latches, edge protectors and a recessed top.
    for x in (1.633,2.744):
        box(olive,x,-1.947,.38,.961,.757,.692)
        box(tar,x,-1.947,.716,.864,.66,.04)
        for s in (-1,1):
            box(paint,x+.327*s,-1.947,.738,.093,.796,.049)
            box(steel,x+.327*s,-2.344,.578,.109,.04,.163,3)
# Rear VHF whip, resilient feed and a fixed warning beacon on the human lamp circuit.
box(tar,2.786,.665,2.349,.683,.74,.27)
pipe(steel,(2.786,.665,2.466),(2.786,.665,4.234),.065,slot=3)
for i in range(3):
    box(paint,2.786,.665,3.664+i*.231,.82-.129*i,.062,.058)
box(white,2.786,.665,4.284,.129,.123,.123,1)
# Slew ring and four outriggers. The central support ends below the moving head.
dx,dy = -1.774,.207
box(tar,dx,dy,.19,2.48,2.48,.31)
pipe(deep,(dx,dy,.342),(dx,dy,1.717),.53,8 if low else 16)
for x in (-1,1):
    for y in (-1,1):
        a = (dx+x*.99,dy+y*.99,.339)
        b = (dx+x*.31,dy+y*.31,1.555)
        pipe(steel,a,b,.103,slot=3)
        if not low:
            box(black,*a,.322,.322,.167)
            pipe(amber,a,Vector(a).lerp(Vector(b),.23),.13)
pipe(black,(dx,dy,1.64),(dx,dy,1.937),.857,12 if low else 28)
if not low:
    for j in range(20):
        a = j*tau/20
        x,y = dx+.769*cos(a),dy+.769*sin(a)
        pipe(steel,(x,y,1.934),(x,y,1.987),.048,6,3)
base = save("comms")

# The fork rotates about vertical. Its trunnions carry an independent elevation axis.
pipe(amber,(0,0,0),(0,0,.211),.697,10 if low else 24)
for s in (-1,1):
    x = s*.878
    pipe(steel,(s*.411,0,.167),(x,0,1.994),.149,slot=3)
    if not low:
        pipe(deep,(s*.243,.448,.16),(x,.034,1.78),.088)
        pipe(steel,(s*.346,.491,.179),(x,.012,1.799),.043,slot=3)
    pipe(deep,(x-.145,0,2.019),(x+.145,0,2.019),.235)
pipe(black,(-1.133,0,2.019),(1.133,0,2.019),.101)
box(white,0,-.69,.112,.415,.105,.119,2)
yaw = save("Azimuth",base,(dx,dy,1.959))

# Segmented paraboloid, amber feed horn and adjustable struts. The reflective
# surface and backing skin join at the rolled rim, without coplanar paint.
segments = 14 if low else 40
radius = 1.634
def point(r,i,back=0):
    a = i*tau/segments
    return (r*cos(a),-.32-.255*r*r+back,r*sin(a))


rings = (.145,.974,1.555,radius) if low else (.145,.403,.793,1.18,1.45,1.544,1.579,radius)
for i in range(segments):
    for r,s in zip(rings,rings[1:]):
        panel = white if i%2 else (.711,.734,.696)
        if r==rings[-2]:
            panel = jade if i%(segments//2)<segments//4 else deep
        face(panel,[point(r,i),point(s,i),point(s,i+1),point(r,i+1)])
        face(paint,[point(r,i,.086),point(r,i+1,.086),point(s,i+1,.086),point(s,i,.086)])
    face(steel,[point(radius,i),point(radius,i,.086),point(radius,i+1,.086),point(radius,i+1)],3)
    if not low and i%2==0:
        for r,s in zip(rings,rings[1:]):
            pipe(steel,point(r,i,.095),point(s,i,.095),.031,4,3)
    if not low and i%4==0:
        for r,s in zip(rings[:-2],rings[1:-1]):
            pipe(paint,point(r,i,-.006),point(s,i,-.006),.007,4)
pipe(tar,(0,.119,0),(0,-.381,0),.221,8 if low else 24)
for i in range(3):
    a = segments*(i/3+.25)
    pipe(tar,point(1.23,a),(0,-1.749,0),.036)
pipe(brass,(0,-1.55,0),(0,-1.948,0),.189)
pipe(amber,(0,-1.944,0),(0,-2.009,0),.163)
pipe(black,(0,-2.009,0),(0,-2.035,0),.116)
pipe(white,(0,-2.036,0),(0,-2.054,0),.09,slot=2)
if not low:
    for i in range(5):
        pipe(steel,(0,-1.576-.062*i,0),(0,-1.608-.062*i,0),.214,12,3)
save("Elevation",yaw,(0,0,2.019))
print(counts)
args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()),export_format="GLB",export_yup=True)
