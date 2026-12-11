import pytest

from shipops import projectspec, vault

SPEC = """
name: gt8
runs_on: core
secrets:
  - key: db_password
    generate: true
  - key: session_key
    generate: true
    length: 48
  - key: openai_api_key
    from: owner
    note: summaries
"""


def test_parse_and_path():
    s = projectspec.parse(SPEC)
    assert s.vault_path() == "secret/k8s/core/gt8"
    assert [x.key for x in s.secrets] == ["db_password", "session_key", "openai_api_key"]
    assert s.secrets[2].source == "owner" and s.secrets[1].length == 48
    assert projectspec.parse("name: x\nruns_on: vm-only\n").vault_path() is None


@pytest.mark.parametrize("bad", [
    "name: x\nsecrets:\n  - key: Bad-Key\n    generate: true\n",
    "name: x\nsecrets:\n  - key: a_key\n    value: hunter2\n",
    "name: x\nsecrets:\n  - key: a_key\n    generate: true\n  - key: a_key\n    generate: true\n",
    "name: x\nruns_on: mars\n",
    "runs_on: core\n",
])
def test_parse_rejects(bad):
    with pytest.raises(projectspec.SpecError):
        projectspec.parse(bad)


def test_plan():
    s = projectspec.parse(SPEC)
    assert vault.plan(s, set()) == {"present": [], "generate": ["db_password", "session_key"],
                                    "owner": ["openai_api_key"], "unknown": []}
    assert vault.plan(s, {"db_password"})["generate"] == ["session_key"]
    assert vault.plan(s, None)["unknown"] == ["db_password", "session_key", "openai_api_key"]


def test_generated_values_lengths_and_uniqueness():
    s = projectspec.parse(SPEC)
    v = vault.generated_values(s, ["db_password", "session_key"])
    assert len(v["db_password"]) == 32 and len(v["session_key"]) == 48
    assert v != vault.generated_values(s, ["db_password", "session_key"])


class FakeKV(vault.KV):
    def __init__(self):
        super().__init__("http://vault.example", "t")
        self.store, self.meta, self.calls = {}, {}, []

    def _call(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path.startswith("/v1/secret/metadata/"):
            key = path.split("/metadata/")[1]
            if method == "GET":
                return {"data": {"custom_metadata": self.meta[key]}} if key in self.meta else None
            self.meta[key] = body["custom_metadata"]
            return {}
        if path.startswith("/v1/secret/data/") and method == "POST":
            key = path.split("/data/")[1]
            if body["options"]["cas"] == 0 and key in self.store:
                return None
            self.store[key] = dict(body["data"])
            return {}
        raise AssertionError(path)


def test_add_creates_then_refuses_overwrite():
    kv = FakeKV()
    assert kv.existing_keys("secret/k8s/core/gt8") == set()
    kv.add("secret/k8s/core/gt8", {"db_password": "x"}, set())
    assert kv.existing_keys("secret/k8s/core/gt8") == {"db_password"}
    with pytest.raises(vault.VaultError):
        kv.add("secret/k8s/core/gt8", {"db_password": "y"}, {"db_password"})


def test_unmanaged_path_is_none():
    kv = FakeKV()
    kv.meta["k8s/core/cards"] = {"owner": "alex-script"}
    assert kv.existing_keys("secret/k8s/core/cards") is None
