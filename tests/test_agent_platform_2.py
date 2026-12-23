"""Gaps 3, 5, 6, 8: needs vocabulary, overview, ssh config, requests."""
import json
import time

import pytest

from shipops import apply, config, connections, gate, needs, overview, registry, requests, scope, sshconfig
from tests.test_agent_platform import FILES, shop_scope


@pytest.fixture
def reg(tmp_path):
    r = registry.Registry(tmp_path / "r.db")
    r.create("shop", repo="example-org/shop", ip="192.0.2.5", state="active")
    return r


# --- needs vocabulary ---------------------------------------------------------------------------------------------------

def test_needs_extended_vocabulary_resolves():
    raw = {"runtime": {"target": "k8s-main"}, "gpu": {"priority": "high"},
           "models": ["bge-m3", {"name": "org/m", "kind": "other", "source": "https://huggingface.co/org/m", "size_gib": 8}],
           "connections": [{"allow_from": "blog", "port": 8080}, {"allow_to": "ns:ai", "port": 4000}, {"allow_from": "lan", "port": 22}],
           "integrations": [{"service": "iptv", "channel": "Shop TV"}], "requests": ["a read-only share of the photo library"]}
    s = config.Settings(raw={"deploy": {"targets": {"k8s-main": {"kind": "k8s"}}}, "needs": {"integrations": {"iptv": {}}}})
    items = needs.resolve(raw, s)
    kinds = sorted({i.kind for i in items})
    assert {"gpu", "model", "connection", "integration", "request"} <= set(kinds)
    g = next(i for i in items if i.kind == "gpu")
    assert g.get("priority") == "high" and g.get("runtime") == "k8s"
    lines = needs.diff([], items).lines()
    assert any("connection: blog -> this app :8080/TCP" in ln for ln in lines)
    assert any("request to the owner: a read-only share" in ln for ln in lines)
    # stable across a JSON round trip (no spurious "changed" lines on every PR)
    assert needs.diff(needs.from_json(json.loads(json.dumps(needs.to_json(items)))), items).empty()


@pytest.mark.parametrize("raw,needle", [
    ({"gpu": {"priority": "urgent"}}, "gpu priority"),
    ({"models": [{"name": "x", "kind": "video"}]}, "kind one of"),
    ({"connections": [{"allow_from": "a", "allow_to": "b"}]}, "allow_from: X} or {allow_to"),
    ({"connections": [{"allow_to": "Bad Name!"}]}, "a project name"),
    ({"integrations": [{"service": "Fax Machine"}]}, "integration 'Fax Machine'"),
    ({"requests": ["no"]}, "requests: each a sentence"),
])
def test_needs_extended_refusals(raw, needle):
    s = config.Settings(raw={"needs": {"integrations": {"iptv": {}}}})
    with pytest.raises(needs.NeedsError, match=needle.replace("{", "\\{").replace("}", "\\}").replace("!", ".")):
        needs.resolve(raw, s)


def test_connections_are_additive_cilium_policies():
    blog = scope.derive("blog", FILES, ["kubernetes/apps/core/blog"])
    text, problems = connections.manifests("shop", shop_scope(), [
        {"direction": "from", "target": "blog", "port": 8080, "protocol": "TCP"},
        {"direction": "to", "target": "ns:ai", "port": 4000, "protocol": "TCP"},
        {"direction": "from", "target": "ghost", "port": None, "protocol": "TCP"}], {"blog": blog})
    import yaml
    docs = list(yaml.safe_load_all(text))
    assert problems == ["connection from ghost: unknown project or namespace"]
    assert all(d["spec"]["enableDefaultDeny"] == {"ingress": False, "egress": False} for d in docs)
    frm = next(d for d in docs if d["metadata"]["name"] == "shipops-shop-from-blog")
    assert frm["metadata"]["namespace"] == "shared"
    assert frm["spec"]["endpointSelector"]["matchExpressions"][0]["values"] == ["shop"]     # shared ns: own pods only
    assert frm["spec"]["ingress"][0]["fromEndpoints"] == [{"matchLabels": {"k8s:io.kubernetes.pod.namespace": "blog"}}]
    assert {d["metadata"]["name"] for d in docs} == {"shipops-shop-from-blog", "shipops-shop-to-ns-ai", "shipops-shop-in-ns-ai"}
    assert connections.in_cluster("ns:ai") and not connections.in_cluster("lan") and not connections.in_cluster("192.0.2.0/24")


