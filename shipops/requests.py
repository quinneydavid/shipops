"""Requests: host-side work a project needs and cannot do itself (download a model to the NAS, a one-off lab change,
access to something), filed from the project chat instead of being carried to another session by the owner.

  VM:       shipops request <kind> "<what>" --why "<why>" [--change "<the exact change>"]
  gate:     request (stdin JSON {kind, what, why, change}) / requests
  needs:    a `needs:` item ShipOps cannot make by itself becomes a request too (source "needs", deduplicated by key),
            and `needs.requests: [free text]` become requests for the owner
  operator: shipops requests [--all] | request-take <id> | request-note <id> "..." | request-done <id> --note "..."
            | request-reject <id> --note "..."  (a chat bot such as an operator agent runs these through the gate's operator door)
            | request-pass <id> --note "why"  (hand it to the next handler) | request-wait <id> --note "what the owner must do"
  owner:    shipops requests --for owner  (what waits for the owner, for a notification script)

States: open -> taken -> done | rejected, and waiting-owner (a handler needs the owner to act; it never expires).

Handlers (settings requests.handlers, e.g. [shipops, labbot]) take requests in turn: an open request goes to the next
handler after requests.handover_minutes (30) untaken, or at once when its handler is not around (no sign of life in
6 h); when the last handler has had it, it waits for the owner after requests.owner_after_minutes (120) from filing.
Without handlers, requests are for one operator as before. A taken request with no update for requests.taken_hours (default 2) goes back
to open on the next tick, so the waiting alert fires again; `request-note` is the update (progress, keeps it taken). Open and taken requests show under "Needs you" on the dashboard and in the
project's overview. When one is done or rejected, the project VM is told: a line in ~/.config/shipops/inbox.md, which
the prompt hook shows the agent with the owner's next message.
"""
from __future__ import annotations

import re
from typing import Any, Callable

KINDS = ("model", "lab-change", "access", "storage", "network", "integration", "other")
FOR = ("operator", "owner")
STATES = ("open", "taken", "waiting-owner", "done", "rejected")
OPEN = ("open", "taken", "waiting-owner")        # not finished: shows under Needs you
HANDOVER_MINUTES = 30
OWNER_AFTER_MINUTES = 120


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


GENERIC_ACTORS = {"operator", "owner", "admin", "root", "cli"}


def actor_name(actor: str | None) -> str:
    """Pure: a readable name from an audit actor ('gate-cli:opsbot' -> 'opsbot'); '' when it says nothing."""
    a = (actor or "").split(":", 1)[-1].strip()[:40]
    return "" if not a or a.lower() in GENERIC_ACTORS else a


def operator_info(name: str, seen: tuple[float, str] | None, now: float, about: str = "",
                  stewards: list[str] | None = None) -> dict[str, Any]:
    """Pure: who handles requests "for the operator", where it runs, what it can do and whether it is around.
    name: Settings > Requests (requests.operator_name), else the name it acted under; about: requests.operator_about;
    seen: (time, actor) of the operator's last sign of life, or None; stewards: steward projects (they take requests too,
    for ShipOps changes, but never reach other machines)."""
    named = (name or "").strip()[:60]
    fallback = actor_name(seen[1]) if seen else ""
    label = named or (f"{fallback} (the lab operator)" if fallback else "the lab operator")
    out: dict[str, Any] = {"name": label, "named": bool(named), "seen": None, "seen_by": None, "around": False,
                           "about": (about or "").strip()[:300], "stewards": list(stewards or [])}
    if seen:
        out.update(seen=seen[0], seen_by=seen[1], around=now - seen[0] < SEEN_RECENTLY)
    if not seen:
        out["status"] = "has not answered a request yet"
    else:
        out["status"] = f"last seen {ago(now - seen[0])}"
    if not named or not out["about"]:
        out["hint"] = "say who handles requests, where it runs and what it can do in Settings > Requests"
    return out


def operator_text(op: dict) -> str:
    """Pure: the operator in a few lines, for `shipops requests` and the overview."""
    t = f"Requests go to {op['name']}, {op['status']}."
    t += f" {op['about']}" if op.get("about") else " (Where it runs and what it can do is not set: Settings > Requests.)"
    if op.get("stewards"):
        t += (f" The steward ({', '.join(op['stewards'])} VM) can take ShipOps changes too (settings, code, `shipops ops`), "
              "but cannot reach other machines.")
    return t


