# Blender jobs through the ShipOps gate

Run these commands in a managed project VM after deploying the updated gate and
refreshing the VM client with `sync-context`. The render namespace needs the
worker, storage, admission policies and a reconciled role for ShipOps. The gate
uses its in-cluster identity. The VM needs only the normal ShipOps SSH route.

```sh
shipops render --repo example-org/shipops --rev "$(git rev-parse HEAD)" --asset bison --preview
shipops render status "$RUN" --wait
shipops render fetch "$RUN" ./out
```

Use the printed run ID as `RUN`. Use the registered repository for the current project
and a full commit SHA on its default branch. A local edit is invisible to the worker.
The gate obtains a read-only repository archive, stages it by revision and starts
the CPU generator at `tools/blender/<asset>.py`. A source tree in a subdirectory
can be selected with `--subdir`. A cached revision must match its repository,
subdirectory and trust level.

The initial command polls every ten seconds. A status poll starts the requested
preview after generation succeeds. If you disconnect, resume with `status RUN --wait`
before the jobs expire in 24 hours. A GPU preview waits for quota. Use `--allow-cpu`
with `--preview` for a CPU preview. Add `--turntable` for a rotation or
`--turntable --frames 1-30 --no-stills` for a subset. The default is 64 samples.
The default timeout is 3600 seconds per job.

Fetch streams the run directory through SSH, verifies the manifest, file sizes
and SHA-256 checksums, and publishes the files to a new or empty directory.
A failed preview can still leave a valid generated GLB. Jobs and temporary I/O
pods are short lived. The render store manages retention of sources and outputs.

## Deployment settings

Set `render.image` to the approved digest-pinned worker image under Blender rendering in Settings.
Rendering is unavailable until it is configured. Use
`render.label_prefix` for the deployment's job label domain. By default
unmerged revisions are denied. The optional `--allow-unmerged` flag also requires
an explicit project entry in the operator's `render.unmerged_projects` list.
