import io
import json
import urllib.error

import pytest

from shipops import config, litellm


class FakeServer:
    def __init__(self):
        self.keys, self.calls = [], []

    def __call__(self, req, timeout=0):
        body = json.loads(req.data) if req.data else None
        self.calls.append((req.get_method(), req.full_url, body, req.headers.get("Authorization")))
        path = req.full_url.split("example", 1)[1]
        if path.startswith("/key/list"):
            alias = path.split("key_alias=")[1].split("&")[0]
            out = {"keys": [k for k in self.keys if k["key_alias"] == alias]}
        elif path == "/key/generate":
            self.keys.append({"key_alias": body["key_alias"], "token": "hash-" + body["key_alias"], "models": body["models"], "spend": 0})
            out = {"key": "sk-secret-value"}
        elif path == "/key/update":
            next(k for k in self.keys if k["token"] == body["key"])["models"] = body["models"]
            out = {}
        elif path == "/key/delete":
            self.keys = [k for k in self.keys if k["key_alias"] not in body["key_aliases"]]
            out = {}
        else:
            raise AssertionError(path)
        return io.BytesIO(json.dumps(out).encode())


def client(srv):
    return litellm.LiteLLM("https://llm.example", "svc-key", "team-1", opener=srv)


def test_lifecycle_by_alias_never_stores_key():
    srv = FakeServer()
    c = client(srv)
    assert c.create("gt8", ["m1", "m2"], max_budget=10) == "sk-secret-value"
    gen = [b for m, u, b, a in srv.calls if u.endswith("/key/generate")][0]
    assert gen["key_alias"] == "shipops-gt8" and gen["team_id"] == "team-1" and gen["models"] == ["m1", "m2"]
    assert all(a == "Bearer svc-key" for *_, a in srv.calls)
    with pytest.raises(litellm.LiteLLMError):
        c.create("gt8", ["m1"])                       # one key per project
    c.update_models("gt8", ["m1"])
    assert c.usage("gt8")["models"] == ["m1"] and "sk-" not in json.dumps(c.usage("gt8"))
    assert c.delete("gt8") is True and c.delete("gt8") is False


def test_allowed_models_sensitive_is_local_only():
    s = config.Settings(raw={"llm": {"models": ["local", "cloud"], "local_models": ["local"]}}, path="x")
    assert litellm.allowed_models(s) == ["local", "cloud"]
    assert litellm.allowed_models(s, sensitive=True) == ["local"]
    with pytest.raises(ValueError):
        litellm.allowed_models(s, "cloud", sensitive=True)


def test_http_error_does_not_echo_body():
    def boom(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b"forbidden"))
    with pytest.raises(litellm.LiteLLMError) as e:
        litellm.LiteLLM("https://llm.example", "svc-key", "t", opener=boom).create("gt8", ["m"])
    assert "svc-key" not in str(e.value)


def test_alias_rejects_bad_names():
    with pytest.raises(ValueError):
        litellm.alias("Bad;rm -rf")
