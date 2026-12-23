"""shipops: one VM per coding project.

  shipops new <name> --idea "..." [--owner <owner>] [--public|--private] [--account <acct>] [--size s|m|l] [--model opus] [--cluster NAME] [--yes]
  shipops adopt <name> --repo OWNER/REPO [--subdir PATH] [--owner ...]   register an existing repo, no VM yet
  shipops change <name> "<request>" [--model M] [--yes]                    same VM for life: wake, log in, hand over
  shipops retire <name> [--yes]                                            delete the VM (repo stays)
  shipops list | status <name> | health [<name>]
  shipops login <name> [--code CODE]   relay the agent login (URL out, code back)
  shipops session <name>               start or show the agent session, print the link
  shipops stop <name> | start <name>
  shipops capacity
  shipops tofu-entry <name>            the import line for the project_vms map (for the record PR)

Anything that creates or deletes a VM is a dry run unless --yes is given AND hypervisor.allow_create is true.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
from typing import Any

from . import authkeys, cloudinit, config, controller, doctor, gate, hostflow, image, keys, nutanix, projectspec, registry, servermenu, session, steward, tofu, vault, shortlink

ACTOR = "shipops-cli"
EXIT_NEEDS_LOGIN = 3


# --- helpers ------------------------------------------------------------------------------------------------
def prism(settings: config.Settings) -> nutanix.PrismClient:
    return nutanix.PrismClient(
        settings.require("hypervisor.endpoint"),
        maybe_secret(settings, settings.require("hypervisor.username")),
        settings.secret(settings.require("hypervisor.password")),
        verify_tls=bool(settings.get("hypervisor.verify_tls", True)),
        vmm_version=settings.get("hypervisor.vmm_version", "v4.0"),
    )


def vm_name(settings: config.Settings, project: str) -> str:
    prefix = settings.get("hypervisor.vm_name_prefix", "shipops-")
    return project if project.startswith(prefix) else f"{prefix}{project}"


def maybe_secret(settings: config.Settings, value: str) -> str:
    """Usernames may be plain text; anything that looks like a reference is resolved."""
    return settings.secret(value) if value.split(":", 1)[0] in ("env", "file", "vault") else value


def live_allowed(args: argparse.Namespace, settings: config.Settings) -> bool:
    return bool(getattr(args, "yes", False)) and bool(settings.get("hypervisor.allow_create", False))


def need(reg: registry.Registry, name: str) -> dict[str, Any]:
    p = reg.get(name)
    if not p:
        raise SystemExit(f"no project {name} (shipops new / shipops adopt)")
    return p


def pick_cluster(settings: config.Settings, client: nutanix.PrismClient | None, want: str | None,
                 memory_gib: int) -> str:
    clusters = settings.clusters()
    if want:
        if want not in clusters:
            raise config.ConfigError(f"unknown cluster {want}; known: {', '.join(clusters)}")
        return want
    if client is None or len(clusters) == 1:
        return next(iter(clusters))
    best, best_free = None, -1.0
    for name, c in clusters.items():
        free = client.cluster_load(c["ext_id"])["mem_free_gib"]
        if free > best_free:
            best, best_free = name, free
    if best is None or best_free < memory_gib:
        raise SystemExit(f"no cluster has {memory_gib} GiB free (best: {best} with {best_free:.0f} GiB)")
    return best


def wait_ip(client: nutanix.PrismClient, vm_id: str, timeout: int = 300) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        vm, _ = client.get_vm(vm_id)
        ip = nutanix.vm_ipv4(vm)
        if ip:
            return ip
        time.sleep(5)
    raise SystemExit("VM has no IP after 5 minutes; check the subnet/IPAM")


def wait_ready(client: nutanix.PrismClient, vm_id: str, name: str, timeout: int = 900) -> str:
    """wait_ssh, but if the VM does not answer, re-read its address from Prism (it can change after the first
    report) and try again on the new one. Returns the address that worked."""
    ip = wait_ip(client, vm_id)
    for attempt in (1, 2):
        try:
            wait_ssh(name, timeout=timeout // 2 if attempt == 1 else timeout - timeout // 2)
            return ip
        except SystemExit as exc:
            new_ip = wait_ip(client, vm_id)
            if attempt == 2:
                raise
            if new_ip != ip:
                print(f"note      {name}: address changed {ip} -> {new_ip}, retrying")
                keys.write_host_entry(name, new_ip)
                ip = new_ip
            else:
                print(f"note      {name}: no answer on {ip} yet ({str(exc)[-80:]}), waiting longer")
    return ip


def wait_ssh(name: str, timeout: int = 900) -> None:
    """Wait until SSH answers and cloud-init has finished (exit 0 = done, 2 = done with recoverable errors)."""
    import subprocess
    deadline, last = time.time() + timeout, ""
    while time.time() < deadline:
        try:
            r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", name,
                                "SHIPOPS_NO_TMUX=1 cloud-init status --wait"], capture_output=True, text=True,
                               timeout=600)
            if r.returncode in (0, 2):
                return
            last = (r.stderr or r.stdout).strip().splitlines()[-1:] or [f"exit {r.returncode}"]
            last = last[0][:200]
        except subprocess.TimeoutExpired:
            last = "cloud-init still running after 600 s"
        time.sleep(10)
    raise SystemExit(f"{name}: not ready (SSH + cloud-init) after {timeout}s; last: {last}")


# --- VM provisioning (shared by new and change) -------------------------------------------------------------
def provision(name: str, settings: config.Settings, reg: registry.Registry, *, size_key: str, cluster: str | None,
              idea: str, live: bool, show_spec: bool = False, check_capacity: bool = False, kvm: bool = False) -> int:
    size = settings.sizes()[size_key]
    start, top, _ = _base_ceiling(settings, size_key, name)          # runs at the base size, grows up to top (+ disk of size)
    client = prism(settings) if live or check_capacity else None
    cluster_name = pick_cluster(settings, client, cluster, size["memory_gib"])
    c = settings.clusters()[cluster_name]
    image_ext_id, from_golden = c["image_ext_id"], False
    if settings.get("image.require_golden", True):
        g = image.gate(reg.images(), max_age_days=int(settings.get("image.max_age_days", 7)))
        print(f"image     {g.reason}")
        if not g.ok:
            if live:
                raise SystemExit("refusing to create a VM: " + g.reason)
        else:
            image_ext_id, from_golden = g.image["ext_id"], True
    pub = keys.ensure_key(name)[1] if live else f"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICreatedOnYes shipops-{name}"
    user_data = cloudinit.render(cloudinit.VmUserData(
        name=name, ssh_public_keys=[pub, *(settings.get("access.owner_ssh_keys") or [])],
        git_name=settings.require("git.author_name"), git_email=settings.require("git.author_email"),
        timezone=settings.get("vm.timezone", "UTC"),
        apt_mirror=settings.get("vm.apt_mirror", "http://archive.ubuntu.com/ubuntu"),
        gate_host=settings.get("gate.host", ""), gate_user=settings.get("gate.user", ""),
        gate_port=settings.get("gate.port"),
        lab_repos=[r for r in settings.get("git.lab_repos") or [] if r != name],
        install_claude=not from_golden, tmux_conf=servermenu.tmux_lines(settings), kvm=kvm))
    spec = nutanix.build_vm_spec(nutanix.VmRequest(
        name=vm_name(settings, name), cluster_ext_id=c["ext_id"], subnet_ext_id=c["subnet_ext_id"],
        storage_container_ext_id=c["storage_container_ext_id"], image_ext_id=image_ext_id,
        vcpu=start["vcpu"], memory_gib=start["memory_gib"], disk_gib=size["disk_gib"],
        user_data=user_data, description=f"shipops project {name}: {idea[:200]}", kvm=kvm,
        cdrom=from_golden and guest_tools_on(settings) and image.has_ngt(g.image)),
        vmm_version=settings.get("hypervisor.vmm_version", "v4.0"))
    if spec.get("enabledCpuFeatures"):
        print("kvm       hardware virtualization on (/dev/kvm, dev user in group kvm)")
    print(f"vm        {spec['name']} on {cluster_name}: {start['vcpu']} vCPU / {start['memory_gib']} GiB / "
          f"{size['disk_gib']} GiB (base size" + ("" if top == start else f"; grows up to {top['vcpu']} vCPU / {top['memory_gib']} GiB when it needs to") + ")")
    if not live:
        if show_spec:
            shown = json.loads(json.dumps(spec))
            shown["guestCustomization"]["config"]["cloudInitScript"]["value"] = "<base64 of user-data below>"
            print(json.dumps(shown, indent=2))
            print(user_data)
        print("DRY RUN. Re-run with --yes (and hypervisor.allow_create: true) to create the VM.")
        return 0
    assert client is not None
    reg.update(name, cluster=cluster_name, size=size_key, state="creating", **({"extra": {"kvm": True}} if spec.get("enabledCpuFeatures") else {}))
    reg.audit(ACTOR, "vm-create-start", name, cluster=cluster_name, size=size_key)
    vm_id = create_vm_cdrom(client, spec)
    reg.update(name, vm_ext_id=vm_id, state="created")
    if spec.get("cdRoms"):                                # the image has NGT: this VM's own config, read at first boot
        said = give_guest_tools(client, vm_id, config_only=True)
        print(f"ngt       guest tools config: {said}")
        reg.audit(ACTOR, "guest-tools", name, result=said[:120])
    client.power(vm_id, "power-on")
    ip = wait_ip(client, vm_id)
    reg.update(name, ip=ip, state="booting")
    keys.write_host_entry(name, ip)
    reg.audit(ACTOR, "vm-create-done", name, vm=vm_id, ip=ip)
    for rid in servermenu.file_ssh_access(settings, reg, name, ip):    # port 22 from the steward VM (operator request)
        print(f"request   #{rid}: firewall, SSH from the steward VM to {name} ({ip})")
    print(f"created   {vm_id}  ip {ip}  -> ssh dev@{name}")
    print(f"record    add to project_vms: {tofu.map_entry(name, spec['name'], vm_id, cluster_name).strip()}")
    if not keys.main_config_includes_ours():
        print("note: add `Include config.d/*` to the top of ~/.ssh/config so `ssh <project>` works")
    return 0


# --- commands -----------------------------------------------------------------------------------------------
def cmd_new(args, settings, reg) -> int:
    from . import repos
    name = cloudinit.validate_name(args.name)
    tgt = repos.target(settings, args.account, args.visibility, args.owner)    # ValueError -> "error: ..."
    args.owner, args.account, args.visibility = tgt["owner"], tgt["account"], tgt["visibility"]
    if tgt["account"]:
        print(f"repo to   {tgt['account']}/{name} ({tgt['visibility']}, owner {tgt['owner']})")
    if reg.get(name):
        print(f"{name} already exists. Use: shipops change {name} \"<request>\"")
        return 1
    print(f"project   {name}  ({args.owner}, harness {args.harness}, model {args.model or 'default'})")
    if args.harness == "opencode" and hostflow.enabled(settings) and not args.own_vm:
        return hostflow.new(name, args.idea, args.owner, args.model, args.sensitive, bool(args.yes), settings, reg, repo_create)
    live = live_allowed(args, settings)
    if live:
        reg.create(name, owner=args.owner, harness=args.harness, model=args.model, size=args.size, state="idea",
                   workdir=f"~/shipops/{name}", extra={"idea": args.idea})
    rc = provision(name, settings, reg, size_key=args.size, cluster=args.cluster, idea=args.idea, live=live,
                   show_spec=args.show_spec, check_capacity=args.check_capacity, kvm=args.kvm)
    if live and rc == 0 and settings.get("git.repo_helper.host"):
        res = repo_create(settings, name, args.account, args.visibility, args.owner)
        print(f"repo      {res.get('repo') if res.get('ok') else 'NOT created: ' + str(res.get('error'))}"
              + (f" ({res.get('visibility')}, main {'protected' if res.get('protected') else 'NOT protected'})" if res.get("ok") else ""))
        if res.get("ok"):
            reg.update(name, repo=res["repo"])
    if live and rc == 0:
        print(f"next      shipops change {name} \"{args.idea}\"   (logs in if needed, starts the session)")
    return rc


def cmd_adopt(args, settings, reg) -> int:
    name = cloudinit.validate_name(args.name)
    if reg.get(name):
        print(f"{name} already exists")
        return 1
    workdir = f"~/shipops/{name}" + (f"/{args.subdir.strip('/')}" if args.subdir else "")
    reg.create(name, owner=args.owner, harness=args.harness, state="imported", repo=args.repo, workdir=workdir,
               extra={"subdir": args.subdir or "", "idea": args.note or f"adopted {args.repo}"})
    reg.audit(ACTOR, "adopt", name, repo=args.repo, subdir=args.subdir)
    print(f"adopted   {name}: {args.repo}" + (f" (folder {args.subdir})" if args.subdir else "") +
          ". No VM yet; the first `shipops change` creates it.")
    return 0


def cmd_import(args, settings, reg) -> int:
    """List apps that already exist (GitHub + GitOps); with --apply, register the named ones (no VM, nothing touched)."""
    from . import importer
    try:
        rows = importer.discover(settings)
    except RuntimeError as exc:                   # gh missing / not logged in
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.names:
        unknown = [n for n in args.names if n not in {c["name"] for c in rows}]
        if unknown:
            print(f"not found: {', '.join(unknown)} (run `shipops import` for the list)", file=sys.stderr)
            return 1
        rows = [c for c in rows if c["name"] in args.names]
    if args.json:
        print(json.dumps(rows, indent=2))
        if not args.apply:
            return 0
    elif not args.apply:
        print(f"{'NAME':22} {'STATUS':9} {'RUNS ON':8} {'CODE':8} {'IN SHIPOPS':10} URL / REPO")
        for c in rows:
            have = reg.get(c["name"])
            print(f"{c['name']:22} {'live' if c['deployed'] else 'code':9} {c['runs_on'] or '-':8} "
                  f"{'private' if c['private'] else 'public':8} {('yes' if have else '-'):10} {c['live_url'] or c['repo']}")
        print(f"\n{len(rows)} candidates. Register: shipops import --apply <name> [<name> ...]")
        return 0
    if not args.names:
        print("--apply needs the names to register (nothing is imported by default)", file=sys.stderr)
        return 1
    from . import repos
    for c in rows:
        name = cloudinit.validate_name(c["name"])
        c["owner"] = c.get("owner") or repos.owner_of(settings, c["repo"].split("/")[0])   # the account says whose it is
        x, have = importer.record(c), reg.get(name)
        if have and not have["extra"].get("imported"):
            print(f"skip      {name}: already a ShipOps project (not an import); left as it is")
            continue
        if have:
            reg.update(name, repo=c["repo"], extra=x, **({"owner": c["owner"]} if c.get("owner") else {}))
            print(f"refreshed {name}")
        else:
            reg.create(name, owner=c.get("owner") or "personal", harness="claude", state="imported", repo=c["repo"],
                       workdir=f"~/shipops/{name}", extra=x)
            print(f"imported  {name}: {c['repo']}" + (f", live at {c['live_url']}" if c["deployed"] and c["live_url"] else ""))
        reg.audit(ACTOR, "import", name, repo=c["repo"], paths=c["paths"], refreshed=bool(have))
    with_vm = [n for n in args.names if (reg.get(n) or {}).get("ip")]     # an import that already has a VM: owner keys
    if with_vm:
        authkeys.sync(settings, reg, with_vm, out=lambda m: print("keys    " + m))
    print("No VMs were created; the first `shipops change <name>` creates one.")
    return 0


def cmd_github(args, settings, reg) -> int:
    """GitHub setup from settings (githubsetup.py): app <code> | check | token <account>."""
    from . import githubsetup
    if args.action == "app":
        return githubsetup.app(settings, args.arg or "")
    if args.action == "check":
        return githubsetup.check(settings)
    return githubsetup.token(settings, args.arg or "")


def cmd_needs(args, settings, reg) -> int:
    """What a project needs (project.yaml `needs:` at a ref) against what ShipOps has made for it: the plan."""
    from . import needs
    p = need(reg, args.name)
    if not p.get("repo"):
        print(f"{p['name']} has no repo", file=sys.stderr)
        return 1
    owner, repo = p["repo"].split("/", 1)
    gh = gate._github(settings).for_owner(owner)
    try:
        wanted = needs.resolve(needs.from_repo(gh, repo, args.ref), settings, p["name"])
    except needs.NeedsError as exc:
        print(f"needs in {p['repo']}@{args.ref} are not valid: {exc}", file=sys.stderr)
        return 1
    plan = needs.diff(needs.from_json(p["extra"].get("needs_made")), wanted)
    if plan.empty():
        print(f"{p['name']}: nothing to change ({len(wanted)} needs, all in place)")
        return 0
    print(f"{p['name']} needs ({p['repo']}@{args.ref}):")
    for line in plan.lines():
        print(f"  {line}")
    for prob in needs.shrink_problems(plan):
        print(f"  REFUSED: {prob}")
    for i in wanted:
        if i.kind == "storage" and i.get("tier") == "nfs":
            print(f"  note: storage {i.key} on {needs.volume(settings, i.get('speed')) or '(set needs.storage.volumes.' + i.get('speed') + ')'}")
    return 0


def cmd_apply(args, settings, reg) -> int:
    """Carry out a project's plan (dry run unless --yes; --allow-downtime for steps that stop the VM briefly)."""
    from . import apply as applymod, needs
    p = need(reg, args.name)
    owner, repo = p["repo"].split("/", 1)
    wanted = needs.resolve(needs.from_repo(gate._github(settings).for_owner(owner), repo, args.ref), settings, p["name"])
    client = prism(settings) if p.get("vm_ext_id") else None
    steps = applymod.plan_steps(settings, reg, p, wanted, client=client, gh_factory=lambda: gate._github(settings))
    print(f"{p['name']} ({p['repo']}@{args.ref}): {'applying' if args.yes else 'dry run'}")
    rc = applymod.run(steps, args.yes, args.allow_downtime, reg=reg, project=p["name"])
    if not args.yes:
        print("Run with --yes to apply the AUTO steps (and --allow-downtime for the OK? ones).")
    return rc


