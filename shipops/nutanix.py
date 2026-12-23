"""Nutanix Prism Central v4 adapter (vmm + clustermgmt + prism tasks).

Rules learned the hard way (see docs/nutanix-notes.md):
- every write needs a dashed UUID in NTNX-Request-Id;
- every mutation of an existing VM needs If-Match with the ETag from a fresh GET (it changes after each write);
- task status may be SUCCEEDED or SUCCESS, and FAILED tasks also reach progressPercentage 100: read status;
- the NIC must be in the create spec (a NIC added later can be dead at layer 2);
- power actions take no body; the VM update is a full-object PUT (echo createTime back).
"""
from __future__ import annotations

import base64
import json
import ssl
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any, Iterator

GIB = 1024 ** 3
TASK_OK = {"SUCCEEDED", "SUCCESS"}
TASK_BAD = {"FAILED", "CANCELED", "CANCELLED"}
# fields the server owns: dropped before a full-object PUT
READ_ONLY_VM_FIELDS = {"powerState", "host", "isLiveMigrateCapable", "isCrossClusterMigrationInProgress",
                       "guestTools", "links", "tenantId", "$reserved", "protectionPolicyState"}


KVM_FEATURE = "HARDWARE_VIRTUALIZATION"      # v4 Vm.enabledCpuFeatures: nested virtualization; set only with the VM off


def has_kvm(vm: dict[str, Any]) -> bool:
    return KVM_FEATURE in (vm.get("enabledCpuFeatures") or [])


class NutanixError(Exception):
    pass


@dataclass
class VmRequest:
    name: str
    cluster_ext_id: str
    subnet_ext_id: str
    storage_container_ext_id: str
    image_ext_id: str
    vcpu: int
    memory_gib: int
    disk_gib: int
    user_data: str
    description: str = ""
    storage_subnet_ext_id: str | None = None    # a second NIC on the storage network (NAS access without the firewall)
    kvm: bool = False                           # needs.runtime.kvm: hardware virtualization for the guest (/dev/kvm)
    cdrom: bool = False                         # an empty CD-ROM, for the guest tools (NGT) ISO Prism inserts


def _nic(subnet_ext_id: str, vmm_version: str, assign_ip: bool = True, mac: str | None = None) -> dict[str, Any]:
    """v4.0 names the NIC parts backingInfo/networkInfo; v4.1+ use nicBackingInfo/nicNetworkInfo.
    assign_ip False for a subnet without IPAM (the address is set statically inside the VM)."""
    network = {"nicType": "NORMAL_NIC", "vlanMode": "ACCESS",
               "subnet": {"$objectType": "vmm.v4.ahv.config.SubnetReference", "extId": subnet_ext_id},
               "ipv4Config": {"$objectType": "vmm.v4.ahv.config.Ipv4Config", "shouldAssignIp": assign_ip}}
    macd = {"macAddress": mac} if mac else {}
    if vmm_version == "v4.0":
        return {"$objectType": "vmm.v4.ahv.config.Nic",
                "backingInfo": {"$objectType": "vmm.v4.ahv.config.EmulatedNic", "model": "VIRTIO",
                                "isConnected": True, "numQueues": 1, **macd},
                "networkInfo": {"$objectType": "vmm.v4.ahv.config.NicNetworkInfo", **network}}
    return {"$objectType": "vmm.v4.ahv.config.Nic",
            "nicBackingInfo": {"$objectType": "vmm.v4.ahv.config.VirtualEthernetNic",
                               "isConnected": True, "numQueues": 1, **macd},
            "nicNetworkInfo": {"$objectType": "vmm.v4.ahv.config.VirtualEthernetNicNetworkInfo", **network}}


