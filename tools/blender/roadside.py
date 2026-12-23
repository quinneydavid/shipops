"""Road luminaire and river swift for Blender 4.5. Metres, Z up.
The streetlight arm extends along +X. The bird's bill points along -Y.
"""
import argparse
from math import cos, pi, sin
from pathlib import Path
import sys

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
kind, lod = args.out.stem.split("-")[0], args.lod
if kind not in ("streetlight", "swift"):
    parser.error("Use streetlight or swift as the output basename")
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"

# Each rigid part is a single primitive. Wing matrices stay independent of the body.
class Part:
    def __init__(self, name, at=(0,0,0)):
        self.name, self.at = name, Vector(at)
        self.points, self.faces, self.colours = [], [], []

    def face(self, tint, points, shade=1):
        start = len(self.points)
        self.points.extend(Vector(p)-self.at for p in points)
        self.faces.append(tuple(range(start, len(self.points))))
        self.colours.extend([(*(v*shade for v in tint),1)]*len(points))

    def link(self, tint, bottom, top, caps=True):
        if caps:
            self.face(tint,bottom[::-1],.52)
            self.face(tint,top)
        for i in range(len(bottom)):
            self.face(tint,[bottom[i-1],bottom[i],top[i],top[i-1]],.85)

    def box(self,tint,x,y,z,w,d,h,pitch=0):
        self.link(tint,*[[(x+i*w/2,y+j*d/2,z+k*h/2+pitch*i*w/2)
                          for i,j in ((-1,-1),(1,-1),(1,1),(-1,1))] for k in (-1,1)])

    def column(self,tint,low,high,base,tip,x=0,y=0,n=8):
        self.link(tint,*[[(x+r*cos(2*pi*i/n),y+r*sin(2*pi*i/n),z) for i in range(n)]
                         for z,r in [(low,base),(high,tip)]])

    def finish(self, mat):
        mesh = bpy.data.meshes.new(self.name)
        mesh.from_pydata(self.points,[],self.faces)
        attr = mesh.color_attributes.new(name="Color",type="FLOAT_COLOR",domain="CORNER")
        for field, color in zip(attr.data,self.colours):
            field.color = color
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(self.name,mesh)
        scene.collection.objects.link(obj)
        obj.location = self.at


def finish(name, metal=.23, rough=.52):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = kind == "streetlight"
    tree = mat.node_tree
    bs = tree.nodes["Principled BSDF"]
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
    attr = tree.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "Color"
    tree.links.new(attr.outputs["Color"],bs.inputs["Base Color"])
    return mat


def streetlight():
    iron = (.063,.074,.078)
    steel = (.138,.157,.162)
    zinc = (.372,.402,.415)
    concrete = (.216,.227,.219)
    black = (.012,.016,.02)
    amber = (.982,.427,.047)
    mast = Part("Mast")
    # Keep the foot inside a .16 square, clear of both asphalt and bridge shoulders.
    mast.box(concrete,0,0,.09,.16,.16,.18)
    mast.column(iron,.177,2.396,.063,.038,n=(12,8,5)[lod])
    mast.box(steel,.225,0,2.42,.46,.045,.049,.28)
    mast.box(iron,.56,0,2.5,.34,.16,.06)
    if lod < 2:
        mast.box(steel,0,0,.187,.146,.146,.022)
        mast.column(steel,.197,.561,.069,.066)
        mast.column(amber,.463,.513,.071,.071)
        mast.column(black,.521,.58,.07,.07)
        mast.column(steel,2.294,2.407,.048,.048)
        mast.box(steel,.544,0,2.544,.259,.127,.029)
        mast.box(black,.563,0,2.469,.315,.141,.009)
    if not lod:
        for x in (-.059,.059):
            for y in (-.059,.059):
                mast.column(zinc,.19,.214,.012,.009,x=x,y=y,n=6)
        mast.box(iron,.061,0,.327,.019,.076,.187)
        mast.box(zinc,.071,0,.322,.009,.061,.161)
        mast.box(black,.077,0,.378,.006,.029,.01)
        mast.box(steel,.137,0,2.338,.274,.028,.022,.697)
        mast.box(iron,.402,0,2.499,.114,.078,.058)
        for i in range(7):
            mast.box(iron,.463+.027*i,0,2.568,.012,.114,.028)
        mast.column(black,2.554,2.599,.026,.023,x=.65)
    mast.finish(finish("Road hardware",.47))
    # The local optical centre must match the mist halo and ground pool in world.js.
    lens = Part("Lens",(.56,0,2.46))
    lens.box((1,1,1),.56,0,2.46,.26,.11,.03)
    lens.finish(finish("Street lens",.06,.17))


def swift():
    back = (.049,.057,.072)
    throat = (.412,.366,.272)
    wings = (.033,.039,.054)
    tail = (.023,.027,.034)
    feathers = finish("Flight feathers",.03,.81)
    torso = Part("Swift")
    # Cross-sections of head, breast and rump, from beak to tail.
    rings = [(-.108,.002,.002,.012),(-.082,.021,.019,.011),(-.039,.034,.033,.004),
             (.025,.032,.033,-.002),(.084,.013,.012,.001)]
    n = (12,8,5)[lod]
    strips = [[(rx*cos(2*pi*i/n),y,base-rz*sin(2*pi*i/n)) for i in range(n)]
              for y,rx,rz,base in rings]
    for j in range(len(strips)-1):
        for i in range(n):
            plumage = tail if j == 0 else throat if j == 1 and 0<i<=n//2 else back
            torso.face(plumage,[strips[j][i-1],strips[j][i],strips[j+1][i],strips[j+1][i-1]])
    torso.face(tail,strips[-1])
    for s in (-1,1):
        torso.face(tail,[(0,.069,.005),(s*.017,.064,.005),(s*.048,.14,.006),(0,.108,.006)])
        if lod < 2:
            torso.box(tail,s*.022,-.077,.017,.004,.008,.007)
        # Broad leading edge and overlapping swept primaries on a cambered wing.
        wing = Part("WingL" if s==1 else "WingR",(s*.019,0,.007))
        stations = [(.016,-.049,.042,.006),(.107,-.077,.039,.028),
                    (.196,-.042,.054,.021),(.262,.014,.066,.017),(.3,.064,.07,.025)]
        for j,(a,b) in enumerate(zip(stations,stations[1:])):
            def strip(p, t):
                x,front,rear,h = p
                return (s*x, front+t*(rear-front), h+.008*sin(pi*t))
            wing.face(back,[strip(a,0),strip(b,0),strip(b,.36),strip(a,.36)])
            count = (5,3,1)[lod]
            for i in range(count):
                lo,hi = i/count,(i+1)/count
                def tip(t):
                    p = Vector(strip(a,1)).lerp(Vector(strip(b,1)),t)
                    if j<3:
                        p.y += .009
                        p.x += s*.011
                    return p
                lead = Vector(strip(a,.36))
                end = Vector(strip(b,.36))
                wing.face(wings if i%2==0 else tail,
                          [lead.lerp(end,lo),lead.lerp(end,hi),tip(hi),tip(lo+.016)])
        wing.finish(feathers)
    torso.finish(feathers)


(streetlight if kind == "streetlight" else swift)()
args.out.parent.mkdir(exist_ok=True,parents=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()),export_format="GLB",export_yup=True)
