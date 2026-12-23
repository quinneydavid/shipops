"""Crossing waterline kit, Blender 4.5. One unit is one metre, Z up before export.

blender -b -P tools/blender/riprap.py -- --out shipops/web/static/models/riprap.glb
blender -b -P tools/blender/riprap.py -- --out shipops/web/static/models/riprap-low.glb --lod 2
"""
import argparse
from math import cos, pi, sin
from pathlib import Path
from random import Random
import sys

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
low = args.lod == 2
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
points, faces, colors = [], [], []
tau = pi*2
counts = {}


def finish(name, roughness, metal=0):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    shader = nodes["Principled BSDF"]
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metal
    tint = nodes.new("ShaderNodeVertexColor")
    tint.layer_name = "Color"
    material.node_tree.links.new(tint.outputs["Color"], shader.inputs["Base Color"])
    return material


def save(name, material):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, [], faces)
    if data.validate(verbose=True):
        raise ValueError(name)
    data.materials.append(material)
    attr = data.color_attributes.new(name="Color", type="BYTE_COLOR", domain="POINT")
    for slot, color in zip(attr.data, colors):
        slot.color = (*color, 1)
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    data.calc_loop_triangles()
    counts[name] = len(data.loop_triangles)
    for seq in points, faces, colors:
        seq.clear()


def face(vertices, rgb, values=None):
    start = len(points)
    points.extend(vertices)
    faces.append(tuple(range(start, len(points))))
    for value in values or [1]*len(vertices):
        colors.append(tuple(k*value for k in rgb))


def grade(x):
    # Behind the stone the material slopes down into the stream. Datum 0 is
    # the water surface. Avoid horizontal polygons where water meets gravel.
    return .044-.29*x


def boulder(rng, x, y, width, length, height, stone, chip=False):
    """A tilted fracture plane over a buried toe, darkened below the splash line."""
    n = (4 if chip else 5) if low else (5 if chip else 7)
    phase = rng.uniform(.1, 1)
    rim = rng.uniform(.34, .84)
    shift = rng.uniform(-.24,.24)
    rise = rng.uniform(-.33,.33)
    bottom, top = [], []
    slope = rng.uniform(-.57,.21)
    for i in range(n):
        angle = phase+(i+rng.uniform(-.18,.18))*tau/n
        dx, dy = cos(angle)*width, sin(angle)*length
        pad = rng.uniform(.84, 1.06)
        u, v = x+dx*pad, y+dy*pad
        # Follow the buried margins of the bed. A chip near the border
        # needs a longer toe than a chip resting on the central fill.
        margin = min(1, max(0, (-u-.487)/.228, (abs(v)-.454)/.246))
        bottom.append((u, v, grade(u)-.069-margin*(grade(u)+.224)))
        top.append((x+dx*rim+width*shift, y+dy*rim, grade(x)+height+dx*slope+dy*rise))

    def wet(point):
        return max(.34, min(1, .45+point[2]*3.5))

    for i in range(n):
        j = (i+1)%n
        a, b, c, d = bottom[i], bottom[j], top[j], top[i]
        brightness = rng.uniform(.66, 1.03)
        if low or chip:
            face((a,b,c,d), stone, (.25,.25,brightness*wet(c),brightness*wet(d)))
        else:
            # Shared vertices at both ends keep the broken shoulder sealed.
            def split(p,q):
                return tuple(.34*u+.66*v+offset for u,v,offset in zip(p,q,(.012,.013,.037)))
            e, f = split(a,d), split(b,c)
            face((a,b,f), stone, (.26,.29,brightness*wet(f)))
            face((a,f,e), stone, (.31,.9*wet(f),.75*wet(e)))
            face((e,f,c,d), stone, (.83*wet(e),.87*wet(f),1.04*wet(c),wet(d)))
    face(top, stone, [1.18*wet(v) for v in top])


def bank(name, seed):
    rng = Random(seed)
    slate = [(.109,.135,.148), (.146,.175,.181), (.249,.223,.18),
             (.204,.209,.199), (.09,.093,.099), (.274,.286,.265)]
    # Each 1.40 m course abuts the next at its gravel apron. Individual
    # stones stay inside the bay ends so their crowns never overlap a join.
    soil = (.087,.074,.055)
    def ground(x,y):
        # Irregularly buried feathered margins avoid a visible tile edge.
        h = grade(x)-.017
        if x <= -.69 or abs(y) >= .69:
            h = -.224
        return x,y,h
    rows = [-.7,-.454,.15,.50,.7]
    columns = [-.715,-.487,-.146,.239,.58]
    for x,u in zip(columns,columns[1:]):
        for y,v in zip(rows,rows[1:]):
            face([ground(x,y),ground(u,y),ground(u,v),ground(x,v)],soil,
                 (.85,.64,.69,.83))
    for i in range(3):
        n = 3 + ((i+seed)%2)
        for j in range(n):
            x = -.363+.363*i+rng.uniform(-.037,.037)
            y = (j+.5)*1.4/n-.7
            boulder(rng, x, y, rng.uniform(.181,.252), .648/n,
                    rng.uniform(.111,.212), rng.choice(slate))
    for i in range(8 if low else 19):
        x = rng.choice((-.542,-.185,.164,.469))+rng.uniform(-.076,.083)
        y = rng.uniform(-.57,.57)
        boulder(rng, x, y, rng.uniform(.053,.107), rng.uniform(.042,.115),
                rng.uniform(.073,.149), rng.choice(slate), chip=True)
    if not low:
        # Slivers of fractured rock between the courses.
        for i in range(18):
            x = rng.choice((-.49,-.15,.181,.386))+rng.uniform(-.068,.051)
            y = rng.uniform(-.524,.476)
            z = grade(x)
            top = (x+.019,y,z+rng.uniform(.083,.192))
            size = rng.uniform(.026,.069)
            corners = [(x+size*dx,y+size*dy,z-.077) for dx,dy in [(-1,-1),(1,-1),(1,1),(-1,1)]]
            color = rng.choice(slate)
            for k in range(4):
                face([corners[k-1],corners[k],top],color,(.36,.42,1.32))
    save(name, mineral)


