"""`shipops infra apply <repo> <PR> [<stack> "<summary>"]`: ShipOps applies a MERGED infra PR itself.

The infra repo's PRs say how they are applied, one line per stack: `hack/apply-reviewed <stack> "<N to add, N to
change, N to destroy>"`. ShipOps checks the PR is merged and lists those lines; with --yes (the owner's `run`) it
creates, per stack in body order, the pinned Job in the cluster (platform/core/iac/infra-apply.yaml in the GitOps
repo): the infra-apply image (Settings operator.infra_apply_image) clones main and applies only when the plan summary
is exactly the approved one, then re-plans and must see no changes. ShipOps never holds the apply credentials, only
the right to start that Job (a ValidatingAdmissionPolicy pins it). The first failure stops the rest. When every stack
is ok, the PR is recorded as applied (the merge guard's "applied" for PRs that wait on it).
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

LINE_RE = re.compile(r'hack/apply-reviewed\s+([A-Za-z0-9_./-]+)\s+"(\d+ to add, \d+ to change, \d+ to destroy)"')
RESULT_RE = re.compile(r"infra-apply: (ok|failed|refused)\b.*")
NAMESPACE = "iac"


class InfraError(Exception):
    pass


def apply_lines(body: str | None) -> list[tuple[str, str]]:
    """Pure: [(stack, summary)] in body order, each stack once (the first line wins)."""
    out, seen = [], set()
    for stack, summary in LINE_RE.findall(body or ""):
        if stack not in seen and ".." not in stack.split("/"):
            seen.add(stack)
            out.append((stack, summary))
    return out


def job(image: str, stack: str, summary: str) -> dict[str, Any]:
    """Pure: the Job exactly as the admission policy pins it (header of platform/core/iac/infra-apply.yaml)."""
    labels = {"app.kubernetes.io/name": "infra-apply"}
    return {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"generateName": "infra-apply-", "namespace": NAMESPACE, "labels": labels},
        "spec": {
            "backoffLimit": 0, "ttlSecondsAfterFinished": 86400, "activeDeadlineSeconds": 1800,
            "template": {
                "metadata": {"labels": labels},
                "spec": {
                    "serviceAccountName": "infra-apply", "automountServiceAccountToken": False, "restartPolicy": "Never",
                    "securityContext": {"runAsNonRoot": True, "runAsUser": 65532, "seccompProfile": {"type": "RuntimeDefault"}},
                    "containers": [{
                        "name": "apply", "image": image, "args": [stack, summary],
                        "envFrom": [{"secretRef": {"name": "tofu-apply"}}],
                        "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": False,
                                            "capabilities": {"drop": ["ALL"]}},
                        "resources": {"requests": {"cpu": "200m", "memory": "512Mi"}, "limits": {"memory": "2Gi"}},
                    }],
                },
            },
        },
    }


def plan(gh, repo: str, number: int, stack: str | None = None, summary: str | None = None) -> dict[str, Any]:
    """The stacks to apply for a merged PR (optionally just the one named, which must be in the body as given)."""
    pr = gh.pr(repo, number)
    if not pr.get("merged_at"):
        raise InfraError(f"{repo}#{number} is not merged: only merged PRs are applied")
    lines = apply_lines(pr.get("body"))
    if not lines:
        raise InfraError(f'{repo}#{number} has no `hack/apply-reviewed <stack> "<summary>"` line in its body')
    if stack:
        want = [(s, m) for s, m in lines if s == stack and (summary is None or m == summary)]
        if not want:
            raise InfraError(f'{repo}#{number} does not say `hack/apply-reviewed {stack} "{summary}"`; it says: '
                             + "; ".join(f'{s} "{m}"' for s, m in lines))
        lines = want
    return {"repo": repo, "number": number, "title": pr.get("title", ""), "stacks": lines}


def last_result(log: str) -> tuple[str, str]:
    """Pure: ('ok'|'failed'|'refused'|'unknown', the line) from the Job's log."""
    for line in reversed((log or "").splitlines()):
        m = RESULT_RE.search(line)
        if m:
            return m.group(1), m.group(0)
    tail = (log or "").strip().splitlines()[-1:] or ["(no log)"]
    return "unknown", tail[0][:300]


def run_stack(kube, image: str, stack: str, summary: str, wait_s: int = 1900,
              sleep: Callable[[float], None] = time.sleep) -> tuple[str, str, str]:
    """Create the Job, wait for it to end, read the last log line. Returns (result, line, job name)."""
    out = kube.kubectl("create", "-f", "-", "-o", "json", stdin=json.dumps(job(image, stack, summary)))
    name = json.loads(out)["metadata"]["name"]
    waited = 0
    while True:
        st = json.loads(kube.kubectl("get", "job", name, "-n", NAMESPACE, "-o", "json")).get("status") or {}
        if st.get("succeeded") or st.get("failed"):
            break
        if waited >= wait_s:
            return "unknown", f"still running after {wait_s // 60} min (job {name})", name
        sleep(10)
        waited += 10
    log = kube.kubectl("logs", "-n", NAMESPACE, f"job/{name}", "--tail=50")
    res, line = last_result(log)
    if res == "unknown" and st.get("failed"):
        res = "failed"
    return res, line, name


def apply(kube, image: str, p: dict, out: Callable[[str], None] = print, **kw) -> list[dict]:
    """Every stack in order; stops at the first one that is not ok."""
    done = []
    for stack, summary in p["stacks"]:
        out(f"applying {stack} ({summary}) ...")
        res, line, name = run_stack(kube, image, stack, summary, **kw)
        done.append({"stack": stack, "summary": summary, "result": res, "line": line, "job": name})
        out(f"  {line}")
        if res != "ok":
            break
    return done
