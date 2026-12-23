"""Render a static War Room geometry capture in Blender 4.5 Cycles."""
import argparse
import base64
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


def point(coords):
    x, y, z = coords
    return Vector((x, -z, y))


def river_layer(tree, layer, label):
    width, height = layer["width"], layer["height"]
    raw = base64.b64decode(layer["pixels"], validate=True)
    pixels = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 4)
    image = bpy.data.images.new(label, width, height, alpha=False, is_data=True)
    # Canvas rows start at the top. Blender starts at the bottom.
    image.pixels.foreach_set((pixels[::-1].astype(np.float32) / 255).ravel())
    image.update()
    coords = tree.nodes.new("ShaderNodeTexCoord")
    mapping = tree.nodes.new("ShaderNodeVectorMath")
    mapping.operation = "MULTIPLY_ADD"
    mapping.inputs[1].default_value = layer["scale"]
    mapping.inputs[2].default_value = layer["offset"]
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    normal = tree.nodes.new("ShaderNodeNormalMap")
    # The river plane is horizontal in Blender world XY.
    normal.space = "WORLD"
    normal.inputs["Strength"].default_value = layer["strength"]
    tree.links.new(coords.outputs["Object"], mapping.inputs[0])
    tree.links.new(mapping.outputs["Vector"], texture.inputs["Vector"])
    tree.links.new(texture.outputs["Color"], normal.inputs["Color"])
    tree.links.new(normal.outputs["Normal"], tree.nodes["Principled BSDF"].inputs[label])


def mesh(scene, source, river=None):
    rows = np.fromfile(source, dtype="<f4").reshape(-1, 11)
    size = len(rows)
    if not size or size % 3 or not np.isfinite(rows).all():
        raise ValueError("Invalid scene geometry")
    data = bpy.data.meshes.new("Map")
    data.vertices.add(size)
    data.vertices.foreach_set("co", rows[:, :3].copy().ravel())
    data.loops.add(size)
    data.loops.foreach_set("vertex_index", np.arange(size, dtype=np.int32))
    data.polygons.add(size // 3)
    data.polygons.foreach_set("loop_start", np.arange(0, size, 3, dtype=np.int32))
    data.update()
    material = bpy.data.materials.new("Map materials")
    material.use_nodes = True
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Emission Strength"].default_value = 2.2
    for start, label in [(3, "Base Color"), (6, "Emission Color")]:
        colors = data.color_attributes.new(name=label, type="FLOAT_COLOR", domain="POINT")
        rgba = np.column_stack((rows[:, start:start+3], np.ones(size, dtype=np.float32)))
        colors.data.foreach_set("color", rgba.ravel())
        node = tree.nodes.new("ShaderNodeVertexColor")
        node.layer_name = label
        tree.links.new(node.outputs["Color"], shader.inputs[label])
    for col, label in [(9, "Metallic"), (10, "Roughness")]:
        attr = data.attributes.new(label, "FLOAT", "POINT")
        attr.data.foreach_set("value", rows[:, col].copy())
        node = tree.nodes.new("ShaderNodeAttribute")
        node.attribute_name = label
        tree.links.new(node.outputs["Fac"], shader.inputs[label])
    data.materials.append(material)
    if river:
        water = material.copy()
        water.name = "Channel"
        shader = water.node_tree.nodes["Principled BSDF"]
        shader.inputs["Coat Weight"].default_value = 1
        shader.inputs["Coat Roughness"].default_value = .05
        shader.inputs["Emission Strength"].default_value = .45
        river_layer(water.node_tree, river["water"], "Normal")
        river_layer(water.node_tree, river["coat"], "Coat Normal")
        data.materials.append(water)
        for index in range(river["first"], river["first"] + river["count"]):
            data.polygons[index].material_index = 1
    scene.collection.objects.link(bpy.data.objects.new("Map", data))


def lighting(scene, lights):
    hemi = next(light for light in lights if light["type"] == "HemisphereLight")
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.use_nodes = True
    sky = scene.world.node_tree.nodes["Background"]
    sky.inputs[0].default_value = (*hemi["color"], 1)
    sky.inputs[1].default_value = .54 * hemi["intensity"]
    for light in lights:
        if light["type"] == "PointLight" and light["intensity"] > .01:
            bpy.ops.object.light_add(type="POINT", location=point(light["position"]))
            bulb = bpy.context.object.data
            bulb.energy = light["intensity"] * 10
            bulb.shadow_soft_size = .35
            bulb.color = light["color"]
            bulb.use_custom_distance = True
            bulb.cutoff_distance = light["range"]
        if light["type"] == "DirectionalLight":
            bpy.ops.object.light_add(type="SUN", location=point(light["position"]))
            sun = bpy.context.object
            sun.data.energy = light["intensity"] * 1.45
            sun.data.angle = .085
            sun.data.color = light["color"]
            sun.rotation_euler = point(light["direction"]).to_track_quat("-Z", "Y").to_euler()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=12)
    opts = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    meta = Path(str(opts.source) + ".json")
    data = json.loads(meta.read_text())
    mesh(scene, opts.source, data.get("river"))
    lighting(scene, data["lights"])
    view = data["camera"]
    bpy.ops.object.camera_add()
    camera = scene.camera = bpy.context.object
    camera.location = point(view["position"])
    camera.rotation_euler = (point(view["target"]) - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = view["width"]
    scene.render.engine = "CYCLES"
    scene.cycles.samples = opts.samples
    scene.cycles.max_bounces = 2
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.use_nodes = True
    tree = scene.node_tree
    glare = tree.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "HIGH"
    glare.inputs["Threshold"].default_value = 1.45
    glare.inputs["Strength"].default_value = .4
    tree.links.new(tree.nodes.get("Render Layers").outputs["Image"], glare.inputs[0])
    tree.links.new(glare.outputs[0], tree.nodes.get("Composite").inputs[0])
    scene.render.filepath = str(opts.out.resolve())
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
