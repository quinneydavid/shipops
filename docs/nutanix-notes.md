# Nutanix v4 notes

- Writes need a dashed UUID in `NTNX-Request-Id`; mutations of an existing VM need `If-Match` with the ETag from a
  fresh GET (it changes after every write).
- Task status can read `SUCCEEDED` or `SUCCESS`; failed tasks also reach 100%. Read `status` and `errorMessages`.
- Put the NIC in the create request. A NIC added afterwards can be dead at layer 2.
- Never send `machineType` without `bootConfig` (VMM-30104).
- vmm v4.0 names NIC parts `backingInfo` / `networkInfo`; v4.1+ use `nicBackingInfo` / `nicNetworkInfo`.
- Cloud-init: `guestCustomization` -> `CloudInit` with `datasourceType: CONFIG_DRIVE_V2` and base64 user-data.
- vCPUs are sockets with one core each, with `isCpuHotplugEnabled`, so scaling up is a live socket hot-add.
  Scaling down needs the VM powered off.
- Pin the apt mirror in cloud-init; a geo-selected mirror has returned 403 for packages.
- To verify on a live Prism Central before first create: supported vmm version, the image -> disk clone shape,
  user-data encoding, and the capacity endpoints used by placement.
