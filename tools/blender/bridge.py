"""Field bridge, Blender 4.5. Six replaceable steel bays. X along road, Z up, in metres."""
import argparse
from math import atan2, cos, hypot, pi, sin
from pathlib import Path
import sys

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
olive = (.147, .17, .101)
sage = (.267, .29, .195)
steel = (.075, .09, .093)
edge = (.395, .426, .38)
rubber = (.022, .03, .028)
concrete = (.28, .278, .239)
ochre = (.97, .414, .036)
stripe = (.55, .49, .314)
points, faces, colors, slots = [], [], [], []


def tint(rgb, amount):
    return tuple(c * amount for c in rgb)


def mesh(vertices, polygons, color, material=0):
    offset = len(points)
    points.extend(vertices)
    for poly in polygons:
        faces.append(tuple(offset + p for p in poly))
        colors.append(color)
        slots.append(0 if lod else material)


def box(color, center, size, angle=0, material=0):
    x, y, z = center
    w, d, h = (n / 2 for n in size)
    c, s = cos(angle), sin(angle)
    vs = [(x + i*c - k*s, y + j, z + i*s + k*c)
          for k in (-h, h) for i, j in ((-w, -d), (w, -d), (w, d), (-w, d))]
    mesh(vs, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
              (2, 3, 7, 6), (3, 0, 4, 7)], color, material)


def bolt(at, normal, radius):
    # Open-backed hex head anchored to a mounting plate.
    n = Vector(normal)
    u = Vector((1, 0, 0))
    v = n.cross(u)
    vs = [Vector(at) + n * h + radius * (u * cos(i*pi/3) + v * sin(i*pi/3))
          for h in (-.002, radius * .58) for i in range(6)]
    mesh(vs, [(i, (i+1) % 6, (i+1) % 6 + 6, i+6) for i in range(6)] + [tuple(range(6, 12))], edge, 1)


def deck_strip(x0, x1, y0, y1, rgb):
    mesh([(x0, y0, .15), (x1, y0, .15), (x1, y1, .15), (x0, y1, .15)], [(0, 1, 2, 3)], rgb, 2)


# Stringers land on neoprene pads over two river piers and the banks.
for end in (-1, 1):
    box(concrete, (end*4.33, 0, -.46), (.74, 3.2, .82), material=2)
    box(concrete, (end*1.55, 0, -.575), (.64, 2.84, .95), material=2)
    box(tint(concrete, .71), (end*1.55, 0, -.102), (.88, 3.1, .104), material=2)
    if lod < 2:
        for x in (1.55, 4.33):
            for y in (-1.27, -.69, 0, .69, 1.27):
                box(rubber, (end*x, y, -.032), (.37, .235, .036))
        for y in (-1.5, 1.5):
            box(tint(concrete, .76), (end*4.34, y, .012), (.69, .18, .124), material=2)
for y in (-1.27, -.69, 0, .69, 1.27):
    box(steel, (0, y, .022), (9.4, .115, .076))
    if lod < 2:
        box(olive, (0, y, -.012), (9.4, .166, .025))
        box(olive, (0, y, .054), (9.4, .166, .023))
if lod < 2:
    for i in range(-3, 4):
        box(steel, (i*1.55, 0, .022), (.088, 2.75, .084))

# Integrate the scuffed tyre paths and edge paint into each panel so markings
# stay flush with the road even when seen from the far side of the map.
box(rubber, (0, 0, .096), (9.4, 2.5, .082))
panels = (24, 12, 6)[lod]
for i in range(panels):
    start = -4.7 + i * 9.4 / panels
    end = -4.7 + (i+1) * 9.4 / panels
    shade = (.95, 1, .89, 1.05, .99)[i % 5]
    plate = tint((.137, .141, .121), shade)
    wear = tint((.065, .068, .061), shade)
    bands = [(.078, plate), (.265, wear), (.645, plate), (.855, wear),
             (1.026, plate), (1.075, tint(stripe, shade)), (1.25, tint(plate, .68))]
    if lod < 2:
        bands = [(.062, plate), (.088, tint(wear, 1.4)), (.234, wear), (.274, tint(wear, 1.36)),
                 (.63, plate), (.663, tint(wear, 1.5)), (.815, wear), (.868, tint(wear, 1.34)), *bands[4:]]
    deck_strip(start, start+.014, -1.25, 1.25, steel)
    for sign in (-1, 1):
        last = 0
        for y, surface in bands:
            deck_strip(start+.014, end, *sorted((last*sign, y*sign)), surface)
            last = y
        if lod == 0:
            for x in (start+.045, end-.045):
                bolt((x, sign*1.164, .15), (0, 0, 1), .017)
            for j in range(6):
                x = start+.034+.059*j
                y = sign*.45
                mesh([(x, y-.088, .151), (x+.019, y-.088, .151),
                      (x+.043, y+.088, .151), (x+.024, y+.088, .151)], [(0, 1, 2, 3)], tint(plate, 1.24))