def test_extended_steps_file_requests_once_and_record_gpu(reg):
    s = config.Settings(raw={"needs": {"gpu": {"priority_classes": {"high": "gpu-high"}, "runtime_class": "nvidia"},
                                       "integrations": {"iptv": {"note": "the IPTV bot adds channels"}}},
                             "llm": {"models": ["bge-m3"]}})
    wanted = needs.resolve({"runtime": {"kind": "k8s"}, "gpu": {"priority": "high"}, "models": ["bge-m3", {"name": "org/m", "kind": "other"}],
                            "connections": [{"allow_from": "lan", "port": 22}], "integrations": [{"service": "iptv", "channel": "Shop"}],
                            "requests": ["a read-only share of the photo library"]}, s)
    steps = apply.extended_steps(s, reg, reg.get("shop"), wanted, None)
    by = {(st.name, st.how) for st in steps}
    assert ("gpu", "auto") in by and ("model", "manual") in by and ("model", "request") in by
    assert ("connection", "request") in by and ("integration", "request") in by and ("request", "request") in by
    assert apply.run(steps, yes=True, allow_downtime=False, out=lambda *_: None) == 0
    assert reg.get("shop")["extra"]["gpu"]["priority_class"] == "gpu-high"
    rows = reg.requests("shop")
    assert {r["kind"] for r in rows} == {"model", "network", "integration", "other"}
    assert next(r for r in rows if r["kind"] == "other")["for_whom"] == "owner"
    again = apply.extended_steps(s, reg, reg.get("shop"), wanted, None)          # second run: nothing new filed
    apply.run(again, yes=True, allow_downtime=False, out=lambda *_: None)
    assert len(reg.requests("shop")) == len(rows)


# --- requests -----------------------------------------------------------------------------------------------------------

def test_request_through_gate_and_done_tells_the_vm(reg):
    s = config.Settings(raw={"git": {"org": "example-org"}})
    body = json.dumps({"kind": "model", "what": "download whisper-large-v3 to the model store", "why": "speech to text for notes"})
    out = gate.handle("shop", "request", s, reg, stdin_text=body)
    assert out["ok"] and out["id"] == 1
    assert "whisper" in gate.handle("shop", "requests", s, reg)["text"]
    bad = gate.handle("shop", "request", s, reg, stdin_text=json.dumps({"kind": "model", "what": "x", "why": "y"}))
    assert not bad["ok"]
    secret = gate.handle("shop", "request", s, reg, stdin_text=json.dumps({"kind": "other", "what": "use this key please",
                                                                          "why": "ghp_" + "a" * 30}))
    assert not secret["ok"] and "secret" in secret["error"]
    told = []
    requests.finish(reg, 1, "done", "in /models/whisper", "opsbot", notify=lambda p, t: told.append((p, t)))
    assert reg.request_get(1)["state"] == "done" and told[0][0] == "shop" and "is done: in /models/whisper" in told[0][1]
    with pytest.raises(requests.RequestError):
        requests.finish(reg, 1, "rejected", "", "opsbot")                      # a rejection needs a reason


def test_request_dedupe_by_key(reg):
    a = reg.request_add("shop", "model", "m", key="needs:model:m")
    b = reg.request_add("shop", "model", "m", key="needs:model:m")
    assert a == (1, True) and b == (1, False)


