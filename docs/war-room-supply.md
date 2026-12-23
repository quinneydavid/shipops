# Supply readings in the War Room

The TV feed measures each project separately. Matching owners, model names,
usage percentages or reset times do not identify a shared subscription.
ShipOps cannot currently infer a combined balance or determine which other
projects a rate limit affects.

| Source in the private project record | Effect |
| --- | --- |
| Managed Claude quota with `observed_at` | The most depleted unexpired window sets pressure. |
| `rate_limited` boolean with `limit_at` | An explicit limit holds the cloud field empty even when a quota window refreshes. |
| `local_available` boolean with `local_at` | Independent local inference availability. Cloud subscription limits do not stop local projects. |
| Claude login check with `login_at` | A confirmed login state can show a supply line. A mid-job loss warning also requires a current VM reading. |

Times are Unix seconds. Readings older than 15 minutes, future timestamps
and missing timestamps are unknown. Once a quota window expires, only
another provider reading can confirm the refill. A reset announcement
requires an improved effective balance and a later reset time on the
previously limiting window. A secondary window rolling over while another
is exhausted does not trigger recovery.

The controller and explicit login checks record their own observation time.
An unanswered auth check clears login freshness. Existing deployments need
a new check before the TV can show legacy login records. Optional rate-limit
and local-model readings must come from a monitor that actually observes
them. No collector runs until its setting is filled. The TV receives neither private
monitor timestamps nor login details.

## Connect a supply monitor

If a monitor already checks provider limits or local inference availability,
it can give the dashboard one JSON snapshot per poll. The input is disabled
by default. ShipOps makes no provider calls and leaves project records alone.

1. Set `tv.supply_file` in `shipops.yaml` to an absolute path such as
   `/run/shipops/supply.json`. The dashboard environment variable
   `SHIPOPS_TV_SUPPLY_FILE` takes precedence. An empty value disables the file.
2. Use a trusted directory on local storage. Give the dashboard read access
   and publish each snapshot by atomically replacing the file. In a container,
   mount the directory read-only. The file must be a regular UTF-8 file up to
   64 KiB. A symlink, duplicate JSON key or malformed document invalidates
   the whole snapshot.
3. Key each check by the exact project name. Both `harness` and `provider`
   must match the current project. The provider can come from the registry
   or the existing `tv.model_providers` mapping. A report cannot assign a
   provider. Projects without a known provider ignore file readings.

This example uses expired times. Use the actual observation time in Unix
seconds for each independent check.

```json
{
  "foundry": {"provider": "claude", "harness": "claude", "observed_at": 1700000000, "rate_limited": true},
  "forge": {"provider": "local", "harness": "opencode", "observed_at": 1700000020, "local_available": true}
}
```

Each entry must contain exactly the four fields shown for its source.
Use a JSON boolean. A cloud project accepts `rate_limited` and a local one
accepts `local_available`. Omit a project when the result is unknown. A
timeout cannot establish that inference is unavailable or a limit has lifted.
An invalid entry is ignored independently of other projects.

Readings expire after 15 minutes. Future readings and checks from before
the project was created are ignored. A current registry check takes
precedence over an older or equally dated file check. Retain the original
timestamp when republishing an observation. Replacing a file or refreshing
the dashboard cannot extend a reading.

To verify the connection, open **Supply** in the War Room. A confirmed stop
appears only at the affected base. If the reading disappears, the crew
waits for confirmation. A fresh clear reading can release the hold without
creating a pickup. The browser receives the existing TV status and expiry
fields. It never needs the report path or the private monitor record.

## Read local model servers directly

The dashboard can check the servers behind local models itself. Name the
metrics page of each one, by the exact model alias the projects use.

```yaml
tv:
  model_providers: {qwen-local: local}
  local_models:
    qwen-local: {url: "http://ai.example.org:8000/metrics", metric: "vllm:num_requests_running"}
```

Both settings are needed. `model_providers` makes a project local, and
`local_models` says whether its server is up. `local_available` means only
that: up or down. It says nothing about how busy the graphics card is.

| What happens | Reading |
| --- | --- |
| The page answers and contains the metric | Available |
| The machine refuses the connection for 20 seconds or longer, on an address that has answered since the dashboard started | Unavailable |
| A timeout, an error page, a missing metric, or a refusal on an address that never answered | Unknown |

The check runs every 30 seconds, only while a War Room is open. After a
failed read an available server stays for up to two minutes. An
unavailable one is dropped at once. A supply file takes precedence. An
empty `SHIPOPS_TV_SUPPLY_FILE` turns both off.

## Measure how busy the cards are

`tv.gpu_monitor` names a metric that gives each card's load in percent,
such as `DCGM_FI_DEV_GPU_UTIL` from NVIDIA's DCGM exporter. Give a fixed
page as `{url, metric}`, or pods as `{namespace, selector, port, metric}`.
The free share is the unused computing time, averaged over all cards.
Memory is left out, because model servers reserve it even when idle.
If one exporter fails, the share is unknown.

The [scout drones](war-room-defence.md#scout-drones) follow this share. The
dashboard stops using a reading two minutes after it was taken.

## The free share from a file

The [scout drones](war-room-defence.md#scout-drones) follow how much of the local graphics card is free. Instead of
`tv.gpu_monitor`, another monitor can write it to a file, which takes precedence:

```json
{"observed_at": 1700000000, "free_percent": 62}
```

Set `tv.gpu_file` in `shipops.yaml`, or `SHIPOPS_TV_GPU_FILE` for the dashboard. The file follows the same rules as the
supply file: an absolute path, a regular file, replaced in one step. It holds exactly these two fields. Decide for
yourself what counts as free, for example 100 minus the share of memory in use. A reading is valid for five minutes.
The TV gets the whole percentage and the time it runs out, but no card name and no user of the card.

Without any share a `local_available` reading still sends up a pair of drones.
