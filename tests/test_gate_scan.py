"""The gate's `scan`: uploads go to disk and one scan runs at a time, so a few of them cannot use up the gate's memory."""
import base64
import io
import tarfile
import threading
import time
import tracemalloc

import pytest

from shipops import gate, publish


class Reg:
    def __init__(self):
        self.seen = []

    def get(self, name):
        return {"name": name, "extra": {}, "repo": f"org/{name}"}

    def audit(self, actor, action, project, **detail):
        self.seen.append((action, detail))


class Settings:
    def get(self, key, default=None):
        return default

    def require(self, key):
        return "org"


def upload(files, wrap=False):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return (base64.encodebytes if wrap else base64.b64encode)(raw.getvalue())


@pytest.fixture(autouse=True)
def own_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    return tmp_path


def scan(body, reg=None):
    return gate.handle("shop", "scan", Settings(), reg or Reg(), gh=object(), upload=io.BytesIO(body))


@pytest.mark.parametrize("wrap", [False, True])
def test_scan_sees_the_files_and_cleans_up(monkeypatch, own_tmp, wrap):
    seen = {}

    def tree(root, settings, project):
        seen.update({p.name: p.read_bytes() for p in root.rglob("*") if p.is_file()})
        return ["a: b"]
    monkeypatch.setattr(publish, "scan_tree", tree)
    reg = Reg()
    out = scan(upload({"a.txt": b"hello" * 999, "d/b.bin": bytes(range(256)) * 50}, wrap), reg)
    assert (out["ok"], out["findings"]) == (False, 1) and reg.seen == [("scan", {"findings": 1})]
    assert seen == {"a.txt": b"hello" * 999, "b.bin": bytes(range(256)) * 50}
    assert [p.name for p in own_tmp.iterdir()] == ["shipops-scan.lock"]


@pytest.mark.parametrize("body", [b"", b"abc", b"!!!!", b"aGVsbG8=", upload({"a": b"x" * 5000})[:-40]],
                         ids=["empty", "short", "not-base64", "not-an-archive", "cut"])
def test_a_broken_upload_is_refused(monkeypatch, body):
    monkeypatch.setattr(publish, "scan_tree", lambda *a: pytest.fail("scanned a broken upload"))
    out = scan(body)
    assert not out["ok"] and "could not scan" in out["error"]


def test_an_upload_over_the_limit_is_cut(tmp_path):
    class Endless(io.RawIOBase):
        def read(self, n=-1):
            return b"QUJD" * (n // 4)
    gate.save_upload(Endless(), tmp_path / "u", limit=3 * 1024 * 1024)
    assert (tmp_path / "u").stat().st_size == 3 * 1024 * 1024 * 3 // 4


def test_a_large_upload_stays_out_of_memory(tmp_path):
    body = tmp_path / "body"
    body.write_bytes(b"QUJD" * (10 * 1024 * 1024))
    tracemalloc.start()
    with open(body, "rb") as f:
        gate.save_upload(f, tmp_path / "u")
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert (tmp_path / "u").stat().st_size == 30 * 1024 * 1024 and peak < 8 * 1024 * 1024


def test_scans_wait_for_each_other(monkeypatch):
    now, most = [0], [0]

    def tree(*_):
        now[0] += 1
        most[0] = max(most[0], now[0])
        time.sleep(0.05)
        now[0] -= 1
        return []
    monkeypatch.setattr(publish, "scan_tree", tree)
    body, results = upload({"a": b"x"}), []
    threads = [threading.Thread(target=lambda: results.append(scan(body)["ok"])) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == [True] * 4 and most == [1]


def test_a_scan_gives_up_when_the_one_before_it_hangs(monkeypatch, own_tmp):
    monkeypatch.setattr(publish, "scan_tree", lambda *a: pytest.fail("ran next to another scan"))
    real = gate.one_scan
    with real(str(own_tmp / "shipops-scan.lock")):
        monkeypatch.setattr(gate, "one_scan", lambda path: real(path, wait=0))
        out = scan(upload({"a": b"x"}))
    assert not out["ok"] and "still running" in out["error"]
