# Choosing a project building

Add a top-level building choice to the project's existing `project.yaml`.
For example, this project selects a garage.

```yaml
name: demo
building: garage
```

The supported choices are `factory`, `vault`, `garage`, `dome`, `hangar`,
`lab`, `depot`, `tower` and `command`. They change only the visual design.

The normal needs check reads the project's default branch at its resolved
commit. It records the choice even when there is no infrastructure request.
Open PRs have no effect on the map. Existing projects pick up the choice
the next time the monitor processes a changed revision or rechecks needs.
There is no background backfill or extra repository read.

The declared choice takes precedence over a registry override and the
usual name-based default. Remove just the `building` entry and keep a
readable project file to return to the previous choice. An unsupported
entry also falls back. Some repository readers cannot distinguish deletion
of a whole file from a read failure. When no document is available, the
last declaration stays in effect. The TV feed continues to use its existing
allowlist. Only the building kind is sent for this feature.
