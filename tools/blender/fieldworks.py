"""Modular outpost service sites. Blender Z up, fronts face -Y, vehicle lane on the right."""
import argparse
from pathlib import Path
from random import Random
import sys

import bpy
from math import cos, sin, pi
from mathutils import Vector
from mathutils.bvhtree import BVHTree

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = args.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
rng = Random(2028)
points, faces, colours, slots = [], [], [], []
tar = (.045, .059, .065)
rubber = (.013, .017, .022)
iron = (.101, .121, .123)
steel = (.299, .324, .341)
concrete = (.237, .236, .206)
amber = (.896, .392, .039)
white = (.754, .739, .595)
olive = (.197, .205, .096)
jade = (.021, .444, .409)
pv = (.013, .056, .098)


def face(c, verts, material=0):
    offset = len(points)
    points.extend(verts)
    faces.append(tuple(range(offset, len(points))))
    slots.append(material)
    colours.extend([(*c, 1)]*len(verts))


def plate(x, y, z, w, d, tint, skew=0, pitch=0):
    face(tint, [(x+i*w/2+j*skew/2, y+j*d/2, z+j*d*pitch/2)
                for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def box(x, y, z, w, d, h, tint, material=0, pitch=0):
    verts = [(x+i*w/2, y+j*d/2, z+k*h/2 + j*d*pitch/2)
             for k in (-1, 1) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for indexes, value in (((0, 3, 2, 1), .53), ((4, 5, 6, 7), 1), ((0, 1, 5, 4), .88),
                           ((1, 2, 6, 5), .77), ((2, 3, 7, 6), .67), ((3, 0, 4, 7), .77)):
        face(tuple(v*value for v in tint), [verts[k] for k in indexes], material)


detail = lod != 2
canvas = (.405, .363, .201)
brass = (.562, .273, .081)
deep = (.033, .124, .118)
seal = (.034, .045, .047)


def rod(a, b, r, tint, end=None, n=None, material=0):
    """Capped tapered pipe in the frame of its centre line."""
    a, b = Vector(a), Vector(b)
    rot = (b-a).to_track_quat("Z", "Y")
    count = n or (10 if detail else 5)
    radial = [rot @ Vector((cos(i*2*pi/count), sin(i*2*pi/count), 0)) for i in range(count)]
    base = [a + v*r for v in radial]
    crown = [b + v*(r if end is None else end) for v in radial]
    face(tint, base[::-1], material)
    face(tint, crown, material)
    for i in range(count):
        shade = .8+.19*radial[i].z
        face(tuple(t*shade for t in tint), [base[i-1], base[i], crown[i], crown[i-1]], material)


def pad(lane=True):
    box(0, 0, .012, 7.6, 5.98, .024, tar)
    for i in range(6):
        for j in range(5):
            age = rng.uniform(.53, .91)
            plate((i-2.5)*1.26, (j-2)*1.19, .025, 1.244, 1.177, tuple(v*age for v in concrete))
    for x in (1.36, 3.61) if lane else (-3.59, 3.59):
        plate(x, 0, .027, .079, 5.63, amber)
    if lane:
        for x in (1.77, 3.19):
            plate(x, -.7, .026, .228, 4.43, tar)
        plate(2.49, 2.41, .029, 2.2, .10, white)
    for i in range(10 if lane else 16):
        plate(-3.41+i*.438, -2.78, .029, .226, .29, white, -.13)
    if detail:
        for _ in range(190):
            plate(rng.uniform(-3.6, 3.6), rng.uniform(-2.79, 2.78), .031,
                  rng.uniform(.007, .043), rng.uniform(.04, .22), rng.choice([iron, tar, concrete]), .02)


def crate(x, y, z, c=olive):
    box(x, y, z+.319, .877, .81, .59, c)
    box(x, y, z+.627, .914, .833, .068, steel)
    box(x, y-.421, z+.376, .21, .023, .159, white)
    for dx in (-.316, .316):
        box(x+dx, y, z+.346, .071, .851, .66, iron)


def cabin(x, y, w, d, h, tint):
    box(x, y, .08+h/2, w, d, h, tint)
    if detail:
        for i in range(int(w/.159)):
            box(x-w/2+.086+i*.159, y, .08+h/2, .054, d+.048, h-.078, tint)
        for i in range(int(d/.154)):
            box(x, y-d/2+.069+i*.154, .08+h/2, w+.042, .049, h-.065, tint)
    for dx in (-w/2, w/2):
        for dy in (-d/2, d/2):
            box(x+dx, y+dy, h/2+.077, .129, .131, h+.077, steel)
    for z in (.088, h+.089):
        box(x, y, z, w+.08, d+.096, .126, iron)
    for i in range(2 if not detail else int(w/.22)):
        plate(x-w/2+.137+i*.215, y, h+.155, .091, d-.16, tint)
    box(x-w*.29, y-d/2-.053, h*.68, w*.25, .038, .275, jade)
    box(x-w*.29, y-d/2-.078, h*.68, w*.061, .021, .274, white)
    for dx in (.09*w, .35*w):
        box(x+dx, y-d/2-.051, h*.53, w*.245, .065, h*.84, seal)
        box(x+dx, y-d/2-.085, h*.53, w*.207, .026, h*.77, tint)
        if detail:
            box(x+dx-.04*w, y-d/2-.112, h*.53, .042, .037, h*.72, steel)
    box(x+.22*w, y-d/2-.095, h, .46, .072, .064, white, 1)


def supply():
    pad()
    cabin(-1.16, 1.64, 4.17, 1.6, 1.32, deep)
    cabin(-1.16, -.34, 4.17, 1.6, 1.32, olive)
    for i in range(4):
        crate(-2.72+i*1.013, -1.997, .03, [olive, brass, olive, deep][i])
    for i in (0, 1):
        crate(-2.72+i*1.013, -1.997, .71, canvas)
    # Folded knuckle boom mounted on a pedestal between the last bin and rail.
    rod((.767, -1.978, .026), (.767, -1.978, 1.69), .264, iron, .178)
    rod((.767, -1.978, 1.59), (.101, -1.978, 2.53), .144, amber, n=4)
    rod((.101, -1.978, 2.53), (-1.74, -1.978, 2.25), .129, amber, .088, n=4)
    rod((-1.69, -1.978, 2.25), (-1.69, -1.978, 1.81), .027, iron)
    for x, z in ((.767, 1.59), (.101, 2.53), (-1.69, 2.25)):
        rod((x, -2.15, z), (x, -1.81, z), .123, seal)
    if detail:
        rod((.45,-2.159,1.87), (-.39,-2.159,2.42), .058, steel)
        rod((.45,-2.159,1.87), (-.09,-2.159,2.21), .079, iron)


def fuel():
    pad()
    for x in (-2.38, -.31):
        for y in (-1.026, 1.74):
            box(x, y, .318, 1.63, .312, .565, concrete)
            rod((x, y-.086, 1.209), (x, y+.086, 1.209), .903, iron, material=2)
        for y, r, end, length, tint in [(-1.89,.458,.859,.325,steel), (-1.565,.859,.859,3.69,white),
                                        (2.125,.859,.441,.325,steel), (-1.969,.343,.343,.089,amber)]:
            rod((x, y, 1.209), (x, y+length, 1.209), r, tint, end, 20 if detail else 10, 2)
        rod((x, -.04, 1.98), (x, -.04, 2.238), .212, iron)
        rod((x, -.04, 2.212), (x, -.04, 2.276), .249, amber)
        rod((x, -2.23, 1.21), (x, -1.919, 1.21), .117, brass)
        rod((x, -2.23, .374), (x, -2.23, 1.242), .087, brass)
        if detail:
            for y in (-1.367, 1.325, 2.047):
                rod((x, y-.044, 1.209), (x, y+.044, 1.209), .875, jade, n=20)
            for i in range(8):
                u = pi*i/4
                box(x+.263*cos(u), -1.986, 1.209+.263*sin(u), .053,.049,.053, iron)
    rod((-2.443,-2.23,.392), (.875,-2.23,.392), .105, brass)
    box(.818,-2.214,.713,.56,.599,1.375,deep)
    box(.818,-2.221,1.414,.609,.638,.12,amber)
    box(.818,-2.523,1.101,.412,.05,.146,white,1)
    if detail:
        for i in range(8):
            box(.818,-2.523,.22+i*.072,.403,.026,.036,seal)


def bunker():
    pad()
    x = -1.18
    for depth, height, width, z, tint in [(3.9,.36,4.55,.218,iron),(3.68,.74,4.29,.734,concrete),
                                           (3.18,.415,3.92,1.3,rubber),(3.61,.301,4.39,1.642,steel),
                                           (3.42,.171,4.16,1.876,concrete)]:
        box(x, .39, z, width, depth, height, tint)
    for dx in (-1.73, -.67, .67, 1.73):
        box(x+dx, -1.204, 1.304, .232,.37,.441, iron)
        box(x+dx, -1.431, 1.652, .193,.074,.234, jade)
        box(x+dx, -.198, 2.035, .137,1.977,.151, iron)
    box(x, -1.208, 1.302, .566,.04,.074,white,1)
    for i in range(5):
        box(-2.976+i*.912,-2.151,.373,.852,.566,.686,concrete)
        box(-2.976+i*.912,-2.151,.738,.859,.588,.079,amber if i%2 else tar)
    rod((x,1.14,1.94), (x,1.14,2.126), .639, seal)
    rod((x,1.14,2.12), (x,1.14,2.213), .567, olive)
    box(x,1.14,2.26,.47,.067,.09,iron)
    rod((-2.894,1.693,1.895),(-2.894,1.693,3.36),.047,iron,.022)
    if detail:
        for side in (-1,1):
            box(x+side*1.157,1.266,1.981,.809,.988,.065,seal)
            for i in range(8):
                box(x+side*1.157,.88+i*.11,2.037,.764,.056,.082,steel)
            for i in range(9):
                box(x+side*2.149,-1.103+i*.38,.737,.093,.263,.535,steel)


def tents():
    pad(False)
    for x, tint in ((-1.79, olive), (1.79, canvas)):
        # Fabric stretched over rib bows. End panels are inset behind the leading hoop.
        segments = 12 if detail else 6
        def arch(y, r, i):
            angle = pi*i/segments
            return (x+r*cos(angle), y, .614+r*sin(angle))
        for i in range(segments):
            face(tint, [arch(-2.05,1.36,i), arch(-2.05,1.36,i+1),
                        arch(2.29,1.36,i+1), arch(2.29,1.36,i)])
        for y in (-2.012, 2.261):
            cap = [(x+1.36,y,.03)] + [arch(y,1.36,i) for i in range(segments+1)] + [(x-1.36,y,.03)]
            face(tint, cap if y < 0 else cap[::-1])
        for dx in (-1.357,1.357):
            box(x+dx,.12,.325,.032,4.34,.591,tint)
        for y in (-2.06, -.96,.12,1.21,2.291) if detail else (-2.06,.12,2.291):
            for i in range(segments):
                face(seal,[arch(y-.042,1.376,i), arch(y-.042,1.376,i+1),
                           arch(y+.042,1.376,i+1), arch(y+.042,1.376,i)])
            for dx in (-1.357,1.357):
                box(x+dx,y,.32,.062,.09,.596,iron)
                if detail:
                    rod((x+dx*.88,y,1.31), (x+dx*1.21,y,.045), .012, white, n=4)
        box(x,-2.04,.693,.978,.11,1.304,deep)
        box(x,-2.116,.689,.04,.074,1.29,steel)
        box(x,-2.21,1.429,1.25,.61,.094,iron,pitch=.19)
        box(x,-2.428,1.316,.428,.071,.059,white,1)
        for dx in (-.862,.862):
            box(x+dx,-2.041,.767,.44,.05,.387,pv)
            box(x+dx,-2.067,.997,.51,.069,.09,jade)
        for i in range(2):
            box(x,.664+i*.462,2.044,1.132,.426,.055,pv,pitch=.04)
            if detail:
                for j in range(6):
                    plate(x-.47+j*.191,.664+i*.462,2.073,.013,.41,steel,pitch=.04)


def comms():
    pad(False)
    cabin(1.288,.592,3.91,3.511,1.97,deep)
    for i in range(3):
        box(.149+1.143*i,1.322,2.328,.979,1.446,.417,steel)
        rod((.149+1.143*i,1.322,2.536),(.149+1.143*i,1.322,2.63),.393,seal)
        if detail:
            for j in range(6):
                box(.149+1.143*i,.998+.12*j,2.665,.52,.034,.04,iron)
    crate(2.678,-1.987,.026,olive)
    crate(1.691,-1.987,.026,brass)
    # Tapered four-leg lattice mast and side-mounted microwave feed.
    def leg(i, j):
        w = .728-.117*j
        return (-2.253+w*(-1 if i%4 in (0,3) else 1), .269+w*(-1 if i%4<2 else 1), .167+j*1.17)
    for i in range(4):
        x,y,_ = leg(i,0)
        box(x,y,.19,.455,.455,.325,concrete)
        rod(leg(i,0),leg(i,5),.082,steel,.048,n=4)
        for j in range(5):
            rod(leg(i,j),leg(i+1,j+1),.042,iron,n=4)
            if detail:
                rod(leg(i+1,j),leg(i,j+1),.035,steel,n=4)
                rod(leg(i,j),leg(i+1,j),.043,iron,n=4)
    for z, w in ((3.725,1.364),(5.969,.78)):
        box(-2.253,.269,z,w,w,.119,amber)
    for i in (-1,1):
        box(-2.253+i*.437,.269,5.218,.213,.365,1.284,white)
    rod((-2.253,.269,5.98),(-2.253,.269,6.605),.063,iron)
    box(-2.253,.269,6.658,.151,.15,.149,white,1)
    rod((-2.253,.271,3.222),(-2.253,-.765,3.222),.091,iron)
    rod((-2.253,-.648,3.222),(-2.253,-1.204,3.509),.162,steel,.802,18 if detail else 9)
    rod((-2.253,-1.201,3.51),(-2.253,-1.251,3.536),.759,white,n=18 if detail else 9)
    rod((-2.253,-1.263,3.54),(-2.253,-1.619,3.737),.046,iron,.077)


def bake(mesh):
    """Bake short-range contact shadows into linear vertex colours, independently per site."""
    tree = BVHTree.FromPolygons(points, faces)
    count = 24 if detail else 12
    rays = []
    for i in range(count):
        u, a = (i+.5)/count, 2.399963*i
        rays.append(Vector((u**.5*cos(a), u**.5*sin(a), (1-u)**.5)))
    attr = mesh.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for poly, index in zip(mesh.polygons, slots):
        poly.material_index = index
        normal = poly.normal
        turn = normal.to_track_quat("Z", "Y")
        directions = [turn @ ray for ray in rays]
        for k in poly.loop_indices:
            start = mesh.vertices[mesh.loops[k].vertex_index].co.lerp(poly.center,.038) + normal*.003
            shade = 0
            if index != 1:
                for ray in directions:
                    distance = tree.ray_cast(start,ray,.77)[3]
                    if distance is not None:
                        shade += 1-distance/.77
            attr.data[k].color = (*(v*(1-.82*shade/count) for v in colours[k][:3]),1)


materials = []
for name, metal, rough in (("Works paint", .21, .63), ("Works lamp", .12, .48), ("Pressure vessel", .69, .32)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    bs = tree.nodes["Principled BSDF"]
    colour = tree.nodes.new("ShaderNodeVertexColor")
    colour.layer_name = "Color"
    tree.links.new(colour.outputs["Color"], bs.inputs["Base Color"])
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
    if name == "Works lamp":
        bs.inputs["Emission Color"].default_value = (1,.72,.41,1)
        bs.inputs["Emission Strength"].default_value = 2
    materials.append(mat)
for i, build in enumerate((supply, fuel, bunker, tents, comms)):
    points, faces, colours, slots = [], [], [], []
    build()
    mesh = bpy.data.meshes.new(build.__name__)
    mesh.from_pydata(points, [], faces)
    for mat in materials:
        mesh.materials.append(mat)
    bake(mesh)
    obj = bpy.data.objects.new(build.__name__, mesh)
    scene.collection.objects.link(obj)
    obj.location.x = (i-2)*8
args.out.parent.mkdir(exist_ok=True, parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
