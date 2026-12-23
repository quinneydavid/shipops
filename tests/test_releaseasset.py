"""Release assets: checks and the upload to the public copy's release."""
import base64

from shipops import releaseasset as ra

YAML = "publish:\n  name: app-go\n  assets: ['app-*.apk', 'app-*.apk.sha256']\n"


def test_checks():
    pats = ra.patterns(YAML)
    assert pats == ["app-*.apk", "app-*.apk.sha256"]
    assert ra.check("app-1.2.3.apk", "v1.2.3", pats) is None
    assert ra.check("app-1.2.3.apk.sha256", "v1.2.3", pats) is None
    assert "release tag" in ra.check("app-1.apk", "latest", pats)
    assert "plain file name" in ra.check("../x.apk", "v1.0.0", pats)
    assert "matches none" in ra.check("other.apk", "v1.0.0", pats)
    assert "only" in ra.check("app-1.sh", "v1.0.0", ["*"])
    assert "no publish.assets" in ra.check("app-1.apk", "v1.0.0", ra.patterns("name: x\n"))


class Reg:
    def __init__(self):
        self.a = []

    def audit(self, *a, **k):
        self.a.append((a, k))


class GH:
    def __init__(self, tag=True):
        self.calls, self.tag = [], tag

    def for_owner(self, o):
        return self

    def file(self, repo, path):
        return YAML

    def api(self, m, path, body=None):
        self.calls.append((m, path))
        if "/git/ref/tags/" in path and not self.tag:
            raise RuntimeError("404")
        if path.endswith("/releases/tags/v1.2.3"):
            return {"id": 7, "html_url": "https://example.invalid/r", "assets": [{"name": "app-1.2.3.apk", "id": 3}]}
        return {}


def test_gate(monkeypatch):
    sent = []
    monkeypatch.setattr(ra, "upload", lambda gh, repo, tag, name, data: sent.append((repo, tag, name, data)) or {"ok": True})
    p = {"repo": "example-org/app", "extra": {"public_repo": "someone/app-go"}}
    b = base64.b64encode(b"APK").decode()
    assert ra.gate(None, Reg(), "app", p, ["v1.2.3", "app-1.2.3.apk"], b, GH())["ok"]
    assert sent == [("someone/app-go", "v1.2.3", "app-1.2.3.apk", b"APK")]
    assert "no public copy" in ra.gate(None, Reg(), "app", {"repo": "example-org/app"}, ["v1.2.3", "app-1.2.3.apk"], b, GH())["error"]
    assert "matches none" in ra.gate(None, Reg(), "app", p, ["v1.2.3", "x.apk"], b, GH())["error"]


def test_upload_needs_the_published_tag_and_replaces_same_name(monkeypatch):
    import pytest
    with pytest.raises(ValueError):
        ra.upload(GH(tag=False), "someone/app-go", "v1.2.3", "app-1.2.3.apk", b"x")
    gh = GH()
    gh._full_token = lambda: "t"

    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"browser_download_url": "https://example.invalid/a"}'
    monkeypatch.setattr(ra.urllib.request, "urlopen", lambda req, timeout=0: R())
    out = ra.upload(gh, "someone/app-go", "v1.2.3", "app-1.2.3.apk", b"x")
    assert out["asset"] == "https://example.invalid/a" and ("DELETE", "/repos/someone/app-go/releases/assets/3") in gh.calls
