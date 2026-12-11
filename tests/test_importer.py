"""shipops import: GitOps scan, repo <-> deployment matching, the registry record, the CLI (no network)."""
import json
import subprocess
import textwrap
from pathlib import Path

from shipops import cli, importer
from shipops.registry import Registry


def write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(text))


def gitops(root: Path) -> Path:
    write(root, "clusters/core/apps.yaml", """
        apiVersion: kustomize.toolkit.fluxcd.io/v1
        kind: Kustomization
        metadata: {name: apps, namespace: flux-system}
        spec: {path: ./kubernetes/apps/core}
    """)
    write(root, "kubernetes/apps/core/kustomization.yaml", "resources: [shop, plain]\n")
    write(root, "kubernetes/apps/core/shop/kustomization.yaml", "resources: [hr.yaml, route.yaml]\n")
    write(root, "kubernetes/apps/core/shop/hr.yaml", """
        apiVersion: helm.toolkit.fluxcd.io/v2
        kind: HelmRelease
        metadata: {name: shop, namespace: retail}
        spec:
          values:
            controllers:
              api: {containers: {app: {image: {repository: registry.example.com/team/shop-api, tag: "1.0@sha256:ab"}}}}
              web: {containers: {app: {image: {repository: registry.example.com/team/shop-web, tag: "1.0"}}}}
    """)
    write(root, "kubernetes/apps/core/shop/route.yaml", """
        apiVersion: traefik.io/v1alpha1
        kind: IngressRoute
        metadata: {name: shop, namespace: retail}
        spec:
          routes:
            - match: Host(`shop.core.example.internal`) || Host(`shop.example.internal`)
    ---
        apiVersion: v1
        kind: Secret
        metadata: {name: nope}
        stringData: {image: registry.example.com/team/leak}
    """.replace("\n    ---", "\n---"))
    write(root, "kubernetes/apps/core/plain/kustomization.yaml", "resources: [app.yaml]\n")
    write(root, "kubernetes/apps/core/plain/app.yaml", """
        apiVersion: apps/v1
        kind: Deployment
        metadata: {name: cards}
        spec: {template: {spec: {containers: [{name: c, image: "registry.example.com/team/card-advisor:0.1"}]}}}
    """)
    write(root, "platform/tunnel.yaml", "ingress:\n  - hostname: shop.example.org\n  - service: http_status:404\n")
    return root


def test_image_helpers():
    assert importer.image_name("registry.example.com/team/shop-api:1.2@sha256:ff") == "shop-api"
    assert importer.image_name("busybox") == "busybox"
    assert importer.repository("registry.example.com:5000/team/x:1@sha256:ff") == "registry.example.com:5000/team/x"


def test_scan_gitops_groups_by_app_folder(tmp_path):
    deps, flux = importer.scan_gitops(gitops(tmp_path))
    by = {d.path: d for d in deps}
    shop = by["kubernetes/apps/core/shop"]
    assert shop.cluster == "core" and shop.helmreleases == [("retail", "shop")]
    assert {importer.image_name(i) for i in shop.images} == {"shop-api", "shop-web"}     # Secret ignored
    assert shop.hosts == ["shop.core.example.internal", "shop.example.internal"]
    assert flux == [{"name": "apps", "namespace": "flux-system", "path": "kubernetes/apps/core", "cluster": "core"}]


def test_candidates_match_prefix_alias_and_order(tmp_path):
    root = gitops(tmp_path)
    deps, flux = importer.scan_gitops(root)
    repos = [{"owner": "org", "name": "shop", "isPrivate": False},
             {"owner": "org", "name": "cards", "isPrivate": True},
             {"owner": "org", "name": "notes", "isPrivate": True},
             {"owner": "org", "name": "forked", "isFork": True},
             {"owner": "user", "name": "shop", "isPrivate": False},        # same name, later owner: dropped
             {"owner": "org", "name": "infra"}]
    rows = importer.candidates(repos, deps, flux, aliases={"cards": ["card-advisor"]}, ignore=["infra"],
                               internet=importer.internet_hosts(root, ["platform/tunnel.yaml"]))
    assert [r["name"] for r in rows] == ["cards", "shop", "notes"]       # deployed first; fork + ignored gone
    shop = rows[1]
    assert shop["repo"] == "org/shop" and shop["runs_on"] == "core"
    assert shop["gitops"] == {"kind": "HelmRelease", "name": "shop", "namespace": "retail", "context": "core"}
    assert shop["live_url"] == "https://shop.example.org" and shop["internet"] is True
    cards = rows[0]
    assert cards["gitops"] == {"kind": "Kustomization", "name": "apps", "namespace": "flux-system", "context": "core"}
    assert cards["live_url"] is None and rows[2]["deployed"] is False


