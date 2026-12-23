"""`shipops apply <project>`: carry out a project's plan (needs vs what exists). Dry run unless --yes.

Each step says what it does and how: automatic, or not set up yet (with what is missing). Steps that interrupt a
running app (a network move needs the VM off for a moment) also need --allow-downtime. What was made is recorded in
the registry (`needs_made`), so the next plan only shows the difference.

Providers here (settings decide which apply):
  vm.serving      this-vm runtime: never stopped or shrunk when idle
  vm.size         CPU/memory to the declared size (hot-add); disk growth is reported, done by hand for now
  vm.network      this-vm runtime on the serve network (hypervisor.clusters.<c>.serve_subnet_ext_id); VM off briefly
  storage.nic     NFS storage -> a storage NIC with an address from hypervisor.storage_static, configured by MAC
  storage.share   the NAS share + NFS rule (needs.storage.provider: synology with credentials) - else manual
  vm.kvm          needs.runtime.kvm: hardware virtualization (AHV CPU feature) on the project VM; VM off briefly,
                  then /dev/kvm and the dev user's kvm group are checked on the guest
  backup.vm       the standard VM backup policy or the opt-out (backup.provider) - else manual
  route           LAN route (needs.route.provider) - else manual
  gpu             a GPU slot: Kubernetes = priority class + runtime class recorded for the agent's manifests (facts);
                  a VM or no needs.gpu settings = a request for the operator
  model           in the AI gateway (llm.models + needs.models.gateway) = added to the project's AI key; otherwise a
                  request for the operator to put it in the lab model store
  connections     in-cluster = shipops-connections.yaml (additive Cilium policies) in a GitOps PR ShipOps opens;
                  LAN / CIDR / host:port = a firewall request for the operator
  provides        needs.provides: this project offers a service; its keys file is kept on its VM (provides.py)
  service         needs.integrations naming a provided service: a key of the project's own, the provider's keys file,
                  the network path (same /24 = direct, else a firewall request)
  integration     a request for the operator (needs.integrations.<service>: who handles it, what it needs)
  request         needs.requests: a "Needs you" item for the owner

`request` steps file a request (deduplicated by key, so re-runs do not repeat it); they show under Needs you and in the
project's overview, and the VM is told when one is done.
"""
from __future__ import annotations

import ipaddress
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from . import needs as needsmod, nutanix


# grow the root partition and filesystem online after the hypervisor grew the disk (ext4 or xfs root)
GROW_ROOT = ("set -e; src=$(findmnt -no SOURCE /); disk=/dev/$(lsblk -no PKNAME \"$src\"); part=${src##*[!0-9]}; "
             "sudo growpart \"$disk\" \"$part\" || true; fs=$(findmnt -no FSTYPE /); "
             "if [ \"$fs\" = xfs ]; then sudo xfs_growfs /; else sudo resize2fs \"$src\"; fi; df -h / | tail -1")


@dataclass
class Step:
    name: str
    what: str
    how: str = "auto"                 # auto | downtime | approve | manual | done  (approve: the owner says yes once)
    run: Callable[[], Any] | None = None
    note: str = ""


@dataclass
class Result:
    steps: list[Step] = field(default_factory=list)


def next_storage_ip(settings, reg, exclude: set[str] | None = None) -> str | None:
    """The first free address in hypervisor.storage_static.range not held by another project (registry)."""
    rng = settings.get("hypervisor.storage_static.range") or []
    if len(rng) != 2:
        return None
    used = {(p.get("extra") or {}).get("storage_nic", {}).get("ip") for p in reg.all()} | (exclude or set())
    a, b = ipaddress.ip_address(rng[0]), ipaddress.ip_address(rng[1])
    n = a
    while n <= b:
        if str(n) not in used:
            return str(n)
        n += 1
    return None


def _cycle_nics(client, vid: str, change: Callable[[dict], None], timeout: int = 300) -> dict:
    """Shut the VM down, change its NICs, start it again; returns the VM afterwards. NICs are only ever changed with
    the VM off (a NIC changed on a running VM can be dead at layer 2)."""
    try:
        client.power(vid, "shutdown")
    except Exception:  # noqa: BLE001 - no guest tools: hard power off
        client.power(vid, "power-off")
    client.wait_power(vid, "OFF", timeout=timeout)
    try:
        change(client.get_vm(vid)[0])
    finally:
        client.power(vid, "power-on")
    for _ in range(60):
        vm = client.get_vm(vid)[0]
        if vm.get("powerState") == "ON" and nutanix.vm_ipv4(vm):
            return vm
        time.sleep(5)
    return client.get_vm(vid)[0]


KVM_GROUP = "sudo groupadd -f kvm && sudo usermod -aG kvm \"$(id -un)\" && echo ok"
KVM_CHECK = "test -c /dev/kvm && id -nG \"$(id -un)\" | tr ' ' '\\n' | grep -qx kvm && echo kvm-ok"


def enable_kvm(client, vid: str, host: str, ssh: Callable, timeout: int = 300) -> None:
    """Turn on hardware virtualization: the dev user joins group kvm first (so the session after the boot has it), then
    the VM is shut down, the CPU feature set and the VM started; afterwards /dev/kvm must exist and the group apply."""
    ssh(host, KVM_GROUP, check=False, timeout=60)
    _cycle_nics(client, vid, lambda vm: client.enable_kvm(vid), timeout=timeout)
    out = ""
    for _ in range(40):
        out = ssh(host, KVM_CHECK, check=False, timeout=30) or ""
        if "kvm-ok" in out:
            return
        time.sleep(5)
    raise ValueError("hardware virtualization is set, but the guest has no /dev/kvm or the dev user is not in group kvm "
                     "(check: ls -l /dev/kvm; id; lsmod | grep kvm)")


