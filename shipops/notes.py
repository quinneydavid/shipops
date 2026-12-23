"""Operator notes: short facts about the lab that a request handler learned and the next one needs, kept by ShipOps
instead of in each agent's own memory (which goes stale or is lost with the session).

  shipops note <topic> "<fact>"     topic = <kind>:<name>, e.g. builder:mac, host:nas, service:iptv
  shipops notes [topic]             all notes, or one topic's
  shipops note-rm <id>              a note that is wrong or no longer true

Notes for the topics a request mentions (the name after the colon, as a word in its what/why/change) are shown with
`shipops requests -v`, so every handler starts from the same facts. Secret values are refused.
"""
from __future__ import annotations

import re
from typing import Any

from .requests import RequestError, validate

TOPIC_RE = re.compile(r"[a-z][a-z0-9-]{0,30}:[a-z0-9][a-z0-9._-]{0,60}")


def check(topic: str, text: str) -> tuple[str, str]:
    """Pure: a clean (topic, text) or RequestError."""
    topic, text = topic.strip().lower(), " ".join(text.split())
    if not TOPIC_RE.fullmatch(topic):
        raise RequestError("topic: <kind>:<name>, e.g. builder:mac, host:nas, service:iptv")
    if not 5 <= len(text) <= 1000:
        raise RequestError("note: 5-1000 characters")
    validate({"kind": "other", "what": "a note", "why": text})      # same secret check as requests
    return topic, text


def matching(notes: list[dict], r: dict) -> list[dict]:
    """Pure: the notes whose topic name appears as a word in the request."""
    words = set(re.findall(r"[a-z0-9._-]+", " ".join(str(r.get(k) or "") for k in ("what", "why", "change")).lower()))
    words |= {w.strip("._-") for w in words}
    return [n for n in notes if n["topic"].split(":", 1)[1] in words]


def text(notes: list[dict], indent: str = "") -> str:
    return "".join(f"{indent}[{n['id']}] {n['topic']}: {n['text']}  ({n['by'] or '?'})\n" for n in notes)


def view(n: dict) -> dict[str, Any]:
    return {k: n.get(k) for k in ("id", "topic", "text", "by", "ts")}