def who_text(r: dict, op: dict | None = None) -> str:
    """Pure: who a request is for, in words (the owner, or the named operator and whether they are around)."""
    if r.get("for_whom") == "owner" or r.get("state") == "waiting-owner":
        return "you (owner)"
    if r.get("handler"):
        return r["handler"]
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
    head = operator_text(op) + "\n" if op else ""
    if not rows:
        return head + f"No requests{' for ' + project if project else ''}.\n"
    return head + "\n".join(line(r, op) for r in rows) + "\n"


def filed_text(rid: int, op: dict) -> str:
    """Pure: what the VM is told when it files a request: who gets it and whether they are around."""
    t = f"request #{rid} filed for {op['name']} ({op['status']}); it also shows under Needs you on the dashboard. "
    if op.get("about"):
        t += f"About them: {op['about']} "
    if not op["around"]:
        t += ("They may not see it soon: if the owner wants it sooner, show them the exact change (`--change`) so they "
              "can make it themselves, or say which ShipOps setting would let ShipOps do it. ")
    return t + "You will be told here when it is done (`shipops requests` shows its state)."


def operator_of(settings, reg, now: float | None = None) -> dict[str, Any]:
    import time
    name = (settings.get("requests.operator_name") if settings else None) or ", then ".join(handlers_of(settings))
    about = (settings.get("requests.operator_about") if settings else None) or ""
    st = (settings.get("gate.steward") if settings else None) or []
    st = [st] if isinstance(st, str) else list(st)
    is_steward = name.strip() in st or any(h in st for h in handlers_of(settings))   # the steward handles requests
    return operator_info(name, reg.operator_seen(include_steward=is_steward), now if now is not None else time.time(),
                         about, [] if is_steward else st)


def view(r: dict) -> dict[str, Any]:
    """For the API / dashboard (no internal columns)."""
    return {k: r.get(k) for k in ("id", "project", "kind", "what", "why", "change", "for_whom", "handler", "state",
                                  "source", "note", "by", "created", "updated")}


def finish(reg, rid: int, state: str, note: str, by: str, notify=None) -> dict:
    """Mark a request done or rejected, audit it and tell the project VM. Returns the request."""
    r = reg.request_get(rid)
    if not r:
        raise RequestError(f"no request #{rid}")
    if state not in ("taken", "done", "rejected", "open", "waiting-owner"):
        raise RequestError("state: taken, done, rejected, open or waiting-owner")
    if state in ("rejected", "waiting-owner") and not note.strip():
        raise RequestError("say why it is rejected (--note)" if state == "rejected" else
                           "say exactly what the owner must do (--note), e.g. the command to run or the PR to merge")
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
    open_rows = [r for r in rows if r.get("state") in OPEN]
    counts: dict[tuple[str, str, str], int] = {}
    oldest: dict[str, float] = {}
    for r in open_rows:
        who, kind, st = r.get("for_whom") or "operator", r.get("kind") or "other", r.get("state")
        who = "owner" if st == "waiting-owner" else who
        counts[(who, kind, st)] = counts.get((who, kind, st), 0) + 1
        if st in ("open", "waiting-owner"):
            since = r.get("updated") if st == "waiting-owner" else r.get("created")
            oldest[who] = max(oldest.get(who, 0.0), now - float(since or now))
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


# --- handlers in turn, and what waits for the owner -------------------------------------------------------------------
def handlers_of(settings) -> list[str]:
    raw = (settings.get("requests.handlers") if settings else None) or []
    raw = [raw] if isinstance(raw, str) else raw
    return [str(h).strip() for h in raw if str(h).strip()]


def route(r: dict, handlers: list[str], seen: dict[str, float | None], now: float,
          handover_min: float = HANDOVER_MINUTES, owner_after_min: float = OWNER_AFTER_MINUTES) -> str | None:
    """Pure: where an open operator request goes now: a handler's name, "owner", or None (it stays).
    seen: handler -> time of its last sign of life (None = never). A handler's turn starts at the request's last update."""
    if r.get("state") != "open" or r.get("for_whom") == "owner" or not handlers:
        return None
    cur = r.get("handler") or ""
    around = lambda h: seen.get(h) is not None and now - float(seen[h]) < SEEN_RECENTLY  # noqa: E731
    if cur and around(cur) and now - float(r.get("updated") or now) < handover_min * 60:
        return None                                       # still its turn
    later = handlers[handlers.index(cur) + 1:] if cur in handlers else handlers
    nxt = [h for h in later if around(h)]
    if nxt:
        return nxt[0]
    if now - float(r.get("created") or now) >= owner_after_min * 60:
        return "owner"
    return None