def build_vm_spec(req: VmRequest, vmm_version: str = "v4.0") -> dict[str, Any]:
    """Pure function: the v4 Vm create body for a cloud-image VM with cloud-init. Unit-tested.

    vCPUs are sockets with one core each, so a later hot-add is a socket change (AHV hot-adds sockets).
    """
    if req.vcpu < 1 or req.memory_gib < 1 or req.disk_gib < 10:
        raise NutanixError("vcpu >= 1, memory_gib >= 1, disk_gib >= 10 required")
    return {
        "name": req.name,
        "description": req.description,
        "numSockets": req.vcpu,
        "numCoresPerSocket": 1,
        "numThreadsPerCore": 1,
        "memorySizeBytes": req.memory_gib * GIB,
        "isCpuHotplugEnabled": True,
        "machineType": "PC",
        **({"enabledCpuFeatures": [KVM_FEATURE]} if req.kvm else {}),
        "cluster": {"$objectType": "vmm.v4.ahv.config.ClusterReference", "extId": req.cluster_ext_id},
        "bootConfig": {"$objectType": "vmm.v4.ahv.config.LegacyBoot", "bootOrder": ["DISK"]},
        "disks": [{
            "$objectType": "vmm.v4.ahv.config.Disk",
            "diskAddress": {"$objectType": "vmm.v4.ahv.config.DiskAddress", "busType": "SCSI", "index": 0},
            "backingInfo": {
                "$objectType": "vmm.v4.ahv.config.VmDisk",
                "diskSizeBytes": req.disk_gib * GIB,
                "storageContainer": {"$objectType": "vmm.v4.ahv.config.VmDiskContainerReference",
                                     "extId": req.storage_container_ext_id},
                "dataSource": {"$objectType": "vmm.v4.ahv.config.DataSource",
                               "reference": {"$objectType": "vmm.v4.ahv.config.ImageReference",
                                             "imageExtId": req.image_ext_id}},
            },
        }],
        **({"cdRoms": [{"$objectType": "vmm.v4.ahv.config.CdRom",
                        "diskAddress": {"$objectType": "vmm.v4.ahv.config.CdRomAddress", "busType": "IDE", "index": 0}}]}
           if req.cdrom else {}),
        "nics": [_nic(req.subnet_ext_id, vmm_version)] + ([_nic(req.storage_subnet_ext_id, vmm_version)]
                                                          if req.storage_subnet_ext_id else []),
        "guestCustomization": {
            "$objectType": "vmm.v4.ahv.config.GuestCustomizationParams",
            "config": {
                "$objectType": "vmm.v4.ahv.config.CloudInit",
                "datasourceType": "CONFIG_DRIVE_V2",
                "cloudInitScript": {
                    "$objectType": "vmm.v4.ahv.config.Userdata",
                    "value": base64.b64encode(req.user_data.encode()).decode(),
                },
            },
        },
    }


def vm_stats_from(resp: Any) -> dict[str, float]:
    """Pure: {cpu_pct, mem_pct} from a Prism v4 VM stats answer (the newest sample with a value)."""
    data = (resp or {}).get("data") if isinstance(resp, dict) else None
    stats = (data or {}).get("stats") if isinstance(data, dict) else None
    out: dict[str, float] = {}
    for key, name in (("hypervisorCpuUsagePpm", "cpu_pct"), ("memoryUsagePpm", "mem_pct")):
        vals = []
        for s in stats or []:
            v = s.get(key) if isinstance(s, dict) else None
            if isinstance(v, list):                      # some versions give [{timestamp, value}, ...]
                v = next((x.get("value") for x in sorted(v, key=lambda x: x.get("timestamp", ""), reverse=True)
                          if isinstance(x, dict) and x.get("value") is not None), None)
            if isinstance(v, (int, float)):
                vals.append((s.get("timestamp", ""), v))
        if vals:
            out[name] = round(max(vals)[1] / 10000.0, 1)
    return out


def task_error(task: dict) -> str:
    """Pure: the readable part of a failed Prism task (its messages, not the envelope)."""
    msgs = []
    for m in task.get("errorMessages") or []:
        if isinstance(m, dict):
            msgs.append(" ".join(str(m.get(k)) for k in ("code", "message") if m.get(k)))
        else:
            msgs.append(str(m))
    return "; ".join(x for x in msgs if x) or str(task.get("errorMessages"))[:300]


def nic_on(vm: dict[str, Any], subnet_ext_id: str) -> dict[str, Any] | None:
    """Pure: the VM's NIC on a subnet: {"mac", "ip"} (ip None until assigned/learned), or None."""
    for nic in vm.get("nics") or []:
        info = nic.get("nicNetworkInfo") or nic.get("networkInfo") or {}
        if (info.get("subnet") or {}).get("extId") != subnet_ext_id:
            continue
        back = nic.get("nicBackingInfo") or nic.get("backingInfo") or {}
        cfg = info.get("ipv4Config") or {}
        ip = (cfg.get("ipAddress") or {}).get("value") or next(
            (x.get("value") for x in (info.get("ipv4Info") or {}).get("learnedIpAddresses") or [] if x.get("value")), None)
        return {"mac": back.get("macAddress"), "ip": ip}
    return None


