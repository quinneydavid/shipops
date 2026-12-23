"""Checks the packaged vehicle interfaces without installing Blender in CI."""
import json
import math
import struct

import pytest
from pathlib import Path


def test_bison_lods():
    models = Path(__file__).parents[1] / "shipops/web/static/models"
    last = 20000
    for suffix in ("", "-mid", "-low"):
        data = (models / f"bison{suffix}.glb").read_bytes()
        magic, version, total, size, chunk = struct.unpack_from("<4sIII4s", data)
        assert (magic, version, total, chunk) == (b"glTF", 2, len(data), b"JSON")
        doc = json.loads(data[20:20 + size])
        names = [node.get("name") for node in doc["nodes"]]
        assert "Cargo" in names
        used = {doc["materials"][part["material"]]["name"]
                for mesh in doc["meshes"] for part in mesh["primitives"]}
        assert {"Stop lamp", "Reverse lamp", "Hazard lamp", "Cell status"} <= used
        for material in doc["materials"]:
            if material["name"] in ("Reverse lamp", "Hazard lamp"):
                # Three.js animates the intensity of the exported colour.
                assert max(material["emissiveFactor"]) >= .99
        work = next(clip for clip in doc["animations"] if clip["name"] == "work")
        assert any(names[c["target"]["node"]] == "Carriage" and c["target"]["path"] == "translation"
                   for c in work["channels"])
        triangles = sum(doc["accessors"][p["indices"]]["count"] // 3
                        for m in doc["meshes"] for p in m["primitives"])
        assert 0 < triangles < last
        last = triangles
    assert last < 2000


@pytest.mark.parametrize("suffix,shoes", [("", 36), ("-mid", 24), ("-low", 0)])
def test_bison_tracks(suffix, shoes):
    models = Path(__file__).parents[1] / "shipops/web/static/models"
    data = (models / f"bison{suffix}.glb").read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + size])
    nodes = doc["nodes"]

    def positions(index):
        accessor = doc["accessors"][index]
        assert accessor["type"] == "VEC3" and accessor["componentType"] == 5126
        view = doc["bufferViews"][accessor["bufferView"]]
        offset = 28 + size + view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        return [struct.unpack_from("<3f", data, offset + i * view.get("byteStride", 12))
                for i in range(accessor["count"])]

    for side in ("Left", "Right"):
        for axle in ("front", "rear"):
            track = next(n for n in nodes if n["name"] == f"{side} {axle}")
            parts = [nodes[i] for i in track["children"]]
            radii = [n["extras"]["rollerRadius"] for n in parts if "rollerRadius" in n.get("extras", {})]
            assert sorted(radii) == ([.24, .24] if shoes else []) + [.425, .425]
            belts = [nodes[i] for n in parts for i in n.get("children", [])
                     if "shoePitch" in nodes[i].get("extras", {})]
            if not shoes:
                assert not belts
                continue
            belt, = belts
            pitch = belt["extras"]["shoePitch"]
            assert pitch * shoes == pytest.approx(2 * (1.68 + math.pi * .61))
            mesh = doc["meshes"][belt["mesh"]]
            assert mesh["extras"]["targetNames"] == ["HalfPitch", "FullPitch"]
            part, = mesh["primitives"]
            start = positions(part["attributes"]["POSITION"])
            delta = positions(part["targets"][1]["POSITION"])
            # The loop must close without a jump. At full pitch each vertex
            # lands on the same corner of the next shoe around the belt.
            assert len(start) == len(delta) and len(start) % shoes == 0
            stride = len(start) // shoes
            for i, point in enumerate(start):
                end = tuple(a+b for a, b in zip(point, delta[i]))
                assert end == pytest.approx(start[(i + stride) % len(start)], abs=1e-5)


def test_exchange_lods():
    models = Path(__file__).parents[1] / "shipops/web/static/models"
    last = 30000
    for suffix in ("", "-mid", "-low"):
        data = (models / f"exchange{suffix}.glb").read_bytes()
        magic, version, total, size, chunk = struct.unpack_from("<4sIII4s", data)
        assert (magic, version, total, chunk) == (b"glTF", 2, len(data), b"JSON")
        doc = json.loads(data[20:20 + size])
        names = [node.get("name") for node in doc["nodes"]]
        assert "Capacity" in names and "Fan 4" in names
        moving = {names[channel["target"]["node"]] for clip in doc["animations"] for channel in clip["channels"]}
        assert moving == {"Bridge", "Transfer", "CableL", "CableR", "Cartridge"}
        triangles = sum(doc["accessors"][p["indices"]]["count"] // 3
                        for m in doc["meshes"] for p in m["primitives"])
        assert 0 < triangles < last
        last = triangles
    assert last < 3000


