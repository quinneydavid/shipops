# CI execution observations

The GitHub launcher reuses its existing job status request. It records execution only when Actions
identifies the requested job and names one managed runner from that source. The runner may have
been provisioned for a different job.

The private registry audit stores actor `launcher`, project `NULL` and actions `ci-job-started` and
`ci-job-finished`. Both rows share the same detail object.

| Field | Meaning |
| --- | --- |
| `job` | Numeric Actions job ID on GitHub.com |
| `pool` | Configured pool key of the actual runner |
| `unit` | Local launcher VM row ID of that runner |

Keep the GitHub ID and pool key private. The TV feed already assigns pool indices and uses local
unit IDs. Audit timestamps indicate when ShipOps observed the transition.

A job first seen completed can produce both rows together if its result and start time or a
completed step prove execution. A cancellation can also close an earlier observed start. A skipped
job alone produces no activity. Repeated polls, restarts and concurrent ticks share the same
record for each job and runner.

Coverage depends on the status replies ShipOps receives. A runner disappearing, timing out or
going idle cannot confirm that a job finished. VM-sourced requests, ARC counts and the legacy
`job-started` and `job-finished` launcher records describe capacity or runner lifecycle. They
cannot establish execution. Managed runners need no extra GitHub requests.

## Results

The War Room counts passed and failed jobs per platform. A passed job ended with `success`. A failed one ended with
`failure` or `timed_out`. A cancelled, skipped or neutral job has no result.

| Source | Where the counts come from |
| --- | --- |
| Shared Mac and Windows builders | The state of the finished build jobs in the registry |
| Managed runners | A third audit row, `job-passed` or `job-failed`, with only the pool. It is written together with the finish. |
| Linux scale sets | Jobs that were running at the last reading and are gone. ShipOps reads each of them once, at most ten per reading. |

The scale set counts start at zero when the dashboard restarts. A job that could not be read is not counted. Jobs that
came through a VM request have no result, because their source reports none.

## Linux scale sets

ARC reporting reuses the Actions requests that already sample the first 100 runners,
100 installation repositories, 50 recent runs per repository and 100 jobs per open run.
The Runners page and War Room share the observation for up to a minute. Counts
describe each pool's sample. A job can match multiple pools, so avoid adding them up.

* `confirmed_running` counts in-progress jobs whose runner ID and name both match
  a single online, busy runner with the pool's labels. Conflicting observations are
  omitted. The field appears only for positive matches. Other busy runners can be
  doing work outside the observed pages.
* `queued` counts distinct matching queued jobs. A missing Actions page suppresses
  the reading. `oldest_queued_age_s` measures seconds since the oldest such job was
  created, at observation time. Scheduling can start later. Missing, future or
  timezone-free creation times suppress the age.

The join happens in memory. No job IDs, runner identities or repository data enter
the TV feed. These samples cannot prove a start between polls. Finished jobs are read once for their
[result](#results).

## Managed VM requests

The feed lists the oldest 200 queued VM request IDs across all pools. If a pool
has more requests than the list includes, `waiting_total` gives its full count
from the same database snapshot. This includes pools with no IDs in the window.