def move_to_serve(client, vid: str, serve_subnet: str) -> str | None:
    """Replace the main NIC with one on the serve subnet, keeping its MAC (VMM-30110: no in-place subnet change)."""
    def change(vm: dict) -> None:
        main = (vm.get("nics") or [])[0]
        mac = (main.get("nicBackingInfo") or main.get("backingInfo") or {}).get("macAddress")
        client.remove_nic(vid, main["extId"])
        client.add_nic(vid, serve_subnet, mac=mac)
    vm = _cycle_nics(client, vid, change)
    return (nutanix.nic_on(vm, serve_subnet) or {}).get("ip")


def add_storage_nic(client, vid: str, storage_subnet: str, ip: str, host: str, ssh: Callable) -> str | None:
    """Add a storage NIC (static, no IPAM) with the VM off, then give it `ip` by MAC, no default route."""
    vm = _cycle_nics(client, vid, lambda vm: client.add_nic(vid, storage_subnet, assign_ip=False))
    mac = (nutanix.nic_on(vm, storage_subnet) or {}).get("mac")
    if not mac:
        return None
    for _ in range(40):
        if "ok" in ssh(host, "echo ok", check=False):
            break
        time.sleep(5)
    netplan = ("network:\n  version: 2\n  ethernets:\n    storage0:\n"
               f"      match: {{macaddress: \"{mac.lower()}\"}}\n      set-name: storage0\n      addresses: [{ip}/24]\n      optional: true\n")
    ssh(host, "sudo tee /etc/netplan/60-shipops-storage.yaml >/dev/null <<'SHIPOPS_NP'\n" + netplan +
        "SHIPOPS_NP\nsudo chmod 600 /etc/netplan/60-shipops-storage.yaml && sudo netplan apply")
    return mac