def _check_magpie_fans(doc, clips, data, binary_start):
    fans = {"CPUFan", "PSUFan", "GraphicsFan0", "GraphicsFan1", "GraphicsFan2", "Extractor"}
    nodes = {node["name"]: node for node in doc["nodes"]}
    assert any(doc["nodes"][i]["name"] == "Extractor" for i in nodes["Radiator"]["children"])
    for clip in clips.values():
        rotations = {}
        for ch in clip["channels"]:
            name = doc["nodes"][ch["target"]["node"]]["name"]
            if name not in fans or ch["target"]["path"] != "rotation":
                continue
            # Check two actual glTF quaternion samples, including TV geometry.
            acc = doc["accessors"][clip["samplers"][ch["sampler"]]["output"]]
            assert acc["count"] > 1 and acc["type"] == "VEC4"
            view = doc["bufferViews"][acc["bufferView"]]
            offset = binary_start + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
            first = struct.unpack_from("<4f", data, offset)
            second = struct.unpack_from("<4f", data, offset + view.get("byteStride", 16))
            assert abs(sum(a * b for a, b in zip(first, second))) < 0.9999
            rotations[name] = second[1]
        assert set(rotations) == fans
        for outer in ("GraphicsFan0", "GraphicsFan2"):
            assert rotations[outer] * rotations["GraphicsFan1"] < 0


@pytest.mark.parametrize("asset", ["spindle", "courier", "magpie"])
def test_machine_actions(asset):
    models = Path(__file__).parents[1] / "shipops/web/static/models"
    last = 30000 if asset == "magpie" else 20000
    for suffix in ("", "-mid", "-low"):
        data = (models / f"{asset}{suffix}.glb").read_bytes()
        size = struct.unpack_from("<I", data, 12)[0]
        doc = json.loads(data[20:20 + size])
        clips = {a["name"]: a for a in doc["animations"]}
        expected = {"idle", "walk", "work", "carry", "attack", "hit", "celebrate", "retreat"}
        if asset == "courier":
            expected.add("land")
        assert set(clips) == expected
        targets = {doc["nodes"][ch["target"]["node"]]["name"] for ch in clips["walk"]["channels"]}
        if asset in ("spindle", "magpie"):
            assert all(f"{s}{i}Lower" in targets for s in "LR" for i in range(3))
        else:
            assert all(f"Impeller{i}" in targets for i in range(4))
            landing = {(doc["nodes"][ch["target"]["node"]]["name"], ch["target"]["path"])
                       for ch in clips["land"]["channels"]}
            assert {("Courier", "rotation"), ("Clamp", "translation")} <= landing
            assert all((f"Impeller{i}", "rotation") in landing for i in range(4))
            lamps = {doc["materials"][part["material"]]["name"]
                     for mesh in doc["meshes"] for part in mesh["primitives"]}
            assert {"Bound IFF", "Supply status"} <= lamps
        if asset == "magpie":
            _check_magpie_fans(doc, clips, data, binary_start=28 + size)
        triangles = sum(doc["accessors"][p["indices"]]["count"] // 3
                        for m in doc["meshes"] for p in m["primitives"])
        assert 0 < triangles < last
        last = triangles
    assert last < 1000


@pytest.mark.parametrize("asset,budget,signal", [
    ("workshop", 750, "Bay signal"),
    ("bridge", 1000, None),
    ("hall", 1000, "Hall light"),
    ("frame", 900, "Site steel"),
    ("watchtower", 450, "Guard light"),
    ("perimeter", 100, "Wall light"),
    ("apron", 220, None),
    ("fir", 180, None),
])
def test_compound_models(asset, budget, signal):
    root = Path(__file__).parents[1]
    assert (root / "tools/blender" / f"{asset}.py").is_file()
    last = 30000
    for suffix in ("", "-mid", "-low"):
        raw = (root / "shipops/web/static/models" / f"{asset}{suffix}.glb").read_bytes()
        magic, version, total, size, chunk = struct.unpack_from("<4sIII4s", raw)
        assert (magic, version, total, chunk) == (b"glTF", 2, len(raw), b"JSON")
        doc = json.loads(raw[20:20 + size])
        triangles = sum(doc["accessors"][p["indices"]]["count"] // 3
                        for m in doc["meshes"] for p in m["primitives"])
        assert 0 < triangles < last
        last = triangles
        if signal:
            assert signal in {m["name"] for m in doc["materials"]}
        if asset == "frame":
            pivots = {"Columns", "Trusses", "LeftDeck", "RightDeck"}
            assert pivots == {doc["nodes"][i]["name"] for i in doc["scenes"][0]["nodes"]}
            parts = [p for mesh in doc["meshes"] for p in mesh["primitives"]]
            assert len(parts) == 4
            assert all("COLOR_0" in p["attributes"] for p in parts)
        if asset in ("workshop", "hall"):
            assert [clip["name"] for clip in doc["animations"]] == ["work"]
        if asset == "workshop":
            assert "Torch" in {n.get("name") for n in doc["nodes"]}
        if asset in ("perimeter", "fir"):
            assert len(doc["nodes"]) == 1
            assert not doc["nodes"][0].keys() & {"matrix", "rotation", "translation", "scale"}
    assert last <= budget


