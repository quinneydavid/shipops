from shipops import needs, routes

INLINE = """spec:
  values:
    config:
          services.yaml: |
            - Media:
              - Plex:
                  href: https://plex.example
            - AI & Agents:
              - Bot:
                  href: https://bot.example

            - Home:
              - HA:
                  href: https://ha.example
          widgets.yaml: |
            - x: 1
"""


def test_tiles_from_routes_and_links():
    t = routes.tiles("survival", [{"name": "nomad", "port": 8080, "tile": {"title": "NOMAD", "health": "/api/health", "icon": "mdi-compass-rose"}},
                                  {"name": "hidden", "port": 1, "homepage": False}],
                     [{"title": "Khan Academy", "port": "8310"}], "example.internal", "Offline server", "survival.example.internal")
    assert [x["title"] for x in t] == ["NOMAD", "Khan Academy"]
    assert t[0]["href"] == "https://nomad.example.internal" and t[0]["monitor"] == "https://nomad.example.internal/api/health"
    assert t[1]["monitor"] is None and t[1]["description"] == "Offline server" and t[1]["href"] == "http://survival.example.internal:8310"


def test_add_tiles_to_existing_group_inline_and_idempotent():
    items = [{"title": "NOMAD", "href": "https://n.example", "description": "Maps: AI chat", "icon": "mdi-x", "monitor": "https://n.example"}]
    out = routes.add_tiles(INLINE, "AI & Agents", items)
    lines = out.split("\n")
    i = lines.index("              - NOMAD:")
    assert lines[i - 1].strip() == "href: https://bot.example"          # after the group's last tile, before the blank
    assert '"Maps: AI chat"' in out and "siteMonitor: https://n.example" in out
    assert "widgets.yaml" in out and routes.add_tiles(out, "AI & Agents", items) == out


def test_add_tiles_creates_group():
    out = routes.add_tiles(INLINE, "Projects", [{"title": "A", "href": "https://a", "description": "d", "icon": "i", "monitor": None}])
    assert out.split("\n")[4:7] == ["            - Projects:", "              - A:", "                  icon: i"]
    assert "siteMonitor" not in out.split("- Media:")[0]


def test_needs_links_and_tile_fields():
    import pytest
    from shipops import config
    st = config.Settings({})
    items = needs.resolve({"runtime": {"kind": "vm"}, "route": [{"name": "nomad", "port": 8080, "title": "NOMAD"}],
                           "links": [{"title": "Kolibri", "port": 8310}]}, st)
    items = getattr(items, "items", items)
    assert any(i.kind == "link" and i.get("port") == "8310" for i in items)
    assert next(i for i in items if i.kind == "route").get("tile") == {"title": "NOMAD"}
    with pytest.raises(needs.NeedsError, match="links entries"):
        needs.resolve({"runtime": {"kind": "vm"}, "links": [{"title": "bad"}]}, st)


def test_public_routes_only_for_kubernetes():
    import pytest
    from shipops import config
    st = config.Settings({"deploy": {"targets": {"this-vm": {"kind": "vm"}, "core": {"kind": "k8s"}}, "default": "this-vm"}})
    with pytest.raises(needs.NeedsError, match="internal only"):
        needs.resolve({"runtime": {"target": "this-vm"}, "route": [{"name": "web", "port": 80, "public": True}]}, st)
    items = needs.resolve({"runtime": {"target": "core"}, "route": [{"name": "web", "port": 80, "public": True}]}, st)
    r = next(i for i in getattr(items, "items", items) if i.kind == "route")
    assert r.get("lan_only") is False and tuple(r.get("login")) == ("admin",)


def test_merge_refused_outside_project_paths():
    import time
    from shipops import guard
    base = dict(project="home-assistant", repo="infra-repo", number=9, shown_sha="a" * 40,
                pr={"head": {"ref": "shipops/home-assistant/x", "sha": "a" * 40}, "state": "open"},
                checks=[{"state": "success", "name": "ci"}], prompts=[{"ts": time.time(), "text": "merge 9"}],
                project_repo="infra-repo", paths=("stacks/home-assistant/", "hack/ha-*"))
    ok = guard.check_merge(guard.MergeFacts(**base, files=("stacks/home-assistant/config/a.yaml", "hack/ha-deploy")))
    assert not [p for p in ok if "outside" in p]
    bad = guard.check_merge(guard.MergeFacts(**base, files=("stacks/home-assistant/x.yaml", "foundation/vault/policies.tf")))
    assert any("foundation/vault/policies.tf" in p for p in bad)