def cmd_storage(args, settings, reg) -> int:
    """One-time: create ShipOps' own NAS account with an administrator's login (from the environment, never printed),
    store its password in secrets.store and point needs.storage at it."""
    import os
    from . import secretstore, synology
    url = args.url or (settings.get("needs.storage.synology") or {}).get("url")
    admin, admin_pw = os.environ.get("SHIPOPS_NAS_ADMIN_USER"), os.environ.get("SHIPOPS_NAS_ADMIN_PASSWORD")
    if not (url and admin and admin_pw):
        print("needs --url (DSM WebAPI, e.g. http://nas:5000) and SHIPOPS_NAS_ADMIN_USER / SHIPOPS_NAS_ADMIN_PASSWORD in the "
              "environment (an administrator, used once)", file=sys.stderr)
        return 2
    with synology.DSM(url, admin, admin_pw) as dsm:
        pw = dsm.create_account(args.name)
    ref = secretstore.put(settings, "NAS_PASSWORD", pw)
    del pw
    config.write_overlay(settings, "storage", {"needs": {"storage": {"provider": "synology", "synology": {
        "url": url, "user": args.name, "password": ref, "nfs": {"privilege": "rw", "root_squash": "root", "async": True}}}}})
    with synology.DSM.from_settings(config.load(settings.path)) as dsm:       # prove the new account logs in
        n = len(dsm.shares())
    print(f"NAS account {args.name} created (administrators: DSM needs it to create shares); password stored ({ref.split('#')[0]}); "
          f"it logs in and sees {n} shares. ShipOps now creates project shares itself.")
    return 0


def cmd_repo(args, settings, reg) -> int:
    """Point a project at another GitHub repo (e.g. moved to a work org): the owner's account for that org (git.owners)
    must already reach it. Dry run without --yes. The old repo is kept as `previous_repo`; nothing on GitHub changes."""
    import re

    from . import repos
    p = reg.get(args.name)
    if not p:
        print(f"no project {args.name}", file=sys.stderr)
        return 1
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}", args.repo or ""):
        print("repo: OWNER/REPO", file=sys.stderr)
        return 2
    owner = repos.owner_of(settings, args.repo.split("/")[0])
    if not owner:
        print(f"no git.owners entry covers {args.repo.split('/')[0]}: ShipOps has no access there", file=sys.stderr)
        return 1
    print(f"{args.name}: repo {p.get('repo')} -> {args.repo} (owner {p.get('owner')} -> {owner})")
    if not args.yes:
        print("dry run: add --yes to save it")
        return 0
    extra = {"previous_repo": p.get("repo") or ""}
    if (p.get("extra") or {}).get("release_repo") == args.repo:
        extra["release_repo"] = None
    reg.update(args.name, repo=args.repo, owner=owner, extra=extra)
    reg.audit("cli", "repo", args.name, old=p.get("repo"), new=args.repo, owner=owner)
    print("saved: run `shipops sync-context " + args.name + "` so the VM's git credentials follow")
    return 0


def cmd_adopt_vm(args, settings, reg) -> int:
    import shlex
    from . import repos
    """Bring a VM you already work on into ShipOps: registered as it is, reporting back (agents working/waiting, load,
    commits, pipeline), never stopped, shrunk or resized by ShipOps. Only ShipOps' own SSH key (the owner adds it once) and the reporting
    hooks are added to it."""
    name = cloudinit.validate_name(args.name)
    existing = reg.get(name)
    if existing and existing.get("vm_ext_id"):
        print(f"{name} already has a VM", file=sys.stderr)
        return 1
    client = prism(settings)
    vms = list(client.find_vms(args.vm)) if hasattr(client, "find_vms") else []
    vm = next((v for v in vms if v.get("name") == args.vm), None)
    if not vm:
        print(f"no VM named {args.vm} in Prism", file=sys.stderr)
        return 1
    ip = nutanix.vm_ipv4(vm)
    cluster = next((k for k, c in settings.clusters().items() if c.get("ext_id") == (vm.get("cluster") or {}).get("extId")), None)
    _, pub = keys.ensure_key(name)                  # ShipOps' own key: wherever ShipOps runs, it can reach the VM
    keys.write_host_entry(name, ip, user=args.user, own_key=True)
    out = session.ssh(name, f"test -d {shlex.quote(args.path)}/.git && echo REPO-OK; " + session.hooks_script(), timeout=60, check=False)
    if "hooks ok" not in out:
        print(f"could not reach {args.user}@{ip} or install the hooks: {out.strip()[-200:]}", file=sys.stderr)
        print(f"if ShipOps' key is not on the VM yet, add it there and run this again:\n"
              f"  echo '{pub}' >> ~/.ssh/authorized_keys", file=sys.stderr)
        return 1
    repo = args.repo or (existing or {}).get("repo")
    owner = args.owner or (existing or {}).get("owner") or (repos.owner_of(settings, repo.split("/")[0]) if repo else None) or "personal"
    extra = {"adopted": True, "repo_path": args.path.replace("~", "$HOME", 1), "ssh_user": args.user, "runs_on": "vm-only",
             **({"release_repo": args.release_repo} if args.release_repo else {}),
             **({"idea": args.note} if args.note else ({} if existing else {"idea": f"adopted VM {args.vm}"}))}
    if existing:                                    # an imported project gets its VM attached (no second project)
        reg.update(name, owner=owner, state="active", vm_ext_id=vm.get("extId"), ip=ip, cluster=cluster, repo=repo,
                   workdir=args.path, extra=extra)
    else:
        reg.create(name, owner=owner, harness="claude", state="active", vm_ext_id=vm.get("extId"), ip=ip, cluster=cluster,
                   repo=repo, workdir=args.path, extra=extra)
    reg.audit(ACTOR, "adopt-vm", name, vm=args.vm, ip=ip, repo=args.repo)
    session.ssh(name, servermenu.tmux_script(servermenu.tmux_lines(settings)), timeout=30, check=False)   # mouse scrolling
    authkeys.sync(settings, reg, [name], out=lambda m: print("keys    " + m))   # owner keys (access.owner_ssh_keys)
    for rid in servermenu.file_ssh_access(settings, reg, name, ip, (existing or {}).get("ip")):
        print(f"request   #{rid}: firewall, SSH from the steward VM to {name} ({ip})")
    print(f"adopted   {name}: VM {args.vm} ({ip}, cluster {cluster}), ssh {args.user}@{name}; repo {repo or '-'} at {args.path}"
          f"{'' if 'REPO-OK' in out else ' (no git repo found there)'}")
    print("          reporting hooks installed; ShipOps never stops, shrinks or resizes this VM")
    return 0


def cmd_vm(args, settings, reg) -> int:
    """Create a project's build VM now (no agent started) and bring the project in as it is: working copy, the Claude
    sessions it was built in, local notes. The first change later only needs the Claude login."""
    from . import importvm, vmtools
    p = need(reg, args.name)
    name = p["name"]
    if args.paths:
        reg.update(name, extra={"paths": args.paths}); p = reg.get(name)
        print(f"paths     merges limited to {', '.join(args.paths)}")
    if not p.get("vm_ext_id"):
        if args.size:
            reg.update(name, size=args.size)
        rc = provision(name, settings, reg, size_key=args.size or p.get("size") or "xs", cluster=args.cluster or p.get("cluster"),
                       idea=p["extra"].get("idea") or name, live=True)
        if rc:
            return rc
        p = need(reg, name)
        wait_ready(prism(settings), p["vm_ext_id"], name)
    print(f"vm        {name} ({p.get('ip')}, size {p.get('size')})")
    if p.get("repo") and not p["extra"].get("gate_ok"):
        g = gate.grant(settings, name, name)
        print(f"gate      {'ok' if g['ok'] else 'NOT reachable: ' + g['detail']}")
        if not g["ok"]:
            return 1
        reg.update(name, extra={"gate_ok": True})
    if not p["extra"].get("gh_ok") and vmtools.install_gh(name, session.ssh):
        reg.update(name, extra={"gh_ok": True})
    push_context(settings, reg, name)
    print(f"repo      {session.ensure_repo(name, name, p.get('repo'), p.get('workdir'))}")
    vm_repo = f"/home/dev/shipops/{name}"
    if args.from_path:
        how = importvm.copy_tree(args.from_path, name, vm_repo)
        if p.get("repo"):                            # origin = the project's repo (a local .git may point elsewhere)
            want = f"https://github.com/{p['repo']}.git"
            session.ssh(name, f"cd {vm_repo} && cur=$(git remote get-url origin 2>/dev/null); "
                              f"if [ \"$cur\" != {want} ]; then [ -n \"$cur\" ] && (git remote get-url upstream >/dev/null 2>&1 || "
                              f"git remote add upstream \"$cur\"); git remote set-url origin {want} 2>/dev/null || git remote add origin {want}; fi",
                        check=False)
        print(f"code      {args.from_path} copied {how}; origin = {p.get('repo')}")
    if args.sessions:
        folder = args.sessions_folder or "~/.claude/projects/" + importvm.claude_dir(os.path.expanduser(args.from_path or "~"))
        files = importvm.pick_sessions(folder, args.sessions, args.min_mentions) if args.sessions != "*" else \
            sorted(glob.glob(os.path.join(os.path.expanduser(folder), "*.jsonl")))
        n = importvm.copy_sessions(files, name, vm_repo, session.ssh)
        print(f"sessions  {n} copied ({folder}, matching {args.sessions!r}): claude --resume on the VM lists them")
    if args.notes:
        text = "\n\n".join(open(os.path.expanduser(f)).read() for f in args.notes)
        importvm.write_notes(name, vm_repo, f"# Notes carried over (local only, never committed)\n\n{text}", session.ssh)
        print("notes     NOTES.local.md (excluded from Git)")
    reg.update(name, state="cold" if p["state"] == "imported" else p["state"], extra={"guide_v1": True, "imported_into_vm": True})
    reg.audit(ACTOR, "vm-import", name, source=args.from_path, sessions=args.sessions)
    print(f"next      talk to it: shipops change {name} \"...\" (asks for the Claude login the first time)")
    return 0


def cmd_dns(args, settings, reg) -> int:
    """Show the project VM DNS records, or (--yes) push them to the DNS server."""
    from . import dns
    for r in dns.records(reg, (settings.get("dns") or {}).get("domain", "lan")):
        print(f"  {r}")
    if args.yes:
        print(dns.sync(settings, reg))
    return 0