def rod(start, end, radius, color, n=6):
    a, b = Vector(start), Vector(end)
    q = Vector((0,0,1)).rotation_difference((b-a).normalized())
    loop = [q @ Vector((radius*cos(i*tau/n),radius*sin(i*tau/n),0)) for i in range(n)]
    for i in range(n):
        p, r = loop[i-1], loop[i]
        face([a+p,a+r,b+r,b+p], color)
    face([b+p for p in loop], color)


def sedge():
    rng = Random(612)
    for i in range(7 if low else 12):
        angle = i*2.4
        direction = Vector((cos(angle),sin(angle),0))
        normal = Vector((-sin(angle),cos(angle),0))
        height = rng.uniform(.283,.632)
        reach = rng.uniform(.115,.30)
        root = direction*rng.uniform(.008,.086)
        base = root+Vector((0,0,-.16))
        knee = root+direction*reach*.29+Vector((0,0,height*.62))
        tip = root+direction*reach+Vector((0,0,height))
        leaf = rng.choice([(.163,.231,.045),(.298,.322,.076),(.447,.37,.092)])
        width = rng.uniform(.014,.023)
        face([base-width*normal,base+width*normal,knee+width*normal,knee-width*normal],
             leaf, (.24,.29,1,.84))
        face([knee-width*normal,knee+width*normal,tip],leaf,(.84,1,1.24))
    for i in range(1 if low else 2):
        base = Vector((.045*i, .034*i, -.119))
        stem = Vector((.053-.169*i,.058,.575+i*.113))
        tip = stem+Vector((.012-.035*i,.011,.131))
        rod(base, stem, .007, (.282,.302,.081), 3)
        rod(stem, tip, .022, (.257,.106,.032), 4 if low else 6)
    save("Rush", finish("Sedge",.88))


def box(center, size, color):
    x, y, h = center
    a, b, c = [k/2 for k in size]
    corners = [(x+u,y+v,h+w) for w in (-c,c) for u,v in ((-a,-b),(a,-b),(a,b),(-a,b))]
    for order in [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]:
        face([corners[i] for i in order], color)


def staff():
    # Fixed, unnumbered depth staff and a ring buoy on two galvanized piles.
    # No readings, warning lights or moving indicators are implied.
    alloy, shadow = (.352,.383,.353), (.042,.058,.058)
    chalk, orange = (.883,.823,.648), (.982,.099,.009)
    box((-.206,0,.378),(.091,.12,1.41),shadow)
    box((.086,0,.337),(.09,.106,1.30),alloy)
    box((-.055,0,.754),(.46,.088,.068),shadow)
    for x,h in [(-.206,1.10),(.086,1.0)]:
        box((x,0,h),(.133,.141,.041),alloy)
        for z in (.238,.886):
            box((x,0,z),(.117,.13,.044),shadow)
    box((-.206,-.083,.53),(.147,.036,1.083),chalk)
    for i in range(12):
        h = .003+i*.089
        width = .139 if i%3==0 else .093
        box((-.276+width/2,-.105,h+.023),(width,.009,.044),orange if i>=8 else shadow)
    # The four high-visibility tapes are flush with the foam ring.
    n, m = (16,5) if low else (32,8)
    def point(i,j):
        a, b = tau*i/n, tau*j/m
        r = .187+.047*cos(b)
        return (.118+r*cos(a),-.137-.047*sin(b),.604+r*sin(a))
    for i in range(n):
        color = chalk if i%(n//4)<n//16 else orange
        for j in range(m):
            face((point(i,j),point(i+1,j),point(i+1,j+1),point(i,j+1)),color)
    for x in (.003,.233):
        box((x,-.094,.767),(.027,.165,.037),alloy)
    if not low:
        for i in range(4):
            for j in range(5):
                def anchor(k):
                    a = (i+.125+.2*k)*pi/2
                    r = .21+.063*sin(pi*k/5)
                    return (.118+r*cos(a),-.136-.035*sin(pi*k/5),.604+r*sin(a))
                rod(anchor(j),anchor(j+1),.009, (.72,.499,.176),4)
    save("Rescue", finish("Station",.48,.22))


mineral = finish("Armour stone",.86)
for name, seed in [("Slate",79),("Gneiss",91),("Shale",68)]:
    bank(name, seed)
sedge()
staff()
print(counts)
args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()),export_format="GLB",export_yup=True)
