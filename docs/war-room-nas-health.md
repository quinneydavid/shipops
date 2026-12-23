# NAS health in the War Room

ShipOps can use a result from an existing storage monitor to drive the War
Room weather. The input is off by default. Leave it off if the lab has no
monitor that can confirm NAS availability. The temporary mount used to set
up a project's NFS permissions cannot establish ongoing storage health.

## Connect an existing monitor

1. Have the monitor publish one small UTF-8 JSON object on local storage.
   Use a trusted, monitor-owned directory. Write a temporary file there and
   atomically replace the previous report. Give the dashboard read access.
2. Set `tv.nas_health_file` in `shipops.yaml` to the absolute path of that
   file, for example `/run/shipops/nas-health.json`. The dashboard environment
   variable `SHIPOPS_TV_NAS_HEALTH_FILE` takes precedence, including an empty
   value to disable the input. Restart the dashboard after changing either.
   In a container, share the local directory read-only with the dashboard.
   Keep it off network filesystems, including the NAS being monitored.
3. Publish a new observation after each check, preferably every 30 seconds.
   Preserve the original observation time when transporting a report. Never
   refresh the timestamp of an old result to keep it current.

The report has exactly two fields. This example shows the format using an
expired timestamp.

```json
{"observed_at": 1700000000, "status": "healthy"}
```

`observed_at` is a Unix timestamp in seconds. A report is current for up to
90 seconds. The dashboard checks the report on each TV feed request. It does
not mount storage, contact the NAS, or run a network check.

| Monitor observation | Value of `status` | TV field `environment.health.nas` |
| --- | --- | --- |
| Confirmed service available | `healthy` | `true` |
| Confirmed NAS outage | `unavailable` | `false` |
| Check could not determine service health | `unknown` | Omitted |

If the monitor loses permissions, cannot collect a reading or no longer
knows which storage service it is observing, publish `unknown` or remove the
report. Reserve `unavailable` for a confirmed storage service failure.

A missing or unreadable file, symlink, pipe, invalid JSON, duplicate or
extra key, report over 1 KiB, stale reading or future timestamp also leaves
the field absent. An absent field cannot trigger a NAS storm. A separately
confirmed cluster outage can still affect weather.

The dashboard ignores reports older than the latest accepted observation,
including an explicit `unknown`. It omits NAS status until a current report
arrives. The shared journal keeps the latest observation time across short
restarts, independently of the 45-second event history.

The first current reading establishes the baseline, including after a gap.
Changes between consecutive confirmed readings produce `health-failed` or
`health-restored` for system `nas`. The public feed omits the file path,
private monitor data and observation time. Demo mode ignores this input.

## Read existing node monitors directly

Some clusters already run a small monitor on every node that tests the
storage portal and offers the result as Prometheus metrics. The dashboard
can read those pods itself. No report file or extra job is needed.

```yaml
tv:
  nas_monitor:
    namespace: storage
    selector: app=portal-check
    port: 9000
    metric: storage_portal_up        # 1 or 0
    clock: storage_last_run_seconds  # Unix time of that test
```

All five fields are required. The dashboard's own ServiceAccount must be
allowed to list pods in that namespace. It asks the cluster for the pods
that run now, then reads `/metrics` from each over plain HTTP. It does so
every 10 seconds, and only while a War Room is open. Each request has a
5-second timeout.

| What the monitors say | Reading |
| --- | --- |
| At least one current monitor reaches the storage | Available |
| At least two, and more than half of all, cannot reach it in two tests each | Outage |
| Anything else | Unknown |

One node that lost its own network is therefore never an outage. The time
of a reading is the monitor's own test time, and the 90-second limit above
applies. During the second test, or after a failed read, the last healthy
reading stays until that limit. An outage is dropped at the first failed
read. A monitor tests one service: an iSCSI portal says nothing about file
shares on the same NAS.

A report file takes precedence. An empty `SHIPOPS_TV_NAS_HEALTH_FILE`
turns both off.

### When ShipOps itself lives on that NAS

The feed saves its replay cache on every poll, next to the registry. If
that volume is on the failed storage, the write hangs and the War Room
freezes before it can show the outage. Set `SHIPOPS_TV_REPLAY_DIR` on the
dashboard to an absolute path on a disk of the node itself, such as an
`emptyDir`. Quiet polls then write nothing to the registry's volume. A new
pod starts with an empty cache, so the recap forgets what it had observed.
Deliveries come from the audit log and stay. The week of check results
also stays with the registry and is not updated during an outage.

This removes the known write. Other parts of ShipOps still use the volume,
so a long outage can still stop the dashboard.

## Turn it off

To disable the monitor, clear both settings or set the environment variable to an empty string.
