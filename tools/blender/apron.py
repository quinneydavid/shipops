"""Paved service apron, Blender 4.5. Metres, front -Y. Procedural, texture-free surfaces."""
import argparse
from math import exp, sin
from pathlib import Path
from random import Random
import sys

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
lod = args.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
rng = Random(2028)
pour = Random(2028)
vertices, faces, surfaces, colors = [], [], [], []
cement = (.224, .231, .224)
joint = (.042, .047, .053)
steel = (.168, .188, .191)
stripe = (.876, .454, .061)
white = (.711, .727, .673)


def quad(points, tint, surface=0, values=(1, 1, 1, 1)):
    start = len(vertices)
    vertices.extend(points)
    faces.append(tuple(range(start, start+4)))
    surfaces.append(surface if lod == 0 else 0)
    colors.extend(tuple(v*k for v in tint)+(1,) for k in values)


def patch(x, y, width, depth, z, tint, surface=0, skew=0):
    points = [(x, y, z), (x+width, y, z), (x+width+skew, y+depth, z), (x+skew, y+depth, z)]
    quad(points, tint, surface, [rng.uniform(.78, .98) for _ in points])


# The shared dark subgrade remains visible in expansion gaps and drainage trenches.
sx, sy = 3.8, 3.7
corners = [(-sx, -.8-sy), (sx, -.8-sy), (sx, -.8+sy), (-sx, -.8+sy)]
for i, (x, y) in enumerate(corners):
    u, v = corners[(i+1)%4]
    quad([(x, y, 0), (u, v, 0), (u, v, .042), (x, y, .042)], cement, 0, (.31, .31, .69, .69))
quad([(x, y, .031) for x, y in corners], joint)
quad([(x, y, 0) for x, y in reversed(corners)], joint)


def exposure(x, y):
    # Bake accumulated grime along drain edges, around the hall and under tyres.
    d = max(0, abs(x)-2.03, abs(y-.44)-1.45)
    apron = 1-.29*exp(-d*3)
    rut = exp(-((abs(y+2.25)-.355)/.127)**2)
    runoff = exp(-((abs(x)-2.48)/.21)**2)
    return apron*(1-.176*rut-.29*runoff+.09*sin(2.1*x+1.5*y))


# Individual concrete pours fit around two steel drainage channels.
x_ranges = [(-3.8, -2.56), (-2.4, -1.39), (-1.39, 0), (0, 1.39), (1.39, 2.4), (2.56, 3.8)]
y_edges = (-4.5, -3.012, -1.504, .008, 1.474, 2.9)
for left, right in x_ranges:
    for bottom, top in zip(y_edges, y_edges[1:]):
        age = pour.uniform(.817, .971)
        wet = pour.random() < .32
        steps = (4, 2, 1)[lod]
        dx = (right-left-.016)/steps
        dy = (top-bottom-.016)/steps
        for j in range(steps):
            for i in range(steps):
                x, y = left+.008+i*dx, bottom+.008+j*dy
                p = [(x, y, .045), (x+dx, y, .045), (x+dx, y+dy, .045), (x, y+dy, .045)]
                quad(p, cement, 1 if wet else 0, [age*exposure(a, b)*rng.uniform(.92, 1.06) for a, b, _ in p])
        if not lod:
            # Thin bright leading edges catch light on broken seams.
            patch(left+.008, bottom+.009, right-left-.016, .014, .047, (.351, .352, .332))
            patch(left+.009, bottom+.024, .014, top-bottom-.032, .047, (.149, .153, .158))
for side in (-1, 1):
    x = side*2.48
    for edge in (-1, 1):
        patch(x+.07*edge-.01, -4.5, .02, 7.4, .046, steel, 2)
    n = (126, 58, 0)[lod]
    for j in range(n):
        pitch = 7.4/n
        patch(x-.062, -4.5+(j+.22)*pitch, .124, pitch*.52, .044, steel, 2)
    if not lod:
        for j in range(7):
            patch(x-.074, -4.36+1.19*j, .148, .061, .049, steel, 2)

# Yellow perimeter brackets and stop bars around the hall threshold.
for x in (-3.619, 3.619):
    for y in (-4.353, 2.671):
        right, back = x > 0, y > 0
        patch(x-.032, y-(.619 if back else -.064), .064, .619, .052, stripe, 3)
        patch(x-(.68 if right else .032), y, .712, .064, .053, stripe, 3)
