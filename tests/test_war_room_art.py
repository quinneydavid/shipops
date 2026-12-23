"""Every packaged model has an original Blender source and an authorable rig."""
import json
import struct
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[1]
MODELS = ROOT / "shipops/web/static/models"
SOURCES = {"motor-lift": "motor_lift", "swift": "roadside", "streetlight": "roadside",
           "quay": "dockyard", "gantry": "dockyard", "feeder": "dockyard", "container": "dockyard",
           "helicopter": "flight", "helipad": "flight",
           "tank": "armour", "apc": "armour", "engineer": "personnel", "guard": "personnel", "officer": "personnel", "motor-pool": "motor_pool",
           "queue-yard": "queue_yard"}


def read_glb(path):
    raw = path.read_bytes()
    magic, version, length, size, kind = struct.unpack_from("<4sIII4s", raw)
    assert (magic, version, length, kind) == (b"glTF", 2, len(raw), b"JSON")
    return json.loads(raw[20:20+size])


def test_all_models_have_blender_sources():
    models = list(MODELS.glob("*.glb"))
    assert models
    for model in models:
        asset = model.stem.removesuffix("-low").removesuffix("-mid")
        script = SOURCES.get(asset, asset)
        assert (ROOT / "tools/blender" / f"{script}.py").is_file(), model
        assert "Blender" in read_glb(model)["asset"]["generator"], model


@pytest.mark.parametrize("asset", ["engineer", "guard", "sentinel"])
def test_crew_actions(asset):
    for suffix in ("", "-mid", "-low"):
        doc = read_glb(MODELS / f"{asset}{suffix}.glb")
        actions = {a["name"] for a in doc["animations"] if a["channels"]}
        assert {"idle", "walk", "work", "carry", "attack", "hit", "celebrate", "retreat"} <= actions
        if asset == "sentinel":
            assert any(n.get("name") == "Muzzle" for n in doc["nodes"])


@pytest.mark.parametrize("suffix", ["", "-mid", "-low"])
def test_staff_officer_carries_a_separate_case(suffix):
    doc = read_glb(MODELS / f"officer{suffix}.glb")
    assert {"idle", "walk", "set", "watch", "salute"} == {a["name"] for a in doc["animations"] if a["channels"]}
    assert "ToolKit" in {n["name"] for n in doc["nodes"] if "mesh" in n}


@pytest.mark.parametrize("asset, parts, limit", [
    ("fieldtable", {"Table", "Case", "Lamp"}, 400),
    ("damage", {"Soot", "Scorch", "Breach", "Ember", "Rubble"}, 300),
    ("floodlight", {"Floodmast body", "Floodhead body", "Floodhead lamp", "Switchgear body"}, 700),
    ("camp", {"Camp body", "Ember lamp", "Flame lamp", "Worklight body", "Worklight lamp"}, 1300),
    ("recovery", {"Mast body", "Boom body", "Tip body", "Hook body", "Rack body", "Rack lamp", "Scrap body"}, 550)])
def test_command_table_and_damage_parts(asset, parts, limit):
    for suffix in ("", "-low"):
        doc = read_glb(MODELS / f"{asset}{suffix}.glb")
        meshes = {n["name"]: doc["meshes"][n["mesh"]] for n in doc["nodes"] if "mesh" in n}
        assert meshes.keys() == parts
        # Soft edges come from vertex alpha, not from a texture.
        for name in parts & {"Soot", "Scorch"}:
            part, = meshes[name]["primitives"]
            assert doc["accessors"][part["attributes"]["COLOR_0"]]["type"] == "VEC4"
        if suffix:
            assert sum(doc["accessors"][p["indices"]]["count"] // 3
                       for mesh in meshes.values() for p in mesh["primitives"]) <= limit


@pytest.mark.parametrize("suffix", ["", "-mid", "-low"])
def test_infrastructure_instruments_and_lift(suffix):
    doc = read_glb(MODELS / f"infrastructure{suffix}.glb")
    names = [n["name"] for n in doc["nodes"]]
    assert {"Fill", "Lid", "Lens", "Mast", "Deck0", "Deck1", "Deck2"} <= set(names)
    assert {"Attention", "Use", "Obstacle", "Alarm"} <= {m["name"] for m in doc["materials"]}
    lift = next(a for a in doc["animations"] if a["name"] == "lift")
    targets = [c["target"] for c in lift["channels"]]
    assert {(names[t["node"]], t["path"]) for t in targets} == {
        ("Slew", "rotation"), ("Trolley", "translation"), ("Cable", "scale"), ("Hook", "translation"),
    }
    if suffix == "-low":
        triangles = sum(doc["accessors"][p["indices"]]["count"] // 3
                        for mesh in doc["meshes"] for p in mesh["primitives"])
        assert triangles < 2500


@pytest.mark.parametrize("suffix", ["", "-mid", "-low"])
def test_gate_defence_pivots(suffix):
    doc = read_glb(MODELS / f"defence{suffix}.glb")
    children = {n["name"]: {doc["nodes"][i]["name"] for i in n.get("children", [])} for n in doc["nodes"]}
    assert "Traverse" in children["Interlock"]
    assert "Cradle" in children["Traverse"]
    assert "Slide" in children["Cradle"]
    assert {"Damage", "Carriage"} <= children["WallRail"]
    assert {"Torch", "Ram"} <= children["Carriage"]
    assert "Arc" in children["Torch"]
    assert {"Interlock lamp", "Hot seam", "Fault lens", "Weld"} <= {m["name"] for m in doc["materials"]}