def cmd_publish(args, settings, reg) -> int:
    """Make a project public as a fresh repo (clean history) in its owner's public account, after scans. Dry run
    unless --yes, and --yes only on the owner's word."""
    from . import gate, publish
    p = need(reg, args.name)
    res = publish.publish(settings, p, lambda: gate._github(settings), to=args.to, as_name=args.as_name, yes=args.yes)
    if res.get("refused"):
        print(f"NOT published: {len(res['refused']) + res.get('more', 0)} finding(s) in {res.get('from')}:")
        for r in res["refused"]:
            print(f"  - {r}")
        print("Fix them in the private repo (or add a path to publish.exclude), then run again.")
        reg.audit(ACTOR, "publish-refused", p["name"], findings=len(res["refused"]))
        return 1
    if not res.get("ok"):
        print(f"error: {res.get('error')}", file=sys.stderr)
        return 1
    if res.get("dry_run"):
        print(f"would publish {res['from']} -> {res['to']} (public, {res['files']} files, clean history); scans clean")
        print("Run again with --yes, on the owner's word.")
        return 0
    reg.update(p["name"], extra={"public_repo": res["repo"], "public": True, "code": "public"})
    reg.audit(ACTOR, "published", p["name"], source=res["from"], repo=res["repo"],
              sent=publish.went_out(res))
    if res.get("pr") and not res.get("updated"):
        print(f"NOT live yet: {res['repo']} has the new copy as PR #{res['pr']}: {res.get('note')} {res.get('pr_url', '')}".rstrip())
        return 1
    print(f"published {res['repo']} from {res['from']} (main {'protected' if res.get('protected') else 'NOT protected'})")
    if res.get("tags"):
        print(f"tagged    {', '.join(res['tags'])} on the public copy (its release workflows run)")
    if res.get("tag_error"):
        print(f"tags      not carried over: {res['tag_error']}")
    return 0


def cmd_change(args, settings, reg) -> int:
    p = need(reg, args.name)
    if p["extra"].get("runs_on_host"):
        return hostflow.change(p, args.request, args.model, settings, reg)
    name = p["name"]
    model = args.model or p.get("model")
    if args.model and args.model != p.get("model"):
        reg.update(name, model=args.model)
    reg.audit(ACTOR, "change" if args.request else "open-session", name, request=args.request[:500], model=model)
    reg.update(name, extra={"last_activity": time.time()})

    # 1. a VM: create it the first time (adopted projects), otherwise wake it and give it its full size back
    if not p.get("vm_ext_id"):
        print(f"{name} has no VM yet")
        rc = provision(name, settings, reg, size_key=p.get("size") or "m", cluster=p.get("cluster"),
                       idea=p["extra"].get("idea", args.request), live=live_allowed(args, settings))
        if rc or not live_allowed(args, settings):
            return rc
        p = need(reg, name)
        wait_ready(prism(settings), p["vm_ext_id"], name)
    else:
        client = prism(settings)
        vm, _ = client.get_vm(p["vm_ext_id"])
        size = _base_ceiling(settings, p.get("size"), name)[0]          # work starts at the base size; it grows if it must
        if vm.get("powerState") != "ON":
            if (vm.get("numSockets") or 1) < size["vcpu"] or (vm.get("memorySizeBytes") or 0) < size["memory_gib"] * nutanix.GIB:
                print(f"sizing    {name} to {size['vcpu']} vCPU / {size['memory_gib']} GiB while off")
                client.resize(p["vm_ext_id"], vcpu=size["vcpu"], memory_gib=size["memory_gib"])   # always takes while off
                reg.audit(ACTOR, "scale-up", name, vcpu=size["vcpu"], memory_gib=size["memory_gib"], off=True)
                reg.update(name, extra={"resize_pending": None})
                vm = client.get_vm(p["vm_ext_id"])[0]
            print(f"starting  {name}")
            client.power(p["vm_ext_id"], "power-on")
            wait_ssh(name)
        if (vm.get("numSockets") or 1) < size["vcpu"] or (vm.get("memorySizeBytes") or 0) < size["memory_gib"] * nutanix.GIB:
            print(f"scaling   {name} up to its base size, {size['vcpu']} vCPU / {size['memory_gib']} GiB (hot-add)")
            try:
                client.resize(p["vm_ext_id"], vcpu=size["vcpu"], memory_gib=size["memory_gib"])
                reg.audit(ACTOR, "scale-up", name, vcpu=size["vcpu"], memory_gib=size["memory_gib"])
                reg.update(name, extra={"resize_pending": None})
            except Exception as exc:  # noqa: BLE001 - the change goes on at the current size
                err = str(exc)[:200]
                print(f"scaling   refused while on ({err}); the size takes at the next start from off "
                      f"(shipops stop {name}, then shipops start {name})")
                reg.update(name, extra={"resize_pending": {"vcpu": size["vcpu"], "memory_gib": size["memory_gib"],
                                                           "error": err, "at": time.time()}})
                reg.audit(ACTOR, "resize-refused", name, error=err, vcpu=size["vcpu"], memory_gib=size["memory_gib"])

        wait_ready(client, p["vm_ext_id"], name)   # a just-created or just-started VM may still be booting

    # 2. the VM's way to the gate (tokens, merges): granted once per project, checked with a ping
    if p.get("repo") and not p["extra"].get("gate_ok"):
        g = gate.grant(settings, name, name)
        print(f"gate      {'ok' if g['ok'] else 'NOT reachable: ' + g['detail']}")
        if not g["ok"]:
            return 1
        reg.update(name, extra={"gate_ok": True})

    # 2b. tools the agent needs: gh through the gate (to open its PR), the project's own AI key (if an AI gateway is set)
    if p.get("repo") and not p["extra"].get("gh_ok"):
        from . import vmtools
        ok = vmtools.install_gh(name, session.ssh)
        print(f"gh        {'ok (token from the gate)' if ok else 'NOT working'}")
        if ok:
            reg.update(name, extra={"gh_ok": True})
    if p.get("repo"):
        push_context(settings, reg, name)
    if settings.get("llm.base_url") and settings.get("llm.service_key") and not p["extra"].get("llm"):
        from . import vmtools
        try:
            rec = vmtools.give_llm_key(settings, p, name, session.ssh)
            reg.update(name, extra={"llm": rec})
            reg.audit(ACTOR, "llm-key-create", name, alias=rec["alias"], models=rec["models"])
            print(f"ai key    {rec['alias']} ({', '.join(rec['models'])}) in ~/.config/shipops/llm.env")
        except Exception as exc:  # noqa: BLE001 - the agent can still work; shown so the owner can fix it
            print(f"ai key    NOT created: {str(exc)[:160]}")

    # 3. the repo lives at exactly ~/shipops/<name> (adopted repos are cloned on first use)
    print(f"repo      {session.ensure_repo(name, name, p.get('repo'), p.get('workdir'))}")

    # 4. the agent must be logged in on its subscription before anyone gets a link
    health = session.login_health(name)
    reg.update(name, extra=health.observation())
    if health.state not in ("ok", "renew_soon"):
        url = session.start_login(name, name)
        reg.audit(ACTOR, "login-start", name, reason=health.state)
        print(f"NEEDS_LOGIN {_login_link(settings, reg, name, url)}")
        print(f"then: shipops login {name} --code <code>   and run this change again")
        return EXIT_NEEDS_LOGIN

    # 5. hand the request to the agent: type it into the running session, or start one with it
    if session.agent_running(name, name):
        if args.request:
            session.send_request(name, name, args.request)
        link = session.session_link(name, name) or p["extra"].get("session_url")
    else:
        # resume the latest conversation when there is one (an earlier session, or ones carried over by `shipops vm`)
        sessions_glob = f"~/.claude/projects/*-shipops-{name.replace('.', '-')}/*.jsonl"   # the repo is ~/shipops/<name>
        has = bool(p["extra"].get("session_url")) or bool(session.ssh(
            name, f"ls {sessions_glob} 2>/dev/null | head -n 1", check=False).strip())
        link = session.start_agent(name, name, model, prompt=args.request or None, resume=has, workdir=p.get('workdir'),
                                   auto=session.auto_mode(settings, p))
    reg.update(name, state="active", extra={"session_url": link})
    print(f"SESSION {link or 'started; open the Claude app and pick ' + name}")
    return 0


def cmd_retire(args, settings, reg) -> int:
    p = need(reg, args.name)
    if p["extra"].get("runs_on_host"):
        return hostflow.retire(p, bool(args.yes), settings, reg)
    name = p["name"]
    print(f"retire    {name}: delete VM {p.get('vm_ext_id') or '(none)'}, remove SSH key and ssh entry; repo stays")
    print(f"record    replace the project_vms entry with:\n{tofu.removed_block(name)}")
    if not live_allowed(args, settings):
        print("DRY RUN. Re-run with --yes (and hypervisor.allow_create: true).")
        return 0
    if p.get("vm_ext_id"):
        prism(settings).delete_vm(p["vm_ext_id"])
    keys.remove_host_entry(name)
    keys.remove_key(name)
    reg.update(name, state="retired", vm_ext_id=None, ip=None)
    reg.audit(ACTOR, "retire", name)
    for rid in servermenu.file_ssh_access(settings, reg, name, None, p.get("ip")):
        print(f"request   #{rid}: firewall, remove SSH from the steward VM to {name}")
    print(f"retired   {name}")
    return 0


def cmd_list(args, settings, reg) -> int:
    rows = reg.all()
    if not rows:
        print("no projects yet")
    for p in rows:
        print(f"{p['name']:24} {p['state']:10} {p['owner']:9} {p['harness']:8} {p.get('model') or '-':10} "
              f"{p.get('cluster') or '-':6} {p.get('ip') or '-':15} {p.get('repo') or ''}")
    return 0


def cmd_status(args, settings, reg) -> int:
    p = need(reg, args.name)
    print(json.dumps({k: v for k, v in p.items() if k != "extra"} | {"extra": p["extra"]}, indent=2, default=str))
    return 0


def cmd_reply(args, settings, reg) -> int:
    """What a project's agent last said: the tail of its screen (tmux window 0), read-only, credentials redacted."""
    p = need(reg, args.name)
    if not p.get("ip"):
        print(f"{p['name']} has no VM (nothing to read)", file=sys.stderr)
        return 1
    name = p["name"]
    raw = session.tmux(name, name, "capture-pane", "-p", "-J", "-S", f"-{steward.REPLY_LINES_MAX}", "-t", f"{name}:0")
    text = steward.reply_text(raw, args.lines)
    if not text.strip():
        print(f"{name}: no agent session on screen (tmux session {name} missing or empty)", file=sys.stderr)
        return 1
    print(text)
    return 0


def cmd_menu_data(args, settings, reg) -> int:
    """The server menu's rows (JSON) for a steward VM: every other project VM and the ssh config to reach them."""
    if not steward.is_steward(settings, args.name):
        print(f"{args.name} is not a steward project (settings gate.steward)", file=sys.stderr)
        return 2
    print(json.dumps(servermenu.menu_data(reg.all(), args.name)))
    return 0


def cmd_show(args, settings, reg) -> int:
    """Everything ShipOps knows about one project, as the dashboard derives it: record, page view (stage, parked,
    waiting), open requests and the latest audit entries. For agents and the steward (the page needs a sign-in)."""
    from . import dashboard as dashmod, requests as reqmod
    p = need(reg, args.name)
    out = {"record": {k: v for k, v in p.items() if k != "extra"}, "extra": p["extra"],
           "page": dashmod.project_view(p),
           "requests": [reqmod.view(r) for r in reg.requests(p["name"], limit=20)],
           "audit": [{"ts": time.strftime("%Y-%m-%d %H:%M", time.localtime(a["ts"])), "actor": a["actor"],
                      "action": a["action"], "detail": (a["detail"] or "")[:300]}
                     for a in reg.audit_log(p["name"], limit=args.limit)]}
    print(json.dumps(out, indent=2, default=str))
    return 0


def cmd_audit(args, settings, reg) -> int:
    for a in reg.audit_log(args.project, limit=args.limit):
        print(f"{time.strftime('%m-%d %H:%M', time.localtime(a['ts']))}  {a['actor']:22} {a['action']:18} "
              f"{a['project'] or '-':20} {(a['detail'] or '')[:160]}")
    return 0


def cmd_repair(args, settings, reg) -> int:
    client = prism(settings)
    steward.repair(settings, reg, lambda ext: client.get_vm(ext)[0], args.names or None, args.yes)
    return 0


def cmd_health(args, settings, reg) -> int:
    targets = [need(reg, args.name)] if args.name else [p for p in reg.all() if p.get("ip")]
    bad = 0
    for p in targets:
        h = session.login_health(p["name"])
        bad += h.state != "ok"
        print(f"{p['name']:24} claude login: {h.state:12} {h.expires_at or '':26} {h.detail}")
        reg.update(p["name"], extra=h.observation())
    return 1 if bad else 0


def cmd_login(args, settings, reg) -> int:
    p = need(reg, args.name)
    if args.code:
        h = session.finish_login(p["name"], p["name"], args.code)
        reg.audit(ACTOR, "login-finish", p["name"], state=h.state)
        reg.update(p["name"], extra={**h.observation(), **(shortlink.FORGET if h.state in ("ok", "renew_soon") else {})})
        print(f"claude login: {h.state} {h.detail}")
        return 0 if h.state in ("ok", "renew_soon") else 1
    print(_login_link(settings, reg, p["name"], session.start_login(p["name"], p["name"])))
    reg.audit(ACTOR, "login-start", p["name"])
    return 0


def _login_link(settings, reg, name: str, url: str) -> str:
    """Keep the full sign-in URL in the registry; hand out the dashboard's short link when one is configured
    (dashboard.public_url), so a phone chat can't cut it off. Falls back to the full URL."""
    fields = shortlink.remember(url)
    reg.update(name, extra=fields)
    return shortlink.short_url(settings.get("dashboard.public_url"), fields["login_code"]) or url


def cmd_session(args, settings, reg) -> int:
    p = need(reg, args.name)
    h = session.login_health(p["name"])
    if h.state not in ("ok", "renew_soon"):
        print(f"needs login first ({h.state}): shipops login {p['name']}")
        return EXIT_NEEDS_LOGIN
    link = session.session_link(p["name"], p["name"]) if session.agent_running(p["name"], p["name"]) else \
        session.start_agent(p["name"], p["name"], p.get("model"), resume=bool(p["extra"].get("session_url")), workdir=p.get("workdir"),
                            auto=session.auto_mode(settings, p))
    reg.update(p["name"], state="active", extra={"session_url": link})
    print(link or f"started; open the Claude app and pick the session named {p['name']}")
    return 0