for sign in (-1, 1):
    y = sign*1.316
    for z in (.15, .991):
        box(olive, (0, y, z), (9.4, .131, .118))
        if lod < 2:
            for dz in (-.05, .05):
                box(sage, (0, y, z+dz), (9.398, .16, .024))
    for i in range(-3, 4):
        x = i*1.55
        box(olive, (x, y, .571), (.099, .128, .819))
        if i < 3:
            # Opposing flat bars cross on separate planes.
            for direction in (-1, 1):
                angle = direction * atan2(.814, 1.55)
                at = (x+.775, y+.029*direction, .57)
                box(sage if direction == sign else olive, at, (hypot(1.55, .814), .052, .083), angle)
                if lod == 0:
                    box(olive, (at[0], at[1]+direction*.024, at[2]), (1.54, .013, .044), angle)
            if lod < 2:
                box(olive, (x+.775, sign*1.379, .57), (.152, .032, .137))
                if lod == 0:
                    bolt((x+.775, sign*1.395, .57), (0, sign, 0), .033)
        if lod < 2:
            # Splice plates and fishplates at both ends of each vertical post.
            x0 = min(max(x, -4.54), 4.54)
            for z in (.184, .951):
                box(olive, (x0, sign*1.411, z), (.301, .035, .194))
                if lod == 0:
                    for dx in (-.102, .102):
                        for dz in (-.057, .057):
                            bolt((x0+dx, sign*1.4285, z+dz), (0, sign, 0), .023)
            box(steel, (x0, y, 1.057), (.302, .165, .016))
            box(sage, (x0, y, 1.066), (.267, .153, .016))
            if lod == 0:
                for dx in (-.096, .096):
                    bolt((x0+dx, y, 1.074), (0, 0, 1), .022)
            box(ochre, (x, sign*1.384, .564), (.098, .014, .126))
    for end in (-1, 1):
        # Reflective yellow and black end panels point traffic toward the opening.
        box(rubber, (end*4.624, y, .571), (.144, .161, .735))
        for i in range(4):
            z = .24 + .17*i
            vs = [(end*4.698, y + sign*v, z + h + v*.49)
                  for v, h in ((-.079, 0), (.079, 0), (.079, .088), (-.079, .088))]
            mesh(vs, [(0, 1, 2, 3) if sign == end else (3, 2, 1, 0)], ochre)
        for i in range(3):
            x = (4.25-.236*i)*end
            if lod == 2:
                mesh([(x+u, y+v, 1.053) for u, v in ((-.07, -.062), (.07, -.062), (.07, .062), (-.07, .062))],
                     [(0, 1, 2, 3)], ochre)
            else:
                box(ochre, (x, y, 1.053), (.135, .124, .01))
        if lod == 0:
            # Clamp-on rope guides and utility conduit on the outer face.
            box(steel, (end*2.32, sign*1.456, .159), (4.605, .042, .043))
            for i in range(6):
                box(sage, (end*(.3875 + i*.775), sign*1.428, .159), (.036, .112, .069))

# Keep a single vertex-coloured batch on TV and use separate material responses up close.
data = bpy.data.meshes.new("Field bridge")
data.from_pydata(points, [], faces)
for name, metal, rough in [("Painted truss", .35, .54), ("Zinc fasteners", .79, .31), ("Aggregate", .09, .81)]:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Roughness"].default_value = rough
    vertex = nodes.new("ShaderNodeVertexColor")
    vertex.layer_name = "Color"
    mat.node_tree.links.new(vertex.outputs["Color"], bsdf.inputs["Base Color"])
    data.materials.append(mat)
    if lod:
        break
paint = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
for face, color, slot in zip(data.polygons, colors, slots):
    face.material_index = slot
    for k in face.loop_indices:
        paint.data[k].color = (*color, 1)
obj = bpy.data.objects.new("Field bridge", data)
scene.collection.objects.link(obj)
data.calc_loop_triangles()
print("Bridge LOD", lod, len(data.loop_triangles), "triangles")
assert len(data.loop_triangles) < (15000, 4000, 1000)[lod]
assert all(abs(x) <= 4.70001 and abs(y) <= 1.60001 for x, y, z in points)
# Wheel tracks stop at +/- .87. Shoulder bolts stand <10 mm proud of the deck.
assert all(abs(y) > 1.23 or z <= .16 for x, y, z in points)
assert all(abs(y) > 1.1 or z <= .15101 for x, y, z in points)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()), export_format="GLB", export_apply=True, export_yup=True)