def test_support_sites_have_vertex_colours_shared_lamps_and_tv_lods():
    counts = {}
    for suffix in ("", "-low"):
        doc = read_glb(MODELS / f"fieldworks{suffix}.glb")
        sites = {n["name"]: doc["meshes"][n["mesh"]] for n in doc["nodes"] if "mesh" in n}
        assert sites.keys() == {"comms", "fuel", "supply", "tents", "bunker"}
        for name, mesh in sites.items():
            parts = mesh["primitives"]
            assert all("COLOR_0" in p["attributes"] for p in parts)
            assert any(doc["materials"][p["material"]]["name"] == "Works lamp" for p in parts)
            tris = sum(doc["accessors"][p["indices"]]["count"] // 3 for p in parts)
            if suffix:
                assert 0 < tris <= 1000 and tris < counts[name]
            else:
                counts[name] = tris


def test_asphalt_is_self_contained_with_shared_aggregate_and_paint():
    path = MODELS / "asphalt.glb"
    assert path.stat().st_size < 512 * 1024
    doc = read_glb(path)
    assert len(doc["materials"]) == 1
    assert doc["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"] == 0
    image = doc["images"][doc["textures"][0]["source"]]
    assert image["mimeType"] == "image/png" and "bufferView" in image and "uri" not in image
    faces = {}
    for mesh in doc["meshes"]:
        part, = mesh["primitives"]
        assert {"COLOR_0", "TEXCOORD_0"} <= part["attributes"].keys()
        faces[mesh["name"]] = doc["accessors"][part["indices"]]["count"] // 3
    assert faces["Carriageway"] + 4*faces["Grade"] < 13000


@pytest.mark.parametrize("suffix,limit", [("", 6000), ("-low", 2600)])
def test_queue_yard_has_a_lane_per_platform_and_a_hanging_door(suffix, limit):
    doc = read_glb(MODELS / f"queue-yard{suffix}.glb")
    nodes = {n["name"]: n for n in doc["nodes"]}
    assert {"Barracks yard", "Workshop yard", "Portal", "Shutter", "Board"} <= nodes.keys()
    assert {"Paint macos", "Paint windows", "Paint linux", "Lane paint", "Queue signal", "Bay lamp"} <= {
        m["name"] for m in doc["materials"]}
    assert nodes["Shutter"]["translation"] == pytest.approx([0, .9, 0])
    top = max(doc["accessors"][p["attributes"]["POSITION"]]["max"][1]
              for p in doc["meshes"][nodes["Shutter"]["mesh"]]["primitives"])
    assert top == pytest.approx(0)      # rolls up into the hood
    assert sum(doc["accessors"][p["indices"]]["count"] // 3 for m in doc["meshes"] for p in m["primitives"]) < limit


@pytest.mark.parametrize("suffix,limit", [("", 4500), ("-low", 650)])
def test_motor_lift_fits_road_and_retracts_inside_frame(suffix, limit):
    doc = read_glb(MODELS / f"motor-lift{suffix}.glb")
    nodes = {n["name"]: n for n in doc["nodes"]}
    pivot, panels = nodes["Shutter"], nodes["ShutterPlates"]
    assert [doc["nodes"][i] for i in pivot["children"]] == [panels]
    assert pivot["translation"] == pytest.approx([0, 0, -1.38])
    assert panels["translation"] == pytest.approx([0, 0, 1.38])
    signal = next(m for m in doc["materials"] if m["name"] == "LiftSignal")
    assert signal["emissiveFactor"][1] > 0
    triangles = 0
    for name, span in (("LiftFrame", .75), ("ShutterPlates", .63)):
        parts = doc["meshes"][nodes[name]["mesh"]]["primitives"]
        bounds = []
        for part in parts:
            triangles += doc["accessors"][part["indices"]]["count"] // 3
            position = doc["accessors"][part["attributes"]["POSITION"]]
            bounds.extend([position["min"], position["max"]])
        x, y, z = zip(*bounds)
        assert (min(x), max(x), min(z), max(z)) == pytest.approx((-span, span, -1.38, 1.38))
        assert 0 <= min(y) < max(y) <= .04
    assert 0 < triangles <= limit


@pytest.mark.parametrize("suffix, budget", [("", 110), ("-low", 75)])
def test_apron_selection(suffix, budget):
    doc = read_glb(MODELS / f"selection{suffix}.glb")
    mesh, = doc["meshes"]
    primitive, = mesh["primitives"]
    attrs = primitive["attributes"]
    assert "COLOR_0" in attrs and not doc.get("textures")
    pos = doc["accessors"][attrs["POSITION"]]
    assert pos["min"] == pytest.approx((-3.97, .072, -3.07))
    assert pos["max"] == pytest.approx((3.97, .072, 4.67))
    assert 0 < doc["accessors"][primitive["indices"]]["count"] <= budget * 3


@pytest.mark.parametrize("suffix, budget", [("", 2600), ("-low", 1300)])
def test_front_line_kit(suffix, budget):
    doc = read_glb(MODELS / f"frontline{suffix}.glb")
    nodes = {n["name"]: n for n in doc["nodes"]}
    assert {m["name"] for m in doc["materials"]} == {"Frontline", "Search lamp", "Machine lamp", "Contest lamp", "Drone lamp"}
    triangles = 0
    for name in ("Works", "Mast", "SearchHead", "Scrap", "Spire", "Contest", "Drone", "Roost"):
        parts = [p for i in nodes[name]["children"] for p in doc["meshes"][doc["nodes"][i]["mesh"]]["primitives"]]
        # Each part is instanced, so every extra mesh is an extra draw call.
        assert 1 <= len(parts) <= 2, name
        triangles += sum(doc["accessors"][p["indices"]]["count"] // 3 for p in parts)
    assert 0 < triangles <= budget