def cmd_power(args, settings, reg) -> int:
    if args.cmd == "stop" and getattr(args, "idle", False):      # what tonight's run would power off, now
        if args.name:
            raise SystemExit("stop --idle takes no project name")
        return cmd_controller(argparse.Namespace(mode="power-off", yes=True), settings, reg)
    if not args.name:
        raise SystemExit("which project? (or: shipops stop --idle)")
    p = need(reg, args.name)
    if not p.get("vm_ext_id"):
        raise SystemExit(f"{p['name']} has no VM")
    client = prism(settings)
    if args.cmd == "start":                  # off: the base size takes for sure (a hot-add AHV refused, a pinned size)
        vm = client.get_vm(p["vm_ext_id"])[0]
        size = _base_ceiling(settings, p.get("size"), p["name"])[0]
        if vm.get("powerState") == "OFF" and (int(vm.get("numSockets") or 1) * int(vm.get("numCoresPerSocket") or 1) < size["vcpu"]
                                             or (vm.get("memorySizeBytes") or 0) < size["memory_gib"] * nutanix.GIB):
            client.resize(p["vm_ext_id"], vcpu=size["vcpu"], memory_gib=size["memory_gib"])
            reg.update(p["name"], extra={"resize_pending": None})
            reg.audit(ACTOR, "scale-up", p["name"], vcpu=size["vcpu"], memory_gib=size["memory_gib"], off=True)
            print(f"{p['name']}: sized to {size['vcpu']} vCPU / {size['memory_gib']} GiB while off")
    if args.cmd == "start":
        client.power(p["vm_ext_id"], "power-on")
    else:
        client.shutdown(p["vm_ext_id"])
    reg.update(p["name"], state="active" if args.cmd == "start" else "stopped",
               extra={"last_activity": time.time()} if args.cmd == "start" else {})   # started: not idle tonight
    reg.audit(ACTOR, args.cmd, p["name"])
    print(f"{p['name']}: {args.cmd} done")
    return 0


def cmd_capacity(args, settings, reg) -> int:
    client = prism(settings)
    for name, c in settings.clusters().items():
        load = client.cluster_load(c["ext_id"])
        print(f"{name:10} memory free {load['mem_free_gib']:.0f} / {load['mem_total_gib']:.0f} GiB   "
              f"vCPU allocated {load['vcpu_allocated']:.0f} / {load['vcpu_total']:.0f} threads")
    return 0


def cmd_gate(args, settings, reg) -> int:
    return gate.main(args.name, settings, reg)


def cmd_gate_key(args, settings, reg) -> int:
    """Print the authorized_keys line for a project's gate key (the operator adds it; ShipOps never edits that file)."""
    p = need(reg, args.name)
    pub = keys.ensure_key(f"{p['name']}-gate")[1]
    print(gate.authorized_keys_line(p["name"], pub, settings.get("gate.shipops_bin", "shipops")))
    return 0


def cmd_gate_cli(args, settings, reg) -> int:
    return gate.cli_main(args.label, settings, reg)


def cmd_gate_cli_key(args, settings, reg) -> int:
    pub = sys.stdin.read().strip() if args.public_key == "-" else args.public_key.strip()
    line = gate.cli_authorized_line(args.label, pub, settings.get("gate.shipops_bin", "shipops"))
    path = settings.get("gate.authorized_keys_file") or "~/.ssh/authorized_keys2"
    gate.write_authorized(path, args.label, line, kind="shipops-cli")
    reg.audit(ACTOR, "gate-cli-key", None, label=args.label)
    print(f"operator key '{args.label}' allowed in {path} (commands: "
          f"{', '.join(settings.get('gate.cli_allow') or gate.CLI_ALLOW_DEFAULT)})")
    return 0


def cmd_gate_repoint(args, settings, reg) -> int:
    rows = gate.repoint(settings, reg)
    for r in rows:
        print(f"{r['name']:24} {'ok  ' if r['ok'] else 'FAIL'} {r['detail'][:120]}")
    print(f"{sum(r['ok'] for r in rows)}/{len(rows)} project VMs reach the gate at {settings.get('gate.host')}")
    return 0 if all(r["ok"] for r in rows) else 1


