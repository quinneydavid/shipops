"""App builds phase 1: apps: parsing, Android signing key, owner task."""
import subprocess

import pytest

from shipops import apps

YAML = """apps:
  - {platform: android, name: Satmux, package: com.example.satmux, account: personal, deliver: [releases]}
  - {platform: ios, name: Satmux, bundle_id: com.example.satmux, deliver: [testflight]}
  - {platform: android, name: Bad, package: NotAPackage}
  - {platform: macos, name: X, bundle_id: com.example.x, deliver: [play]}
"""


def test_parse():
    ok, probs = apps.parse(YAML)
    assert [(a["platform"], a["id"]) for a in ok] == [("android", "com.example.satmux"), ("ios", "com.example.satmux")]
    assert len(probs) == 2 and ok[1]["account"] == "personal"


def test_keystore_is_a_real_pkcs12_with_the_fingerprint(tmp_path):
    if subprocess.run(["which", "openssl"], capture_output=True).returncode:
        pytest.skip("no openssl")
    v = apps.keystore("Satmux", "com.example.satmux")
    pre = "ANDROID_COM_EXAMPLE_SATMUX"
    assert set(v) == {f"{pre}_KEYSTORE_B64", f"{pre}_KEYSTORE_PASSWORD", f"{pre}_KEY_ALIAS", f"{pre}_CERT_SHA256"}
    import base64
    (tmp_path / "ks.p12").write_bytes(base64.b64decode(v[f"{pre}_KEYSTORE_B64"]))
    (tmp_path / "pw").write_text(v[f"{pre}_KEYSTORE_PASSWORD"])
    r = subprocess.run(["openssl", "pkcs12", "-in", str(tmp_path / "ks.p12"), "-nokeys", "-passin", f"file:{tmp_path / 'pw'}"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "friendlyName: upload" in r.stdout
    assert len(v[f"{pre}_CERT_SHA256"].split(":")) == 32


def test_owner_task():
    what, change = apps.owner_task({"name": "Satmux", "id": "com.example.satmux"}, "AA:BB")
    assert "com.example.satmux" in what and "SHA-256: AA:BB" in change
