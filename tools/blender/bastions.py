"""Four Coalition project buildings. Blender 4.5, metres, front -Y.

The catalogue keeps the four roots 16 m apart for inspection in Blender.
The game places only the chosen root on a 14 x 10 m foundation.
"""
import argparse
from collections import defaultdict
from math import atan2, cos, pi, sin, sqrt
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = "work"
scene.unit_settings.system = "METRIC"
scene.render.fps = 24
scene.frame_end = 193
olive = (.155, .175, .087)
sage = (.258, .275, .154)
iron = (.067, .082, .092)
steel = (.39, .43, .44)
slate = (.021, .031, .042)
gold = (.91, .39, .025)
cyan = (.013, .64, .76)
glass = (.008, .069, .108)
white = (.64, .65, .57)
cement = (.227, .237, .219)
lamp = (1., .42, .076)
parts = defaultdict(lambda: ([], [], []))


def pivot(name, pos, parent=None):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent, obj.location = parent, pos
    return obj


def motor(parent, pos, turns):
    obj = pivot(parent.name + "Rotor", pos, parent)
    obj.rotation_mode = "QUATERNION"
    for frame in range(1, 194, 3):
        a = pi * (frame-1) / 192 * turns
        obj.rotation_quaternion = (cos(a), 0, 0, sin(a))
        obj.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    obj.animation_data.action.name = parent.name + " work"
    for curve in obj.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
    return obj


def mesh(parent, tint, points, faces):
    verts, polys, colors = parts[parent]
    start = len(verts)
    verts.extend(map(Vector, points))
    for face in faces:
        polys.append(tuple(start+i for i in face))
        colors.append(tint)


