"""Record project VMs in OpenTofu (an import PR is the system of record; the VM itself is made via the API).

Renders the line for a `project_vms` map plus the file that consumes it. Pure, unit-tested. The PR is opened by
the caller; applies stay with the human.
"""
from __future__ import annotations

PROJECT_VMS_TF = '''# Project VMs created by ShipOps (one per coding project). Recorded here by import PRs; created/resized/stopped
# by ShipOps through the API. Sizes and power state are ignored (ShipOps autoscales), and there is no
# prevent_destroy: retiring a project replaces the entry with a `removed` block so Tofu forgets the VM.
resource "nutanix_virtual_machine_v2" "project" {
  for_each = local.project_vms

  name                 = each.value.name
  num_sockets          = 1
  num_cores_per_socket = 1
  num_threads_per_core = 1
  memory_size_bytes    = 2147483648

  cluster {
    ext_id = local.cluster_ids[each.value.cluster]
  }

  lifecycle {
    ignore_changes = [
      num_sockets, num_cores_per_socket, num_threads_per_core, memory_size_bytes, machine_type,
      disks, cd_roms, nics, gpus, serial_ports, guest_customization, guest_tools, boot_config,
      description, power_state, source, storage_config, vtpm_config, apc_config, host, categories,
      availability_zone, ownership_info, protection_policy_state, generation_uuid, bios_uuid,
    ]
  }
}

import {
  for_each = local.project_vms
  to       = nutanix_virtual_machine_v2.project[each.key]
  id       = each.value.ext_id
}
'''


def map_entry(key: str, name: str, ext_id: str, cluster: str) -> str:
    safe = key.replace("-", "_")
    return f'    {safe} = {{ ext_id = "{ext_id}", name = "{name}", cluster = "{cluster}" }}'


def removed_block(key: str) -> str:
    safe = key.replace("-", "_")
    return (f'removed {{\n  from = nutanix_virtual_machine_v2.project["{safe}"]\n'
            f'  lifecycle {{\n    destroy = false\n  }}\n}}\n')


def add_to_locals(text: str, entry: str) -> str:
    """Insert an entry into `project_vms = { ... }` in a locals file (creating the map if needed)."""
    marker = "  project_vms = {"
    if marker not in text:
        return text.rstrip("\n") + "\n\nlocals {\n" + marker + "\n" + entry + "\n  }\n}\n"
    head, _, tail = text.partition(marker)
    return head + marker + "\n" + entry + tail