def plan_steps(settings, reg, project: dict, wanted: list[needsmod.Item], client=None, ssh=None,
               gh_factory: Callable | None = None) -> list[Step]:
    from . import session, vmtools
    ssh = ssh or session.ssh
    x = project.get("extra") or {}
    steps: list[Step] = []
    rt = next((i for i in wanted if i.kind == "runtime"), None)
    is_vm = rt is not None and rt.get("kind") == "vm"
    cluster = (settings.clusters() or {}).get(project.get("cluster") or "a", {}) if settings.get("hypervisor.clusters") else {}
    name, vid = project["name"], project.get("vm_ext_id")

    if is_vm:
        if x.get("serving"):
            steps.append(Step("vm.serving", "kept running (serving)", "done"))
        else:
            steps.append(Step("vm.serving", "keep this VM running: it serves the app", "auto",
                              lambda: reg.update(name, extra={"serving": True})))
        vm = client.get_vm(vid)[0] if client and vid else {}
        want_cpu, want_mem = rt.get("vcpu"), rt.get("memory_gib")
        cpu = int(vm.get("numSockets") or 1) * int(vm.get("numCoresPerSocket") or 1) if vm else None
        mem = int((vm.get("memorySizeBytes") or 0) // nutanix.GIB) if vm else None
        if want_cpu and want_mem and vm and (cpu < want_cpu or mem < want_mem):
            steps.append(Step("vm.size", f"grow to {want_cpu} vCPU / {want_mem} GiB (now {cpu} / {mem})", "auto",
                              lambda: client.resize(vid, vcpu=want_cpu, memory_gib=want_mem)))
        elif vm:
            steps.append(Step("vm.size", f"{cpu} vCPU / {mem} GiB", "done"))
        if rt.get("disk_gib"):
            disk = sum(int(d.get("diskSizeBytes") or ((d.get("backingInfo") or {}).get("diskSizeBytes") or 0)) for d in vm.get("disks") or []) // nutanix.GIB if vm else 0
            if vm and disk and disk < rt.get("disk_gib"):
                def _grow(size=rt.get("disk_gib")):
                    client.grow_disk(vid, size)
                    out = ssh(name, GROW_ROOT, check=False, timeout=180)
                    reg.audit("apply", "vm.disk", name, size_gib=size, guest=out.strip()[-200:])
                steps.append(Step("vm.disk", f"grow the disk to {rt.get('disk_gib')} GiB (now {disk}), online", "auto", _grow))
            elif vm and disk:
                steps.append(Step("vm.disk", f"disk {disk} GiB", "done"))
        serve = cluster.get("serve_subnet_ext_id")
        if serve and vm and not nutanix.nic_on(vm, serve):
            def _move(serve=serve):
                from . import keys
                ip = move_to_serve(client, vid, serve)
                if ip:
                    reg.update(name, ip=ip, extra={"network": "serve"})
                    keys.write_host_entry(name, ip)
                reg.audit("apply", "vm.network", name, ip=ip)
            steps.append(Step("vm.network", "move to the serve network (servers); the VM is off for a moment", "downtime", _move,
                              note="same MAC kept, so the guest config still matches; new address from the serve pool"))

    if any(i.kind == "kvm" for i in wanted):
        vm = client.get_vm(vid)[0] if client and vid else {}
        if not (client and vid):
            steps.append(Step("vm.kvm", "hardware virtualization (KVM)", "manual",
                              note="this project has no VM ShipOps manages (hypervisor not set up or no vm_ext_id)"))
        elif nutanix.has_kvm(vm):
            steps.append(Step("vm.kvm", "hardware virtualization on (/dev/kvm)", "done"))
        else:
            def _kvm():
                enable_kvm(client, vid, name, ssh)
                reg.update(name, extra={"kvm": True})
                reg.audit("apply", "vm.kvm", name)
            steps.append(Step("vm.kvm", "turn on hardware virtualization (KVM) for emulators; the VM is off for a moment",
                              "downtime", _kvm, note="AHV sets the CPU feature only with the VM off; /dev/kvm is checked after the boot"))

    for st in (i for i in wanted if i.kind == "storage" and i.get("tier") == "nfs"):
        sub = cluster.get("storage_subnet_ext_id")
        have = (x.get("storage_nic") or {})
        if have.get("ip"):
            steps.append(Step("storage.nic", f"storage NIC {have['ip']}", "done"))
        elif not sub or not settings.get("hypervisor.storage_static.range"):
            steps.append(Step("storage.nic", "storage NIC", "manual",
                              note="set hypervisor.clusters.<c>.storage_subnet_ext_id and hypervisor.storage_static"))
        else:
            ip = next_storage_ip(settings, reg)

            def _nic(ip=ip, sub=sub):
                mac = add_storage_nic(client, vid, sub, ip, name, ssh)
                reg.update(name, extra={"storage_nic": {"mac": mac, "ip": ip}})
                reg.audit("apply", "storage.nic", name, ip=ip, mac=mac)
            steps.append(Step("storage.nic", f"storage NIC with {ip} on the storage network (VM off for a moment)", "downtime", _nic))
        vol = needsmod.volume(settings, st.get("speed"))
        made = (x.get("shares") or {}).get(st.key)
        if made:
            steps.append(Step("storage.share", f"share {made}", "done"))
        else:
            prov = settings.get("needs.storage.provider")
            nas = settings.get("hypervisor.storage_static.nas")

            def _share(vol=vol, key=st.key):
                from . import synology
                sip = ((reg.get(name) or {}).get("extra") or {}).get("storage_nic", {}).get("ip")
                if not sip:
                    raise ValueError("the storage NIC has no address yet (run the storage.nic step first)")
                with synology.DSM.from_settings(settings) as dsm:
                    dsm.create_share(name, vol, f"ShipOps {name}: {key}")
                    dsm.nfs_allow(name, sip, (settings.get("needs.storage.synology") or {}).get("nfs") or {})
                export = f"{nas}:{vol}/{name}"
                ssh(name, f"sudo mkdir -p /mnt/shipops-share && sudo mount -t nfs4 -o vers=4.1,hard {export} /mnt/shipops-share && "
                          "sudo chmod 0755 /mnt/shipops-share; sudo umount /mnt/shipops-share; sudo rmdir /mnt/shipops-share", check=False)
                reg.update(name, extra={"shares": {**(x.get("shares") or {}), key: export}})
                reg.audit("apply", "storage.share", name, export=export, client=sip)
            ok = prov == "synology" and vol and nas and settings.get("needs.storage.synology.password")
            steps.append(Step("storage.share", f"NAS share {name} on {vol or '(volume not set)'} ({st.get('size_gib')} GiB) + NFS rule for the storage NIC",
                              "auto" if ok else "manual", _share if ok else None,
                              note="" if ok else "set up ShipOps' NAS account: shipops storage account (needs.storage.provider: synology)"))
    bk = next((i for i in wanted if i.kind == "backup"), None)
    if bk:
        pol = settings.get("backup.hycu.policy" if bk.get("on") else "backup.hycu.exclude_policy")
        if x.get("backup_policy") == pol and pol:
            steps.append(Step("backup.vm", f"backup policy {pol}", "done"))
        elif settings.get("backup.provider") == "hycu" and pol and settings.get("backup.hycu.api_key"):
            def _backup(pol=pol):
                from . import hycu
                h = hycu.Hycu.from_settings(settings)
                vmname = f"{settings.get('hypervisor.vm_name_prefix', '')}{name}"
                rec = h.vm(vmname)
                if not rec:
                    raise ValueError(f"HYCU does not know {vmname} yet (it discovers new VMs on its next inventory)")
                if rec["policy"] != pol:
                    h.assign(pol, rec["uuid"])
                reg.update(name, extra={"backup_policy": pol})
                reg.audit("apply", "backup.vm", name, policy=pol, was=rec["policy"])
            steps.append(Step("backup.vm", f"backup policy {pol} (HYCU)", "auto", _backup))
        else:
            steps.append(Step("backup.vm", f"backup policy {pol or '(not set)'}", "manual",
                              note="set backup.provider: hycu with backup.hycu.url / api_key (ShipOps' own key) / policy"))
    routes = [i for i in wanted if i.kind == "route"]
    links = [{k: i.get(k) for k in ("title", "url", "port", "path", "scheme", "description", "icon") if i.get(k)} for i in wanted if i.kind == "link"]
    if routes or links:
        from . import routes as routesmod
        made = x.get("routes") or {}
        pr = made.get("_pr") or {}
        missing = [r for r in routes if r.key not in made]
        cfg = settings.get("needs.route") or {}
        rlist = [{"name": r.key, "port": r.get("port"), "tile": r.get("tile") or {}, "homepage": r.get("homepage", True)} for r in routes]
        about = project.get("description") or ""
        tile_titles = [t["title"] for t in routesmod.tiles(name, rlist, links, cfg.get("domain", ""), about,
                                                           routesmod.vm_host(settings, name, project.get("ip") or ""))] \
            if (cfg.get("homepage") or {}).get("file") else []
        tiles_missing = [t for t in tile_titles if t not in (made.get("_tiles") or [])]
        if not missing and not tiles_missing:
            steps.append(Step("route", "routes " + ", ".join(r.key for r in routes), "done"))
        elif pr.get("number") and not pr.get("merged"):
            gh_ = gh_factory() if gh_factory else None
            merged = False
            closed = False
            if gh_:
                try:
                    info = gh_.pr(pr["repo"], pr["number"])
                    merged, closed = bool(info.get("merged_at")), info.get("state") == "closed" and not info.get("merged_at")
                except Exception:  # noqa: BLE001
                    merged = False
            if closed:                         # closed without merging: forget it, the next run opens a fresh PR
                reg.update(name, extra={"routes": {**{k: v for k, v in made.items() if k != "_pr"}}})
            if merged:
                def _done(pr=pr, missing=missing):
                    reg.update(name, extra={"routes": {**made, **{r.key: pr["pr"] for r in missing}, "_pr": {**pr, "merged": True},
                                                       "_tiles": sorted(set((made.get("_tiles") or []) + (pr.get("tiles") or [])))}})
                steps.append(Step("route", f"routes merged ({pr['repo']}#{pr['number']})", "auto", _done))
            else:
                steps.append(Step("route", f"routes waiting for merge: {pr['repo']}#{pr['number']}", "done",
                                  note="say \"merge %s\" for it" % pr["number"]))
        elif cfg.get("provider") == "gitops-traefik" and gh_factory and project.get("ip"):
            def _routes(missing=missing):
                res = routesmod.open_pr(gh_factory(), settings, name, project["ip"], rlist, links, about, write_routes=bool(missing))
                reg.update(name, extra={"routes": {**made, "_pr": res}})
                reg.audit("apply", "route-pr", name, pr=res.get("pr"))
            what = (["routes " + ", ".join(f"{r.key} -> :{r.get('port')}" for r in missing)] if missing else []) + \
                   (["dashboard tiles " + ", ".join(tiles_missing)] if tiles_missing else [])
            steps.append(Step("route", "open a PR for " + " and ".join(what), "auto", _routes))
        else:
            steps.append(Step("route", "routes " + ", ".join([r.key for r in missing] + tiles_missing), "manual",
                              note="set needs.route (provider gitops-traefik, repo, dir, domain)"))
    steps += extended_steps(settings, reg, project, wanted, gh_factory)
    return steps


def _request_step(reg, name: str, step: str, what: str, kind: str, why: str, change: str = "", for_whom: str = "operator",
                  key: str = "") -> Step:
    open_ = [r for r in reg.requests(name, ("open", "taken", "waiting-owner")) if r.get("key") == key] if key else []
    done = [r for r in reg.requests(name, ("done",)) if r.get("key") == key] if key else []
    if done:
        return Step(step, f"{what} (request #{done[0]['id']} done)", "done")
    if open_:
        return Step(step, f"{what} (request #{open_[0]['id']} {open_[0]['state']})", "done",
                    note="waiting for the " + ("owner" if for_whom == "owner" else "operator"))

    def _file():
        rid, _ = reg.request_add(name, kind, what, why, change, for_whom=for_whom, source="needs", key=key)
        reg.audit("apply", "request", name, id=rid, step=step)
    return Step(step, what, "request", _file, note=f"filed as a request for the {'owner' if for_whom == 'owner' else 'operator'}")


def extended_steps(settings, reg, project: dict, wanted: list[needsmod.Item], gh_factory: Callable | None) -> list[Step]:
    """gpu, models, connections, integrations, requests."""
    name, x = project["name"], project.get("extra") or {}
    steps: list[Step] = []
    why = f"declared in {name}'s project.yaml needs"
    for g in (i for i in wanted if i.kind == "gpu"):
        classes = settings.get("needs.gpu.priority_classes") or {}
        if g.get("runtime") == "k8s" and classes.get(g.get("priority")):
            rec = {"priority_class": classes[g.get("priority")], "runtime_class": settings.get("needs.gpu.runtime_class"),
                   "resource": settings.get("needs.gpu.resource", "nvidia.com/gpu"), "count": g.get("count"),
                   "on_demand": g.get("on_demand"), "note": settings.get("needs.gpu.note")}
            if x.get("gpu") == rec:
                steps.append(Step("gpu", f"GPU slot: {rec['priority_class']}", "done"))
            else:
                steps.append(Step("gpu", f"GPU slot: priority class {rec['priority_class']}, runtime class {rec['runtime_class'] or '-'}"
                                  " (in the lab facts for the app's manifests)", "auto", lambda rec=rec: reg.update(name, extra={"gpu": rec})))
        else:
            steps.append(_request_step(reg, name, "gpu", f"GPU slot for {name} ({g.describe()})", "lab-change", why,
                                       change=g.describe(), key=f"needs:gpu:{g.get('priority')}:{g.get('count')}"))
    models = [i for i in wanted if i.kind == "model"]
    if models:
        gateway = set(settings.get("llm.models") or []) | set(settings.get("needs.models.gateway") or [])
        have = set((x.get("llm") or {}).get("models") or [])
        add = [m.key for m in models if m.key in gateway and m.key not in have]
        if add and settings.get("llm.service_key"):
            def _models(add=add):
                from . import litellm
                api = litellm.LiteLLM.from_settings(settings)
                litellm.ensure_team_models(api, settings)       # a model the team lacks never reaches the key: say so
                new = sorted(have | set(add))
                api.update_models(name, new)
                reg.update(name, extra={"llm": {**(x.get("llm") or {}), "models": new}})
                reg.audit("apply", "models", name, added=add)
            steps.append(Step("model", f"add {', '.join(add)} to the project's AI key", "auto", _models))
        elif any(m.key in gateway for m in models):
            steps.append(Step("model", "models in the AI key: " + ", ".join(m.key for m in models if m.key in gateway),
                              "done" if not add else "manual", note="" if not add else "set llm.service_key"))
        for m in (m for m in models if m.key not in gateway):
            steps.append(_request_step(reg, name, "model", f"model {m.key} ({m.get('model_kind')}) in the lab model store and AI gateway",
                                       "model", why, change="\n".join(filter(None, [f"name: {m.key}", f"kind: {m.get('model_kind')}",
                                                                                   m.get("source") and f"source: {m.get('source')}",
                                                                                   m.get("size_gib") and f"size: {m.get('size_gib')} GiB",
                                                                                   "then add it to the project's AI key (needs.models.gateway)"])),
                                       key=f"needs:model:{m.key}"))
    conns = [i for i in wanted if i.kind == "connection"]
    if conns:
        from . import connections as cx
        inside = [dict(i.spec) for i in conns if cx.in_cluster(i.get("target"))]
        for c in (dict(i.spec) for i in conns if not cx.in_cluster(i.get("target"))):
            steps.append(_request_step(reg, name, "connection", f"firewall: {cx.firewall_change(name, c, x.get('runs_on') or 'its runtime')}",
                                       "network", why, change=cx.firewall_change(name, c, project.get("ip") or x.get("runs_on") or "?"),
                                       key=f"needs:conn:{c['direction']}:{c['target']}:{c.get('port')}"))
        if inside:
            steps.append(connections_step(settings, reg, project, inside, gh_factory))
    from . import provides as pv, session as _session
    ssh = _session.ssh
    for o in (i for i in wanted if i.kind == "provides"):
        rec = {k: o.get(k) for k in ("port", "keys_file", "description")}
        if (x.get("provides") or {}).get(o.key) == rec:
            steps.append(Step("provides", f"provides {o.key} on :{rec['port']}", "done"))
        else:
            def _offer(svc=o.key, rec=rec):
                reg.update(name, extra={"provides": {**((reg.get(name) or {}).get("extra") or {}).get("provides", {}), svc: rec}})
                pv.write_keys_file(ssh, name, rec["keys_file"], pv.keys_lines(reg, svc))
                reg.audit("apply", "provides", name, service=svc, port=rec["port"])
            steps.append(Step("provides", f"offer {o.key} on :{rec['port']} to other projects (keys file {rec['keys_file']})",
                              "auto", _offer))
    offered = pv.providers(reg)
    for it in (i for i in wanted if i.kind == "integration"):
        svc = (settings.get("needs.integrations") or {}).get(it.get("service")) or {}
        prov = offered.get(it.get("service"))
        if not svc and prov and prov["project"] != name:
            steps += service_steps(settings, reg, project, {**prov, "service": it.get("service")}, why)
            continue
        from . import integrations
        if svc.get("provider") in integrations.PROVIDERS:          # ShipOps makes it itself (find-or-create, re-runnable)
            def _make(svc=svc, it=it):
                line = integrations.PROVIDERS[svc["provider"]](settings, svc, integrations.params(it))
                reg.audit("apply", "integration", name, service=it.get("service"), result=line[:300])
                for r in reg.requests(name, ("open", "taken", "waiting-owner")):       # a request filed before the provider existed
                    if r.get("key") == f"needs:integration:{it.key}":
                        reg.request_set(r["id"], "done", note=f"made by ShipOps ({svc['provider']}): {line[:200]}", by="shipops")
                return line
            steps.append(Step("integration", f"{it.get('service')} via {svc['provider']}: " + (it.get("params") or ""), "auto", _make))
            continue
        steps.append(_request_step(reg, name, "integration", f"register {name} with {it.get('service')}" + (f" ({it.get('params')})" if it.get("params") else ""),
                                   "integration", why + (f"; {svc['note']}" if svc.get("note") else ""),
                                   change=f"service: {it.get('service')}\n" + "\n".join((it.get("params") or "").split("; ")),
                                   for_whom=svc.get("for", "operator"), key=f"needs:integration:{it.key}"))
    for r in (i for i in wanted if i.kind == "request"):
        steps.append(_request_step(reg, name, "request", r.get("text"), "other", why, for_whom="owner", key=f"needs:request:{r.key}"))
    steps += secrets_steps(settings, reg, project, [i for i in wanted if i.kind == "secrets"])
    return steps


def secrets_steps(settings, reg, project: dict, items: list, ssh: Callable | None = None) -> list[Step]:
    """needs.secrets: a new set of Vault references waits for the owner's yes (approve); an approved set is
    re-delivered when a value changes in Vault. Gone from project.yaml = the file is removed."""
    from . import session, vmsecrets
    ssh = ssh or session.ssh
    name, x = project["name"], project.get("extra") or {}
    have = x.get("secrets_given") or {}
    if not items:
        if have:
            def _rm():
                vmsecrets.remove(ssh, name)
                reg.update(name, extra={"secrets_given": {}})
                reg.audit("apply", "secrets-removed", name)
            return [Step("secrets", f"remove {vmsecrets.ENV_FILE} (no secrets declared any more)", "auto", _rm)]
        return []
    entries = items[0].get("entries")
    rid, names = items[0].key, ", ".join(f"{e['as']} ({e['vault']})" for e in entries)

    def _give():
        vals = vmsecrets.read(entries, settings.secret)
        vmsecrets.deliver(ssh, name, vals)
        reg.update(name, extra={"secrets_given": {"refs": rid, "values": vmsecrets.values_id(vals), "names": [e["as"] for e in entries]}})
        reg.audit("apply", "secrets-given", name, names=[e["as"] for e in entries], refs=rid)
    if have.get("refs") != rid:
        return [Step("secrets", f"copy from Vault to {name}'s VM ({vmsecrets.ENV_FILE}): {names}", "approve", _give,
                     note="a secret on the VM: the agent there can use it; approve on the dashboard")]
    try:
        current = vmsecrets.values_id(vmsecrets.read(entries, settings.secret))
    except Exception as exc:  # noqa: BLE001 - Vault unreachable: keep what the VM has
        return [Step("secrets", f"secrets on the VM: {names}", "done", note=f"Vault not readable now: {str(exc)[:80]}")]
    if current != have.get("values"):
        return [Step("secrets", f"update {vmsecrets.ENV_FILE} (a value changed in Vault): {names}", "auto", _give)]
    return [Step("secrets", f"secrets on the VM: {names}", "done")]


def service_steps(settings, reg, project: dict, prov: dict, why: str, ssh: Callable | None = None) -> list[Step]:
    """Using a service another project provides: its own key (delivered, hash to the provider), the network path."""
    from . import provides as pv, secretstore, session
    ssh = ssh or session.ssh
    name, x, svc = project["name"], project.get("extra") or {}, prov["service"]
    steps: list[Step] = []
    have = (x.get("services") or {}).get(svc)
    url = pv.address(settings, prov)
    if have and have.get("url") == url and have.get("provider") == prov["project"]:
        steps.append(Step("service", f"{svc} from {prov['project']}: {url}, key in {have['env_file']}", "done"))
    else:
        steps.append(Step("service", f"use {svc} from {prov['project']} ({url or 'no address yet'}): a key of its own in "
                          f"~/.config/shipops/{svc}.env, its hash in {prov['project']}'s keys file", "auto",
                          lambda: pv.give(settings, reg, reg.get(name), prov, ssh, secretstore.put)))
    if pv.same_subnet(project.get("ip"), prov.get("ip")):
        steps.append(Step("service.network", f"{name} -> {prov['project']}:{prov['port']} (same network)", "done"))
    else:
        steps.append(_request_step(reg, name, "service.network", f"firewall: {name} -> {prov['project']}:{prov['port']} ({svc})",
                                   "network", why, change=f"allow {project.get('ip') or name} -> {prov.get('ip') or prov['project']} "
                                   f"tcp/{prov['port']}", key=f"needs:service:{svc}:{prov['port']}"))
    return steps


def connections_step(settings, reg, project: dict, inside: list[dict], gh_factory: Callable | None) -> Step:
    """In-cluster connections: one PR with shipops-connections.yaml in the project's folder (tracked like routes)."""
    from . import connections as cx, scope as scopemod
    name, x = project["name"], project.get("extra") or {}
    made = (x.get("needs_prs") or {}).get("connections") or {}
    want_key = repr(sorted((c["direction"], c["target"], c.get("port")) for c in inside))
    if made.get("gen") != cx.GEN:                  # made by an older generator (e.g. invalid ports): write it again
        made = {k: v for k, v in made.items() if k not in ("key", "merged")}
    if made.get("key") == want_key and made.get("merged"):
        return Step("connections", f"network policies for {len(inside)} connection(s)", "done")
    gh = gh_factory() if gh_factory else None
    if made.get("key") == want_key and made.get("number") and gh:
        try:
            info = gh.pr(made["repo"], made["number"])
            if info.get("merged_at"):
                return Step("connections", f"network policies merged ({made['repo']}#{made['number']})", "auto",
                            lambda: reg.update(name, extra={"needs_prs": {**(x.get("needs_prs") or {}), "connections": {**made, "merged": True}}}))
            if info.get("state") == "open":
                return Step("connections", f"network policies waiting for merge: {made['repo']}#{made['number']}", "done",
                            note=f"say \"merge {made['number']}\" for it")
        except Exception:  # noqa: BLE001
            pass
    if not gh or not scopemod.gitops_repo(settings):
        return Step("connections", f"network policies for {len(inside)} connection(s)", "manual", note="needs the GitOps repo (gitops.repo) and the App")

    def _open():
        from . import release
        repo = scopemod.gitops_repo(settings)
        files = release.repo_yaml_files(gh, repo, "main", prefixes=scopemod.GITOPS_PREFIXES)
        sc = scopemod.load(settings, reg, reg.get(name), gh, files=files)
        others = {c["target"] for c in inside if not c["target"].startswith("ns:")}
        scopes = {o: scopemod.load(settings, reg, reg.get(o), gh, files=files) for o in others if reg.get(o)}
        text, problems = cx.manifests(name, sc, inside, scopes)
        if problems and not text:
            raise ValueError("; ".join(problems))
        folder = sc.paths[0]
        res = open_file_pr(gh, repo, name, "connections", {f"{folder}/{cx.FILE}": text}, folder, cx.FILE,
                           title=f"{name}: network policies from needs.connections",
                           body=(f"Network policies for **{name}**, generated by ShipOps from its `needs.connections`:\n\n"
                                 + "\n".join(f"- {'from' if c['direction'] == 'from' else 'to'} `{c['target']}`" + (f" port {c['port']}/{c['protocol']}" if c.get("port") else "") for c in inside)
                                 + "\n\nAdditive only (`enableDefaultDeny: false`): they open these paths and never close others."
                                 + (f"\n\nNot generated: {'; '.join(problems)}" if problems else "")
                                 + "\n\nMerge on the owner's word (\"merge <number>\" in the project chat)."))
        reg.update(name, extra={"needs_prs": {**(x.get("needs_prs") or {}),
                                              "connections": {**res, "key": want_key, "merged": False, "gen": cx.GEN}}})
        reg.audit("apply", "connections-pr", name, number=res.get("number"))
    return Step("connections", f"open a PR with network policies for {len(inside)} connection(s)", "auto", _open)


def open_file_pr(gh, repo: str, project: str, topic: str, files: dict[str, str], folder: str, fname: str,
                 title: str, body: str) -> dict:
    """Branch shipops/<project>/<topic> from main, write the files (+ the folder's kustomization entry), open the PR.
    The files are checked like the GitOps repo's CI does first: an invalid one opens no PR (the step fails with why)."""
    import base64
    from . import routes as routesmod, validate
    validate.check(files)
    branch = f"shipops/{project}/{topic}"
    base = gh.branch_sha(repo, "main")
    try:
        gh.api("POST", f"/repos/{gh.org}/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": base})
    except Exception:  # noqa: BLE001 - exists: reset it to main so the PR shows only this change
        gh.api("PATCH", f"/repos/{gh.org}/{repo}/git/refs/heads/{branch}", {"sha": base, "force": True})

    def put(path: str, content: str, message: str) -> None:
        cur = None
        try:
            cur = gh.api("GET", f"/repos/{gh.org}/{repo}/contents/{path}?ref={branch}")
        except Exception:  # noqa: BLE001
            pass
        b = {"message": message, "branch": branch, "content": base64.b64encode(content.encode()).decode()}
        if cur and cur.get("sha"):
            b["sha"] = cur["sha"]
        gh.api("PUT", f"/repos/{gh.org}/{repo}/contents/{path}", b)
    for path, text in files.items():
        put(path, text, f"{project}: {title.split(': ', 1)[-1]} (ShipOps)")
    kust = gh.file(repo, f"{folder}/kustomization.yaml", branch) or ""
    new = routesmod.add_to_kustomization(kust, fname) if kust else kust
    if new != kust:
        put(f"{folder}/kustomization.yaml", new, f"{project}: add {fname}")
    prs = gh.api("GET", f"/repos/{gh.org}/{repo}/pulls?head={gh.org}:{branch}&state=open") or []
    pr = prs[0] if prs else gh.api("POST", f"/repos/{gh.org}/{repo}/pulls", {"title": title, "head": branch, "base": "main", "body": body})
    return {"repo": repo, "number": pr.get("number"), "pr": pr.get("html_url"), "branch": branch}