def cmd_infra(args, settings, reg) -> int:
    """Apply a merged infra PR through the pinned infra-apply Job: dry run lists the stacks; --yes (owner's word) runs."""
    from . import infra, observe
    try:
        p = infra.plan(gate._github(settings), args.repo, args.number, args.stack, args.summary)
    except infra.InfraError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(f"{p['repo']}#{p['number']} ({p['title']}), merged; stacks in order:")
    for stack, summary in p["stacks"]:
        print(f'  {stack}: "{summary}"')
    image = settings.get("operator.infra_apply_image")
    if not image:
        print("error: Settings > Infra applies: operator.infra_apply_image is not set", file=sys.stderr)
        return 1
    if not args.yes:
        print("dry run: on the owner's word, run again with --yes (one Job per stack, stops at the first failure)")
        return 0
    cfg = settings.get("operator.infra_apply_cluster") or {
        "server": "https://kubernetes.default.svc", "token_file": "/var/run/secrets/kubernetes.io/serviceaccount/token",
        "ca_file": "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"}
    try:
        kube = observe.Cluster("infra-apply", cfg, settings)
        done = infra.apply(kube, image, p)
    except (observe.ObserveError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        reg.audit(ACTOR, "infra-apply-failed", None, pr=f"{p['repo']}#{p['number']}", error=str(exc)[:200])
        return 1
    ok = len(done) == len(p["stacks"]) and all(d["result"] == "ok" for d in done)
    reg.audit(ACTOR, "infra-apply", None, pr=f"{p['repo']}#{p['number']}",
              results=[{k: d[k] for k in ("stack", "result", "job")} for d in done])
    if ok:
        reg.audit("infra-apply", "applied", None, pr=f"{p['repo']}#{p['number']}")
        print(f"applied: {p['repo']}#{p['number']} (recorded)")
        return 0
    bad = done[-1] if done else {"stack": "?", "result": "?"}
    print(f"NOT applied: {bad['stack']} {bad['result']}; later stacks skipped" if len(done) < len(p["stacks"]) else
          f"NOT applied: {bad['stack']} {bad['result']}")
    return 1


def cmd_launcher(args, settings, reg) -> int:
    """The launcher's pools, sources and live VMs (docs/plans/launcher.md); `key`: ShipOps' launcher public key."""
    from . import launcher
    if args.action == "key":
        from . import keys
        print(keys.ensure_key("launcher")[1])
        return 0
    if args.action == "template":            # build a tart pool's template on its host(s), on the owner's word
        from . import keys, tartpool
        raw = (settings.get("launcher.pools") or {}).get(args.pool or "")
        if not isinstance(raw, dict) or raw.get("provider") != "tart":
            print(f"error: {args.pool!r} is not a tart pool in Settings > Launcher", file=sys.stderr)
            return 1
        name, image = args.name or raw.get("template"), args.image
        if not name or not image:
            print("error: give --image <public image> (and the pool's template name, or --name)", file=sys.stderr)
            return 1
        for label, cmd in tartpool.template_steps(image, name, "<launcher key>", raw.get("network", "bridged"), raw.get("iface"),
                                                  keep_password=bool(raw.get("filevault"))):
            print(f"  {label:8} {cmd[:140]}")
        if not args.yes:
            print("dry run: on the owner's word, run again with --yes (the image pull can take an hour)")
            return 0
        ok, password = True, None
        if raw.get("filevault"):             # a clean pool: the admin password is kept (FileVault needs it per job)
            import secrets as _secrets
            from . import secretstore
            password = _secrets.token_hex(24)
            where = secretstore.put(settings, tartpool.admin_password_name(args.pool), password)
            print(f"  admin password: new, kept at {where.split('#')[0]} (not shown)")
        for h in raw.get("hosts") or []:
            print(f"{h['host']}:")
            ok = tartpool.make_template(h, raw, image, name, keys.ensure_key("launcher")[1], password=password) and ok
        reg.audit(ACTOR, "launcher-template", None, pool=args.pool, image=image, name=name, ok=ok,
                  kept_password=bool(password))
        return 0 if ok else 1
    if args.action == "fv-trial":            # one throwaway clone: FileVault + a standard user, then deleted
        from . import tartpool
        raw = (settings.get("launcher.pools") or {}).get(args.pool or "")
        if not isinstance(raw, dict) or raw.get("provider") != "tart":
            print(f"error: {args.pool!r} is not a tart pool in Settings > Launcher", file=sys.stderr)
            return 1
        print("steps: clone the template (NAT, never a runner) -> boot -> random admin password (not shown) -> "
              "fdesetup enable -> fdesetup status -> add a standard user -> still answering? -> delete the clone")
        if not args.yes:
            print("dry run: on the owner's word, run again with --yes (takes a few minutes, uses one VM slot)")
            return 0
        ok = tartpool.fv_trial(args.pool, raw, reg, from_image=args.from_image)
        reg.audit(ACTOR, "launcher-fv-trial", None, pool=args.pool, ok=ok)
        return 0 if ok else 1
    if args.action == "logs":                # read-only: a live pool VM's runner log and processes
        from . import ntxpool, tartpool, vmsource
        v = next((x for x in reg.vms(states=launcher.LIVE_STATES) if x["name"] == args.pool), None)
        p = launcher.pools(settings).get(v["pool"]) if v else None
        if not v or not p:
            print(f"error: no live launcher VM named {args.pool!r} (see `shipops launcher`)", file=sys.stderr)
            return 1
        kind = "windows" if p.get("platform") == "windows" else "posix"
        run = tartpool.vm_exec if p["provider"] == "tart" else ntxpool.vm_exec
        print(run(p, v, vmsource.check_cmd(vmsource.DIAG, kind, p)))
        return 0
    raw_p, raw_s = settings.get("launcher.pools") or {}, settings.get("launcher.sources") or {}
    for prob in launcher.check_pools(raw_p) + launcher.check_sources(raw_s, raw_p):
        print(f"settings: {prob}")
    from . import ghsource
    ps = launcher.pools(settings)
    arc = ghsource.arc_report(settings) if any(p["provider"] == "arc" for p in ps.values()) else None
    print(launcher.status_text(ps, launcher.sources(settings), reg.vms(), arc=arc), end="")
    return 0


def cmd_applied(args, settings, reg) -> int:
    """Record that an infra PR was applied (called by the apply wrapper), so the merge guard can open the gate."""
    reg.audit(args.actor, "applied", None, pr=f"{args.repo}#{args.number}")
    print(f"recorded: {args.repo}#{args.number} applied")
    return 0


def load_spec(args, settings, p) -> projectspec.ProjectSpec:
    if getattr(args, "spec", None):
        return projectspec.parse(open(args.spec, encoding="utf-8").read())
    repo = (p.get("repo") or p["name"]).split("/")[-1]
    sub = p["extra"].get("subdir") or ""
    text = gate._github(settings).file(repo, f"{sub + '/' if sub else ''}project.yaml")
    if text is None:
        raise SystemExit(f"no project.yaml in {repo}{'/' + sub if sub else ''} (or pass --spec)")
    return projectspec.parse(text)


def vault_kv(settings) -> vault.KV:
    return vault.KV.approle(settings.require("vault.addr"),
                            settings.secret(settings.require("vault.shipops_role_id")),
                            settings.secret(settings.require("vault.shipops_secret_id")))


def cmd_secrets(args, settings, reg) -> int:
    """Show which declared secrets exist; with --yes create the generated ones. Values are never shown."""
    p = need(reg, args.name)
    spec = load_spec(args, settings, p)
    path = spec.vault_path()
    if not path:
        print(f"{p['name']}: runs_on={spec.runs_on}, no lab Vault path (secrets stay with the project's own setup)")
        return 0
    kv = vault_kv(settings)
    existing = kv.existing_keys(path)
    if args.adopt:                       # a path written by hand: ShipOps manages it from now on (owner's word)
        if existing is not None:
            print(f"{path} is already managed by ShipOps")
        elif not args.yes:
            print(f"would adopt {path} (written outside ShipOps): ShipOps records its key names and adds missing keys "
                  "there from now on; it never changes or removes existing ones. Run again with --yes, on the owner's word.")
            return 0
        else:
            names = kv.adopt(path)
            reg.audit(ACTOR, "secrets-adopted", p["name"], path=path, keys=sorted(names))
            print(f"adopted {path}: {', '.join(sorted(names))}")
            existing = names
    pl = vault.plan(spec, existing)
    print(f"vault path  {path}")
    for label, keys_ in (("present", pl["present"]), ("will generate", pl["generate"]),
                         ("needs owner", pl["owner"]), ("unknown (path not ShipOps-managed)", pl["unknown"])):
        if keys_:
            print(f"  {label:36} {', '.join(keys_)}")
    if pl["unknown"]:
        print("  this path was created outside ShipOps: nothing will be written; the owner checks it")
    if pl["generate"] and args.yes:
        kv.add(path, vault.generated_values(spec, pl["generate"]), existing or set())
        reg.audit(ACTOR, "secrets-generated", p["name"], path=path, keys=pl["generate"])
        print(f"  generated   {', '.join(pl['generate'])}  (values not shown to anyone)")
    elif pl["generate"]:
        print("  DRY RUN: re-run with --yes to generate them")
    if pl["owner"]:
        reg.update(p["name"], extra={"secrets_needed": pl["owner"]})
        print(f"  owner action: shipops secret-set {p['name']} <key>   (or the dashboard form)")
    return 0 if not pl["owner"] and not pl["unknown"] else 4


def cmd_apps(args, settings, reg) -> int:
    """App builds, phase 1: `apps keystore <project> [--yes]` makes each personal Android app's signing key once
    (Vault, the project's path) and asks the owner to register its fingerprint. Work apps are never touched."""
    from . import apps as appsmod
    p = need(reg, args.name)
    owner, repo = p["repo"].split("/", 1)
    text = gate._github(settings).for_owner(owner).file(repo, "project.yaml")
    found, probs = appsmod.parse(text)
    for pr in probs:
        print(f"project.yaml: {pr}")
    android = [a for a in found if a["platform"] == "android" and a["account"] != appsmod.WORK]
    if not android:
        print(f"{p['name']}: no personal Android apps in project.yaml apps:")
        return 0
    spec = load_spec(args, settings, p)
    path = spec.vault_path()
    if not path:
        print(f"error: {p['name']} has no lab Vault path (runs_on {spec.runs_on})", file=sys.stderr)
        return 1
    kv = vault_kv(settings)
    existing = kv.existing_keys(path)
    if existing is None:
        print(f"error: {path} is not ShipOps-managed: adopt it first (shipops secrets {p['name']} --adopt --yes)", file=sys.stderr)
        return 1
    rc = 0
    for a in android:
        pre = appsmod.key_prefix(a["id"])
        if f"{pre}_KEYSTORE_B64" in existing:
            fp = settings.secret(f"vault:{path}#{pre}_CERT_SHA256")
            print(f"  {a['id']}: signing key present (SHA-256 {fp})")
        elif not args.yes:
            print(f"  {a['id']}: would generate the signing key into {path} ({pre}_*) and ask the owner to register it")
            continue
        else:
            vals = appsmod.keystore(a["name"], a["id"])
            kv.add(path, vals, existing)
            existing = existing | set(vals)
            fp = vals[f"{pre}_CERT_SHA256"]
            reg.audit(ACTOR, "apps-keystore", p["name"], package=a["id"], path=path, fingerprint=fp)
            print(f"  {a['id']}: signing key generated (SHA-256 {fp})")
        what, change = appsmod.owner_task(a, fp)
        rid, _ = reg.request_add(p["name"], "other", what, why="the app's signing key must be registered once",
                                 change=change, for_whom="owner", source="shipops", key=f"apps:android:{a['id']}")
        print(f"    owner task: request #{rid}")
    if not args.yes:
        print("dry run: on the owner's word, run again with --yes")
    return rc


def cmd_secret_set(args, settings, reg) -> int:
    """The owner types a value once (no echo); it goes straight to Vault. Needs a real terminal."""
    import getpass
    p = need(reg, args.name)
    if not sys.stdin.isatty():
        print(f"needs a terminal: ssh -t <shipops host> shipops secret-set {p['name']} {args.key}")
        return 2
    spec = load_spec(args, settings, p)
    if args.key not in {s.key for s in spec.secrets if s.source == "owner"}:
        raise SystemExit(f"{args.key} is not declared as an owner secret in project.yaml")
    path = spec.vault_path()
    kv = vault_kv(settings)
    existing = kv.existing_keys(path)
    if existing is None:
        raise SystemExit(f"{path} was not created by ShipOps; not writing to it")
    value = getpass.getpass(f"{args.key} for {p['name']} (not shown): ")
    if not value:
        raise SystemExit("empty value, nothing written")
    kv.add(path, {args.key: value}, existing)
    reg.audit("owner", "secret-set", p["name"], path=path, key=args.key)
    needed = [k for k in p["extra"].get("secrets_needed", []) if k != args.key]
    reg.update(p["name"], extra={"secrets_needed": needed})
    print(f"stored {args.key} at {path} (value not shown)")
    return 0


def _throwaway_vm(client, settings, cluster, vm_name_, image_ext_id, user_data, size_key="s"):
    size = settings.sizes()[size_key]
    c = settings.clusters()[cluster]
    spec = nutanix.build_vm_spec(nutanix.VmRequest(
        name=vm_name_, cluster_ext_id=c["ext_id"], subnet_ext_id=c["subnet_ext_id"],
        storage_container_ext_id=c["storage_container_ext_id"], image_ext_id=image_ext_id,
        vcpu=size["vcpu"], memory_gib=size["memory_gib"], disk_gib=size["disk_gib"], user_data=user_data,
        description="shipops golden image pipeline (temporary)", cdrom=guest_tools_on(settings)),
        vmm_version=settings.get("hypervisor.vmm_version", "v4.0"))
    vm_id = create_vm_cdrom(client, spec)
    client.power(vm_id, "power-on")
    return vm_id, wait_ip(client, vm_id)


def guest_tools_on(settings) -> bool:
    """image.guest_tools (default on): golden images carry Nutanix Guest Tools and each new VM gets its own config."""
    return bool(settings.get("image.guest_tools", True))


def create_vm_cdrom(client, spec: dict) -> str:
    """Create the VM; when the spec's empty CD-ROM is refused, create it without one (guest tools then skip)."""
    try:
        return client.create_vm(spec)
    except nutanix.NutanixError as exc:
        if not spec.get("cdRoms"):
            raise
        print(f"warn      VM create with a CD-ROM refused ({str(exc)[:120]}); creating it without (no guest tools)")
        return client.create_vm({k: v for k, v in spec.items() if k != "cdRoms"})


def give_guest_tools(client, vm_id: str, config_only: bool) -> str:
    """Prism inserts the NGT ISO (full installer or this VM's config); a refusal is reported, never fatal."""
    try:
        client.insert_guest_tools(vm_id, config_only=config_only)
        return "inserted"
    except nutanix.NutanixError as exc:
        return f"refused: {str(exc)[:160]}"


def cmd_image(args, settings, reg) -> int:
    if args.action == "list":
        rows = reg.images()
        if not rows:
            print("no golden images yet")
        for i in rows:
            age = (time.time() - i["created"]) / 86400
            print(f"{i['name']:28} {i['state']:9} age {age:4.1f} d  critical {i.get('critical')}  high {i.get('high')}  "
                  f"smoke {'ok' if i['smoke_ok'] else 'FAIL'}")
        return 0
    if args.action == "gate":
        g = image.gate(reg.images(), max_age_days=int(settings.get("image.max_age_days", 7)))
        print(("OK   " if g.ok else "BLOCK ") + g.reason)
        return 0 if g.ok else 1
    # build
    day = time.strftime("%Y%m%d")
    name = image.image_name(day) + time.strftime("-%H%M")   # a same-day rebuild must not reuse the name
    base = {k: v["image_ext_id"] for k, v in settings.clusters().items()}
    cluster = args.cluster or next(iter(settings.clusters()))
    print(f"golden    {name}: builder on {cluster} from base image {base[cluster]}")
    if not live_allowed(args, settings):
        print("steps     builder VM -> cloud-init (upgrade, common tools from image.tools/packages, Claude Code, OpenCode, Paseo, trivy)")
        if guest_tools_on(settings):
            print("          -> guest tools (NGT) from the ISO Prism inserts (image.guest_tools)")
        print("          -> trivy scan -> clean + shut down -> snapshot disk -> smoke-test VM -> prune old images")
        print("DRY RUN. Re-run with --yes (and hypervisor.allow_create: true).")
        return 0
    client = prism(settings)
    bkey = keys.ensure_key("golden-builder")[1]
    # a fresh start for this row: no result from an earlier build may survive into this one
    reg.image_upsert(name, state="building", smoke_ok=0, critical=None, high=None, ext_id=None, created=time.time(),
                     detail={"cluster": cluster})
    reg.audit(ACTOR, "image-build-start", None, image=name)
    builder_id = smoke_id = None
    try:
        ud = cloudinit.render_builder([bkey], apt_mirror=settings.get("vm.apt_mirror", "http://archive.ubuntu.com/ubuntu"),
                                      packages=image.packages(settings), runcmd=image.runcmd(settings))
        builder_id, ip = _throwaway_vm(client, settings, cluster, "shipops-golden-builder", base[cluster], ud)
        keys.write_host_entry("golden-builder", ip)
        wait_ready(client, builder_id, "golden-builder", timeout=1800)
        session.ssh("golden-builder", image.UPGRADE_CMD, timeout=1800)
        session.ssh("golden-builder", "(sleep 2; sudo reboot) >/dev/null 2>&1 &", timeout=30, check=False)
        time.sleep(30)
        wait_ssh("golden-builder", timeout=900)
        kernel = session.ssh("golden-builder", image.PURGE_CMD, timeout=900).strip().splitlines()[-1:]
        print(f"kernel    {kernel[0] if kernel else '?'} (old kernels purged)")
        ngt = "off"
        if guest_tools_on(settings):                          # NGT from the cluster's own ISO, never a download
            said = give_guest_tools(client, builder_id, config_only=False)
            out = session.ssh("golden-builder", image.NGT_INSTALL_CMD, timeout=600, check=False) if said == "inserted" else ""
            ngt = image.ngt_result(out) if said == "inserted" else said
            print(f"ngt       guest tools: {ngt}")
            session.ssh("golden-builder", image.NGT_FORGET, timeout=60, check=False)
        scan = image.summarize_scan(session.ssh("golden-builder", image.SCAN_CMD, timeout=900, check=False))
        print(f"scan      OS: fixable critical {scan['critical']}, high {scan['high']}  |  bundled in tools (upstream): "
              f"critical {scan['app_critical']}, high {scan['app_high']}")
        session.ssh("golden-builder", image.CLEAN_SCRIPT + " && (sudo shutdown -h now &)", timeout=120, check=False)
        client.wait_power(builder_id, "OFF", timeout=600)
        img_id = client.create_image_from_disk(name, client.first_disk(builder_id),
                                               [c["ext_id"] for c in settings.clusters().values()],
                                               description=f"shipops golden image {day}")
        client.delete_vm(builder_id)
        builder_id = None
        reg.image_upsert(name, ext_id=img_id, critical=scan["critical"], high=scan["high"], state="testing",
                         detail={"cluster": cluster, "app_critical": scan["app_critical"], "app_high": scan["app_high"],
                                 "kernel": kernel[0] if kernel else None, "ngt": ngt})
        # smoke test: the image must boot, take cloud-init, answer SSH and run the agent
        skey = keys.ensure_key("golden-smoke")[1]
        sud = cloudinit.render(cloudinit.VmUserData(name="golden-smoke", ssh_public_keys=[skey], git_name="shipops",
                                                    git_email="shipops@example.invalid", install_claude=False))
        smoke_id, sip = _throwaway_vm(client, settings, cluster, "shipops-golden-smoke", img_id, sud)
        keys.write_host_entry("golden-smoke", sip)
        wait_ready(client, smoke_id, "golden-smoke", timeout=1200)
        out = session.ssh("golden-smoke", image.smoke_cmd(settings), timeout=180, check=False)
        smoke_ok = "SMOKE-DONE" in out and "FAIL:" not in out
        if ngt == "ok":                                       # a VM from the image gets its own NGT identity
            said = give_guest_tools(client, smoke_id, config_only=True)
            ngt = image.ngt_result(session.ssh("golden-smoke", image.NGT_CONFIGURE_CMD, timeout=120, check=False)) \
                if said == "inserted" else said
            print(f"ngt       on a VM from the image: {ngt}")
        reg.image_upsert(name, smoke_ok=int(smoke_ok), state="ready" if smoke_ok else "failed",
                         detail={"cluster": cluster, "claude": out.strip()[:80], "app_critical": scan["app_critical"],
                                 "app_high": scan["app_high"], "kernel": kernel[0] if kernel else None,
                                 "ngt": ngt})
        print(f"smoke     {'ok: agent + ' + str(len(image.tools(settings))) + ' tools' if smoke_ok else 'FAILED: ' + ' '.join(w for w in out.split() if w.startswith('FAIL:'))}")
    except BaseException as exc:     # any failure (incl. SystemExit from wait_ssh) marks the image failed, never usable
        reg.image_upsert(name, state="failed", smoke_ok=0)
        reg.audit(ACTOR, "image-build-failed", None, image=name, error=str(exc)[:200])
        raise
    finally:
        for vid in (builder_id, smoke_id):
            if vid:
                try:
                    client.delete_vm(vid)
                except nutanix.NutanixError as exc:
                    print(f"warn      could not delete temporary VM {vid}: {exc}")
        for k in ("golden-builder", "golden-smoke"):
            keys.remove_host_entry(k)
    for old in image.to_delete([i for i in reg.images() if i.get("ext_id")], keep=int(settings.get("image.keep", 3))):
        try:
            client.delete_image(old["ext_id"])
        except nutanix.NutanixError as exc:
            print(f"warn      could not delete old image {old['name']}: {exc}")
            continue
        reg.image_delete(old["name"])
        print(f"pruned    {old['name']}")
    reg.audit(ACTOR, "image-build-done", None, image=name)
    return 0


def _policy(settings) -> controller.Policy:
    floor = settings.sizes().get("floor", {"vcpu": 1, "memory_gib": 2})
    return controller.Policy(floor_vcpu=int(floor.get("vcpu", 1)), floor_memory_gib=int(floor.get("memory_gib", 2)),
                             idle_hours_for_warm=float(settings.get("autoscale.idle_hours_for_warm", 6)),
                             cold_days=float(settings.get("autoscale.cold_days", 3)),
                             busy_load=float(settings.get("autoscale.busy_load", 0.8)),
                             pressure_load_per_cpu=float(settings.get("autoscale.pressure_load_per_cpu", 0.85)),
                             pressure_mem_pct=int(settings.get("autoscale.pressure_mem_pct", 85)),
                             pressure_ticks=int(settings.get("autoscale.pressure_ticks", 2)))


def _pinned(settings, name: str | None) -> dict:
    own = (settings.get("vm.base_sizes") or {}) if name else {}
    v = own.get(name) if isinstance(own, dict) else None
    return v if isinstance(v, dict) else {"size": v} if v else {}


def pinned_base(settings, name: str | None) -> str | None:
    """A project's own base size (Settings vm.base_sizes: {<project>: <size>} or {<project>: {size, disk_gib}}), e.g.
    l for a compiler-heavy build that must not wait for load to grow it; None: the shared vm.base_size."""
    v = _pinned(settings, name).get("size")
    return v if v in settings.sizes() and v != "floor" else None


RESIZE_RETRY_S = 3600    # a hot-add AHV refused is tried again after this (a ShipOps update may have fixed it)


def _resize_waits(pending, now: float) -> bool:
    """Pure: a refused hot-add is recent enough not to try again yet (until then: a start from off sizes the VM)."""
    return isinstance(pending, dict) and now - float(pending.get("at") or 0) < RESIZE_RETRY_S


def pinned_disk(settings, name: str | None) -> int | None:
    """Pure: the disk (GiB) that project's VM is grown to (vm.base_sizes.<name>.disk_gib), or None."""
    try:
        d = int(_pinned(settings, name).get("disk_gib") or 0)
    except (TypeError, ValueError):
        return None
    return d if d > 0 else None


def _base_ceiling(settings, project_size: str | None, name: str | None = None) -> tuple[dict, dict, str]:
    """(base size, ceiling size, ceiling name) for a project: runs at its base (vm.base_sizes.<name>, else
    vm.base_size), may grow to its own size. A project's own base above its size raises the ceiling to it."""
    sizes = settings.sizes()
    want = project_size or "m"
    ceiling = (sizes.get(want) or {}).get("burst") or want      # xs: bursts to its burst size
    own = pinned_base(settings, name)
    if own and controller.ladder(sizes).index(own) > controller.ladder(sizes).index(ceiling if ceiling in sizes else "m"):
        ceiling = own
    base, ceiling = controller.base_and_ceiling(sizes, ceiling, own or settings.get("vm.base_size", "s"))
    return sizes[base], sizes[ceiling], ceiling


def push_context(settings, reg, name: str) -> bool:
    """The full current context (VM client, hooks, credential helper, agent guide, Claude settings, lab facts) on this
    project's VM, every time it is created, adopted into a VM or changed. Never stops the change."""
    from . import context as ctxmod
    try:
        gh = gate._github(settings) if settings.get("git.app_id") else None
        res = ctxmod.sync(settings, reg, names=[name], gh=gh, out=lambda line: None)
    except Exception as exc:  # noqa: BLE001
        print(f"context   NOT pushed: {str(exc)[:160]}")
        return False
    if not res:
        from . import vmtools
        p = reg.get(name) or {}
        vmtools.install_guide(name, session.ssh, vmtools.is_public(p), vmtools.standards(settings, name))  # no gate key yet: at least the guide
        print("context   guide only (no gate key)")
        return False
    print(f"context   {res[0]['detail'] if res[0]['ok'] else 'NOT pushed: ' + res[0]['detail']}")
    return bool(res[0]["ok"])


def cmd_sync_context(args, settings, reg) -> int:
    """Push the current VM client, hooks, agent guide, Claude settings and lab facts to running project VMs."""
    from . import context as ctxmod
    gh = gate._github(settings) if settings.get("git.app_id") else None
    res = ctxmod.sync(settings, reg, names=args.names or None, facts_only=args.facts_only, dry_run=args.dry_run, gh=gh)
    if not res:
        print("no running project VMs with a gate key" + (f" among {', '.join(args.names)}" if args.names else ""))
    return 0 if all(r["ok"] for r in res) else 1


def cmd_sync_keys(args, settings, reg) -> int:
    """Add the owner keys (access.owner_ssh_keys) a project VM is missing to its authorized_keys; never removes any."""
    if not authkeys.owner_keys(settings):
        print("access.owner_ssh_keys has no valid public key (Settings > Access)", file=sys.stderr)
        return 1
    res = authkeys.sync(settings, reg, names=args.names or None, dry_run=args.dry_run)
    if not res:
        print("no project VMs to reach" + (f" among {', '.join(args.names)}" if args.names else ""))
    return 0 if all(r["ok"] for r in res) else 1


def cmd_requests(args, settings, reg) -> int:
    """Requests from project agents (host-side work). Open and taken by default; --all for every state."""
    from . import requests as reqmod
    rows = reg.requests(args.project, None if args.all else reqmod.OPEN)
    if args.for_ == "owner":
        rows = reqmod.for_owner(rows)
    if args.json:
        print(json.dumps([reqmod.view(r) for r in rows], indent=2))
        return 0
    op = reqmod.operator_of(settings, reg)
    print(reqmod.operator_text(op))
    from . import notes as notesmod
    all_notes = reg.notes() if args.verbose else []
    for r in rows:
        print(f"{r['project']:18} {reqmod.line(r, op)}")
        if args.verbose:
            print(f"    why: {r['why']}")
            if r["change"]:
                print("    change:\n      " + r["change"].replace("\n", "\n      "))
            hits = notesmod.matching(all_notes, r)
            if hits:
                print("    notes (what handlers found before; trust these over your own memory):\n"
                      + notesmod.text(hits, "      "), end="")
    if not rows:
        print("no requests" + ("" if args.all else " open"))
    return 0


def cmd_request_state(args, settings, reg) -> int:
    """request-take | request-done | request-reject <id> [--note ...]: the VM is told when it is done or rejected."""
    from . import context as ctxmod, requests as reqmod
    state = {"request-take": "taken", "request-done": "done", "request-reject": "rejected"}[args.cmd]
    try:
        r = reqmod.finish(reg, args.id, state, args.note or "", args.by or os.environ.get("SHIPOPS_ACTOR", "operator"),
                          notify=lambda proj, text: ctxmod.notify(settings, reg, proj, text))
    except reqmod.RequestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"#{r['id']} {r['project']}: {state}")
    return 0