def box(p, color, pos, dims, angle=0, axis="Z"):
    r = Matrix.Rotation(angle, 3, axis)
    points = [Vector(pos) + r @ Vector((x*dims[0]/2, y*dims[1]/2, z*dims[2]/2))
              for z in (-1, 1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mesh(p, color, points, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
                            (2, 3, 7, 6), (3, 0, 4, 7)])


def cylinder(p, color, a, b, radius, sides=None):
    n = sides or (24, 12, 8)[lod]
    rot = Vector((0, 0, 1)).rotation_difference((Vector(b)-Vector(a)).normalized())
    points = [Vector(v) + rot @ Vector((radius*cos(i*2*pi/n), radius*sin(i*2*pi/n), 0))
              for v in (a, b) for i in range(n)]
    mesh(p, color, points, [tuple(reversed(range(n))), tuple(range(n, 2*n))] +
         [(i, (i+1) % n, n+(i+1) % n, n+i) for i in range(n)])


def foundation(name, index):
    p = pivot(name, (index*16 - 24, 0, 0))
    box(p, cement, (0, 0, .12), (14, 10, .24))
    if lod < 2:
        for s in (-1, 1):
            box(p, iron, (s*6.81, 0, .26), (.22, 9.8, .04))
            for j in range(6):
                box(p, gold, (s*6.81, -4.33+j*1.72, .291), (.17, .69, .012))
    return p


def vent(p, x, y, z, r):
    cylinder(p, iron, (x, y, z), (x, y, z+.19), r)
    cylinder(p, slate, (x, y, z+.19), (x, y, z+.23), r*.89)
    rotor = motor(p, (x, y, z+.31), 6)
    for j in range((7, 5, 4)[lod]):
        a = j*2*pi/(7, 5, 4)[lod]
        box(rotor, sage, (.43*r*cos(a), .43*r*sin(a), 0), (.73*r, .18*r, .057), a+.24)
    if lod < 2:
        cylinder(rotor, steel, (0, 0, -.07), (0, 0, .09), r*.18)
        if not lod:
            for j in range(-4, 5):
                w = r*sqrt(1-(.195*j)**2)
                cylinder(p, iron, (x-w, y+.195*j*r, z+.48), (x+w, y+.195*j*r, z+.48), .024, 5)


def access(p, x, y, height=2.25):
    box(p, slate, (x, y, .24+height/2), (1.59, .15, height))
    box(p, sage, (x, y-.089, .22+height/2), (1.32, .073, height-.12))
    box(p, lamp, (x, y-.104, height+.41), (1.24, .09, .105))
    if lod < 2:
        box(p, iron, (x+.43, y-.16, 1.31), (.087, .12, .36))
        box(p, glass, (x, y-.14, 1.93), (.94, .04, .35))


def command():
    # Raised command bridge, wraparound ballistic glazing, rotating panel radar.
    p = foundation("Command", 0)
    box(p, olive, (0, .08, 1.62), (12.68, 8.92, 2.76))
    box(p, iron, (0, .08, 3.08), (13.09, 9.23, .16))
    box(p, sage, (0, .08, 3.24), (12.97, 9.11, .16))
    access(p, -1.3, -4.46)
    for s in (-1, 1):
        box(p, sage, (s*4.36, -4.48, 1.6), (3.78, .2, 2.58))
        box(p, glass, (s*4.36, -4.6, 1.97), (3.32, .06, 1.14))
        box(p, lamp, (s*4.36, -4.64, 2.39), (3.23, .04, .06))
        box(p, cyan, (s*4.36, -4.61, .87), (3.23, .04, .21))
        if lod < 2:
            for j in range(-2, 3):
                box(p, iron, (s*4.36+j*.605, -4.67, 1.97), (.083, .085, 1.14))
            for j in range(9):
                box(p, iron, (s*6.39, j*.94-3.68, 1.64), (.11, .26, 2.66))
    # Blast shutters and a recessed communications cabinet beside the door.
    box(p, iron, (.85, -4.49, 1.51), (1.72, .26, 2.51))
    if lod < 2:
        box(p, sage, (-1.3, -4.67, 2.85), (2.17, .53, .18))
        for j in range(2):
            x = .45+j*.8
            box(p, sage, (x, -4.655, 1.49), (.74, .08, 2.31))
            box(p, slate, (x, -4.706, 1.98), (.56, .04, .62))
            box(p, cyan, (x, -4.735, 2.16), (.32, .024, .065))
            if not lod:
                for k in range(8):
                    box(p, iron, (x, -4.73, .59+.089*k), (.54, .09, .035))
                for side in (-1, 1):
                    box(p, steel, (-1.3+.92*side, -4.49, .66), (.14, .18, .84))
    box(p, iron, (-1.41, .21, 3.55), (7.29, 6, .46))
    box(p, glass, (-1.41, .21, 4.36), (7.62, 6.21, 1.16))
    box(p, sage, (-1.41, .21, 5.077), (8.05, 6.61, .274))
    for s in (-1, 1):
        box(p, lamp, (-1.41, .21+s*3.116, 4.79), (7.57, .044, .065))
        for x in (-4.99, -1.41, 2.17):
            box(p, olive, (x, .21+s*3.15, 4.36), (.24, .23, 1.16))
        if lod < 2:
            for y in (-2.75, -1.19, .33, 1.86, 3.18):
                box(p, olive, (-1.41+s*3.82, y, 4.36), (.16, .2, 1.16))
            for i in range(3):
                box(p, iron, (4.42, s*1.58, 3.49+i*.182), (2.43, 2.68, .145))
        if not lod:
            for i in range(12):
                box(p, steel, (4.42, s*1.58-1.28+i*.23, 3.974), (2.23, .073, .092))
    for x, h in ((5.35, 6.25), (4.56, 5.28)):
        cylinder(p, iron, (x, 3.45, 3.32), (x, 3.45, h), .082, 6)
        cylinder(p, lamp, (x, 3.45, h), (x, 3.45, h+.17), .109, 6)
    if lod < 2:
        # Reinforce the corners and split the long observation windows.
        for s in (-1, 1):
            for j in range(-3, 4):
                box(p, iron, (-1.41+j*.897, .21+s*3.122, 4.36), (.056, .075, 1.13))
            box(p, olive, (-1.41, .21+s*3.21, 3.855), (7.96, .29, .18))
        for x in (4.56, 5.35):
            cylinder(p, steel, (x, 3.45, 3.32), (x, 3.45, 4.29), .167)
        for j in range(4):
            box(p, white, (-4.66+j*.31, -2.25, 5.236), (.15, .71, .04), -.28)
    cylinder(p, iron, (-1.41, .21, 5.214), (-1.41, .21, 5.8), .68)
    r = motor(p, (-1.41, .21, 5.8), 1)
    box(r, olive, (0, 0, .81), (5.52, .53, 1.62))
    box(r, slate, (0, -.292, .81), (5.28, .055, 1.39))
    box(r, cyan, (0, .271, .92), (5.19, .049, .22))
    if lod < 2:
        for j in range(-6, 7):
            box(r, iron, (j*.396, -.344, .81), (.056, .06, 1.38))
            box(r, sage, (j*.396, .327, .81), (.072, .15, 1.52))
        for j in range(3):
            box(r, steel, (0, -.385, .32+.46*j), (5.28, .04, .035))


def archive():
    # Low concrete blockhouse with a three-ring blast door and a recessed extractor.
    p = foundation("Archive", 1)
    box(p, cement, (0, .43, 2.37), (12.86, 7.9, 4.26))
    box(p, iron, (0, .43, 4.64), (13.31, 8.18, .28))
    box(p, olive, (0, .43, 5.02), (13.04, 8.03, .48))
    for s in (-1, 1):
        for x in (2.91, 5.83):
            box(p, sage, (s*x, -4, 2.46), (1.17, 1.61, 4.44))
            box(p, iron, (s*x, -4.813, 1.5), (1.19, .05, .31))
            box(p, gold, (s*x, -4.845, 1.5), (.79, .03, .15))
        box(p, slate, (s*4.37, -3.59, 2.19), (1.73, .14, 3.89))
        box(p, lamp, (s*4.37, -3.69, 3.94), (1.46, .064, .11))
        box(p, sage, (s*4.85, .43, 5.52), (2.42, 7.72, .52))
        if lod < 2:
            for j in range(6):
                box(p, iron, (s*4.85, -2.76+j*1.25, 5.85), (2.24, .96, .14))
                box(p, olive, (s*4.85, -2.76+j*1.25, 5.96), (2.09, .81, .08))
                if not lod:
                    for x in (4.05, 5.65):
                        box(p, steel, (s*x, -2.76+j*1.25, 6.026), (.14, .61, .052))
                box(p, iron, (s*4.37, -3.72, .67+.514*j), (1.64, .114, .23))
                box(p, sage, (s*6.52, -2.67+j*1.31, 2.32), (.36, .71, 4.16))
    for color, y, r in ((iron, -3.77, 2.17), (steel, -4.01, 1.91), (olive, -4.24, 1.54),
                        (slate, -4.43, .77), (gold, -4.60, .49)):
        cylinder(p, color, (0, y+.25, 2.43), (0, y, 2.43), r, (48, 24, 12)[lod])
    for i in range(8):
        a = i*pi/4
        box(p, iron, (1.41*cos(a), -4.29, 2.43+1.41*sin(a)), (1.14, .17, .24), -a, "Y")
        if lod < 2:
            box(p, steel, (1.38*cos(a), -4.393, 2.43+1.38*sin(a)), (.77, .076, .093), -a, "Y")
    if lod < 2:
        for side in (-1, 1):
            for z in (1.47, 3.39):
                box(p, iron, (side*2.36, -4.43, z), (1.16, .44, .46))
                cylinder(p, steel, (side*2.05, -4.57, z-.37), (side*2.05, -4.57, z+.37), .16)
                box(p, gold, (side*2.67, -4.664, z), (.31, .039, .23))
            for j in range(3):
                box(p, iron, (side*2.91, -4.816, 3.61+j*.19), (.84, .044, .094))
                box(p, sage, (side*5.82, -4.843, 3.51+j*.21), (.94, .12, .11))
        cylinder(p, iron, (0, -4.6, 2.43), (0, -4.68, 2.43), .31)
        cylinder(p, steel, (0, -4.68, 2.43), (0, -4.78, 2.43), .19, 6)
    cylinder(p, iron, (0, .43, 5.26), (0, .43, 5.46), 3.19)
    cylinder(p, gold, (0, .43, 5.46), (0, .43, 5.54), 2.92)
    vent(p, 0, .43, 5.54, 2.78)
    if not lod:
        for i in range(24):
            a = pi*i/12
            x, y = 3.065*cos(a), .43+3.065*sin(a)
            cylinder(p, steel, (x, y, 5.46), (x, y, 5.54), .062, 6)


def hangar():
    p = foundation("Hangar", 2)
    # A clear-span roof with separate inside faces. The centre bay remains open.
    n = (24, 14, 8)[lod]
    for s in (-1, 1):
        box(p, cement, (s*5.47, 0, 1.54), (2.12, 9.26, 2.60))
        box(p, sage, (s*5.47, 0, 2.98), (2.28, 9.37, .28))
        box(p, cyan, (s*5.47, -4.65, 2.42), (2.02, .066, .28))
        for j in range(4):
            box(p, iron, (s*6.55, -4+j*2.62, 1.47), (.31, .44, 2.46))
    box(p, iron, (0, 4.44, 1.68), (8.82, .35, 2.88))
    for i in range(n):
        a, b = pi*i/n, pi*(i+1)/n
        def point(angle, y, inset=0):
            return ((5.04-inset)*cos(angle), y, 3.11+(3.67-inset)*sin(angle))
        verts = [point(angle, y, inset) for inset in (0, .31) for y in (-4.61, 4.61) for angle in (a, b)]
        mesh(p, olive if i % 3 else sage, verts, [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3)])
        mesh(p, iron, [point(a, 4.41, .29), point(b, 4.41, .29), (0, 4.41, 3.10)], [(0, 1, 2)])
        if lod < 2:
            for y in (-4.63, -1.54, 1.54, 4.63):
                cylinder(p, steel, point(a, y), point(b, y), .084, 6)
        # Bolt the side vents to the actual chord of this roof panel.
        if lod < 2 and .5 < abs((a+b)*.5-pi/2) < 1.0:
            u, v = Vector(point(a, 0)), Vector(point(b, 0))
            mid, chord = (u+v)*.5, v-u
            angle = atan2(chord.z, -chord.x)
            normal = Vector((sin(angle), 0, cos(angle)))
            for y in (-3.14, -.07, 3.08):
                bed = mid+Vector((0, y, 0))
                box(p, iron, bed+normal*.035, (.92*chord.length, 1.82, .07), angle, "Y")
                if not lod:
                    for k in range(4):
                        box(p, steel, bed+normal*.092+Vector((0, -.66+.44*k, 0)),
                            (.81*chord.length, .087, .044), angle, "Y")
    box(p, iron, (0, -4.48, 3.03), (9.88, .51, .29))
    for x in (-3.14, 0, 3.14):
        box(p, lamp, (x, -4.756, 3.05), (2.02, .056, .13))
    for x in (-4.22, -1.23, 1.23, 4.22):
        box(p, gold, (x, 0, .251), (.119, 8.88, .022))
    if lod < 2:
        for x in (-5.46, 5.46):
            for j in range(6):
                box(p, iron, (x, -4.677, .57+j*.286), (1.46, .13, .162))
        for s in (-1, 1):
            for y in (-3, 0, 3):
                box(p, lamp, (s*4.32, y, 2.45), (.12, 1.73, .15))
    # Compact maintenance tractor in the service bay. No deployment implied.
    box(p, olive, (-2.71, -1.71, .97), (2.02, 3.73, .92))
    box(p, glass, (-2.71, -1.74, 1.88), (1.91, 1.83, .9))
    box(p, sage, (-2.71, -1.74, 2.39), (2.06, 2.02, .12))
    box(p, iron, (-2.71, -3.61, .83), (2.18, .19, .33))
    for s in (-1, 1):
        x = -2.71+s*1.03
        box(p, steel, (-2.71+s*.72, -3.603, 1.21), (.39, .08, .17))
        for y in (-2.95, -.52):
            cylinder(p, slate, (x-s*.06, y, .71), (x+s*.33, y, .71), .47)
            if lod < 2:
                cylinder(p, steel, (x+s*.33, y, .71), (x+s*.36, y, .71), .23)
    if lod < 2:
        for side in (-1, 1):
            box(p, gold, (-2.71+side*.91, -2.64, 1.89), (.12, .12, .92))
            box(p, steel, (-2.71+side*.91, -.85, 1.89), (.12, .12, .92))
            box(p, sage, (side*4.68, -4.73, 1.58), (.25, .3, 2.62))
            for j in range(4):
                box(p, gold, (side*4.68, -4.896, .62+j*.57), (.24, .038, .21))
        for j in range(7):
            box(p, slate, (-3.19+j*.16, -3.595, 1.21), (.089, .049, .32))
    # Ridge exhaust.
    box(p, iron, (0, 1.37, 6.74), (2.55, 2.86, .31))
    vent(p, 0, 1.37, 6.895, 1.19)