for x in (-2.231, 2.231):
    patch(x-.033, -1.378, .066, 3.555, .051, stripe, 3)
    if lod < 2:
        patch(x-.211, -1.393, .422, .068, .053, stripe, 3)
        patch(x-.211, 2.16, .422, .068, .053, stripe, 3)
for left, length in ((-2.17, 2.89), (1.846, .32)):
    patch(left, -1.195, length, .065, .052, stripe, 3)
patch(.754, -1.414, 1.035, .238, .05, joint)
for i in range(5):
    patch(.773+i*.186, -1.404, .095, .218, .054, stripe, 3, skew=.14)

# Traffic moves left to right across the loading strip. Keep the service lane
# uninterrupted under vehicle wheels and leave gaps for the two drains.
for x in (-3.568, -2.294, -1.462, -.63, .202, 1.034, 1.866, 3.135):
    patch(x, -2.286, .451, .072, .054, white, 3)

# Six equal-width rally spaces, each deep enough for two waiting units.
for i in range(7):
    x = -3.48+i*1.16
    patch(x-.022, -4.25, .044, 1.171, .052, white, 3)
    patch(x-.113, -3.081, .226, .048, .052, white, 3)
if lod < 2:
    for i in range(6):
        x = -2.9+i*1.16
        patch(x-.294, -4.234, .588, .061, .052, stripe, 3)
        if not lod:
            for side in (-1, 1):
                patch(x+side*.178-.015, -3.948, .03, .419, .049, (.119, .129, .128))
    # Utility access covers with recessed pull tabs.
    for x in (-1.428, 1.428):
        patch(x-.29, 2.18, .58, .46, .049, joint, 2)
        patch(x-.27, 2.2, .54, .42, .052, steel, 2)
        for a in (-.198, .198):
            patch(x+a-.014, 2.34, .028, .147, .055, joint, 2)
        if not lod:
            for k in range(11):
                patch(x-.128, 2.23+k*.032, .256, .013, .054, (.26, .27, .255), 2)
if not lod:
    # Flush inspection fasteners and chips along the painted loading edge.
    for i in range(43):
        patch(-2.126+i*.065, -1.194, rng.uniform(.009, .04), rng.uniform(.006, .023), .055, cement)
    for x in (-2.594, 2.594):
        for j in range(19):
            patch(x-.014, -4.435+j*.394, .028, .028, .05, steel, 2)

# Four recessed Courier pads. The paired contact strips sit 15 mm
# above the concrete, under the skids of a 0.55-scale courier.
for i in range(4):
    x, y = -1.83 + 1.22*i, -1.91
    patch(x-.263, y-.246, .526, .492, .050, joint, 2)
    patch(x-.235, y-.219, .470, .438, .053, (.083,.104,.104), 2)
    for side in (-1, 1):
        half = .182 if lod == 2 else .124
        patch(x+side*.088-.028, y-half, .056, 2*half, .060, steel, 2)
        patch(x+side*.249-.014, y-.143, .028, .286, .055, stripe, 3)
        if lod < 2:
            for end in (-1, 1):
                patch(x+side*.181-.052, y+end*.202-.011, .104, .022, .056, stripe, 3)
                patch(x+side*.088-.028, y+end*.153-.029, .056, .058, .060, (.61,.33,.112), 2)
            if not lod:
                for j in range(7):
                    patch(x+side*.18-.033, y-.122+.039*j, .066, .016, .056, joint, 2)
    patch(x-.047, y-.008, .094, .016, .055, white, 3)

data = bpy.data.meshes.new("Service apron")
data.from_pydata(vertices, [], faces)
color = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
for slot, value in zip(color.data, colors):
    slot.color = value
# One vertex-coloured draw on TV. The close-up adds steel, traffic paint and
# patches of smoother concrete that pick up reflections from the server rows.
finishes = [("Paving", .06, .52), ("Polished aggregate", .08, .3),
            ("Galvanized steel", .74, .31), ("Traffic paint", .08, .438)]
for name, metal, rough in finishes[:max(surfaces)+1]:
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
for f, index in zip(data.polygons, surfaces):
    f.material_index = index
scene.collection.objects.link(bpy.data.objects.new("Service apron", data))
args.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.out.resolve()), export_format="GLB", export_yup=True)
