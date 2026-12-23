"""Which idle project VMs are powered off at night (controller.decide_nightly), and what counts as work."""
import types

import pytest

from shipops import cli, controller as c, registry, servermenu, steward

NOW, DAY = 1_800_000_000.0, 86400
POL = c.Policy()


def vm(days, probe=None, **kw):
    return c.VmState("demo", "ON", 1, 2, 1, 4, last_activity=NOW - days * DAY, probe=probe or c.Probe(), **kw)


def test_off_after_three_idle_days_and_not_before():
    assert c.decide_nightly(vm(2.9), NOW, POL) == []
    assert c.decide_nightly(vm(3.1), NOW, POL) == ["power-off"]


def test_a_vm_that_serves_something_or_cannot_be_looked_at_stays_on():
    assert c.decide_nightly(vm(30, keep_on=True), NOW, POL) == []
    assert c.decide_nightly(vm(30, c.Probe(containers=1)), NOW, POL) == []
    unseen = vm(30)
    unseen.probe = None
    assert c.decide_nightly(unseen, NOW, POL) == []
    assert c.serves({"provides": {"x": {}}}) and c.serves({"routes": {"_tiles": ["a"]}}) and c.serves({"serving": True})
    assert not c.serves({"routes": {}, "services": {"x": {}}})             # using another project's service is not serving


def test_a_commit_counts_as_work_a_git_status_does_not():
    assert c.decide_nightly(vm(30, c.Probe(last_index=NOW)), NOW, POL) == ["power-off"]
    assert c.decide_nightly(vm(30, c.Probe(last_commit=NOW - DAY)), NOW, POL) == []


def test_used_tokens_count_as_work():
    quiet = c.Probe(load=0.1, agent="claude", tokens=500, has_tokens=True)
    assert c.worked(quiet, {"tokens": 400}, POL)
    assert not c.worked(quiet, {"tokens": 500}, POL) and not c.worked(quiet, {}, POL) and not c.worked(None, {"tokens": 1}, POL)


def test_the_probe_reports_containers():
    assert c.parse_probe('{"load":0.1,"containers":2}').containers == 2 and c.parse_probe('{"load":0.1}').containers == 0


class Prism:
    def __init__(self):
        self.off, self.gib = [], 2

    def get_vm(self, ext):
        return {"powerState": "ON", "numSockets": 1, "memorySizeBytes": self.gib * 1024 ** 3}, "etag"

    def shutdown(self, ext):
        if ext == "bad":
            raise RuntimeError("no guest tools")
        self.off.append(ext)

    def power(self, ext, action):
        pass


def lab(tmp_path, monkeypatch):
    reg, prism = registry.Registry(tmp_path / "r.db"), Prism()
    for name, ext in (("bad", "bad"), ("old", "vm-old"), ("tile", "vm-tile")):
        reg.create(name, owner="personal", harness="claude", size="xs", state="active", vm_ext_id=ext)
    reg.update("tile", extra={"routes": {"_tiles": ["Tile"]}})
    reg.db.execute("UPDATE projects SET created = created - 40 * 86400")
    settings = types.SimpleNamespace(get=lambda k, d=None: d, sizes=lambda: {
        "floor": {"vcpu": 1, "memory_gib": 2}, "xs": {"vcpu": 1, "memory_gib": 4}, "s": {"vcpu": 2, "memory_gib": 4},
        "m": {"vcpu": 4, "memory_gib": 8}})
    monkeypatch.setattr(cli, "prism", lambda s: prism)
    monkeypatch.setattr(cli, "live_allowed", lambda a, s: True)
    monkeypatch.setattr(cli.session, "ssh", lambda *a, **k: '{"load":0.0,"cpus":1}')
    return reg, prism, settings


def test_nightly_powers_off_a_vm_without_recorded_activity(tmp_path, monkeypatch):
    """`updated` changes at every tick: eight VMs without `last_activity` were never idle (23 Dec 2026)."""
    reg, prism, settings = lab(tmp_path, monkeypatch)
    cli.cmd_controller(types.SimpleNamespace(mode="nightly", yes=True), settings, reg)
    assert prism.off == ["vm-old"] and reg.get("old")["state"] == "cold" and reg.get("tile")["state"] == "active"
    cli.cmd_power(types.SimpleNamespace(name="old", cmd="start", yes=True), settings, reg)
    assert reg.get("old")["state"] == "active" and reg.get("old")["extra"]["last_activity"] > 0


def test_stop_idle_powers_off_now_and_does_nothing_else(tmp_path, monkeypatch):
    reg, prism, settings = lab(tmp_path, monkeypatch)
    reg.update("tile", extra={"routes": {}, "last_activity": cli.time.time() - 10 * 3600})     # idle for hours, not days
    prism.gib = 4                                            # above the floor: the nightly run would shrink it
    cli.cmd_power(types.SimpleNamespace(name=None, cmd="stop", idle=True), settings, reg)
    assert prism.off == ["vm-old"] and reg.get("tile")["state"] == "active"
    assert steward.needs_owner_word(["stop", "--idle"])
    for bad in (types.SimpleNamespace(name="old", cmd="stop", idle=True), types.SimpleNamespace(name=None, cmd="stop", idle=False)):
        with pytest.raises(SystemExit):
            cli.cmd_power(bad, settings, reg)


def test_the_menu_offers_to_start_a_vm_that_is_off():
    assert "is powered off (idle). Start it?" in servermenu.MENU_SCRIPT and 'shipops ops start "$name"' in servermenu.MENU_SCRIPT