def observatory():
    p = foundation("Observatory", 3)
    box(p, sage, (-1.74, .21, 1.44), (9.39, 8.41, 2.4))
    box(p, iron, (-1.74, .21, 2.77), (9.61, 8.72, .26))
    access(p, -1.74, -4.08, 1.98)
    for x in (-4.65, 1.18):
        box(p, glass, (x, -4.014, 1.71), (3.02, .07, .92))
        box(p, cyan, (x, -4.039, .93), (3.02, .07, .18))
        if lod < 2:
            for i in range(-2, 3):
                box(p, iron, (x+i*.583, -4.083, 1.71), (.092, .11, 1.06))
    cylinder(p, olive, (-1.74, .21, 2.9), (-1.74, .21, 3.29), 4.08, (48, 24, 12)[lod])
    cylinder(p, iron, (-1.74, .21, 3.29), (-1.74, .21, 3.45), 3.97, (48, 24, 12)[lod])
    # Offset successive latitude rings by half a facet. Recessed seals sit
    # behind the triangular radio-transparent panels.
    n, bands = ((24, 8), (16, 5), (10, 3))[lod]
    def point(j, i):
        theta, a = j*pi/(2*bands), (i+j*.5)*2*pi/n
        return Vector((-1.74+3.91*cos(a)*cos(theta), .21+3.91*sin(a)*cos(theta), 3.45+3.91*sin(theta)))
    for j in range(bands):
        for i in range(n):
            a, b, c, d = point(j, i), point(j, i+1), point(j+1, i), point(j+1, i+1)
            for face in ([(a, b, c)] if j == bands-1 else [(a, b, c), (c, b, d)]):
                tint = white if (i*7+j*3) % 11 else (.43, .46, .412)
                if not lod:
                    mesh(p, iron, face, [(0, 1, 2)])
                    mid = sum(face, Vector())/3
                    offset = (face[1]-face[0]).cross(face[2]-face[0]).normalized()*.011
                    face = [v.lerp(mid, .049)+offset for v in face]
                mesh(p, tint, face, [(0, 1, 2)])
    if lod < 2:
        for side in (-1, 1):
            x = -1.74+side*1.18
            cylinder(p, steel, (x, -4.09, .24), (x, -4.09, 2.5), .085)
            box(p, iron, (x, -4.121, .78), (.34, .32, 1.07))
        box(p, sage, (-1.74, -4.27, 2.6), (2.21, .78, .16))
        for i in range(20):
            a = pi*i/10
            box(p, sage, (-1.74+4.026*cos(a), .21+4.026*sin(a), 3.112), (.19, .21, .395), a)
    box(p, olive, (4.89, .12, 1.86), (3.49, 8.78, 3.24))
    box(p, iron, (4.89, .12, 3.62), (3.58, 8.88, .28))
    box(p, lamp, (4.89, -4.323, 3.14), (2.92, .109, .12))
    vent(p, 4.89, -2.38, 3.76, 1.32)
    for y in (.43, 2.97):
        cylinder(p, steel, (4.89, y, 3.76), (4.89, y, 5.38), 1.15)
        cylinder(p, cyan, (4.89, y, 5.38), (4.89, y, 5.71), 1.15)
        cylinder(p, iron, (4.89, y, 5.71), (4.89, y, 5.93), 1.04)
        if lod < 2:
            for z in (3.91, 5.16):
                cylinder(p, iron, (4.89, y, z), (4.89, y, z+.119), 1.184)
            cylinder(p, steel, (4.89, y, 5.93), (4.89, y, 6.11), .28)
            cylinder(p, gold, (6.067, y, 3.86), (6.067, y, 5.57), .081)
    if lod < 2:
        for j in range(6):
            box(p, iron, (4.89, -4.33, .62+j*.403), (2.86, .146, .26))
        for j in range(11):
            box(p, sage, (6.68, -3.91+j*.797, 1.86), (.16, .27, 3.24))


