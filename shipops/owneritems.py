"""Owner items (docs/plans/owner-list.md, part 1): the one list of what only the owner can do.

An agent files one with `shipops owner "<ask>" --kind <kind> --action "<exact line or URL>" [--blocks "<what>"]
[--check <type>:<ref>]`. Only four kinds reach the owner; everything else is agent work (do it, `needs:`, or
`shipops request`). Stored as a request (kind "owner", for the owner, waiting-owner), deduped by kind + action: the same
item again adds to what it blocks instead of a new id.
"""
from __future__ import annotations

import re
from typing import Any

from . import guard, requestcheck

KINDS = ("word", "login", "decision", "third-party")
CHECK_RE = re.compile(r"^(review|merged|release|login|session|url):\S{1,200}$")


class OwnerItemError(ValueError):
    pass


def is_word(action: str) -> bool:
    """Pure: an exact gate word: merge <numbers>, release <version>, run <command>, publish <project>."""
    cmd = guard.owner_command(action)
    if not cmd:
        return False
    verb, arg = cmd
    if verb == "merge":
        return bool(guard.prompt_numbers(action))
    if verb == "release":
        return bool(re.fullmatch(r"v?\d+\.\d+\.\d+\S*", arg))
    if verb == "publish":
        return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", arg))
    return True


def validate(body: dict) -> dict[str, str]:
    """Pure: the item, or OwnerItemError saying what is wrong and the right route."""
    if not isinstance(body, dict):
        raise OwnerItemError("send JSON {kind, ask, action, blocks, check}")
    kind, ask, action, blocks, check = (str(body.get(k) or "").strip() for k in ("kind", "ask", "action", "blocks", "check"))
    probs = []
    if kind not in KINDS:
        probs.append(f"kind: one of {', '.join(KINDS)}. Anything else is agent work: do it yourself, declare it under "
                     "needs:, or `shipops request` it (the request handlers)")
    if not 5 <= len(ask) <= 200 or "\n" in ask:
        probs.append("ask: one line, 5-200 characters")
    if not action or len(action) > 2000:
        probs.append("action: the exact thing the owner does (a copyable line or a URL), up to 2000 characters")
    if kind == "word" and action and not is_word(action):
        probs.append("action: a word the gate reserves, exactly as the owner sends it (merge N, release X, run ..., publish P)")
    if kind in ("login", "third-party") and not CHECK_RE.match(check):
        probs.append("check: how ShipOps sees it is done, e.g. review:<owner/repo>#<n>, login:<project>, url:<page>")
    elif check and not CHECK_RE.match(check):
        probs.append("check: <review|merged|release|login|session|url>:<ref>")
    if len(blocks) > 300:
        probs.append("blocks: at most 300 characters")
    if kind in KINDS and requestcheck.covered({"kind": "lab-change", "what": ask}, {"name": "", "extra": {}}, []):
        probs.append("needs: covers this (VM size, KVM, storage, routes, network): declare it in project.yaml instead")
    if probs:
        raise OwnerItemError("not filed:\n- " + "\n- ".join(probs))
    return {"kind": kind, "ask": ask, "action": action, "blocks": blocks, "check": check}


def key(item: dict) -> str:
    return "owner:" + item["kind"] + ":" + re.sub(r"\s+", " ", item["action"].strip().lower())[:400]


def file(reg, project: str, item: dict) -> dict[str, Any]:
    """Files or reuses the item. Returns {id, reused, text}."""
    k = key(item)
    rid, created = reg.request_add(project, "owner", item["ask"], why=item["blocks"], change=item["action"],
                                   for_whom="owner", source="agent", key=k)
    if created:
        reg.request_set(rid, "waiting-owner", f"owner item ({item['kind']})" + (f"; check {item['check']}" if item["check"] else ""), "")
        reg.audit("gate", "owner-item", project, id=rid, kind=item["kind"])
        return {"id": rid, "reused": False,
                "text": f"owner item #{rid} filed ({item['kind']}): it is on the owner's list with the action. Say "
                        f"\"filed as owner item #{rid}\" here; do not list it again in chat."}
    old = reg.request_get(rid) or {}
    if item["blocks"] and item["blocks"] not in (old.get("why") or ""):
        reg.request_why(rid, "; ".join(x for x in (old.get("why"), item["blocks"]) if x)[:600])
    return {"id": rid, "reused": True, "text": f"already on the owner's list as #{rid}; what it blocks is updated."}