def pending_of(steps: list[Step], applied: set[str] | None = None) -> list[dict]:
    """What still waits on someone: downtime and manual steps not applied (the overview's 'waiting on the owner')."""
    return [{"name": s.name, "what": s.what, "how": s.how, "note": s.note} for s in steps
            if s.how in ("downtime", "approve", "manual") and s.name not in (applied or set())]


def run(steps: list[Step], yes: bool, allow_downtime: bool, out: Callable[[str], None] = print,
        reg=None, project: str | None = None) -> int:
    """Run the steps. With reg + project (a real apply), what still waits is written back at once, so the overview
    does not list applied steps as waiting until the next tick."""
    rc = 0
    applied: set[str] = set()
    for s in steps:
        tag = {"auto": "AUTO", "downtime": "OK? ", "approve": "OK? ", "manual": "TODO", "done": "done", "request": "REQ "}[s.how]
        out(f"  [{tag}] {s.name:14} {s.what}" + (f"   - {s.note}" if s.note else ""))
        if not yes or s.how in ("done", "manual"):
            continue
        if s.how in ("downtime", "approve") and not allow_downtime:
            continue
        if s.run:
            try:
                s.run()
                applied.add(s.name)
                out(f"         {s.name}: applied")
            except Exception as exc:  # noqa: BLE001 - the rest still runs; shown
                out(f"         {s.name}: FAILED {str(exc)[:160]}")
                rc = 1
    if yes and reg is not None and project:
        reg.update(project, extra={"needs_pending": pending_of(steps, applied), "needs_retry": True})  # the tick still re-plans
    return rc


