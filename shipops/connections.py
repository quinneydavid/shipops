"""needs.connections -> network policies (in-cluster) and firewall requests (LAN), made by ShipOps after the merge.

In-cluster: one file in the project's own GitOps folder, `shipops-connections.yaml`, with CiliumNetworkPolicies that
only ADD allowances (`enableDefaultDeny: false`): they open a path where another policy would block it and never cut
traffic that flows today. ShipOps opens the PR (branch shipops/<project>/connections); the owner merges with "merge N".

  allow_from X  -> ingress to the project's pods from X's pods
  allow_to   Y  -> egress from the project's pods to Y's pods, plus ingress at Y from the project's pods
  X / Y: another ShipOps project (its namespaces + workloads, from its scope) or ns:<namespace> (the whole namespace)

Outside the cluster (lan, a CIDR, host:port) the rule belongs on the firewall: ShipOps files a request for the operator
with the exact flow, because firewall changes are reviewed infrastructure, not app config.
"""
from __future__ import annotations

from typing import Any

import yaml

from .scope import Scope

FILE = "shipops-connections.yaml"
GEN = 3          # bump when the generated policies change shape: older PRs/files are regenerated
                 # (2 = toPorts, 0.3.4; 3 = only namespaces where the project runs workloads, 0.3.7)


def workload_namespaces(sc: Scope) -> list[str]:
    """Pure: the namespaces where the project actually runs something (not ones it only has a Role or Secret in)."""
    nss = {w.get("namespace") for w in sc.workloads} | {h.get("target") or h.get("namespace") for h in sc.helmreleases}
    nss = sorted(n for n in nss if n)
    return nss or list(sc.namespaces)


def selector(sc: Scope, namespace: str) -> dict:
    """Pure: an endpoint selector for a project's pods in a namespace: all pods when the namespace is its own, else
    its workloads by the usual name labels."""
    base = {"k8s:io.kubernetes.pod.namespace": namespace}
    if namespace in sc.exclusive:
        return {"matchLabels": base}
    names = sorted(sc.names())
    return {"matchLabels": base,
            "matchExpressions": [{"key": "app.kubernetes.io/name", "operator": "In", "values": names or ["__none__"]}]}


def peer(target: str, scopes: dict[str, Scope]) -> list[tuple[str, dict]]:
    """Pure: (namespace, selector) for each place the target's pods live. Empty when unknown."""
    if target.startswith("ns:"):
        ns = target[3:]
        return [(ns, {"matchLabels": {"k8s:io.kubernetes.pod.namespace": ns}})]
    sc = scopes.get(target)
    if not sc:
        return []
    return [(ns, selector(sc, ns)) for ns in sc.namespaces]


def in_cluster(target: str) -> bool:
    return target.startswith("ns:") or (target not in ("lan", "internet") and ":" not in target and not target[0].isdigit())


def _to_ports(ports: list[tuple[int, str]]) -> dict:
    """Pure: the Cilium port clause for a rule: {"toPorts": [{"ports": [...]}]}, or {} for any port."""
    return {"toPorts": [{"ports": [{"port": str(p), "protocol": proto} for p, proto in ports]}]} if ports else {}


def group(conns: list[dict]) -> list[dict]:
    """Pure: one entry per (direction, target) with all its ports (several connections to the same peer share one
    policy name, so they must be one rule); a connection without a port opens every port for that peer."""
    out: dict[tuple[str, str], dict] = {}
    for c in conns:
        g = out.setdefault((c["direction"], c["target"]), {"direction": c["direction"], "target": c["target"], "ports": [], "any": False})
        if c.get("port"):
            pp = (int(c["port"]), c.get("protocol") or "TCP")
            if pp not in g["ports"]:
                g["ports"].append(pp)
        else:
            g["any"] = True
    for g in out.values():
        if g["any"]:
            g["ports"] = []
    return list(out.values())


def manifests(project: str, sc: Scope, conns: list[dict], scopes: dict[str, Scope]) -> tuple[str, list[str]]:
    """Pure: (YAML text, problems). conns: [{direction, target, port, protocol}] (in-cluster ones only)."""
    docs: list[dict] = []
    problems: list[str] = []
    if not sc.namespaces:
        return "", ["this project has no namespace in the GitOps repo yet: deploy it first, then connections apply"]
    for c in group(conns):
        peers = peer(c["target"], scopes)
        if not peers:
            problems.append(f"connection {c['direction']} {c['target']}: unknown project or namespace")
            continue
        tag = c["target"].replace("ns:", "ns-").replace(".", "-")[:40]
        ports = _to_ports(c["ports"])
        for ns in workload_namespaces(sc):
            mine = selector(sc, ns)
            if c["direction"] == "from":
                docs.append(_cnp(f"shipops-{project}-from-{tag}", ns, mine, ingress=[{
                    "fromEndpoints": [sel for _, sel in peers], **ports}]))
            else:
                docs.append(_cnp(f"shipops-{project}-to-{tag}", ns, mine, egress=[{
                    "toEndpoints": [sel for _, sel in peers], **ports}]))
        if c["direction"] == "to":                     # and let us in at the other side
            for pns, psel in peers:
                docs.append(_cnp(f"shipops-{project}-in-{tag}", pns, psel, ingress=[{
                    "fromEndpoints": [selector(sc, ns) for ns in workload_namespaces(sc)], **ports}]))
    seen, out = set(), []
    for d in docs:
        k = (d["metadata"]["namespace"], d["metadata"]["name"])
        if k not in seen:
            seen.add(k)
            out.append(d)
    head = (f"# Generated by ShipOps from {project}'s project.yaml needs.connections. Do not edit: change the needs.\n"
            "# Additive only (enableDefaultDeny false): opens these paths, never closes others.\n")
    return (head + yaml.safe_dump_all(out, sort_keys=False, width=120)) if out else "", problems


def _cnp(name: str, ns: str, endpoint: dict, ingress: list | None = None, egress: list | None = None) -> dict:
    spec: dict[str, Any] = {"endpointSelector": {k: v for k, v in endpoint.items()},
                            "enableDefaultDeny": {"ingress": False, "egress": False}}
    if ingress:
        spec["ingress"] = ingress
    if egress:
        spec["egress"] = egress
    return {"apiVersion": "cilium.io/v2", "kind": "CiliumNetworkPolicy",
            "metadata": {"name": name[:63].rstrip("-"), "namespace": ns, "labels": {"app.kubernetes.io/managed-by": "shipops"}},
            "spec": spec}


def firewall_change(project: str, c: dict, where: str) -> str:
    """Pure: the exact flow for the operator."""
    src, dst = (c["target"], f"{project} ({where})") if c["direction"] == "from" else (f"{project} ({where})", c["target"])
    return f"allow {src} -> {dst}" + (f" port {c['port']}/{c['protocol']}" if c.get("port") else " (any port)")