# --- overview -----------------------------------------------------------------------------------------------------------

class GH:
    org = "example-org"

    def __init__(self, prs):
        self.prs = prs

    def api(self, method, path, body=None):
        repo = path.split("/")[3]
        return self.prs.get(repo, [])

    def checks(self, repo, sha):
        return {"g": [{"name": "ci", "state": "success"}], "r": [{"name": "ci", "state": "failure"}]}.get(sha, [])


def test_overview_collects_prs_release_requests(reg):
    s = config.Settings(raw={"git": {"lab_repos": ["gitops"]}})
    reg.update("shop", extra={"release": {"version": "1.2.0", "state": "pr-open", "pr": 9, "deploy_repo": "gitops"},
                              "needs_pending": [{"name": "vm.network", "what": "move to serve", "how": "downtime"}]})
    reg.request_add("shop", "model", "download a model", "why", for_whom="operator")
    gh = GH({"shop": [{"number": 3, "title": "feat", "head": {"ref": "shipops/shop/feat", "sha": "g"}}],
             "gitops": [{"number": 9, "title": "deploy", "head": {"ref": "shipops/shop/release-1.2.0", "sha": "r"}},
                        {"number": 10, "title": "other app", "head": {"ref": "shipops/other/x", "sha": "g"}}]})
    live = lambda: {"ok": True, "workloads": [{"images": ["reg/team/shop:1.1.0@sha256:" + "a" * 64]}], "pods": [], "flux": []}  # noqa: E731
    ov = overview.collect(s, reg, reg.get("shop"), gh, gh, observe_fn=live)
    assert [(p["repo"], p["number"], p["ci"]) for p in ov["prs"]] == [("shop", 3, "passed"), ("gitops", 9, "failed")]
    assert ov["live"]["versions"] == ["shop 1.1.0"] and ov["live"]["health"] == "ok"
    assert overview.next_command(ov) == "merge 3"
    t = overview.text(ov)
    assert "gitops#9 deploy [CI RED (ci)" in t and "Last release: 1.2.0 (pr-open)" in t and "download a model" in t
    assert "move to serve" in t and "merge 3" in t


def test_ci_state():
    assert overview.ci_state([]) == "none"
    assert overview.ci_state([{"state": "success"}, {"state": "skipped"}]) == "passed"
    assert overview.ci_state([{"state": "in_progress"}]) == "running"
    assert overview.ci_state([{"state": "success"}, {"state": "failure"}]) == "failed"


# --- ssh config for the owner's laptop -----------------------------------------------------------------------------------

def test_ssh_config_snippet(tmp_path):
    kh = tmp_path / "kh"
    kh.write_text("|1|hashed= ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExample\n192.0.2.5 ecdsa-sha2-nistp256 AAAAE2Vj\n")
    keys = sshconfig.host_keys("shop", "192.0.2.5", known_hosts=kh)
    assert keys == ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExample", "ecdsa-sha2-nistp256 AAAAE2Vj"]
    text = sshconfig.snippet("shop", {"ip": "192.0.2.5", "extra": {}}, config.Settings(raw={"dns": {"domain": "example.internal"}}), keys)
    assert "Host shop\n  HostName shop.example.internal\n  User dev\n  HostKeyAlias shipops-shop" in text
    assert "shipops-shop ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExample" in text and "StrictHostKeyChecking yes" in text
    none = sshconfig.snippet("shop", {"ip": "192.0.2.5", "extra": {"ssh_user": "alex"}}, None, [])
    assert "HostName 192.0.2.5" in none and "User alex" in none and "accept-new" in none