def vm_ipv4(vm: dict[str, Any]) -> str | None:
    for nic in vm.get("nics") or []:
        info = nic.get("nicNetworkInfo") or nic.get("networkInfo") or {}
        cfg = info.get("ipv4Config") or {}
        addr = (cfg.get("ipAddress") or {}).get("value")
        if addr:
            return addr
        for learned in (info.get("ipv4Info") or {}).get("learnedIpAddresses") or []:
            if learned.get("value"):
                return learned["value"]
    return None


class PrismClient:
    def __init__(self, base_url: str, username: str, password: str, verify_tls: bool = True, timeout: int = 60,
                 vmm_version: str = "v4.0"):
        self.base = base_url.rstrip("/")
        self.vmm = vmm_version
        self.auth = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()
        self.timeout = timeout
        self.ctx = ssl.create_default_context()
        if not verify_tls:
            self.ctx.check_hostname = False
            self.ctx.verify_mode = ssl.CERT_NONE

    # --- transport ------------------------------------------------------------------------------------------
    def request(self, method: str, path: str, body: Any = None, etag: str | None = None,
                params: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, str]]:
        url = f"{self.base}{path}"
        if params:
            url += "?" + "&".join(f"{k}={urllib.request.quote(str(v), safe='')}" for k, v in params.items())
        headers = {"Authorization": self.auth, "Accept": "application/json"}
        data = None
        if method != "GET":
            headers["NTNX-Request-Id"] = str(uuid.uuid4())
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if etag:
            headers["If-Match"] = etag
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ctx) as resp:  # noqa: S310
                raw = resp.read()
                return (json.loads(raw) if raw else {}), dict(resp.headers)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:800]
            raise NutanixError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc

    def paged(self, path: str, limit: int = 100, filter_: str | None = None) -> Iterator[dict[str, Any]]:
        page = 0
        while True:
            params: dict[str, Any] = {"$page": page, "$limit": limit}
            if filter_:
                params["$filter"] = filter_
            body, _ = self.request("GET", path, params=params)
            data = body.get("data") or []
            items = list(data.values()) if isinstance(data, dict) else data
            yield from items
            if len(items) < limit:
                return
            page += 1

    # --- tasks ----------------------------------------------------------------------------------------------
    def wait_task(self, task_ref: dict[str, Any] | str, timeout: int = 900) -> dict[str, Any]:
        ext_id = task_ref if isinstance(task_ref, str) else (task_ref.get("data") or {}).get("extId")
        if not ext_id:
            raise NutanixError(f"no task id in response: {task_ref}")
        deadline = time.time() + timeout
        while time.time() < deadline:
            body, _ = self.request("GET", f"/api/prism/v4.0/config/tasks/{urllib.request.quote(ext_id, safe='')}")
            task = body.get("data") or {}
            status = str(task.get("status", "")).upper()
            if status in TASK_OK:
                return task
            if status in TASK_BAD:
                raise NutanixError(f"task {status}: {task_error(task)}")
            time.sleep(3)
        raise NutanixError(f"task {ext_id} still running after {timeout}s")

    @staticmethod
    def affected_vm(task: dict[str, Any], exclude: tuple[str, ...] = ()) -> str | None:
        """The VM a task made or changed. `exclude`: VMs that are never the answer (a clone task lists its SOURCE
        first, then the new VM)."""
        ents = [e for e in task.get("entitiesAffected") or [] if e.get("extId") not in exclude]
        for ent in ents:
            if "vm" in str(ent.get("rel", "")).lower() or "vm" in str(ent.get("$objectType", "")).lower():
                if "disk" not in str(ent.get("rel", "")).lower():
                    return ent.get("extId")
        return ents[0].get("extId") if ents else None

    # --- VMs ------------------------------------------------------------------------------------------------
    def create_vm(self, spec: dict[str, Any]) -> str:
        body, _ = self.request("POST", f"/api/vmm/{self.vmm}/ahv/config/vms", spec)
        task = self.wait_task(body)
        vm_id = self.affected_vm(task)
        if not vm_id:
            raise NutanixError(f"VM create succeeded but no VM id in task: {task.get('extId')}")
        return vm_id

    def get_vm(self, ext_id: str) -> tuple[dict[str, Any], str]:
        body, headers = self.request("GET", f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}")
        etag = headers.get("ETag") or headers.get("Etag") or headers.get("etag") or ""
        return body.get("data") or {}, etag

    def find_vms(self, name: str) -> list[dict[str, Any]]:
        return list(self.paged(f"/api/vmm/{self.vmm}/ahv/config/vms", filter_=f"name eq '{name}'"))

    def power(self, ext_id: str, action: str) -> None:
        if action not in {"power-on", "power-off", "shutdown", "reboot", "guest-shutdown"}:
            raise NutanixError(f"unknown power action {action}")
        _, etag = self.get_vm(ext_id)
        # guest-* actions take a (optional) GuestPowerOptions body: without one, VMM v4.2 answers 415
        payload = {} if action.startswith("guest-") else None
        body, _ = self.request("POST", f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}/$actions/{action}",
                               payload, etag=etag)
        self.wait_task(body)

    def shutdown(self, ext_id: str) -> str:
        """A clean shutdown: through the guest tools (NGT) when the VM has them, else the ACPI power button (systemd
        on the guest shuts down cleanly either way). Returns the action that worked."""
        try:
            self.power(ext_id, "guest-shutdown")
            return "guest-shutdown"
        except NutanixError:
            self.power(ext_id, "shutdown")      # ACPI: no guest tools needed (seen: VMM-10000 without NGT)
            return "shutdown"

    def guest_tools(self, ext_id: str) -> tuple[dict[str, Any], str]:
        """The VM's guest tools (NGT) state: isEnabled, isInstalled, isReachable, version, ... and its ETag."""
        body, headers = self.request("GET", f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}/guest-tools")
        return (body or {}).get("data") or {}, headers.get("ETag") or headers.get("Etag") or ""

    def insert_guest_tools(self, ext_id: str, config_only: bool = False) -> None:
        """Prism puts the cluster's NGT ISO in the VM's CD-ROM: the full installer, or (config_only, for a VM whose
        image already has NGT) just this VM's config and certificates, which the agent reads from the CD."""
        _, etag = self.guest_tools(ext_id)
        body, _ = self.request("POST", f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}/guest-tools/$actions/insert-iso",
                               {"capabilities": ["SELF_SERVICE_RESTORE", "VSS_SNAPSHOT"], "isConfigOnly": config_only},
                               etag=etag or None)
        self.wait_task(body)

    def resize(self, ext_id: str, vcpu: int | None = None, memory_gib: int | None = None) -> None:
        """Full-object PUT. Raising vCPU/memory works while ON (hot-add); lowering needs the VM OFF. While ON, CPU and
        memory go as two updates, CPU first: AHV can refuse a hot-add that changes both at once (VMM-30102)."""
        vm, etag = self.get_vm(ext_id)
        if vm.get("powerState") == "ON" and vcpu is not None and memory_gib is not None:
            if int(vm.get("numSockets") or 1) * int(vm.get("numCoresPerSocket") or 1) != vcpu:
                self.resize(ext_id, vcpu=vcpu)
            if int(vm.get("memorySizeBytes") or 0) != memory_gib * GIB:
                self.resize(ext_id, memory_gib=memory_gib)
            return
        body = {k: v for k, v in vm.items() if k not in READ_ONLY_VM_FIELDS}
        if vcpu is not None:
            body["numSockets"] = vcpu
            body["numCoresPerSocket"] = 1
        if memory_gib is not None:
            body["memorySizeBytes"] = memory_gib * GIB
        resp, _ = self.request("PUT", f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}", body, etag=etag)
        self.wait_task(resp)

    def enable_kvm(self, ext_id: str) -> None:
        """Full-object PUT adding HARDWARE_VIRTUALIZATION to enabledCpuFeatures. AHV takes it only with the VM OFF."""
        vm, etag = self.get_vm(ext_id)
        if has_kvm(vm):
            return
        if vm.get("powerState") not in (None, "OFF"):
            raise NutanixError("hardware virtualization can only be set with the VM powered off")
        body = {k: v for k, v in vm.items() if k not in READ_ONLY_VM_FIELDS}
        body["enabledCpuFeatures"] = [*(vm.get("enabledCpuFeatures") or []), KVM_FEATURE]
        resp, _ = self.request("PUT", f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}", body, etag=etag)
        self.wait_task(resp)

    def add_nic(self, ext_id: str, subnet_ext_id: str, assign_ip: bool = True, mac: str | None = None) -> None:
        """Attach a NIC on a subnet to an existing VM. All NICs of a VM must be the same kind (advanced or basic).
        A NIC added after creation can be dead at layer 2 until a power cycle: add it with the VM off."""
        _, etag = self.get_vm(ext_id)
        body, _ = self.request("POST", f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}/nics",
                               _nic(subnet_ext_id, self.vmm, assign_ip, mac), etag=etag)
        self.wait_task(body)

    def grow_disk(self, ext_id: str, size_gib: int, index: int = 0) -> int:
        """Grow the VM's disk at SCSI index (online; never shrinks). Returns the old size in GiB."""
        vm, _ = self.get_vm(ext_id)
        disk = next(d for d in vm.get("disks") or [] if (d.get("diskAddress") or {}).get("index", 0) == index)
        path = f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}/disks/{disk['extId']}"
        body, headers = self.request("GET", path)
        cur = body.get("data") or disk
        old = int((cur.get("backingInfo") or {}).get("diskSizeBytes") or 0)
        want = size_gib * GIB
        if want <= old:
            return old // GIB
        new = {k: v for k, v in cur.items() if k not in ("links", "tenantId")}
        new["backingInfo"] = {**cur["backingInfo"], "diskSizeBytes": want}
        etag = headers.get("ETag") or headers.get("Etag") or headers.get("etag") or self.get_vm(ext_id)[1]
        resp, _ = self.request("PUT", path, new, etag=etag)
        self.wait_task(resp)
        return old // GIB

    def remove_nic(self, ext_id: str, nic_ext_id: str) -> None:
        path = f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}/nics/{nic_ext_id}"
        _, headers = self.request("GET", path)
        etag = headers.get("ETag") or headers.get("Etag") or headers.get("etag") or self.get_vm(ext_id)[1]
        resp, _ = self.request("DELETE", path, etag=etag)
        self.wait_task(resp)

    def move_nic(self, ext_id: str, nic_ext_id: str, subnet_ext_id: str) -> None:
        """Put an existing NIC on another subnet, keeping its MAC (so the guest's network config still matches)."""
        path = f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}/nics/{nic_ext_id}"
        body, headers = self.request("GET", path)
        nic = body.get("data") or {}
        etag = headers.get("ETag") or headers.get("Etag") or headers.get("etag") or self.get_vm(ext_id)[1]
        key = "nicNetworkInfo" if "nicNetworkInfo" in nic else "networkInfo"
        info = {k: v for k, v in (nic.get(key) or {}).items() if k != "ipv4Info"}
        info["subnet"] = {"$objectType": "vmm.v4.ahv.config.SubnetReference", "extId": subnet_ext_id}
        info["ipv4Config"] = {"$objectType": "vmm.v4.ahv.config.Ipv4Config", "shouldAssignIp": True}
        new = {k: v for k, v in nic.items() if k not in ("links", "tenantId")}
        new[key] = info
        resp, _ = self.request("PUT", path, new, etag=etag)
        self.wait_task(resp)

    def delete_vm(self, ext_id: str) -> None:
        _, etag = self.get_vm(ext_id)
        body, _ = self.request("DELETE", f"/api/vmm/{self.vmm}/ahv/config/vms/{ext_id}", etag=etag)
        self.wait_task(body)

    # --- capacity -------------------------------------------------------------------------------------------
    def vm_stats(self, ext_id: str, window_s: int = 300) -> dict[str, float]:
        """Live use of one VM: the latest CPU and memory usage in percent (Prism v4 VM stats; ppm -> %).
        Empty when Prism has no sample yet."""
        import datetime as _dt
        end = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)
        start = end - _dt.timedelta(seconds=window_s)
        fmt = lambda t: t.isoformat().replace("+00:00", "Z")   # noqa: E731
        out = self.request("GET", f"/api/vmm/{self.vmm}/ahv/stats/vms/{ext_id}?$startTime={fmt(start)}&$endTime={fmt(end)}"
                                  "&$samplingInterval=30&$statType=LAST")
        return vm_stats_from(out)

    def cluster_load(self, cluster_ext_id: str) -> dict[str, float]:
        """Host capacity minus memory/vCPU of powered-on VMs. Endpoint shapes to verify live (see docs)."""
        mem_total = cpu_total = 0.0
        for host in self.paged("/api/clustermgmt/v4.0/config/hosts"):
            if (host.get("cluster") or {}).get("uuid", (host.get("cluster") or {}).get("extId")) != cluster_ext_id:
                continue
            mem_total += float(host.get("memorySizeBytes") or 0)
            cpu_total += float(host.get("numberOfCpuThreads") or host.get("numberOfCpuCores") or 0)
        mem_used = cpu_used = 0.0
        for vm in self.paged(f"/api/vmm/{self.vmm}/ahv/config/vms"):
            if (vm.get("cluster") or {}).get("extId") != cluster_ext_id or vm.get("powerState") != "ON":
                continue
            mem_used += float(vm.get("memorySizeBytes") or 0)
            cpu_used += float((vm.get("numSockets") or 1) * (vm.get("numCoresPerSocket") or 1))
        return {"mem_total_gib": mem_total / GIB, "mem_free_gib": (mem_total - mem_used) / GIB,
                "vcpu_total": cpu_total, "vcpu_allocated": cpu_used}