# --- the loop: plans on PRs, apply after merges, downtime steps wait for the owner ---------------------------------
COMMENT_MARK = "<!-- shipops-needs -->"


def pr_comment(gh, repo: str, number: int, lines: list[str], problems: list[str]) -> None:
    """Post or update ShipOps' one plan comment on a PR."""
    body = (f"{COMMENT_MARK}\n**What this PR changes in the project's infrastructure** (from `project.yaml` needs):\n\n```\n"
            + ("\n".join(lines) or "no change") + "\n```\n"
            + ("".join(f"\n**Refused:** {p}" for p in problems)) +
            "\n\nMerging this PR approves these changes: ShipOps then makes them (anything that stops the VM waits for "
            "an Approve on the dashboard; removals need a separate OK).")
    comments = gh.api("GET", f"/repos/{gh.org}/{repo}/issues/{number}/comments?per_page=100") or []
    mine = next((c for c in comments if COMMENT_MARK in (c.get("body") or "")), None)
    if mine:
        if mine.get("body") != body:
            gh.api("PATCH", f"/repos/{gh.org}/{repo}/issues/comments/{mine['id']}", {"body": body})
    else:
        gh.api("POST", f"/repos/{gh.org}/{repo}/issues/{number}/comments", {"body": body})


def settings_fingerprint(settings) -> str:
    """Pure: a hash of the settings that decide how needs are made (references only, never secret values), so a change
    there re-runs the steps without waiting for the next merge."""
    import hashlib
    import json as _json
    part = {k: settings.get(k) for k in ("needs.integrations", "needs.gpu", "needs.models")}
    return hashlib.sha256(_json.dumps(part, sort_keys=True, default=str).encode()).hexdigest()[:16]


