"""Check manifests ShipOps generates before it opens a GitOps PR, the way the GitOps repo's CI does (kubeconform,
strict, the CRDs catalog for Flux/Cilium/Traefik/Shipwright...). A PR the owner cannot merge is worse than none.

Without the kubeconform binary (a dev machine) the check is skipped and says so; the image ships it."""
from __future__ import annotations

import shutil
import subprocess
from typing import Callable

CATALOG = "https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"


class ManifestError(ValueError):
    pass


def command(binary: str = "kubeconform") -> list[str]:
    return [binary, "-strict", "-summary", "-output", "text", "-ignore-missing-schemas",
            "-schema-location", "default", "-schema-location", CATALOG, "-"]


def problems(text: str, run: Callable = subprocess.run, which: Callable = shutil.which) -> list[str] | None:
    """Pure-ish: kubeconform's complaints about these YAML documents ([] = valid); None = not checked (no binary)."""
    binary = which("kubeconform")
    if not binary:
        return None
    r = run(command(binary), input=text, capture_output=True, text=True, timeout=120)
    if r.returncode == 0:
        return []
    out = [ln.strip() for ln in (r.stdout + "\n" + r.stderr).splitlines()
           if ln.strip() and not ln.startswith("Summary:") and ("is invalid" in ln or "failed" in ln.lower() or "error" in ln.lower())]
    return out[:10] or [f"kubeconform exit {r.returncode}"]


def check(files: dict[str, str], run: Callable = subprocess.run, which: Callable = shutil.which) -> None:
    """Raise ManifestError when any generated YAML file is invalid (non-YAML files are not checked)."""
    yaml_files = {p: t for p, t in files.items() if p.endswith((".yaml", ".yml")) and not p.endswith("kustomization.yaml")}
    if not yaml_files:
        return
    bad = problems("\n---\n".join(yaml_files.values()), run=run, which=which)
    if bad:
        raise ManifestError("generated manifests are not valid, so no PR was opened: " + "; ".join(bad))