# --- images -------------------------------------------------------------------------------------------------------
def image_from_disk_body(name: str, disk_ext_id: str, cluster_ext_ids: list[str], description: str = "") -> dict:
    """Pure: v4 content/images body that snapshots a VM disk into a DISK_IMAGE. Unit-tested."""
    return {"name": name, "description": description, "type": "DISK_IMAGE",
            "source": {"$objectType": "vmm.v4.content.VmDiskSource", "extId": disk_ext_id},
            "clusterLocationExtIds": cluster_ext_ids}


def _image_methods():
    def list_images(self, prefix: str = "") -> list[dict]:
        return [i for i in self.paged(f"/api/vmm/{self.vmm}/content/images") if str(i.get("name", "")).startswith(prefix)]

    def create_image_from_disk(self, name: str, disk_ext_id: str, cluster_ext_ids: list[str], description: str = "") -> str:
        body, _ = self.request("POST", f"/api/vmm/{self.vmm}/content/images",
                               image_from_disk_body(name, disk_ext_id, cluster_ext_ids, description))
        task = self.wait_task(body, timeout=1800)
        for ent in task.get("entitiesAffected") or []:
            if "image" in str(ent.get("rel", "")).lower() or "image" in str(ent.get("$objectType", "")).lower():
                return ent.get("extId")
        found = self.list_images(name)
        if not found:
            raise NutanixError(f"image {name} not found after create")
        return found[0]["extId"]

    def delete_image(self, ext_id: str) -> None:
        _, headers = self.request("GET", f"/api/vmm/{self.vmm}/content/images/{ext_id}")
        etag = headers.get("ETag") or headers.get("Etag") or ""
        body, _ = self.request("DELETE", f"/api/vmm/{self.vmm}/content/images/{ext_id}", etag=etag)
        self.wait_task(body)

    def first_disk(self, vm_ext_id: str) -> str:
        vm, _ = self.get_vm(vm_ext_id)
        for d in vm.get("disks") or []:
            if d.get("extId"):
                return d["extId"]
        raise NutanixError(f"VM {vm_ext_id} has no disk")

    def wait_power(self, vm_ext_id: str, state: str = "OFF", timeout: int = 600) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            vm, _ = self.get_vm(vm_ext_id)
            if vm.get("powerState") == state:
                return
            time.sleep(5)
        raise NutanixError(f"VM {vm_ext_id} not {state} after {timeout}s")

    for f in (list_images, create_image_from_disk, delete_image, first_disk, wait_power):
        setattr(PrismClient, f.__name__, f)


_image_methods()
