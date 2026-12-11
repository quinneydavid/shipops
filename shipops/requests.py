"""Requests: host-side work a project needs and cannot do itself (download a model to the NAS, a one-off lab change,
access to something), filed from the project chat instead of being carried to another session by the owner.

  VM:       shipops request <kind> "<what>" --why "<why>" [--change "<the exact change>"]
  gate:     request (stdin JSON {kind, what, why, change}) / requests
  needs:    a `needs:` item ShipOps cannot make by itself becomes a request too (source "needs", deduplicated by key),
            and `needs.requests: [free text]` become requests for the owner
  operator: shipops requests [--all] | request-take <id> | request-note <id> "..." | request-done <id> --note "..."
            | request-reject <id> --note "..."  (a chat bot such as an operator agent runs these through the gate's operator door)

States: open -> taken -> done | rejected. A taken request with no update for requests.taken_hours (default 2) goes back
to open on the next tick, so the waiting alert fires again; `request-note` is the update (progress, keeps it taken). Open and taken requests show under "Needs you" on the dashboard and in the
project's overview. When one is done or rejected, the project VM is told: a line in ~/.config/shipops/inbox.md, which
the prompt hook shows the agent with the owner's next message.
"""
from __future__ import annotations

import re
from typing import Any

KINDS = ("model", "lab-change", "access", "storage", "network", "integration", "other")
FOR = ("operator", "owner")
STATES = ("open", "taken", "done", "rejected")
OPEN = ("open", "taken")


class RequestError(ValueError):
    pass


def validate(body: dict) -> dict:
    """Pure: a request from the VM. Raises RequestError listing what is wrong."""
    if not isinstance(body, dict):
        raise RequestError("send JSON {kind, what, why, change}")
    kind, what, why, change = (str(body.get(k) or "").strip() for k in ("kind", "what", "why", "change"))
    problems = []
    if kind not in KINDS:
        problems.append(f"kind: one of {', '.join(KINDS)}")
    if not 5 <= len(what) <= 300:
        problems.append("what: one line, 5-300 characters")
    if not 5 <= len(why) <= 1000:
        problems.append("why: say why the project needs it (5-1000 characters)")
    if len(change) > 4000:
        problems.append("change: at most 4000 characters")
    if re.search(r"(gh[pousr]_[A-Za-z0-9]{20}|github_pat_|-----BEGIN [A-Z ]*PRIVATE KEY|sk-[A-Za-z0-9]{20}|AKIA[0-9A-Z]{16})",
                 " ".join((what, why, change))):
        problems.append("that looks like a secret: never put secret values in a request")
    if problems:
        raise RequestError("; ".join(problems))
    return {"kind": kind, "what": what.splitlines()[0], "why": why, "change": change}


SEEN_RECENTLY = 6 * 3600     # an operator who answered or used the operator door within 6 h counts as around