def surface(name, metal, roughness, glow=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    shader = nodes.get("Principled BSDF")
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = roughness
    if glow:
        shader.inputs["Emission Color"].default_value = (*lamp, 1)
        shader.inputs["Emission Strength"].default_value = 2
    else:
        channel = nodes.new("ShaderNodeVertexColor")
        channel.layer_name = "Color"
        mat.node_tree.links.new(channel.outputs["Color"], shader.inputs["Base Color"])
    return mat


def bake(parent, vertices, faces, colors):
    data = bpy.data.meshes.new(parent.name+" panels")
    data.from_pydata(vertices, [], faces)
    data.update()
    channel = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    # Short cosine-weighted rays in assembly space. Keep the animated
    # mechanism out of the shell bake to avoid a permanent moving shadow.
    tree = BVHTree.FromPolygons(vertices, faces)
    samples = (12, 7, 4)[lod]
    rays = []
    for j in range(samples):
        r = sqrt((j+.5)/samples)
        rays.append(Vector((r*cos(2.4*j), r*sin(2.4*j), sqrt(1-r*r))))
    for face, color in zip(data.polygons, colors):
        mat = lights if color == lamp else metal if not lod and color in (steel, iron) else paint
        if mat.name not in data.materials:
            data.materials.append(mat)
        face.material_index = data.materials.find(mat.name)
        spin = Vector((0, 0, 1)).rotation_difference(face.normal)
        directions = [spin @ ray for ray in rays]
        for i in face.loop_indices:
            v = vertices[data.loops[i].vertex_index].lerp(face.center, .036) + face.normal*.018
            cover = sum(tree.ray_cast(v, direction, 1.1)[0] is not None for direction in directions)
            ao = 1 - .57*cover/samples
            channel.data[i].color = tuple(c*ao for c in color)+(1,)
    obj = bpy.data.objects.new(data.name, data)
    scene.collection.objects.link(obj)
    obj.parent = parent


paint = surface("Baked field paint", .33, .48)
metal = surface("Machined steel", .74, .29)
lights = surface("Hall light", .05, .41, True)
command()
archive()
hangar()
observatory()
for parent, geometry in parts.items():
    bake(parent, *geometry)
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True,
                          export_yup=True, export_animation_mode="SCENE", export_anim_scene_split_object=False,
                          export_nla_strips_merged_animation_name="work", export_anim_slide_to_zero=True,
                          export_force_sampling=False)