def test_dashboard_requests_ssh_config_and_needs_you(tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from shipops import context, dashboard
    main = tmp_path / "shipops.yaml"
    main.write_text("git:\n  org: my-org\ndns:\n  domain: example.internal\n")
    monkeypatch.setattr(config, "DEFAULT_PATHS", [str(main)])
    r = registry.Registry(tmp_path / "r.db")
    r.create("shop", repo="my-org/shop", ip="192.0.2.5", state="active")
    rid, _ = r.request_add("shop", "model", "download a model", "for speech")
    told = []
    monkeypatch.setattr(context, "notify", lambda s, reg, p, t, ssh=None: told.append(t) or True)
    monkeypatch.setattr(sshconfig, "host_keys", lambda name, ip, **k: ["ssh-ed25519 AAAAC3Nza"])
    c = TestClient(dashboard.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: None))
    proj = c.get("/api/projects").json()
    assert proj["projects"][0]["requests"][0]["what"] == "download a model"
    cfg = c.get("/api/projects/shop/ssh-config")
    assert cfg.status_code == 200 and "HostName shop.example.internal" in cfg.text and "attachment" in cfg.headers["content-disposition"]
    tok = proj["csrf"]
    url = f"/api/requests/{rid}"
    assert c.post(url, json={"state": "done"}, headers={"origin": "http://evil", "x-shipops-token": tok}).status_code == 403
    ok = c.post(url, json={"state": "done", "note": "in the store"}, headers={"origin": "http://testserver", "x-shipops-token": tok})
    assert ok.status_code == 200 and r.request_get(rid)["state"] == "done" and "is done: in the store" in told[0]


def test_change_pushes_full_context(reg, monkeypatch):
    from shipops import cli, context
    calls = []
    monkeypatch.setattr(context, "sync", lambda s, r, names=None, gh=None, out=None, **k: calls.append(names) or [{"name": "shop", "ok": True, "detail": "context abc"}])
    assert cli.push_context(config.Settings(raw={}), reg, "shop") and calls == [["shop"]]
    monkeypatch.setattr(context, "sync", lambda *a, **k: [])
    guided = []
    monkeypatch.setattr("shipops.vmtools.install_guide", lambda host, ssh, public=True, extra="": guided.append(host))
    monkeypatch.setattr("shipops.vmtools.is_public", lambda p: True)
    assert not cli.push_context(config.Settings(raw={}), reg, "shop") and guided == ["shop"]


def test_connections_use_cilium_toports_and_merge_ports_per_peer():
    """Cilium rules take ports only under toPorts (a bare `ports` is invalid), and two connections from the same peer
    share one policy name, so their ports must end up in one rule (found live: the second port was dropped)."""
    import yaml
    text, problems = connections.manifests("shop", shop_scope(), [
        {"direction": "from", "target": "ns:iptv", "port": 8750, "protocol": "TCP"},
        {"direction": "from", "target": "ns:iptv", "port": 8740, "protocol": "TCP"},
        {"direction": "to", "target": "ns:ai", "port": None, "protocol": "TCP"}], {})
    assert problems == []
    docs = list(yaml.safe_load_all(text))
    for d in docs:
        for rule in d["spec"].get("ingress", []) + d["spec"].get("egress", []):
            assert "ports" not in rule
    frm = next(d for d in docs if d["metadata"]["name"] == "shipops-shop-from-ns-iptv")
    assert frm["spec"]["ingress"][0]["toPorts"] == [{"ports": [{"port": "8750", "protocol": "TCP"}, {"port": "8740", "protocol": "TCP"}]}]
    to = next(d for d in docs if d["metadata"]["name"] == "shipops-shop-to-ns-ai")
    assert "toPorts" not in to["spec"]["egress"][0]                                   # no port = every port