def ago(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60} min ago" if s < 3600 else f"{s // 3600} h ago" if s < 2 * 86400 else f"{s // 86400} days ago"


def operator_info(name: str, seen: tuple[float, str] | None, now: float) -> dict[str, Any]:
    """Pure: who handles requests "for the operator" and whether they are around, for screens and the VM.
    name: Settings > Requests (requests.operator_name); seen: (time, actor) of the operator's last sign of life
    (a request taken/done/rejected, or a command through the operator door), or None."""
    named = (name or "").strip()[:60]
    out: dict[str, Any] = {"name": named or "the lab operator", "named": bool(named), "seen": None, "seen_by": None,
                           "around": False}
    if seen:
        out.update(seen=seen[0], seen_by=seen[1], around=now - seen[0] < SEEN_RECENTLY)
    if not seen:
        out["status"] = "has not answered a request yet"
    else:
        out["status"] = f"last seen {ago(now - seen[0])}"
    if not named:
        out["hint"] = "name who handles requests in Settings > Requests"
    return out


def who_text(r: dict, op: dict | None = None) -> str:
    """Pure: who a request is for, in words (the owner, or the named operator and whether they are around)."""
    if r.get("for_whom") == "owner":
        return "you (owner)"
    if not op:
        return "the lab operator"
    return f"{op['name']}, {op['status']}"


def line(r: dict, op: dict | None = None) -> str:
    """Pure: one request as a line."""
    who = who_text(r, op)
    out = f"#{r['id']} [{r['state']}] {r['kind']}: {r['what']}  (for {who}{', from needs' if r.get('source') == 'needs' else ''})"
    if r.get("note"):
        out += f"\n    note: {r['note']}"
    return out


def text(rows: list[dict], project: str | None = None, op: dict | None = None) -> str:
    if not rows:
        return f"No requests{' for ' + project if project else ''}.\n"
    return "\n".join(line(r, op) for r in rows) + "\n"


def filed_text(rid: int, op: dict) -> str:
    """Pure: what the VM is told when it files a request: who gets it and whether they are around."""
    t = f"request #{rid} filed for {op['name']} ({op['status']}); it also shows under Needs you on the dashboard. "
    if not op["around"]:
        t += ("They may not see it soon: if the owner wants it sooner, show them the exact change (`--change`) so they "
              "can make it themselves, or say which ShipOps setting would let ShipOps do it. ")
    return t + "You will be told here when it is done (`shipops requests` shows its state)."


def operator_of(settings, reg, now: float | None = None) -> dict[str, Any]:
    import time
    name = (settings.get("requests.operator_name") if settings else None) or ""
    return operator_info(name, reg.operator_seen(), now if now is not None else time.time())


def view(r: dict) -> dict[str, Any]:
    """For the API / dashboard (no internal columns)."""
    return {k: r.get(k) for k in ("id", "project", "kind", "what", "why", "change", "for_whom", "state", "source", "note",
                                  "by", "created", "updated")}


def finish(reg, rid: int, state: str, note: str, by: str, notify=None) -> dict:
    """Mark a request done or rejected, audit it and tell the project VM. Returns the request."""
    r = reg.request_get(rid)
    if not r:
        raise RequestError(f"no request #{rid}")
    if state not in ("taken", "done", "rejected", "open"):
        raise RequestError("state: taken, done, rejected or open")
    if state == "rejected" and not note.strip():
        raise RequestError("say why it is rejected (--note)")
    reg.request_set(rid, state, note.strip()[:1000], by)
    reg.audit(by or "operator", f"request-{state}", r["project"], id=rid, kind=r["kind"])
    if state in ("done", "rejected") and notify:
        notify(r["project"], f"request #{rid} ({r['kind']}: {r['what']}) is {state}" + (f": {note.strip()}" if note.strip() else ""))
    return {**r, "state": state, "note": note}


TAKEN_HOURS = 2


def stale_taken(rows: list[dict], now: float, hours: float) -> list[dict]:
    """Pure: taken requests with no update (take or note) for `hours`. hours <= 0 = never."""
    if hours <= 0:
        return []
    return [r for r in rows if r.get("state") == "taken" and now - float(r.get("updated") or now) >= hours * 3600]


def expire_taken(settings, reg, now: float | None = None) -> list[int]:
    """Put stale taken requests back to open (audited as shipops, so it is not the operator's sign of life)."""
    import time
    now = now if now is not None else time.time()
    hours = settings.get("requests.taken_hours", TAKEN_HOURS) if settings else TAKEN_HOURS
    done = []
    for r in stale_taken(reg.requests(states=("taken",)), now, float(hours if hours is not None else TAKEN_HOURS)):
        who = r.get("by") or "the operator"
        note = f"back to open: taken by {who}, no update for {ago(now - float(r['updated']))[:-4]}" + (
            f". Last note: {r['note']}" if r.get("note") else "")
        reg.request_set(r["id"], "open", note[:1000], "shipops")
        reg.audit("shipops", "request-open", r["project"], id=r["id"], kind=r["kind"], reason="taken, no update")
        done.append(r["id"])
    return done


def note(reg, rid: int, text_: str, by: str) -> dict:
    """Progress on a taken request: replaces its note and counts as an update (it stays taken)."""
    r = reg.request_get(rid)
    if not r:
        raise RequestError(f"no request #{rid}")
    if r["state"] != "taken":
        raise RequestError(f"#{rid} is {r['state']}: take it first (request-take)")
    if not text_.strip():
        raise RequestError("say what is happening")
    reg.request_set(rid, "taken", text_.strip()[:1000], by)
    reg.audit(by or "operator", "request-note", r["project"], id=rid)
    return reg.request_get(rid)


def metrics_text(rows: list[dict], now: float) -> str:
    """Pure: Prometheus text for open requests, so an alert reaches the operator (or owner) when one waits.
    shipops_requests_open{for_whom,kind} and shipops_request_oldest_open_seconds{for_whom}."""
    open_rows = [r for r in rows if r.get("state") in ("open", "taken")]
    counts: dict[tuple[str, str, str], int] = {}
    oldest: dict[str, float] = {}
    for r in open_rows:
        who, kind, st = r.get("for_whom") or "operator", r.get("kind") or "other", r.get("state")
        counts[(who, kind, st)] = counts.get((who, kind, st), 0) + 1
        if st == "open":
            oldest[who] = max(oldest.get(who, 0.0), now - float(r.get("created") or now))
    lines = ["# HELP shipops_requests_open Requests from project agents not done yet.",
             "# TYPE shipops_requests_open gauge"]
    lines += [f'shipops_requests_open{{for_whom="{w}",kind="{k}",state="{s}"}} {n}' for (w, k, s), n in sorted(counts.items())]
    lines += ["# HELP shipops_request_oldest_open_seconds Age of the oldest request nobody has taken.",
              "# TYPE shipops_request_oldest_open_seconds gauge"]
    lines += [f'shipops_request_oldest_open_seconds{{for_whom="{w}"}} {int(a)}' for w, a in sorted(oldest.items())]
    for w in ("operator", "owner"):
        if w not in oldest:
            lines.append(f'shipops_request_oldest_open_seconds{{for_whom="{w}"}} 0')
    return "\n".join(lines) + "\n"