def needs_tick(settings, reg, gh_factory, client_factory, live: bool, out=print) -> None:
    """For every project with a repo: (1) a plan comment on each open PR whose head changed; (2) when main changed,
    run the automatic steps (live only) and keep downtime/manual steps for the dashboard."""
    from . import tv
    gh_root = gh_factory()
    for p in reg.all():
        if p.get("state") == "retired" or not p.get("repo") or "/" not in p["repo"]:
            continue
        owner, repo = p["repo"].split("/", 1)
        name, x = p["name"], p.get("extra") or {}
        acc = (settings.get("git.accounts") or {}).get(owner) or {}
        if acc.get("access") == "token":                 # an org reached with the owner's own token (no App)
            if not acc.get("token"):
                continue
            from . import repos as reposmod
            gh = reposmod.TokenGH(owner, settings.secret(acc["token"]))
        else:
            gh = gh_root.for_owner(owner)
        try:
            try:
                prs = gh.pulls(repo, limit=10)
            except Exception as exc:  # noqa: BLE001 - e.g. a token without pull-request access: no PR comments here
                if "403" not in str(exc):
                    raise
                prs = []
            for pr in prs:
                if pr.get("state") != "open":
                    continue
                head = (pr.get("head") or {}).get("sha")
                seen = (x.get("needs_pr_seen") or {}).get(str(pr["number"]))
                if head == seen:
                    continue
                try:
                    wanted = needsmod.resolve(needsmod.from_repo(gh, repo, head), settings, name)
                    plan = needsmod.diff(needsmod.from_json(x.get("needs_made")), wanted)
                    lines, probs = plan.lines(), needsmod.shrink_problems(plan)
                except needsmod.NeedsError as exc:
                    lines, probs = [], [f"project.yaml needs are not valid: {exc}"]
                if live:
                    pr_comment(gh, repo, pr["number"], lines, probs)
                reg.update(name, extra={"needs_pr_seen": {**(x.get("needs_pr_seen") or {}), str(pr["number"]): head}})
            try:
                default = (gh.repo_info(repo) or {}).get("default_branch") or "main"
                main = gh.branch_sha(repo, default)
            except Exception as exc:  # noqa: BLE001 - empty or unreadable repo: nothing to apply
                if "409" in str(exc) or "404" in str(exc):
                    continue
                raise
            conf = settings_fingerprint(settings)          # e.g. an integration provider set up after the merge
            if main == x.get("needs_main_seen") and not x.get("needs_retry") and conf == x.get("needs_settings_seen", conf):
                continue
            document = needsmod.project_from_repo(gh, repo, main)
            wanted = needsmod.resolve((document or {}).get("needs") or {}, settings, name)
            # Only a default-branch observation may change the War Room. Keep
            # the registry override intact when a declaration is removed.
            observed = {"needs_main_seen": main}
            # Some readers return None for both absent and unreadable files.
            building = (document or {}).get("building")
            if building in tv.ENUMS["building"]:
                observed["declared_building"] = building
            elif document is not None and x.get("declared_building") is not None:
                observed["declared_building"] = None
            if not wanted:                                  # no needs declared: nothing to do
                reg.update(name, extra=observed)
                continue
            client = client_factory() if p.get("vm_ext_id") else None
            steps = plan_steps(settings, reg, reg.get(name), wanted, client=client, gh_factory=gh_factory)
            failed = 0
            if live:
                for s in steps:
                    if s.how in ("auto", "request") and s.run:
                        try:
                            s.run()
                        except Exception as exc:  # noqa: BLE001 - recorded for the dashboard
                            failed += 1
                            reg.audit("apply", f"{s.name}-failed", name, error=str(exc)[:200])
            pending = pending_of(steps)
            reg.update(name, extra={**observed, "needs_pending": pending, "needs_retry": bool(failed),
                                    "needs_settings_seen": conf})
            if pending or failed:
                out(f"needs     {name}: {len(pending)} waiting, {failed} failed")
        except Exception as exc:  # noqa: BLE001 - one project never stops the others
            out(f"needs     {name}: {str(exc)[:160]}")