def test_requests_name_who_handles_them_and_whether_they_are_around(reg):
    s = config.Settings(raw={"git": {"org": "example-org"}})
    body = json.dumps({"kind": "integration", "what": "point the channel at the TS stream", "why": "Plex cannot tune it",
                       "change": "stream 1: url .../stream.m3u8 -> .../stream.ts"})
    out = gate.handle("shop", "request", s, reg, stdin_text=body)
    assert "for the lab operator (has not answered a request yet)" in out["next"]
    assert "show them the exact change" in out["next"]                             # nobody around: the owner can do it
    op = gate.handle("shop", "requests", s, reg)["operator"]
    assert op["hint"] == "say who handles requests, where it runs and what it can do in Settings > Requests" and not op["around"]
    reg.audit("shipops", "request-done", "shop", id=9)                             # ShipOps itself, the dashboard owner:
    reg.audit("dashboard:alex", "request-done", "shop", id=9)                     # not signs of the operator
    assert reg.operator_seen() is None
    requests.finish(reg, 1, "taken", "", "opsbot")
    named = config.Settings(raw={"git": {"org": "example-org"}, "requests": {"operator_name": "Ops Bot on the lab host"}})
    txt = gate.handle("shop", "requests", named, reg)["text"]
    assert "(for Ops Bot on the lab host, last seen 0 min ago)" in txt and "operator)" not in txt
    other = json.dumps({"kind": "other", "what": "a TestFlight invite for the tester", "why": "beta testing of the app"})
    out2 = gate.handle("shop", "request", named, reg, stdin_text=other)
    assert out2["next"].startswith("request #2 filed for Ops Bot on the lab host (last seen 0 min ago)")
    assert "show them the exact change" not in out2["next"]


def test_operator_info_ages_and_owner_requests():
    op = requests.operator_info("", (1000.0, "gate-cli:opsbot"), 1000.0 + 3 * 86400)
    assert op["status"] == "last seen 3 days ago" and not op["around"] and op["name"] == "opsbot (the lab operator)"
    assert requests.operator_info("ops", (0.0, "x"), 2 * 3600)["status"] == "last seen 2 h ago"
    assert requests.who_text({"for_whom": "owner"}, op) == "you (owner)"


def test_taken_request_without_update_goes_back_to_open(reg, monkeypatch):
    s = config.Settings(raw={})
    rid, _ = reg.request_add("shop", "lab-change", "build the image for 1.2.0")
    requests.finish(reg, rid, "taken", "", "operator-bot")
    now = time.time()
    assert requests.expire_taken(s, reg, now + 3600) == []                       # 1 h: still taken
    monkeypatch.setattr(registry.time, "time", lambda: now + 1.5 * 3600)
    requests.note(reg, rid, "building", "operator-bot")                           # an update restarts the clock
    monkeypatch.undo()
    assert requests.expire_taken(s, reg, now + 2.5 * 3600) == []
    assert requests.expire_taken(s, reg, now + 5 * 3600) == [rid]
    r = reg.request_get(rid)
    assert r["state"] == "open" and "Last note: building" in r["note"]
    assert reg.operator_seen()[1] == "operator-bot"                              # reopening is not the operator's sign of life
    assert requests.expire_taken(config.Settings(raw={"requests": {"taken_hours": 0}}), reg, now + 99 * 3600) == []
    with pytest.raises(requests.RequestError):
        requests.note(reg, rid, "x", "operator-bot")                             # notes only on taken requests


def test_operator_named_from_its_actor_with_about_and_steward():
    op = requests.operator_info("", (1000.0, "opsbot"), 1000.0 + 7200, "", ["shipops"])
    assert op["name"] == "opsbot (the lab operator)" and "Settings > Requests" in op["hint"]
    t = requests.operator_text(op)
    assert "Requests go to opsbot (the lab operator), last seen 2 h ago." in t and "not set" in t and "steward (shipops VM)" in t
    op = requests.operator_info("Opsbot", (1000.0, "operator"), 1000.0, "an agent on the host: SSH to the builders")
    assert op["name"] == "Opsbot" and "hint" not in op and "About them: an agent" in requests.filed_text(3, op)
    assert requests.operator_info("", (1.0, "operator"), 2.0)["name"] == "the lab operator"


