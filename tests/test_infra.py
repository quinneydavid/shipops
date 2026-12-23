"""shipops infra apply: merged PR, apply lines, the pinned Job, results."""
import json

import pytest

from shipops import infra

BODY = '''Vault: shipops reads secret/k8s/*
After merge:
hack/apply-reviewed foundation/vault "0 to add, 1 to change, 0 to destroy"
hack/apply-reviewed stacks/firewalla "2 to add, 0 to change, 0 to destroy"
hack/apply-reviewed foundation/vault "9 to add, 0 to change, 0 to destroy"
'''
IMG = "registry.example/homelab/infra-apply:1.0.0@sha256:" + "a" * 64


def test_apply_lines_in_order_first_wins():
    assert infra.apply_lines(BODY) == [("foundation/vault", "0 to add, 1 to change, 0 to destroy"),
                                       ("stacks/firewalla", "2 to add, 0 to change, 0 to destroy")]
    assert infra.apply_lines('hack/apply-reviewed ../x "1 to add, 0 to change, 0 to destroy"') == []


def test_job_is_the_pinned_one():
    j = infra.job(IMG, "foundation/vault", "0 to add, 1 to change, 0 to destroy")
    c = j["spec"]["template"]["spec"]["containers"][0]
    assert j["metadata"] == {"generateName": "infra-apply-", "namespace": "iac", "labels": {"app.kubernetes.io/name": "infra-apply"}}
    assert c["args"] == ["foundation/vault", "0 to add, 1 to change, 0 to destroy"] and "command" not in c and "env" not in c
    assert c["envFrom"] == [{"secretRef": {"name": "tofu-apply"}}] and "volumes" not in j["spec"]["template"]["spec"]
    assert j["spec"]["template"]["spec"]["serviceAccountName"] == "infra-apply"


class GH:
    def __init__(self, merged=True):
        self.merged = merged

    def pr(self, repo, n):
        return {"merged_at": "2026-12-14" if self.merged else None, "body": BODY, "title": "Vault read"}


def test_plan_checks_merged_and_line():
    assert len(infra.plan(GH(), "homelab-infra", 271)["stacks"]) == 2
    assert infra.plan(GH(), "homelab-infra", 271, "foundation/vault", "0 to add, 1 to change, 0 to destroy")["stacks"] == \
        [("foundation/vault", "0 to add, 1 to change, 0 to destroy")]
    with pytest.raises(infra.InfraError, match="not merged"):
        infra.plan(GH(False), "homelab-infra", 271)
    with pytest.raises(infra.InfraError, match="does not say"):
        infra.plan(GH(), "homelab-infra", 271, "foundation/vault", "1 to add, 0 to change, 0 to destroy")


class Kube:
    def __init__(self, results):
        self.results, self.created, self.n = list(results), [], 0

    def kubectl(self, *args, stdin=None, **kw):
        if args[0] == "create":
            self.created.append(json.loads(stdin)["spec"]["template"]["spec"]["containers"][0]["args"])
            self.n += 1
            return json.dumps({"metadata": {"name": f"infra-apply-{self.n}"}})
        if args[0] == "get":
            return json.dumps({"status": {"succeeded": 1}})
        if args[0] == "logs":
            r = self.results.pop(0)
            return f"plan ...\ninfra-apply: {r} stack done"


def test_apply_stops_at_first_failure():
    p = infra.plan(GH(), "homelab-infra", 271)
    k = Kube(["refused", "ok"])
    done = infra.apply(k, IMG, p, out=lambda l: None, sleep=lambda s: None)
    assert [d["result"] for d in done] == ["refused"] and len(k.created) == 1
    k = Kube(["ok", "ok"])
    assert [d["result"] for d in infra.apply(k, IMG, p, out=lambda l: None, sleep=lambda s: None)] == ["ok", "ok"]


def test_last_result():
    assert infra.last_result("x\ninfra-apply: ok foundation/vault applied\n") == ("ok", "infra-apply: ok foundation/vault applied")
    assert infra.last_result("boom")[0] == "unknown"