def cmd_request_note(args, settings, reg) -> int:
    """request-note <id> "<progress>": an update on a taken request, so it does not go back to open."""
    from . import requests as reqmod
    try:
        r = reqmod.note(reg, args.id, args.text, args.by or os.environ.get("SHIPOPS_ACTOR", "operator"))
    except reqmod.RequestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"#{r['id']} {r['project']}: noted")
    return 0


def cmd_request_pass(args, settings, reg) -> int:
    """request-pass <id> --note | request-wait <id> --note: hand it on (next handler, then the owner) / wait for the owner."""
    from . import requests as reqmod
    by = args.by or os.environ.get("SHIPOPS_ACTOR", "operator")
    try:
        if args.cmd == "request-pass":
            from . import context as ctxmod
            r = reqmod.pass_on(settings, reg, args.id, args.note, by,
                               notify=lambda proj, text: ctxmod.notify(settings, reg, proj, text))
            print(f"#{r['id']} {r['project']}: passed to {r['to']}")
        else:
            r = reqmod.finish(reg, args.id, "waiting-owner", args.note, by)
            print(f"#{r['id']} {r['project']}: waiting for the owner")
    except reqmod.RequestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_settings(args, settings, reg) -> int:
    """settings show [key] | settings set <key> <value> [--yes] | settings set <key> --clear [--yes]: the Settings
    page's fields from the command line, checked the same way. Without --yes it only shows the change."""
    from . import config as cfg, settings_edit as se
    if args.action == "show":
        k = args.key or ""
        for name, sch in se.SCHEMA.items():
            for f in sch["fields"]:
                p = k if k.startswith(f["path"] + ".") else f["path"]
                if not k or k in (name, p) or p.startswith(k + "."):
                    print(f"{p}: {se.json_dump(se._get(settings.raw, p))}")
        return 0
    if not args.key:
        print("settings set <key> <value>", file=sys.stderr)
        return 2
    if args.value is None and not args.clear:
        print("give a value, or --clear", file=sys.stderr)
        return 2
    try:
        frag, before, after = se.set_value(args.key, None if args.clear else args.value, settings.raw)
    except se.EditError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(f"{args.key}\n  now: {se.json_dump(before)}\n  new: {se.json_dump(after)}")
    if not args.yes:
        print("dry run: add --yes to save it")
        return 0
    se.save(settings, frag)
    by = os.environ.get("SHIPOPS_ACTOR", "shipops-cli")
    reg.audit(by, "settings-set", None, key=args.key)
    print("saved" if se._get(cfg.load(settings.path).raw, args.key) == after else "saved, but another settings file overrides it")
    return 0


def cmd_note(args, settings, reg) -> int:
    """note <topic> "<fact>" | notes [topic] | note-rm <id>: operator notes, the facts every request handler reads."""
    from . import notes as notesmod, requests as reqmod
    by = args.by if getattr(args, "by", "") else os.environ.get("SHIPOPS_ACTOR", "operator")
    try:
        if args.cmd == "note":
            topic, text_ = notesmod.check(args.topic, args.text)
            nid = reg.note_add(topic, text_, by)
            reg.audit(by, "note", None, id=nid, topic=topic)
            print(f"note [{nid}] {topic}: saved")
        elif args.cmd == "note-rm":
            n = reg.note_rm(args.id)
            if not n:
                raise reqmod.RequestError(f"no note [{args.id}]")
            reg.audit(by, "note-rm", None, id=args.id, topic=n["topic"], text=n["text"][:200])
            print(f"note [{args.id}] {n['topic']}: removed")
        else:
            rows = reg.notes(args.topic.lower() if args.topic else None)
            if args.json:
                print(json.dumps([notesmod.view(n) for n in rows], indent=2))
            else:
                print(notesmod.text(rows) or "no notes", end="" if rows else "\n")
    except reqmod.RequestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_builds(args, settings, reg) -> int:
    """Builds queued on the shared builders (all projects, or one)."""
    from . import buildq
    print(buildq.queue_text(reg.jobs(args.project, limit=args.limit), args.project), end="")
    return 0


def cmd_builder_key(args, settings, reg) -> int:
    """The public key ShipOps logs in to builders with: add it to the builder account's authorized_keys once."""
    from . import keys
    print(keys.ensure_key("builders")[1])
    return 0


def cmd_builder(args, settings, reg) -> int:
    """A shared builder's GitHub Actions runner: status / logs at once; restart only with --yes (owner's word)."""
    import subprocess
    from . import buildq
    bs = buildq.builders(settings)
    if args.name not in bs:
        print(f"error: unknown builder {args.name} ({', '.join(bs) or 'none configured'})", file=sys.stderr)
        return 1
    if args.action == "ok":                   # a test machine back in service after the owner checked it
        if not args.yes:
            print(f"would put {args.name} back in service (jobs start on it again). Run again with --yes, on the owner's word.")
            return 0
        reg.audit(ACTOR, "builder-ok", None, builder=args.name)
        print(f"{args.name}: back in service")
        return 0
    if args.action == "restart" and not args.yes:
        print(f"would restart the Actions runner on {args.name}: {buildq.runner_command(bs[args.name], 'restart')}")
        print("Run again with --yes, on the owner's word.")
        return 0
    try:
        out = buildq.ssh_run(args.name, bs[args.name], buildq.runner_command(bs[args.name], args.action), timeout=120)
    except (buildq.BuildError, subprocess.TimeoutExpired) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    reg.audit(ACTOR, f"builder-runner-{args.action}", None, builder=args.name)
    print(out.rstrip()[-6000:] or "(no output)")
    return 0


def cmd_overview(args, settings, reg) -> int:
    """The same overview a project agent sees (open PRs + CI, release, live version, needs, requests)."""
    from . import observe as obs, overview as ovmod, scope as scopemod
    p = reg.get(args.name)
    if not p:
        print(f"unknown project {args.name}", file=sys.stderr)
        return 1
    gh = gate._github(settings)
    owner = (p.get("repo") or "/").split("/")[0]
    proj_gh = gh.for_owner(owner) if owner and owner != gh.org and hasattr(gh, "for_owner") else gh

    def live():
        sc = scopemod.load(settings, reg, p, gh)
        return obs.collect(sc, settings, "summary") if sc.namespaces else {"ok": False, "error": "nothing deployed"}
    print(ovmod.text(ovmod.collect(settings, reg, p, proj_gh, gh, observe_fn=live if settings.get("observe.clusters") else None)), end="")
    return 0


def cmd_scope(args, settings, reg) -> int:
    """What a project owns in the GitOps repo (folders, namespaces, workloads) and what it may create."""
    from . import scope as scopemod
    p = reg.get(args.name)
    if not p:
        print(f"unknown project {args.name}", file=sys.stderr)
        return 1
    sc = scopemod.load(settings, reg, p, gate._github(settings), refresh=True)
    print("\n".join(scopemod.describe(sc)))
    return 0