def test_steward_actions_are_not_the_operator(reg):
    rid, _ = reg.request_add("shop", "other", "x")
    reg.audit("steward:shipops", "request-note", "shop", id=rid)
    assert reg.operator_seen() is None


def test_steward_as_the_operator_counts_its_own_actions(reg):
    rid, _ = reg.request_add("shop", "other", "y")
    reg.audit("steward:shipops", "request-note", "shop", id=rid)
    s = config.Settings(raw={"gate": {"steward": ["shipops"]}, "requests": {"operator_name": "shipops"}})
    op = requests.operator_of(s, reg)
    assert op["name"] == "shipops" and op["around"] and op["stewards"] == []


def test_builder_runner_commands():
    from shipops import buildq
    assert buildq.runner_command({"kind": "apple"}, "status") == "cd ~/actions-runner && ./svc.sh status"
    assert buildq.runner_command({"kind": "apple", "runner": {"dir": "/opt/r"}}, "restart").startswith("cd /opt/r && ./svc.sh stop")
    assert "Restart-Service" in buildq.runner_command({"kind": "windows"}, "restart")
    import pytest
    with pytest.raises(buildq.BuildError):
        buildq.runner_command({"kind": "apple"}, "rm")


def test_handlers_take_requests_in_turn_then_the_owner(reg):
    s = config.Settings(raw={"requests": {"handlers": ["shipops", "labbot"]}})
    reg.audit("steward:shipops", "requests", None)
    reg.audit("gate-cli:labbot", "requests", None)
    reg.audit("shipops", "tick", None)                                        # ShipOps' own actions are not the steward's
    rid, _ = reg.request_add("shop", "lab-change", "restart the builder runner")
    now = time.time()
    assert requests.advance(s, reg, now) == [(rid, "shipops")]
    assert requests.advance(s, reg, now + 10 * 60) == []                      # its turn: 30 min
    assert requests.advance(s, reg, now + 31 * 60) == [(rid, "labbot")]
    r = reg.request_get(rid)
    assert requests.who_text(r) == "labbot"
    assert requests.advance(s, reg, now + 125 * 60) == [(rid, "owner")]      # nobody took it in 2 h
    r = reg.request_get(rid)
    assert r["state"] == "waiting-owner" and "nobody took it (shipops, labbot)" in r["note"]
    assert [x["id"] for x in requests.for_owner(reg.requests(states=requests.OPEN))] == [rid]
    assert 'shipops_request_oldest_open_seconds{for_whom="owner"}' in requests.metrics_text(reg.requests(), now + 126 * 60)
    # a handler that is not around is skipped at once
    seen = {"shipops": None, "labbot": now}
    assert requests.route({"state": "open", "handler": "", "created": now, "updated": now}, ["shipops", "labbot"], seen, now) == "labbot"


def test_pass_on_and_wait_for_the_owner(reg):
    s = config.Settings(raw={"requests": {"handlers": ["shipops", "labbot"]}})
    rid, _ = reg.request_add("shop", "access", "admin restart on the Mac")
    with pytest.raises(requests.RequestError):
        requests.pass_on(s, reg, rid, "", "steward:shipops")                 # always say why
    assert requests.pass_on(s, reg, rid, "needs admin on the Mac", "steward:shipops")["to"] == "labbot"
    r = reg.request_get(rid)
    assert r["state"] == "open" and r["handler"] == "labbot" and r["note"].startswith("passed on by shipops: needs admin")
    assert requests.pass_on(s, reg, rid, "no admin either", "gate-cli:labbot")["to"] == "owner"
    assert reg.request_get(rid)["state"] == "waiting-owner"
    rid2, _ = reg.request_add("shop", "other", "invite a tester")
    with pytest.raises(requests.RequestError):
        requests.finish(reg, rid2, "waiting-owner", "", "labbot")            # the owner is told exactly what to do
    requests.finish(reg, rid2, "waiting-owner", "pick the tester group in App Store Connect", "labbot")
    assert requests.expire_taken(s, reg, time.time() + 99 * 3600) == []      # waiting-owner never expires
    assert {x["id"] for x in requests.for_owner(reg.requests(states=requests.OPEN))} == {rid, rid2}


