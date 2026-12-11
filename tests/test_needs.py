"""needs: validation, storage policy (use -> tier + volume speed), implied flows, diffs and refusals."""
import pytest

from shipops import needs

SURVIVAL = {"runtime": {"kind": "vm", "vcpu": 8, "memory_gib": 16, "disk_gib": 100},
            "storage": [{"name": "content", "size_gib": 800, "use": "content"}, {"name": "db", "size_gib": 20, "use": "database"}],
            "network": [{"from": "lan", "port": 8080}],
            "route": {"name": "nomad", "port": 8080, "lan_only": True}, "llm": {"models": "local"}}


def test_resolve_survival_policy_and_implied_flows():
    items = {(i.kind, i.key): i for i in needs.resolve(SURVIVAL)}
    c, db = items[("storage", "content")], items[("storage", "db")]
    assert (c.get("tier"), c.get("speed"), c.get("backup")) == ("nfs", "bulk", "none")
    assert (db.get("tier"), db.get("speed"), db.get("backup")) == ("local-disk", "fast", "standard")   # VM: DB on its own disk
    assert ("flow", "out:storage") in items and ("flow", "out:llm") in items and ("flow", "in:lan:8080") in items
    assert sum(1 for k in items if k[0] == "flow") == 3                                              # route reused the declared flow


def test_k8s_database_goes_to_iscsi_and_settings_override():
    k = {"runtime": {"kind": "k8s"}, "storage": [{"name": "pg", "size_gib": 10, "use": "database"}]}
    assert needs.resolve(k)[1].get("tier") == "iscsi"

    class S:
        def get(self, key, d=None):
            return {"needs.storage.policy": {"vm": {"content": ["nfs", "fast"]}}}.get(key, d)
    i = needs.resolve({"storage": [{"name": "c", "size_gib": 5, "use": "content"}]}, S())
    assert i[0].get("speed") == "fast"


@pytest.mark.parametrize("raw,msg", [
    ({"storage": [{"name": "db", "size_gib": 5, "use": "database", "tier": "nfs"}]}, "never goes on NFS"),
    ({"storage": [{"name": "Bad", "size_gib": 5, "use": "files"}]}, "lowercase"),
    ({"storage": [{"name": "x", "size_gib": 5, "use": "pictures"}]}, "use must be"),
    ({"runtime": {"kind": "lambda"}}, "runtime kind"),
    ({"network": [{"to": "anywhere"}]}, "host:port or \\*:port"),
    ({"databases": []}, "unknown needs"),
])
def test_refusals(raw, msg):
    with pytest.raises(needs.NeedsError, match=msg):
        needs.resolve(raw)


def test_diff_grow_add_remove_and_refuse_shrink():
    old = needs.resolve(SURVIVAL)
    grown = dict(SURVIVAL, storage=[{"name": "content", "size_gib": 1050, "use": "content"}], route=None)
    plan = needs.diff(old, needs.resolve(grown))
    lines = "\n".join(plan.lines())
    assert "~ storage content: 1050 GiB" in lines and "(was: 800 GiB" in lines
    assert "- storage db" in lines and "storage only on retire" in lines and "- route: nomad" in lines
    assert not needs.shrink_problems(plan)
    shrunk = needs.diff(old, needs.resolve(dict(SURVIVAL, storage=[{"name": "content", "size_gib": 100, "use": "content"}])))
    assert any("would shrink" in p for p in needs.shrink_problems(shrunk))
    assert needs.diff(old, needs.resolve(SURVIVAL)).empty()


def test_route_list_and_internet_egress():
    raw = {"runtime": {"kind": "vm"}, "network": [{"to": "*:443"}, {"to": "internet:80"}],
           "route": [{"name": "nomad", "port": 8080}, {"name": "library", "port": 8090}]}
    items = {(i.kind, i.key): i for i in needs.resolve(raw)}
    assert ("route", "nomad") in items and ("route", "library") in items
    assert items[("flow", "out:internet:443")].get("dst") == "internet" and ("flow", "out:internet:80") in items
    assert ("flow", "in:lan:8080") in items and ("flow", "in:lan:8090") in items


def test_vm_backup_on_by_default_opt_out_only():
    on = {(i.kind, i.key): i for i in needs.resolve({"runtime": {"kind": "vm"}})}
    assert on[("backup", "vm")].get("on") is True and "standard VM policy" in on[("backup", "vm")].describe()
    off = {(i.kind, i.key): i for i in needs.resolve({"runtime": {"kind": "vm", "backup": False}})}
    assert off[("backup", "vm")].get("on") is False
    assert not any(i.kind == "backup" for i in needs.resolve({"runtime": {"kind": "k8s"}}))   # k8s: volume backup tiers
    with pytest.raises(needs.NeedsError, match="true or false"):
        needs.resolve({"runtime": {"kind": "vm", "backup": "gold"}})


class T:
    def get(self, k, d=None):
        return {"deploy.targets": {"this-vm": {"kind": "vm"}, "core": {"kind": "k8s"}, "lab": {"kind": "docker-host"}},
                "deploy.default": "core"}.get(k, d)


def test_runtime_target_from_settings():
    rt = lambda raw: next(i for i in needs.resolve(raw, T()) if i.kind == "runtime")   # noqa: E731
    assert (rt({"runtime": {"target": "this-vm"}}).get("kind"), rt({"runtime": {"target": "this-vm"}}).get("target")) == ("vm", "this-vm")
    assert rt({"runtime": {"target": "lab"}}).get("kind") == "docker"
    assert rt({"runtime": {"vcpu": 2}}).get("target") == "core"                  # default target
    assert "core (k8s)" in rt({"runtime": {"vcpu": 2}}).describe()
    with pytest.raises(needs.NeedsError, match="one of this-vm, core, lab"):
        needs.resolve({"runtime": {"target": "mars"}}, T())