def cmd_controller(args, settings, reg) -> int:
    """tick (scale up) | nightly (shrink idle, power off cold, take reboots) | morning (pre-warm) | hourly (health)."""
    live = bool(args.yes)
    if args.mode == "morning" and not settings.get("autoscale.morning_prewarm", False):
        print("morning pre-warm is off (autoscale.morning_prewarm: false)")
        return 0
    policy = _policy(settings)
    client = prism(settings)
    now = time.time()
    if args.mode == "tick" and live and (settings.get("dns") or {}).get("provider"):   # <project>.lan names
        from . import dns
        try:
            res = dns.sync(settings, reg)
            if not res.startswith("unchanged"):
                print(f"dns       {res}")
        except Exception as exc:  # noqa: BLE001
            print(f"dns       skipped: {str(exc)[:120]}")
    if args.mode == "tick" and live and settings.get("render.image"):     # GPU job runs: start each next step
        from . import gpujobs
        try:
            for line in gpujobs.tick(reg):
                print(f"gpu-job   {line}")
        except Exception as exc:  # noqa: BLE001 - scaling below still runs
            print(f"gpu-job   skipped: {str(exc)[:160]}")
    if args.mode == "tick" and settings.get("git.app_id"):     # needs: plans on PRs, apply after merges
        from . import apply as applymod
        try:
            applymod.needs_tick(settings, reg, lambda: gate._github(settings), lambda: client, live)
        except Exception as exc:  # noqa: BLE001 - scaling below still runs
            print(f"needs     skipped: {str(exc)[:160]}")
    if args.mode == "hourly" and live and settings.get("git.app_id"):     # keep each VM's lab facts current
        from . import context as ctxmod
        try:
            ctxmod.sync(settings, reg, facts_only=True, gh=gate._github(settings), out=lambda line: None)
        except Exception as exc:  # noqa: BLE001
            print(f"facts     skipped: {str(exc)[:160]}")
    if args.mode == "tick" and live:      # taken requests nobody updates go back to open (the waiting alert fires again)
        from . import requests as reqmod
        for rid in reqmod.expire_taken(settings, reg):
            print(f"requests  #{rid} back to open (taken, no update)")
        from . import context as ctxmod
        for rid, to in reqmod.advance(settings, reg, notify=lambda proj, text: ctxmod.notify(settings, reg, proj, text)):
            print(f"requests  #{rid} -> {to}")
    if args.mode == "tick" and settings.get("launcher.pools"):   # launcher: sweep leftovers, keep warm VMs
        from . import launcher as launchermod
        from . import ghsource, poolwatch      # stuck pool jobs and the canary -> owner alerts (first: never starved)
        poolwatch.tick(settings, reg, live, lambda s: ghsource.client(settings, s),
                       lambda owner: ghsource.client(settings, {"org": owner}))
        launchermod.tick(settings, reg, live)
    if args.mode == "tick" and settings.get("builders"):     # build queue: one job per builder at a time
        from . import buildq, context as ctxmod
        try:
            def token_for(repo):
                owner, name_ = (repo.split("/") + [""])[:2]
                g_ = gate._github(settings)
                g_ = g_.for_owner(owner) if owner and owner != g_.org else g_
                return g_.token(repositories=[name_], permissions={"contents": "read", "metadata": "read"})["token"]
            def file_for(repo, sha, path):
                owner, name_ = (repo.split("/") + [""])[:2]
                g_ = gate._github(settings)
                g_ = g_.for_owner(owner) if owner and owner != g_.org else g_
                return g_.file(name_, path, sha)
            buildq.tick(settings, reg, token_for, lambda proj, text: ctxmod.notify(settings, reg, proj, text), live,
                        file_for=file_for)
        except Exception as exc:  # noqa: BLE001 - scaling below still runs
            print(f"builds    skipped: {str(exc)[:160]}")
    if args.mode == "tick" and (settings.get("release") or {}).get("build"):   # release to live: build, deploy PR, live
        from . import release as releasemod
        try:
            releasemod.tick(settings, reg, lambda: gate._github(settings), live)
        except Exception as exc:  # noqa: BLE001 - scaling below still runs
            print(f"release   skipped: {str(exc)[:160]}")
    for p in reg.all():
        if not p.get("vm_ext_id") or p["state"] in ("retired", "creating"):
            continue
        name = p["name"]
        vm, _ = client.get_vm(p["vm_ext_id"])
        base, size, ceiling = _base_ceiling(settings, p.get("size"), name)
        fix = steward.true_state(p["state"], True, vm.get("powerState"))
        ip_now = nutanix.vm_ipv4(vm) if vm.get("powerState") == "ON" else None
        if live and ip_now and p.get("ip") and ip_now != p["ip"]:          # the VM got a new address
            ad = p["extra"].get("adopted")
            reg.update(name, ip=ip_now)
            keys.write_host_entry(name, ip_now, user=p["extra"].get("ssh_user") or "dev",
                                  own_key=not ad or keys.key_exists(name))
            reg.audit("controller", "ip", name, was=p["ip"], now=ip_now)
            servermenu.file_ssh_access(settings, reg, name, ip_now, p["ip"])
            p = {**p, "ip": ip_now}
        if fix and live:                  # a label from before the VM or its first boot never sticks (steward.py)
            reg.update(name, state=fix)
            reg.audit("controller", "label", name, was=p["state"], now=fix, power=vm.get("powerState"))
        probe = None
        if vm.get("powerState") == "ON":
            try:
                ad = p["extra"].get("adopted")
                probe = controller.parse_probe(session.ssh(name, controller.probe_command(
                    name, p["extra"].get("repo_path") if ad else None, any_session=bool(ad)), timeout=30,
                                                           check=False))
            except Exception:  # noqa: BLE001 - unreachable VM: decide without a probe
                probe = None
        state = controller.VmState(
            name=name, power=vm.get("powerState", "OFF"), vcpu=int(vm.get("numSockets") or 1) * int(vm.get("numCoresPerSocket") or 1),
            memory_gib=int((vm.get("memorySizeBytes") or 0) // nutanix.GIB),
            full_vcpu=base["vcpu"], full_memory_gib=base["memory_gib"],                 # busy: back to the base size
            last_activity=float(p["extra"].get("last_activity") or p["created"]),   # not `updated`: every tick sets it
            probe=probe, serving=bool(p["extra"].get("serving")), keep_on=controller.serves(p["extra"]),
            pressure_ticks=int(p["extra"].get("pressure_ticks") or 0),
            pinned=pinned_base(settings, name) is not None and not _resize_waits(p["extra"].get("resize_pending"), now))
        state.can_grow = controller.next_step(settings.sizes(), state.vcpu, state.memory_gib, ceiling) is not None
        want_disk = pinned_disk(settings, name)
        if live and args.mode == "tick" and want_disk and vm.get("powerState") == "ON" and not p["extra"].get("adopted"):
            from . import apply as applymod
            disks = [d for d in vm.get("disks") or [] if (d.get("diskAddress") or {}).get("index", 0) == 0]
            have = int(disks[0].get("diskSizeBytes") or (disks[0].get("backingInfo") or {}).get("diskSizeBytes") or 0) // nutanix.GIB if disks else 0
            if have and have < want_disk:                # online: the disk, then the root partition and file system
                try:
                    client.grow_disk(p["vm_ext_id"], want_disk)
                    out = session.ssh(name, applymod.GROW_ROOT, check=False, timeout=180)
                    reg.audit("controller", "disk-grown", name, was_gib=have, size_gib=want_disk, guest=out.strip()[-200:])
                    print(f"{name:24} disk       {have} -> {want_disk} GiB")
                except Exception as exc:  # noqa: BLE001 - one VM must not stop the tick
                    print(f"{name:24} disk       not grown: {str(exc)[:160]}")
        if live or probe:
            metrics = controller.telemetry(probe, p["extra"], now)
            if probe:
                h = session.parse_auth_status(json.dumps(probe.auth))
                # Never refresh the last known login with a probe that had no auth reading.
                metrics.update(h.observation(now) if h.state != "unknown" else {"login_at": None})
            metrics.update(power=vm.get("powerState"), memory_gib=state.memory_gib or None,
                           vcpu=state.vcpu if vm.get("numSockets") and vm.get("numCoresPerSocket") else None)
            if any(p["extra"].get(k) != value for k, value in metrics.items()):
                reg.update(name, extra=metrics)
        if args.mode == "tick" and probe:
            reg.update(name, extra={"pressure_ticks": state.pressure_ticks + 1 if controller.under_pressure(probe, policy) else 0})
        if probe:
            if p["extra"].get("adopted") and probe.vm_builds.get("tags") is not None:   # builds made on the VM itself
                reg.update(name, extra={"vm_builds": probe.vm_builds, "vm_builds_at": time.time()})
        if controller.worked(probe, p["extra"], policy):
            reg.update(name, extra={"last_activity": now})
        if args.mode == "hourly":
            if probe:
                reg.update(name, extra={"reboot_pending": probe.reboot})
                print(f"{name:24} login {h.state:12} reboot {'pending' if probe.reboot else 'no':8} load {probe.load}")
            else:
                print(f"{name:24} {state.power}{' (unreachable)' if state.power == 'ON' else ''}")
            continue
        decide = {"tick": controller.decide_tick, "nightly": controller.decide_nightly,
                  "power-off": lambda *a: [x for x in controller.decide_nightly(*a) if x == "power-off"],
                  "morning": controller.decide_morning}[args.mode]
        if p["extra"].get("adopted"):          # adopted VMs (your own working VMs): watched, never stopped or resized
            continue
        actions = decide(state, now, policy)
        for action in actions:
            print(f"{name:24} {action:10} {'' if live else '(dry run)'}")
            if not live:
                continue
            reg.audit("controller", action, name, mode=args.mode)
            if action in ("scale-up", "grow"):
                step = controller.next_step(settings.sizes(), state.vcpu, state.memory_gib, ceiling) if action == "grow" else None
                to = settings.sizes()[step] if step else base
                if action == "grow" and not step:
                    continue
                try:                                   # hot-add; AHV can refuse it (VMM-30102): then only off, by hand
                    client.resize(p["vm_ext_id"], vcpu=to["vcpu"], memory_gib=to["memory_gib"])
                except Exception as exc:  # noqa: BLE001 - one VM must not stop the tick for the others
                    err = str(exc)[:200]
                    print(f"{name:24} {action:10} refused while on: {err}")
                    reg.update(name, extra={"resize_pending": {"vcpu": to["vcpu"], "memory_gib": to["memory_gib"],
                                                               "error": err, "at": now}})
                    reg.audit("controller", "resize-refused", name, action=action, error=err,
                              vcpu=to["vcpu"], memory_gib=to["memory_gib"])
                    continue
                reg.update(name, extra={"resize_pending": None})
                if action == "scale-up":
                    reg.update(name, state="active")
                else:
                    reg.update(name, state="active", extra={"pressure_ticks": 0, "size_now": step})
                    reg.audit("controller", "grown", name, to=step, load=probe.load if probe else None,
                              mem_pct=probe.mem_pct if probe else None)
            elif action == "shrink":
                was_running = bool(probe and probe.agent_running)
                client.shutdown(p["vm_ext_id"])
                client.wait_power(p["vm_ext_id"], "OFF")
                client.resize(p["vm_ext_id"], vcpu=policy.floor_vcpu, memory_gib=policy.floor_memory_gib)
                client.power(p["vm_ext_id"], "power-on")
                wait_ssh(name)
                if was_running:
                    session.start_agent(name, name, p.get("model"), resume=True, timeout=30, workdir=p.get("workdir"),
                                        auto=session.auto_mode(settings, p))
                reg.update(name, state="warm")
            elif action == "power-off":
                try:
                    client.shutdown(p["vm_ext_id"])
                except Exception as exc:  # noqa: BLE001 - one VM must not stop the night for the others
                    print(f"{name:24} {action:10} failed: {str(exc)[:160]}")
                    continue
                reg.update(name, state="cold")
            elif action == "reboot":
                session.ssh(name, "sudo systemctl reboot", timeout=30, check=False)
    if args.mode == "hourly" and hostflow.enabled(settings):
        hostflow.check(settings, reg)                      # host health + drift per OpenCode project
        hostflow.record_usage(settings, reg)               # LiteLLM spend per project key (no secrets)
    return 0


def repo_create(settings, name: str, account: str | None = None, visibility: str | None = None,
                owner: str | None = None) -> dict:
    """Create the project repo. With ShipOps' own GitHub App (git.repo_helper.host: app) in any configured account or
    org, public or private (repos.py); else the legacy helper with the owner's gh login (private, git.org only)."""
    host = settings.require("git.repo_helper.host")
    if host == "app":
        from . import gate, repos
        return repos.create(settings, name, account, visibility, gh_factory=lambda: gate._github(settings), owner=owner)
    if account and account != settings.require("git.org") or visibility == "public":
        return {"ok": False, "error": "other accounts and public repos need ShipOps' GitHub App (git.repo_helper.host: app)"}
    env = (f"SHIPOPS_ORG={settings.require('git.org')} "
           f"SHIPOPS_TEMPLATE={settings.get('git.repo_helper.template', 'shipops-template')} "
           f"SHIPOPS_APP_INSTALLATION={settings.require('git.repo_helper.app_installation')} "
           f"GH_CONFIG_DIR={settings.get('git.repo_helper.gh_config_dir', '~/.config/gh')}")
    cmd = f"{env} {settings.get('git.repo_helper.path', 'shipops-repo-helper')} create {name}"
    if host == "local":                          # the gh login is on this host: no SSH hop
        import os
        import subprocess
        res = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=180,
                             env={**os.environ, "PATH": f"{os.path.expanduser('~/.local/bin')}:{os.environ.get('PATH', '')}"})
        out = res.stdout + (res.stderr if res.returncode else "")
    else:
        out = session.ssh(host, cmd, timeout=180, check=False)
    try:
        return json.loads(out.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return {"ok": False, "error": out.strip()[:300] or "no output from the repo helper"}


def cmd_repo_create(args, settings, reg) -> int:
    name = cloudinit.validate_name(args.name)
    from . import repos
    t = repos.target(settings, args.account, args.visibility, args.owner)
    if not args.yes:
        print(f"would create {t['visibility']} {t['account']}/{name} (owner {t['owner']}), seed it from the template, protect main")
        print("DRY RUN. Re-run with --yes.")
        return 0
    res = repo_create(settings, name, t["account"], t["visibility"], t["owner"])
    print(json.dumps(res))
    if res.get("ok") and reg.get(name):
        reg.update(name, repo=res["repo"])
    reg.audit(ACTOR, "repo-create", name, result=res)
    return 0 if res.get("ok") else 1


def cmd_dashboard(args, settings, reg) -> int:
    from . import dashboard
    print(f"dashboard on http://{args.host}:{args.port}  ({'DEMO data' if args.demo else 'registry ' + str(reg.path)})")
    if args.saver_port:
        print(f"screensaver listener (read-only, screensaver keys) on http://{args.host}:{args.saver_port}")
    dashboard.serve(None if args.demo else str(reg.path), args.port, args.demo, host=args.host, saver_port=args.saver_port)
    return 0


def cmd_doctor(args, settings, reg) -> int:
    results = doctor.run_all(settings, reg, prism, live=not args.offline)
    for r in results:
        print(f"{'OK  ' if r.ok else 'FAIL'} {r.name:16} {r.detail}" + (f"\n     -> {r.fix}" if r.fix and not r.ok else ""))
    bad = [r for r in results if not r.ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} checks ok")
    return 0 if not bad else 1


def cmd_tofu_entry(args, settings, reg) -> int:
    p = need(reg, args.name)
    if not p.get("vm_ext_id"):
        raise SystemExit(f"{p['name']} has no VM")
    print(tofu.map_entry(p["name"], vm_name(settings, p["name"]), p["vm_ext_id"], p.get("cluster") or "a"))
    return 0


def main(argv: list[str] | None = None) -> int:
    try:                    # a CronJob killed at its deadline still leaves every line it printed in the log
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(prog="shipops", description="One VM per coding project.")
    ap.add_argument("--config", help="path to shipops.yaml")
    sub = ap.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("new")
    n.add_argument("name")
    n.add_argument("--idea", required=True)
    n.add_argument("--owner", help="an owner under git.owners (default git.default_owner); picks the account with --public/--private")
    n.add_argument("--account", help="override: this GitHub account or org instead of the owner's default")
    vis = n.add_mutually_exclusive_group()
    vis.add_argument("--public", dest="visibility", action="store_const", const="public")
    vis.add_argument("--private", dest="visibility", action="store_const", const="private")
    n.add_argument("--harness", choices=["claude", "opencode"], default="claude")
    n.add_argument("--model")
    n.add_argument("--size", choices=["xs", "s", "m", "l"], default="m",
                   help="the most it may grow to (default m); every VM runs at vm.base_size (default s) until it needs more")
    n.add_argument("--cluster")
    n.add_argument("--yes", action="store_true")
    n.add_argument("--show-spec", action="store_true")
    n.add_argument("--check-capacity", action="store_true")
    n.add_argument("--kvm", action="store_true",
                   help="hardware virtualization from the first boot (/dev/kvm for emulators; same as needs.runtime.kvm)")
    n.add_argument("--sensitive", action="store_true", help="data must stay in the lab: local models only")
    n.add_argument("--own-vm", action="store_true", help="OpenCode on its own VM instead of the shared OpenCode host")

    hc = sub.add_parser("host", help="the shared OpenCode host")
    hc.add_argument("action", choices=["check"])

    a = sub.add_parser("adopt")
    a.add_argument("name")
    a.add_argument("--repo", required=True, help="OWNER/REPO")
    a.add_argument("--subdir", help="working folder inside the repo")
    a.add_argument("--owner", default="personal", help="an owner under git.owners")
    a.add_argument("--harness", choices=["claude", "opencode"], default="claude")
    a.add_argument("--note")

    gh_ = sub.add_parser("github", help="GitHub setup: app <code> | check | token <personal account>")
    gh_.add_argument("action", choices=["app", "check", "token"])
    gh_.add_argument("arg", nargs="?")

    nd = sub.add_parser("needs", help="what a project needs (project.yaml) vs what exists: the plan")
    nd.add_argument("name")
    nd.add_argument("--ref", default="main", help="branch, tag or commit (e.g. a PR branch)")

    apl = sub.add_parser("apply", help="carry out a project's plan (dry run unless --yes)")
    apl.add_argument("name")
    apl.add_argument("--ref", default="main")
    apl.add_argument("--yes", action="store_true")
    apl.add_argument("--allow-downtime", action="store_true")

    sto = sub.add_parser("storage", help="one-time: ShipOps' own NAS account (shipops storage account --url ...)")
    sto.add_argument("action", choices=["account"])
    sto.add_argument("--url")
    sto.add_argument("--name", default="shipops")

    rp = sub.add_parser("repo", help="point a project at another GitHub repo (dry run unless --yes)")
    rp.add_argument("name")
    rp.add_argument("repo", help="OWNER/REPO")
    rp.add_argument("--yes", action="store_true")
    av = sub.add_parser("adopt-vm", help="bring a VM you already work on into ShipOps (watched, never stopped/resized)")
    av.add_argument("name")
    av.add_argument("--vm", required=True, help="the VM's name in Prism")
    av.add_argument("--user", required=True, help="the user you work as on it")
    av.add_argument("--path", required=True, help="the repo folder on the VM, e.g. ~/my-repo")
    av.add_argument("--repo", help="OWNER/REPO")
    av.add_argument("--owner", help="an owner under git.owners (default: from the repo's account)")
    av.add_argument("--note")
    av.add_argument("--release-repo", help="OWNER/REPO where releases go, if different from --repo (e.g. a work org)")

    vmp = sub.add_parser("vm", help="create a project's build VM now and bring the project in as it is")
    vmp.add_argument("name")
    vmp.add_argument("--size", choices=["xs", "s", "m", "l"])
    vmp.add_argument("--cluster")
    vmp.add_argument("--from", dest="from_path", help="local working copy to bring over (uncommitted work included)")
    vmp.add_argument("--sessions", help="text that marks this project's Claude sessions (e.g. projects/smokehouse), or *")
    vmp.add_argument("--sessions-folder", help="Claude session folder to pick from (default: the one for --from)")
    vmp.add_argument("--min-mentions", type=int, default=20)
    vmp.add_argument("--notes", nargs="*", help="files to put in NOTES.local.md (never committed)")
    vmp.add_argument("--paths", nargs="*", help="for a shared repo: the only paths this project may change (merges outside are refused)")

    dn = sub.add_parser("dns", help="<project>.lan names for project VMs (--yes pushes them)")
    dn.add_argument("--yes", action="store_true")

    pb = sub.add_parser("publish", help="make a project public: fresh repo in the owner's public account, after scans")
    pb.add_argument("name")
    pb.add_argument("--to", help="account instead of the owner's default public one")
    pb.add_argument("--as", dest="as_name", help="public repo name (default: the same)")
    pb.add_argument("--yes", action="store_true")

    im_ = sub.add_parser("import", help="list existing apps (GitHub + GitOps); --apply registers the named ones")
    im_.add_argument("names", nargs="*")
    im_.add_argument("--apply", action="store_true")
    im_.add_argument("--json", action="store_true")

    c = sub.add_parser("change")
    c.add_argument("name")
    c.add_argument("request", nargs="?", default="", help="omit to just open the session (resumes where it left off)")
    c.add_argument("--model")
    c.add_argument("--yes", action="store_true")

    r = sub.add_parser("retire")
    r.add_argument("name")
    r.add_argument("--yes", action="store_true")

    sub.add_parser("list")
    for cmd in ("status", "session", "start", "tofu-entry"):
        sub.add_parser(cmd).add_argument("name")
    st_ = sub.add_parser("stop", help="power off a project's VM, or every idle one now (--idle: the nightly rule)")
    st_.add_argument("name", nargs="?")
    st_.add_argument("--idle", action="store_true")
    rp_ = sub.add_parser("reply", help="what a project's agent last said (its screen, read-only, credentials redacted)")
    rp_.add_argument("name")
    rp_.add_argument("--lines", type=int, default=60, help="lines from the bottom (default 60, at most 300)")
    md_ = sub.add_parser("menu-data", help="the server menu's rows for a steward VM (JSON)")
    md_.add_argument("name")
    sh_ = sub.add_parser("show", help="one project as ShipOps sees it: record, page view, requests, recent audit")
    sh_.add_argument("name")
    sh_.add_argument("--limit", type=int, default=15, help="audit entries (default 15)")
    au = sub.add_parser("audit", help="the audit log (newest first)")
    au.add_argument("--project")
    au.add_argument("--limit", type=int, default=30)
    rp = sub.add_parser("repair", help="make project labels match their VMs (dry run unless --yes)")
    rp.add_argument("names", nargs="*")
    rp.add_argument("--yes", action="store_true")
    h = sub.add_parser("health")
    h.add_argument("name", nargs="?")
    lg = sub.add_parser("login")
    lg.add_argument("name")
    lg.add_argument("--code")
    sub.add_parser("capacity")
    se = sub.add_parser("secrets")
    se.add_argument("name")
    se.add_argument("--spec", help="local project.yaml (default: read it from the repo)")
    se.add_argument("--yes", action="store_true")
    se.add_argument("--adopt", action="store_true", help="take over the project's path that was written by hand")
    ap2 = sub.add_parser("apps", help="app builds: signing keys and owner tasks (docs/plans/app-builds.md)")
    ap2.add_argument("action", choices=["keystore"])
    ap2.add_argument("name")
    ap2.add_argument("--spec", help="local project.yaml for the Vault path (default: read it from the repo)")
    ap2.add_argument("--yes", action="store_true")
    ss = sub.add_parser("secret-set")
    ss.add_argument("name")
    ss.add_argument("key")
    ss.add_argument("--spec")
    im = sub.add_parser("image")
    im.add_argument("action", choices=["build", "list", "gate"])
    im.add_argument("--cluster")
    im.add_argument("--yes", action="store_true")
    co = sub.add_parser("controller")
    co.add_argument("mode", choices=["tick", "nightly", "morning", "hourly"])
    co.add_argument("--yes", action="store_true", help="carry the actions out (otherwise only print them)")
    rc_ = sub.add_parser("repo-create")
    rc_.add_argument("name")
    rc_.add_argument("--yes", action="store_true")
    rc_.add_argument("--account")
    rc_.add_argument("--owner")
    rvis = rc_.add_mutually_exclusive_group()
    rvis.add_argument("--public", dest="visibility", action="store_const", const="public")
    rvis.add_argument("--private", dest="visibility", action="store_const", const="private")
    db = sub.add_parser("dashboard")
    db.add_argument("--port", type=int, default=8740)
    db.add_argument("--host", default="127.0.0.1")
    db.add_argument("--demo", action="store_true", help="sample data (labelled DEMO on screen)")
    db.add_argument("--saver-port", type=int, default=None,
                    help="also serve the read-only screensaver listener here (a route without login points at it)")
    dr = sub.add_parser("doctor")
    dr.add_argument("--offline", action="store_true", help="skip checks that call Prism")
    sub.add_parser("gate").add_argument("name")
    sub.add_parser("gate-key").add_argument("name")
    sub.add_parser("gate-cli", help="forced command of an operator key (gate.cli_allow)").add_argument("label")
    gck = sub.add_parser("gate-cli-key", help="allow an operator key (e.g. a chat bot) through the gate")
    gck.add_argument("label")
    gck.add_argument("public_key", help="ssh-ed25519 public key text, or - to read it from stdin")
    sub.add_parser("gate-repoint", help="after moving the ShipOps host: point every project VM at gate.host")
    sc_ = sub.add_parser("sync-context", help="push VM client, hooks, agent guide, Claude settings and lab facts to project VMs")
    sc_.add_argument("names", nargs="*")
    sc_.add_argument("--facts-only", action="store_true")
    sc_.add_argument("--dry-run", action="store_true")
    sk_ = sub.add_parser("sync-keys", help="add the owner keys (access.owner_ssh_keys) missing on project VMs")
    sk_.add_argument("names", nargs="*")
    sk_.add_argument("--dry-run", action="store_true")
    sub.add_parser("scope", help="a project's folders, namespaces and workloads in the GitOps repo").add_argument("name")
    rq = sub.add_parser("requests", help="requests from project agents (host-side work)")
    rq.add_argument("--project")
    rq.add_argument("--all", action="store_true")
    rq.add_argument("--json", action="store_true")
    rq.add_argument("-v", "--verbose", action="store_true")
    rq.add_argument("--for", dest="for_", choices=["owner"], help="only what waits for the owner")
    for verb in ("request-take", "request-done", "request-reject"):
        rs = sub.add_parser(verb)
        rs.add_argument("id", type=int)
        rs.add_argument("--note", default="")
        rs.add_argument("--by", default="")
    for verb, h in (("request-pass", "hand it to the next handler (or the owner), saying why"),
                    ("request-wait", "it waits for the owner: say exactly what they must do")):
        rp = sub.add_parser(verb, help=h)
        rp.add_argument("id", type=int)
        rp.add_argument("--note", required=True)
        rp.add_argument("--by", default="")
    rn = sub.add_parser("request-note", help="progress on a taken request (keeps it taken)")
    rn.add_argument("id", type=int)
    rn.add_argument("text")
    rn.add_argument("--by", default="")
    se_ = sub.add_parser("settings", help="show or set a Settings page field (checked like the page; --yes saves)")
    se_.add_argument("action", choices=["show", "set"])
    se_.add_argument("key", nargs="?")
    se_.add_argument("value", nargs="?")
    se_.add_argument("--clear", action="store_true")
    se_.add_argument("--yes", action="store_true")
    nt_ = sub.add_parser("note", help="save an operator note: a fact about the lab the next request handler needs")
    nt_.add_argument("topic", help="<kind>:<name>, e.g. builder:mac")
    nt_.add_argument("text")
    nt_.add_argument("--by", default="")
    ns_ = sub.add_parser("notes", help="operator notes (all, or one topic)")
    ns_.add_argument("topic", nargs="?")
    ns_.add_argument("--json", action="store_true")
    nr_ = sub.add_parser("note-rm", help="remove an operator note that is wrong or no longer true")
    nr_.add_argument("id", type=int)
    nr_.add_argument("--by", default="")
    bl_ = sub.add_parser("builds", help="builds queued on the shared builders")
    bl_.add_argument("--project")
    bl_.add_argument("--limit", type=int, default=30)
    sub.add_parser("builder-key", help="the public key ShipOps logs in to builders with")
    bd_ = sub.add_parser("builder", help="a shared builder's GitHub Actions runner: status, logs, restart (--yes)")
    bd_.add_argument("name")
    bd_.add_argument("action", choices=["status", "logs", "restart", "ok"])
    bd_.add_argument("--yes", action="store_true")
    sub.add_parser("overview", help="a project's open PRs, release, live version, needs, requests").add_argument("name")
    la_ = sub.add_parser("launcher", help="launcher pools, sources and live VMs")
    la_.add_argument("action", choices=["status", "key", "template", "logs", "fv-trial"], nargs="?", default="status")
    la_.add_argument("pool", nargs="?")
    la_.add_argument("--image", help="template: the public image to build from (e.g. a cirruslabs macOS + Xcode image)")
    la_.add_argument("--name", help="template: the template's name on the host (default: the pool's template setting)")
    la_.add_argument("--from-image", action="store_true",
                     help="fv-trial: clone the host's cached public base image (admin/admin) instead of the template")
    la_.add_argument("--yes", action="store_true")
    if_ = sub.add_parser("infra", help="apply a merged infra PR through the pinned infra-apply Job")
    if_.add_argument("action", choices=["apply"])
    if_.add_argument("repo")
    if_.add_argument("number", type=int)
    if_.add_argument("stack", nargs="?")
    if_.add_argument("summary", nargs="?")
    if_.add_argument("--yes", action="store_true")
    ap_ = sub.add_parser("applied")
    ap_.add_argument("repo")
    ap_.add_argument("number", type=int)
    ap_.add_argument("--actor", default="apply-wrapper")
    from . import tvstream
    tvstream.add_parser(sub)
    args = ap.parse_args(argv)
    if args.cmd == "tv":                     # runs without shipops.yaml or a registry (the TV container has neither)
        try:
            return tvstream.cli(args)
        except (config.ConfigError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    settings = config.load(args.config)
    reg = registry.Registry(settings.get("state.registry_path"))
    handlers = {"host": lambda a, s, r: hostflow.check(s, r), "new": cmd_new, "adopt": cmd_adopt, "import": cmd_import, "publish": cmd_publish, "github": cmd_github, "needs": cmd_needs, "apply": cmd_apply, "storage": cmd_storage, "adopt-vm": cmd_adopt_vm, "repo": cmd_repo, "vm": cmd_vm, "dns": cmd_dns, "change": cmd_change, "retire": cmd_retire,
                "list": cmd_list, "status": cmd_status, "health": cmd_health, "login": cmd_login,
                "session": cmd_session, "stop": cmd_power, "start": cmd_power, "capacity": cmd_capacity,
                "tofu-entry": cmd_tofu_entry, "gate": cmd_gate, "gate-key": cmd_gate_key, "gate-cli": cmd_gate_cli,
                "gate-cli-key": cmd_gate_cli_key, "gate-repoint": cmd_gate_repoint,
                "applied": cmd_applied, "infra": cmd_infra, "apps": cmd_apps, "launcher": cmd_launcher, "sync-context": cmd_sync_context, "sync-keys": cmd_sync_keys, "scope": cmd_scope,
                "requests": cmd_requests, "request-take": cmd_request_state, "request-done": cmd_request_state,
                "request-reject": cmd_request_state, "request-note": cmd_request_note,
                "request-pass": cmd_request_pass, "request-wait": cmd_request_pass, "builds": cmd_builds, "settings": cmd_settings, "note": cmd_note, "notes": cmd_note, "note-rm": cmd_note, "builder-key": cmd_builder_key, "builder": cmd_builder, "overview": cmd_overview, "show": cmd_show, "menu-data": cmd_menu_data, "reply": cmd_reply, "audit": cmd_audit, "repair": cmd_repair, "secrets": cmd_secrets, "secret-set": cmd_secret_set, "image": cmd_image, "controller": cmd_controller, "doctor": cmd_doctor, "repo-create": cmd_repo_create, "dashboard": cmd_dashboard}
    try:
        return handlers[args.cmd](args, settings, reg)
    except (config.ConfigError, nutanix.NutanixError, session.SessionError, vault.VaultError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