def test_operator_notes_reach_the_requests_they_are_about(reg):
    from shipops import notes
    with pytest.raises(requests.RequestError):
        notes.check("mac", "no kind in the topic")
    with pytest.raises(requests.RequestError):
        notes.check("builder:mac", "token ghp_" + "a" * 36)                  # never a secret
    topic, text_ = notes.check("Builder:Mac", "runner = on-demand VM orchestrator under user runner;  restart needs admin")
    nid = reg.note_add(topic, text_, "steward:shipops")
    reg.note_add("host:nas", "share writes go through the storage provider", "gate-cli:labbot")
    r = {"what": "Mac builder: Actions runner offline", "why": "jobs queued", "change": ""}
    hits = notes.matching(reg.notes(), r)
    assert [n["id"] for n in hits] == [nid] and "restart needs admin" in notes.text(hits)
    assert reg.note_rm(nid)["topic"] == "builder:mac" and reg.notes("builder:mac") == []


def test_steward_as_a_handler_is_not_described_as_an_extra(reg):
    s = config.Settings(raw={"gate": {"steward": ["shipops"]}, "requests": {"handlers": ["shipops", "labbot"]}})
    op = requests.operator_of(s, reg)
    assert op["name"] == "shipops, then labbot" and op["stewards"] == []
    assert "can take ShipOps changes too" not in requests.operator_text(op)


def test_handover_tells_a_project_handler(reg, monkeypatch):
    reg.create("shipops", owner="personal", harness="claude", model="opus", size="m", state="active", workdir="~", extra={})
    s = config.Settings(raw={"requests": {"handlers": ["shipops", "opsbot"]}})
    rid, _ = reg.request_add("shop", "other", "test the installer on a real server", change="deploy a VM")
    reg.audit("steward:shipops", "request-note", "shop", id=999)
    monkeypatch.setattr(requests, "seen_of", lambda reg_, hs: {h: time.time() for h in hs})
    told = []
    moved = requests.advance(s, reg, notify=lambda p, t: told.append((p, t)) or True)
    assert moved == [(rid, "shipops")] and told[0][0] == "shipops"
    assert f"request #{rid} from shop is yours" in told[0][1] and f"request-pass {rid}" in told[0][1]
    told.clear()
    out = requests.pass_on(s, reg, rid, "needs a cloud account", "steward:shipops", notify=lambda p, t: told.append(p) or True)
    assert out["to"] == "opsbot" and told == []          # opsbot is no ShipOps project: nothing to push to


def test_unchecked_ssh_says_why_instead_of_nothing(monkeypatch):
    from shipops import session

    class R:
        returncode, stdout, stderr = 255, "", "ssh: connect to host x port 22: Connection timed out"
    monkeypatch.setattr(session.subprocess, "run", lambda *a, **k: R())
    assert session.ssh("x", "true", check=False).startswith("[exit 255] ssh: connect to host x")


def test_adopted_vm_keeps_its_own_workdir():
    from shipops import session
    assert session.workdir_path("acme", "/home/david/projects/acme") == "/home/david/projects/acme"
    assert session.workdir_path("acme", "~/projects/acme") == "~/projects/acme"
    assert session.workdir_path("shop") == "~/shipops/shop"
    assert session.agent_command("acme", None, None, False, "/home/david/projects/acme").startswith("cd /home/david/projects/acme && claude")


def test_agent_running_sees_claude_by_its_version_title(monkeypatch):
    from shipops import session
    for title, want in (("2.1.42", True), ("claude", True), ("bash", False), ("node", True)):
        monkeypatch.setattr(session, "tmux", lambda *a, t=title: t + "\n")
        assert session.agent_running("h", "p") is want