def test_bastion_catalogues():
    root = Path(__file__).parents[1]
    assert (root / "tools/blender/bastions.py").is_file()
    roles = {"Command", "Hangar", "Archive", "Observatory"}
    previous = dict.fromkeys(roles, 6000)
    for suffix in ("", "-mid", "-low"):
        data = (root / f"shipops/web/static/models/bastions{suffix}.glb").read_bytes()
        magic, version, total, length, chunk = struct.unpack_from("<4sIII4s", data)
        assert (magic, version, total, chunk) == (b"glTF", 2, len(data), b"JSON")
        assert len(data) < 2_000_000
        doc = json.loads(data[20:20+length])
        assert "Blender" in doc["asset"]["generator"]
        nodes = doc["nodes"]
        roots = {nodes[i]["name"]: i for i in doc["scenes"][0]["nodes"]}
        assert roots.keys() == roles
        action, = doc["animations"]
        assert action["name"] == "work"
        assert {(nodes[c["target"]["node"]]["name"], c["target"]["path"]) for c in action["channels"]} == {
            (name + "Rotor", "rotation") for name in roles}
        for name, index in roots.items():
            assert any(nodes[i]["name"] == name + "Rotor" for i in nodes[index]["children"])
            pending, triangles, used = [index], 0, set()
            while pending:
                node = nodes[pending.pop()]
                pending.extend(node.get("children", []))
                if "mesh" in node:
                    for part in doc["meshes"][node["mesh"]]["primitives"]:
                        triangles += doc["accessors"][part["indices"]]["count"] // 3
                        used.add(doc["materials"][part["material"]]["name"])
            assert {"Hall light", "Baked field paint"} <= used
            assert 0 < triangles < previous[name]
            previous[name] = triangles
    assert max(previous.values()) <= 1000


def test_standard_lods():
    root = Path(__file__).parents[1]
    assert (root / "tools/blender/standard.py").is_file()
    for suffix, budget in (("", 1100), ("-low", 400)):
        raw = (root / f"shipops/web/static/models/standard{suffix}.glb").read_bytes()
        magic, version, total, size, chunk = struct.unpack_from("<4sIII4s", raw)
        assert (magic, version, total, chunk) == (b"glTF", 2, len(raw), b"JSON")
        doc = json.loads(raw[20:20 + size])
        nodes = {node["name"]: node for node in doc["nodes"]}
        assert {doc["nodes"][i]["name"] for i in nodes["Carriage"]["children"]} == {"Swallowtail", "Cleats"}
        cloth = doc["meshes"][nodes["Swallowtail"]["mesh"]]
        assert cloth["extras"]["targetNames"] == ["Swell", "Roll", "Slack"]
        assert {doc["materials"][p["material"]]["name"] for p in cloth["primitives"]} == {"Binding", "Guidon"}
        for p in cloth["primitives"]:
            assert len(p["targets"]) == 3
            assert all("POSITION" in target and "NORMAL" in target for target in p["targets"])
        lens = doc["meshes"][nodes["Beacon"]["mesh"]]["primitives"][0]
        assert doc["materials"][lens["material"]]["name"] == "Standard lens"
        triangles = sum(doc["accessors"][p["indices"]]["count"] // 3
                        for m in doc["meshes"] for p in m["primitives"])
        assert 0 < triangles <= budget


def test_image_packager_lods():
    root = Path(__file__).parents[1]
    assert (root / "tools/blender/packager.py").is_file()
    for suffix, budget in (("", 6200), ("-low", 600)):
        raw = (root / f"shipops/web/static/models/packager{suffix}.glb").read_bytes()
        magic, version, total, size, chunk = struct.unpack_from("<4sIII4s", raw)
        assert (magic, version, total, chunk) == (b"glTF", 2, len(raw), b"JSON")
        doc = json.loads(raw[20:20 + size])
        assert {n["name"] for n in doc["nodes"]} == {"Housing", "Head", "Shutter"}
        assert "Packaging signal" in {m["name"] for m in doc["materials"]}
        assert [a["name"] for a in doc["animations"]] == ["work"]
        for channel in doc["animations"][0]["channels"]:
            assert doc["nodes"][channel["target"]["node"]]["name"] == "Head"
        triangles = sum(doc["accessors"][p["indices"]]["count"] // 3
                        for m in doc["meshes"] for p in m["primitives"])
        assert 0 < triangles <= budget