def test_live_url_prefers_internet_then_shortest():
    assert importer.pick_live_url(["a.core.x.example.internal", "a.x.example.internal"], set(), []) == ("https://a.x.example.internal", False)
    assert importer.pick_live_url(["a.x.example.internal"], set(), [".x.example.internal"]) == ("https://a.x.example.internal", True)
    assert importer.pick_live_url([], set(), []) == (None, False)


def test_record_live_public_and_image_path():
    c = {"name": "shop", "repo": "org/shop", "private": False, "description": "a shop", "deployed": True,
         "runs_on": "core", "paths": ["p"], "images": ["registry.example.com/team/shop-web", "registry.example.com/team/shop"],
         "gitops": {"kind": "HelmRelease", "name": "shop", "namespace": "retail"}, "live_url": "https://shop.example.org",
         "internet": True, "idea": None}
    x = importer.record(c)
    assert x["image"] == "team/shop" and x["public"] is True and x["deployed"] is True and x["access"] == "internet"
    x = importer.record({**c, "private": True, "deployed": False, "images": [], "live_url": None, "internet": False, "gitops": None})
    assert x["public"] is False and "image" not in x and "access" not in x and x["code"] == "private"


def test_cli_lists_then_applies_without_touching_native_projects(tmp_path, monkeypatch, capsys):
    root = gitops(tmp_path / "g")
    cfg = tmp_path / "shipops.yaml"
    cfg.write_text(f"state:\n  registry_path: {tmp_path}/reg.db\nimport:\n  github_owners: [org]\n"
                   f"  gitops_path: {root}\n  aliases: {{cards: [card-advisor]}}\n")
    listing = [{"name": "shop", "isPrivate": False}, {"name": "cards", "isPrivate": True}]

    def fake_run(cmd, **kw):
        assert cmd[:3] == ["gh", "repo", "list"]
        return subprocess.CompletedProcess(cmd, 0, json.dumps(listing), "")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(importer.subprocess, "run", fake_run)
    reg = Registry(tmp_path / "reg.db")
    reg.create("cards", state="active", repo="org/cards", extra={})

    assert cli.main(["--config", str(cfg), "import"]) == 0
    out = capsys.readouterr().out
    assert "shop" in out and "2 candidates" in out and reg.get("shop") is None
    assert cli.main(["--config", str(cfg), "import", "--apply"]) == 1          # names required
    assert cli.main(["--config", str(cfg), "import", "--apply", "shop", "cards"]) == 0
    out = capsys.readouterr().out
    assert "skip      cards" in out and "imported  shop" in out
    shop = Registry(tmp_path / "reg.db").get("shop")
    assert shop["state"] == "imported" and shop["extra"]["deployed"] and shop["extra"]["gitops"]["name"] == "shop"
    assert Registry(tmp_path / "reg.db").get("cards")["state"] == "active"
    assert cli.main(["--config", str(cfg), "import", "--apply", "shop"]) == 0
    assert "refreshed shop" in capsys.readouterr().out
    assert cli.main(["--config", str(cfg), "import", "nope"]) == 1


def test_override_marks_an_app_outside_gitops_live():
    rows = importer.candidates([{"owner": "org", "name": "docs", "isPrivate": True}], [], [], suffixes=[".example.dev"],
                               overrides={"docs": {"live_url": "https://docs.example.dev", "runs_on": "lab-docker",
                                                   "owner": "work", "image": "team/docs-web"}})
    c = rows[0]
    assert c["deployed"] and c["internet"] and c["runs_on"] == "lab-docker" and c["owner"] == "work"
    x = importer.record(c)
    assert x["image"] == "team/docs-web" and x["access"] == "internet" and x["final"] is True
