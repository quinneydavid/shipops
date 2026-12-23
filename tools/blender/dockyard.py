"""River terminal kit in map units. Blender 4.5. Local -Y points downriver (+Z in Three.js).

The feeder and apron carry fixed freight in their own meshes. Only the project
container has twist-lock pivots on the moving gantry. The quay uses map coordinates,
the gantry the crane centreline and the feeder the waterline datum of harbour.js.
"""
import argparse
from collections import defaultdict
from math import pi, cos, sin
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = opts.lod
name = opts.out.stem.split("-")[0]
if name not in ("container", "quay", "gantry", "feeder"):
    parser.error("Output must be container, quay, gantry or feeder")
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"


def material(name, rgb, metal=.4, rough=.5, glow=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (*rgb, 1)
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
    if glow:
        bs.inputs["Emission Color"].default_value = (*rgb, 1)
        bs.inputs["Emission Strength"].default_value = glow
    return m


deck = material("Deck", (.26,.265,.25), .08, .87)
dark = material("Graphite", (.034,.043,.051), .52)
zinc = material("Galvanised", (.31,.37,.38), .72, .35)
steel = material("Gunmetal", (.084,.117,.14), .44)
yellow = material("Signal yellow", (.91,.444,.023), .32)
ochre = material("Girder flange", (.52,.214,.015), .43)
chalk = material("Limewash", (.72,.703,.605), .1, .62)
red = material("Red oxide", (.42,.067,.033))
orange = material("Survival orange", (.99,.133,.008))
glass = material("Window", (.04,.135,.177), .47, .18)
bulb = material("Bulb", (1,.75,.398), .1, .35, 2)
beacon = material("Beacon", (1,.019,.007), .2, .24, 2)
starboard = material("Starboard", (.01,.96,.28), .14, .18, 2)
paint = material("ContainerPaint", (.051,.392,.347))
freight = [red, material("Blue", (.028,.137,.269)), material("Khaki", (.397,.327,.18)),
           material("Cloud", (.42,.46,.45)), material("Fern", (.083,.177,.119))]
packed = material("Dock steel", (1,1,1), .25)
vertex = packed.node_tree.nodes.new("ShaderNodeVertexColor")
vertex.layer_name = "Color"
packed.node_tree.links.new(vertex.outputs["Color"], packed.node_tree.nodes["Principled BSDF"].inputs["Base Color"])


def pivot(name, pos=(0, 0, 0), parent=None):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    return obj


body = pivot(name.title())
parts = defaultdict(lambda: ([], [], []))


def mesh(mat, vertices, polygons, parent=body):
    vs, fs, mats = parts[parent]
    offset = len(vs)
    vs.extend(vertices)
    fs.extend(tuple(offset+i for i in face) for face in polygons)
    mats.extend([mat]*len(polygons))


def extrusion(mat, vertices, parent=body):
    n = len(vertices)//2
    mesh(mat, vertices, [tuple(reversed(range(n))), tuple(range(n, n*2))] +
         [(i, (i+1)%n, (i+1)%n+n, i+n) for i in range(n)], parent)


def box(mat, at, size, parent=body, angle=0, axis="X"):
    q = Matrix.Rotation(angle, 3, axis)
    w, d, h = [s/2 for s in size]
    extrusion(mat, [Vector(at)+q@Vector((x, y, z)) for z in (-h, h)
                    for x, y in ((-w, -d), (w, -d), (w, d), (-w, d))], parent)


def rod(mat, a, b, r, parent=body, n=None):
    n = n or (14, 8, 5)[lod]
    q = Vector((0, 0, 1)).rotation_difference((Vector(b)-Vector(a)).normalized())
    extrusion(mat, [Vector(p)+q@Vector((r*cos(i*2*pi/n), r*sin(i*2*pi/n), 0))
                    for p in (a, b) for i in range(n)], parent)


# Helpers accept map axes so clearances are directly comparable to the JS route.
def block(mat, x,y,z, w,h,d, parent=body):
    box(mat, (x,-z,y), (w,d,h), parent)


def line(mat, a,b,r, parent=body, n=6):
    rod(mat, (a[0],-a[2],a[1]), (b[0],-b[2],b[1]), r, parent, n)


def stripe(mat,x,y,z,w,d):
    mesh(mat, [(x-w/2,-z-d/2,y), (x+w/2,-z-d/2,y),
               (x+w/2,-z+d/2,y),(x-w/2,-z+d/2,y)], [(0,1,2,3)])


def container(x, y, z, colour):
    active = colour == paint
    block(colour,x,y+.25,z,.493,.491,1.14)
    if lod==2 and not active:
        return
    for b in (y+.015,y+.485):
        block(steel,x,b,z,.516,.03,1.162)
    if lod==0 or active:
        for s in (-1,1):
            for i in range(13 if not lod else 5):
                block(colour,x+s*.251,y+.25,z-.48+i*(.08 if not lod else .24),.016,.44,.023)
            block(dark,x+s*.129,y+.25,z+.573,.223,.415,.012)
            block(colour,x+s*.129,y+.25,z+.578,.211,.395,.011)
            block(zinc,x+s*.099,y+.25,z+.587,.018,.442,.012)
            if not lod:
                for end in (-1,1):
                    block(steel,x+s*.241,y+.25,z+end*.56,.035,.456,.04)
                for b in (y+.084,y+.412):
                    block(chalk,x+s*.211,b,z+.586,.054,.018,.007)
            if active:
                block(chalk,x+s*.26,y+.323,z+.365,.007,.112,.202)
                block(yellow,x+s*.26,y+.16,z+.419,.007,.084,.086)
        if not lod:
            for i in range(7):
                block(colour,x-.185+i*.062,y+.496,z,.032,.007,1.07)


def feeder():
    stations = [(0,-2.7),(.49,-2.31),(.72,-1.75),(.72,2.32),(.65,2.7),
                (-.65,2.7),(-.72,2.32),(-.72,-1.75),(-.49,-2.31)]
    for m,h1,h2,r1,r2 in [(red,-.48,-.163,.78,1),(steel,-.163,.169,1,1),(dark,.169,.194,1.01,1.01)]:
        extrusion(m,[(x*r,z*r,h) for r,h in [(r1,h1),(r2,h2)] for x,z in stations])
    block(zinc,0,.217,0,1.195,.046,3.68)
    for i,z in enumerate((-1.2,0,1.2)):
        for j,x in enumerate((-.27,.27)):
            container(x,.24,z,freight[(i*2+j+3)%5])
    container(-.27,.74,-1.2,freight[1])
    # Accommodation, wraparound pilothouse and twin exhaust uptakes.
    block(chalk,0,.57,-2.224,1.14,.75,.8)
    block(chalk,0,.957,-2.079,1.49,.065,.507)
    block(glass,0,1.109,-2.079,1.065,.241,.439)
    block(chalk,0,1.238,-2.079,1.13,.044,.53)
    block(steel,0,1.205,-2.48,.386,.52,.255)
    block(yellow,0,1.345,-2.48,.393,.08,.261)
    block(dark,0,1.478,-2.48,.411,.036,.27)
    line(zinc,(0,1.23,-2.08),(0,1.76,-2.08),.022)
    block(dark,0,1.584,-2.08,.36,.032,.06)
    block(bulb,0,1.776,-2.08,.054,.05,.054)
    line(steel,(0,.19,2.14),(0,.86,2.14),.02)
    block(bulb,0,.868,2.14,.047,.04,.046)
    for s in (-1,1):
        block(starboard if s < 0 else beacon,s*.716,1.023,-1.899,.066,.077,.075)
        block(orange,s*.634,.735,-2.356,.16,.13,.446)
        block(chalk,s*.703,.255,0,.024,.125,3.52)
        if lod<2:
            for i in range(3):
                for y in (.458,.819):
                    block(glass,s*.573,y,-2.46+i*.238,.011,.104,.146)
            for i in range(7):
                block(chalk,-.501+i*.167,1.103,-2.079+s*.221,.024,.248,.022)
            line(dark,(s*.073,1.48,-2.48),(s*.073,1.565,-2.48),.049)
            for z in (-2.477,2.103):
                line(dark,(s*.502,.19,z),(s*.502,.291,z),.055)
            for a,b in [((.704,1.735),(.479,2.305)),((.479,2.305),(0,2.68))]:
                line(chalk,(s*a[0],.313,a[1]),(s*b[0],.313,b[1]),.015)
                line(steel,(s*a[0],.193,a[1]),(s*a[0],.313,a[1]),.014)
            if not lod:
                for i in range(9):
                    block(zinc,s*.694,.272,-1.731+i*.427,.022,.166,.025)
                block(zinc,s*.694,.351,0,.015,.018,3.48)
                line(dark,(s*.529,.965,-2.231),(s*.658,.733,-2.231),.016)
                for i in range(3):
                    block(chalk,s*.724,-.056,1.272+.079*i,.013,.122,.044)
                for z in (-1.482,.07,1.571):
                    line(dark,(s*.707,.071,z),(s*.754,.071,z),.088,n=12)
                line(zinc,(s*.222,1.22,-2),(s*.254,1.655,-2),.008)
    if not lod:
        for i in range(5):
            block(dark,0,1.027+i*.047,-2.61,.294,.018,.025)
        block(zinc,0,.246,2.338,.248,.1,.157)
        line(dark,(-.188,.297,2.338),(.188,.297,2.338),.052)


def gantry():
    for x in (8,12.75):
        block(ochre,x,.089,0,.264,.172,2.7)
        block(yellow,x,3.042,0,.265,.183,2.46)
        for s in (-1,1):
            z=s*1.1
            block(yellow,x,1.51,z,.203,2.74,.212)
            block(dark,x,-.015,z,.312,.146,.588)
            line(ochre,(x,1.41,z),(x+(.674 if x==8 else -.674),2.04,z),.075,n=4)
            if lod<2:
                for y in (.313,.504):
                    block(dark,x,y,z,.209,.083,.222)
                for a in (-1,1):
                    line(steel,(x-.16,-.014,z+a*.16),(x+.16,-.014,z+a*.16),.082,n=8)
                    block(ochre,x+a*.094,1.522,z,.04,2.718,.236)
                if not lod:
                    for i in range(6):
                        block(zinc,x,1.963+i*.151,z+s*.127,.219,.015,.024)
    for s in (-1,1):
        block(ochre,10.375,2.046,s*1.1,4.78,.171,.166)
        z=s*.692
        block(yellow,9.1,2.935,z,9.6,.228,.123)
        block(steel,9.1,2.806,z,9.61,.04,.164)
        tip=(11.9,4.75,z)
        for x in (11.05,12.75):
            line(yellow,(x,3,z),tip,.095,n=4)
        for x in (4.4,13.81):
            line(dark,(x,3,z),tip,.028)
        if lod<2:
            line(steel,(8.069,3,z),tip,.018)
            block(ochre,9.1,3.055,z,9.6,.04,.161)
            for x in (6,9,11.6):
                block(bulb,x,2.761,z,.199,.05,.113)
            # Bracing stays outside the trolley's travel envelope.
            for i in range(12):
                x=4.45+i*.835
                block(ochre,x,2.938,z+s*.069,.047,.22,.034)
                if not lod:
                    line(zinc,(x,3.053,z),(x,3.29,z),.012)
                    for y in (2.844,3.018):
                        line(zinc,(x,y,z+s*.085),(x,y,z+s*.102),.013)
            if not lod:
                for y in (3.165,3.287):
                    block(zinc,9.06,y,z,9.24,.012,.012)
                for i in range(7):
                    block(dark,13.101+.081*i,3.28,s*.529,.039,.22,.023)
    for x in (4.397,13.794):
        block(yellow,x,2.932,0,.17,.25,1.39)
    block(yellow,11.9,4.754,0,.222,.15,1.509)
    block(beacon,11.9,4.882,0,.118,.142,.114)
    block(chalk,13.337,3.305,0,1.071,.535,1.045)
    block(steel,13.337,3.588,0,1.108,.054,1.086)
    if lod<2:
        block(glass,12.795,3.346,0,.023,.219,.887)
        for i in range(14):
            block(zinc,12.557,.273+i*.188,-1.222,.285,.021,.029)
        for a in (-1,1):
            block(zinc,12.557+a*.144,1.514,-1.222,.026,2.653,.03)
    cart = pivot("Trolley",(10.4,0,0),body)
    cables = pivot("Ropes",(0,0,2.7),cart)
    lift = pivot("Spreader",(0,0,1.95),cart)
    block(steel,0,2.732,0,.576,.114,1.45,cart)
    block(ochre,0,2.822,0,.418,.101,.98,cart)
    block(chalk,-.092,2.48,.784,.406,.363,.337,cart)
    block(glass,-.092,2.511,.784,.412,.196,.348,cart)
    block(steel,-.092,2.287,.784,.422,.046,.358,cart)
    for s in (-1,1):
        block(yellow,s*.182,.056,0,.103,.105,1.16,lift)
        block(ochre,0,.066,s*.45,.519,.132,.109,lift)
        for a in (-1,1):
            block(dark,s*.182,-.5,a*.45,.017,1,.017,cables)
            if lod<2:
                block(dark,s*.203,.026,a*.529,.106,.05,.112,lift)
                line(steel,(s*.132,.119,a*.45),(s*.232,.119,a*.45),.049,lift,n=8)
    block(dark,0,.105,0,.305,.117,.289,lift)


def quay():
    block(steel,12.15,-.526,24,8.9,.69,8.8)
    block(deck,12.15,-.14,24,8.9,.08,8.8)
    for x in (8,12.75):
        block(steel,x,-.098,23.85,.116,.011,6.61)
        if lod<2:
            block(zinc,x,-.089,23.85,.05,.009,6.61)
            for i in range(10):
                block(dark,x,-.097,20.68+i*.693,.202,.009,.064)
    for i in range(7):
        z=20.38+i*1.228
        block(dark,7.668,-.315,z,.162,.487,.346)
        if lod<2:
            line(yellow,(7.794,-.1,z+.379),(7.794,.041,z+.379),.074,n=8)
            block(dark,7.794,.053,z+.379,.119,.048,.217)
            for s in (-1,1):
                block(steel,7.582,-.315,z+s*.096,.036,.386,.065)
    for x in (10.75,11.35,11.95):
        for a in (-1,1):
            stripe(yellow,x+.282*a,-.093,23.4,.039,1.298)
            stripe(yellow,x,-.093,23.4+a*.652,.522,.037)
    for x in (9.117,10.375):
        stripe(chalk,x,-.093,22.9,.041,6.456)
    for i in range(8):
        stripe(yellow,9.74,-.093,22.226+i*.317,.051,.19)
    for z in (22.155,24.7):
        stripe(chalk,9.739,-.093,z,1.118,.072)
    for i,x in enumerate((14.925,15.544,16.163)):
        for j,z in enumerate((23.886,25.185,26.485)):
            for k in range(((1,2,1),(2,2,1),(3,1,2))[i][j]):
                container(x,-.1+.5*k,z,freight[(i+j*2+k*3)%5])
    # Dispatcher cabin on the far bank, roof ventilation and radio aerial.
    block(chalk,15.39,.278,20.79,1.705,.755,1.47)
    block(steel,15.39,.694,20.79,1.903,.101,1.646)
    block(glass,15.39,.973,20.79,1.522,.474,1.326)
    block(chalk,15.39,1.234,20.79,1.754,.093,1.54)
    block(zinc,15.704,1.379,20.694,.56,.212,.582)
    block(dark,14.534,.207,20.981,.041,.601,.349)
    line(steel,(14.889,1.274,20.282),(14.889,2.126,20.282),.025)
    if lod<2:
        for i in range(5):
            block(steel,14.634+i*.374,.966,20.79,.041,.465,1.353)
            block(zinc,15.704,1.489,20.499+i*.085,.479,.016,.039)
        for i in range(2):
            block(glass,14.531,.311,20.299+i*.261,.047,.268,.203)
        for i in range(3):
            block(glass,15.054+i*.406,.324,21.52,.257,.281,.059)
        for z in (19.909,27.895):
            for i in range(9):
                stripe(chalk,9.982+.539*i,-.093,z,.315,.04)
        if not lod:
            for i in range(13):
                stripe(steel,8.08+.664*i,-.098,24,.008,8.784)
            for i in range(10):
                stripe(steel,12.15,-.098,19.809+i*.877,8.886,.009)
            for i in range(15):
                block(ochre,7.748,-.075,19.891+i*.584,.101,.052,.269)
            for x in (9.393,10.101,13.385,14.013):
                stripe(zinc,x,-.097,23.52,.144,6.463)
    for x,z in [(7.95,28.05),(16.3,28.05),(16.3,22.45),(7.95,20.25)]:
        toward = Vector((12.15-x,24-z)).normalized()
        u,v = x+toward.x*.22,z+toward.y*.22
        block(zinc,x,-.019,z,.273,.167,.273)
        line(steel,(x,.034,z),(x,3.226,z),.045)
        line(steel,(x,3.214,z),(u,3.214,v),.045)
        block(dark,u,3.214,v,.46,.086,.17)
        block(bulb,u,3.158,v,.363,.052,.134)
        if not lod:
            for i in range(3):
                block(yellow,x,.154+i*.129,z,.092,.061,.098)


if name=="container":
    container(0,0,0,paint)
else:
    {"quay":quay, "gantry":gantry, "feeder":feeder}[name]()

# Batch fixed finishes into a single colour attribute per moving part at lower detail.
for parent, (points, faces, finishes) in parts.items():
    data = bpy.data.meshes.new(parent.name)
    data.from_pydata(points, [], faces)
    if name == "quay":
        uv = data.uv_layers.new(name="Concrete")
        for idx, loop in enumerate(data.loops):
            x,y,_ = data.vertices[loop.vertex_index].co
            uv.data[idx].uv = ((x-7.7)/8.9,(y+28.4)/8.8)
    if lod:
        colors = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for f, mat in zip(data.polygons, finishes):
        target = mat
        if lod:
            rgb = (1, 1, 1, 1)
            if mat not in (paint, glass, deck, bulb, starboard, beacon):
                target = packed
                rgb = mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value
            for idx in f.loop_indices:
                colors.data[idx].color = rgb
        if target.name not in data.materials:
            data.materials.append(target)
        f.material_index = data.materials.find(target.name)
    obj = bpy.data.objects.new(parent.name+"Skin", data)
    scene.collection.objects.link(obj)
    obj.parent = parent
    if not lod and name != "quay":
        mod = obj.modifiers.new("Panel radii","BEVEL")
        mod.width, mod.segments, mod.harden_normals = .0025, 1, True
        obj.modifiers.new("Broad faces","WEIGHTED_NORMAL")
opts.out.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()),export_apply=True,export_yup=True,export_format="GLB")
