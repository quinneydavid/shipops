"""Route provider: generated manifest, kustomization edit."""
import yaml

from shipops import routes

CFG = {"namespace": "infra", "domain": "example.internal", "allow": ["192.0.2.0/24"], "entrypoint": "websecure"}


def test_manifest_services_allowlist_and_ingressroute():
    docs = [d for d in yaml.safe_load_all(routes.manifest("shop", "192.0.2.9", [{"name": "shop", "port": 8080}, {"name": "docs", "port": 8090}], CFG)) if d]
    kinds = [d["kind"] for d in docs]
    assert kinds == ["Service", "Service", "Middleware", "IngressRoute"]
    assert docs[0]["spec"] == {"type": "ExternalName", "externalName": "192.0.2.9",
                               "ports": [{"name": "http", "port": 8080, "targetPort": 8080, "protocol": "TCP"}]}
    assert docs[2]["spec"]["ipAllowList"]["sourceRange"] == ["192.0.2.0/24"]
    rr = docs[3]["spec"]["routes"]
    assert rr[0]["match"] == "Host(`shop.example.internal`)" and rr[0]["middlewares"] == [{"name": "shop-lan-only"}]
    assert rr[1]["services"] == [{"name": "shop-docs", "port": 8090}]


def test_manifest_without_allowlist_and_kustomization_edit():
    docs = [d for d in yaml.safe_load_all(routes.manifest("shop", "192.0.2.9", [{"name": "shop", "port": 80}], {**CFG, "allow": []})) if d]
    assert [d["kind"] for d in docs] == ["Service", "IngressRoute"] and "middlewares" not in docs[1]["spec"]["routes"][0]
    k = "apiVersion: kustomize.config.k8s.io/v1beta1\nkind: Kustomization\nresources:\n  - a.yaml\n  - b.yaml\n"
    out = routes.add_to_kustomization(k, "shipops-shop.yaml")
    assert yaml.safe_load(out)["resources"] == ["a.yaml", "b.yaml", "shipops-shop.yaml"]
    assert routes.add_to_kustomization(out, "shipops-shop.yaml") == out