def seen_of(reg, handlers: list[str]) -> dict[str, float | None]:
    return {h: reg.actor_seen(h) for h in handlers}


def handover_text(r: dict, project_handler: bool = True) -> str:
    """Pure: what a handler is told when a request becomes theirs."""
    t = f"request #{r['id']} from {r['project']} is yours to handle: {r.get('kind')}: {r.get('what')}"
    if r.get("change"):
        t += f" (change: {str(r['change'])[:300]})"
    pre = "shipops ops " if project_handler else "shipops "
    return t + (f". Take it now (`{pre}request-take {r['id']}`) and finish it (`{pre}request-done {r['id']} --note ...`), "
                f"or, when you cannot do it, pass it on at once saying why (`{pre}request-pass {r['id']} --note ...`).")


def tell_handler(reg, rid: int, to: str, notify: Callable | None) -> bool:
    """Push the request to a handler that is a ShipOps project (its VM inbox, waking an idle agent)."""
    if not notify or to == "owner" or not reg.get(to):
        return False
    r = reg.request_get(rid)
    try:
        return bool(r and notify(to, handover_text(r)))
    except Exception:  # noqa: BLE001 - a VM off: the handover still happened; the next handler gets its turn
        return False


def advance(settings, reg, now: float | None = None, notify: Callable | None = None) -> list[tuple[int, str]]:
    """Move open operator requests along the handler chain (tick) and tell each handler that is a ShipOps project.
    Returns [(id, where)]."""
    import time
    now = now if now is not None else time.time()
    handlers = handlers_of(settings)
    if not handlers:
        return []
    get = lambda k, d: float(settings.get(k) if settings.get(k) is not None else d)  # noqa: E731
    seen, moved = seen_of(reg, handlers), []
    for r in reg.requests(states=("open",), limit=500):
        to = route(r, handlers, seen, now, get("requests.handover_minutes", HANDOVER_MINUTES),
                   get("requests.owner_after_minutes", OWNER_AFTER_MINUTES))
        if not to or to == r.get("handler"):
            continue
        if to == "owner":
            tried = ", ".join(handlers)
            reg.request_set(r["id"], "waiting-owner", (f"nobody took it ({tried}); it waits for you. "
                                                       + (r.get("note") or ""))[:1000], "shipops")
        else:
            reg.request_handler(r["id"], to)
        told = tell_handler(reg, r["id"], to, notify)
        reg.audit("shipops", "request-handover", r["project"], id=r["id"], to=to, told=told)
        moved.append((r["id"], to))
    return moved


def pass_on(settings, reg, rid: int, note_: str, by: str, notify: Callable | None = None) -> dict:
    """A handler that can't do it hands it to the next handler (or the owner), saying why. Never a close."""
    r = reg.request_get(rid)
    if not r:
        raise RequestError(f"no request #{rid}")
    if r["state"] not in ("open", "taken"):
        raise RequestError(f"#{rid} is {r['state']}")
    if not note_.strip():
        raise RequestError("say why you pass it on and what you found (--note)")
    handlers, me = handlers_of(settings), actor_name(by) or (r.get("handler") or "")
    cur = me if me in handlers else (r.get("handler") or (handlers[0] if handlers else ""))
    rest = handlers[handlers.index(cur) + 1:] if cur in handlers else []
    note_ = f"passed on by {me or 'a handler'}: {note_.strip()}"[:1000]
    if rest:
        reg.request_set(rid, "open", note_, by)
        reg.request_handler(rid, rest[0])
        to = rest[0]
    else:
        reg.request_set(rid, "waiting-owner", note_, by)
        to = "owner"
    told = tell_handler(reg, rid, to, notify)
    reg.audit(by or "operator", "request-pass", r["project"], id=rid, to=to, told=told)
    return {**reg.request_get(rid), "to": to}


def for_owner(rows: list[dict]) -> list[dict]:
    """Pure: what waits for the owner now: waiting-owner, or an unfinished request filed for the owner."""
    return [r for r in rows if r.get("state") == "waiting-owner" or (r.get("for_whom") == "owner" and r.get("state") in OPEN)]
