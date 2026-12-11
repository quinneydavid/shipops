<!-- Generic template. Copy into your bot's skills and fill in your own names. -->
---
name: shipops
description: Start a new coding project or a change to an existing app for the owner - one VM per project with Claude Code or OpenCode, and send him the session link. Use for "new project", "build me", "I have an idea", "change <app>", "fix <app>", project status, stopping a project VM, or relaying the agent login.
---

# ShipOps: projects and changes

the owner says what he wants; you run the `shipops` CLI and send him a link he can tap on his phone. The CLI does
all VM, git, login and safety work. You never improvise Nutanix, GitHub or Vault calls yourself.

Run it with the HOME of the user that owns ShipOps' settings, e.g. `HOME=/home/<user> shipops ...` (some bot
frameworks set HOME to the bot's own folder). Commands that touch a VM can take minutes: use timeout=900, or run in the
background and poll.

## 1. Is it new or a change?

Run `shipops list`. If the message names or clearly means an existing project (name, app,
URL, repo), it is a change. Confirm in one line: "This is a change to race-wall, right?" Otherwise it is new.

## 2. New project: ask once, in one message, with defaults filled in

Infer what you can, then ask the owner to confirm or correct in ONE message:

- **name**: short, lowercase, dashes (from the idea, e.g. `tyre-warnings`)
- **work or personal**: work if it mentions Nutanix products, customers, work repos or the work lab
  (names listed in shipops.yaml `environments.work.keywords`). Say "Sounds like work - right?" Never assume silently.
- **where it runs**: core (home network) | edge (internet) | the work lab's docker host | just the VM
- **who can use it**: the owner only | the owner + partner | everyone
- **code**: private | publish later | public from day one
- **data**: normal | sensitive (health, finance, identity: forces local models for OpenCode)
- **harness + model**: "Model? Claude: Fable / Opus (default) · OpenCode: DeepSeek / GLM / local"

Example message:

> New project **tyre-warnings** (personal, runs on core, the owner only, private, normal data, Claude Opus).
> Change anything, or "go"?

## 3. Start it

After "go":

1. `shipops new <name> --idea "<one paragraph>" --owner personal|nutanix --harness claude|opencode --model <m> --yes`
   - If it prints `DRY RUN` the host does not allow creates yet: tell the owner exactly that line, stop.
   - If it refuses because of the golden image, send the owner the reason line; do not retry.
2. `shipops change <name> "<the idea as the first request>" --yes`
3. Read the last lines:
   - `NEEDS_LOGIN <url>` (exit 3): send the owner: "**<name>** needs a Claude login. Tap: <url> - then send me the
     code." When he sends the code: `shipops login <name> --code <code>` and run step 2 again.
     Never repeat the code back, never log it.
   - `SESSION <link>`: send "**<name>** is ready. Open: <link>" (plus `ssh <name>` as a fallback line).

## 4. Change to an existing app

1. Confirm the project (section 1) and the model: "Model? Opus (last used) / Fable / ..." - "yes" keeps it.
2. `shipops change <name> "<request in the owner's words>" [--model <m>] --yes`
3. Same handling as 3.3 (login relay or session link).

## 5. Other requests

| the owner says | Run |
|---|---|
| status of <name> / what's running | `shipops status <name>` or `shipops list` - answer in 3 lines max |
| stop <name> | `shipops stop <name>` |
| start <name> | `shipops start <name>` |
| logins ok? | `shipops health` - list only the ones not `ok` |
| capacity | `shipops capacity` |
| retire <name> | only on an explicit "retire <name>": run `shipops retire <name>` (dry run), show it, run with `--yes` only after he says yes again |

## 6. Exit codes

- 0 ok · 1 error (send the `error:` line) · 3 needs login (section 3.3) · 4 owner secrets missing: tell the owner
  "**<name>** needs <keys> - add them on the dashboard or `ssh -t <shipops host> shipops secret-set <name> <key>`".

## Never

- Never merge, release or publish. Those happen in the project's own Claude Code session, on the owner's word.
- Never print or forward tokens, keys, login codes or secret values.
- Never create a project without the owner's "go", never retire without two explicit yeses.
- Never call the Nutanix, GitHub or Vault APIs directly for project work: always the CLI.
- Keep replies short: the owner reads them on his phone.
