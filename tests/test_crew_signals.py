"""Measure the shipped engineer poses in glTF Y-up space without Blender."""
import json
import math
import struct
from pathlib import Path

import pytest


MODELS = Path(__file__).parents[1] / "shipops/web/static/models"
FRAMES = {"radio": 84, "signal": 60, "reset": 72}


def cross(a, b):
    x, y, z = a
    i, j, k = b
    return y*k-z*j, z*i-x*k, x*j-y*i


def animation(path, action):
    data = path.read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + size])
    nodes = doc["nodes"]
    parents = {child: i for i, n in enumerate(nodes) for child in n.get("children", ())}
    ids = {n["name"]: i for i, n in enumerate(nodes)}
    actions = {a["name"]: a for a in doc["animations"]}
    assert {"idle", "walk", "work", "carry", "attack", "hit", "celebrate", "retreat", *FRAMES} <= actions.keys()

    def read(index):
        attr = doc["accessors"][index]
        view = doc["bufferViews"][attr["bufferView"]]
        assert attr["componentType"] == 5126
        dim = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[attr["type"]]
        offset = 28 + size + view.get("byteOffset", 0) + attr.get("byteOffset", 0)
        stride = view.get("byteStride", dim * 4)
        return [struct.unpack_from(f"<{dim}f", data, offset + i*stride) for i in range(attr["count"])]

    clip = actions[action]
    keys = {}
    for channel in clip["channels"]:
        sampler = clip["samplers"][channel["sampler"]]
        target = channel["target"]
        samples = read(sampler["input"])
        assert len(samples) == FRAMES[action]+1
        assert all(abs(value[0] - i/24) < 1e-6 for i, value in enumerate(samples))
        keys[target["node"], target["path"]] = read(sampler["output"])

    def point(name, frame, xyz=(0, 0, 0)):
        # Compose local rotation and translation along this joint's parent chain.
        idx = ids[name]
        while idx is not None:
            node = nodes[idx]
            rot = keys.get((idx, "rotation"))
            q = rot[frame] if rot else node.get("rotation", (0, 0, 0, 1))
            pos = keys.get((idx, "translation"))
            offset = pos[frame] if pos else node.get("translation", (0, 0, 0))
            c = cross(q[:3], xyz)
            d = cross(q[:3], c)
            xyz = tuple(xyz[k] + 2*(q[3]*c[k] + d[k]) + offset[k] for k in range(3))
            idx = parents.get(idx)
        return xyz
    return point


@pytest.mark.parametrize("suffix", ["", "-mid", "-low"])
@pytest.mark.parametrize("action", FRAMES)
def test_service_pose(suffix, action):
    point = animation(MODELS / f"engineer{suffix}.glb", action)
    frames = range(FRAMES[action]+1)
    glove = [point("LeftForearm", f, (0, -.321, 0)) for f in frames]
    assert math.dist(glove[0], glove[-1]) < .001
    assert max(math.dist(a, b) for a, b in zip(glove, glove[1:])) < .22
    for foot in ("LeftBoot", "RightBoot"):
        assert max(math.dist(point(foot, f), point(foot, 0)) for f in frames) < .003
    if action == "radio":
        assert max(math.dist(glove[f], point("Head", f, (-.173, .079, .007))) for f in range(14, 71)) < .012
        # The gaze sweeps the front while the glove remains on the earpiece.
        assert math.dist(point("Head", 30, (0, 0, 1)), point("Head", 54, (0, 0, 1))) > .8
    elif action == "signal":
        for start in (10, 30):
            assert glove[start+10][1] > 1.89
            assert glove[start+10][0] - glove[start][0] > .52
    else:
        assert math.dist(glove[18], (-.209, 1.429, .592)) < .005
        assert math.dist(glove[36], (-.209, 1.046, .408)) < .005
        assert all(abs(math.dist(glove[f], (-.209, 1.17, .64)) - .263) < .01 for f in range(18, 37))
        assert point("Head", 54, (0, 0, 1))[0] > .4
