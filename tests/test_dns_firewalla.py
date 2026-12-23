from shipops import dns


def devs(*rows):
    return [dict(zip(("id", "ip", "name", "online"), r), macVendor="Nutanix") for r in rows]


def test_renames_live_project_by_address():
    plan = dns.firewalla_plan([{"name": "garden", "ip": "198.18.3.199", "state": "active"}],
                              devs(("AA", "198.18.3.199", "Nutanix", True)))
    assert plan == [("AA", "Nutanix", "garden")]


def test_unchanged_when_name_matches_and_unknown_address_skipped():
    projects = [{"name": "garden", "ip": "198.18.3.199"}, {"name": "ghost", "ip": "198.18.4.250"}]
    assert dns.firewalla_plan(projects, devs(("AA", "198.18.3.199", "garden", True))) == []


def test_online_device_wins_over_stale_entry_with_same_address():
    plan = dns.firewalla_plan([{"name": "bookclub", "ip": "198.18.4.96"}],
                              devs(("OLD", "198.18.4.96", "", False), ("NEW", "198.18.4.96", "Nutanix", True)))
    assert plan == [("NEW", "Nutanix", "bookclub")]


def test_retired_project_renamed_only_while_it_still_has_the_name():
    projects = [{"name": "cookbook", "ip": "198.18.4.50", "state": "retired"}]
    assert dns.firewalla_plan(projects, devs(("AA", "198.18.4.50", "cookbook", True))) == \
        [("AA", "cookbook", "cookbook-retired")]
    assert dns.firewalla_plan(projects, devs(("AA", "198.18.4.50", "someone-else", True))) == []


def test_name_capped_at_32_and_bad_names_ignored():
    long = "a" * 40
    plan = dns.firewalla_plan([{"name": long, "ip": "198.18.4.7"}, {"name": "Bad_Name", "ip": "198.18.4.8"}],
                              devs(("A", "198.18.4.7", "", True), ("B", "198.18.4.8", "", True)))
    assert plan == [("A", "", "a" * 32)]


def test_a_chosen_name_is_kept_adopted_vm():
    # 18 Nov: adopted work VMs acme-central / sdkfactory were renamed to their project names - never again
    projects = [{"name": "acme", "ip": "198.18.5.174"}, {"name": "wheel-forge", "ip": "198.18.3.192"}]
    assert dns.firewalla_plan(projects, devs(("A", "198.18.5.174", "acme-central", True),
                                             ("B", "198.18.3.192", "sdkfactory", True))) == []


class Settings:
    def __init__(self, raw): self.raw = raw
    def get(self, k, d=None):
        node = self.raw
        for p in k.split("."):
            if not isinstance(node, dict) or p not in node:
                return d
            node = node[p]
        return node
    def secret(self, ref): return "tok"


class Reg:
    def __init__(self, rows): self.rows = rows
    def all(self): return self.rows


def test_sync_patches_through_the_api_one_by_one():
    calls = []

    def http(method, path, body):
        calls.append((method, path, body))
        return devs(("AA", "198.18.3.199", "Nutanix", True)) if method == "GET" else {}
    s = Settings({"dns": {"provider": "firewalla-api", "domain": "lan",
                          "firewalla": {"api_domain": "x.firewalla.net", "box": "B", "token": "env:T"}}})
    out = dns.sync(s, Reg([{"name": "garden", "ip": "198.18.3.199"}]), http=http)
    assert out == "renamed Nutanix -> garden"
    assert calls[1] == ("PATCH", "/v2/boxes/B/devices/AA", {"name": "garden"})
    assert dns.sync(s, Reg([{"name": "garden", "ip": "198.18.3.199"}]),
                    http=lambda m, p, b: devs(("AA", "198.18.3.199", "garden", True))) == "unchanged"
