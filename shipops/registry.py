"""Local registry: which projects exist, which VM each owns, and an audit log. SQLite now; CNPG later."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  name TEXT PRIMARY KEY,
  owner TEXT NOT NULL DEFAULT 'personal',
  harness TEXT NOT NULL DEFAULT 'claude',
  model TEXT,
  size TEXT,
  cluster TEXT,
  vm_ext_id TEXT,
  ip TEXT,
  state TEXT NOT NULL DEFAULT 'idea',
  repo TEXT,
  workdir TEXT,
  created REAL NOT NULL,
  updated REAL NOT NULL,
  extra TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS render_runs (
  id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  spec TEXT NOT NULL,
  state TEXT NOT NULL,
  message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS images (
  name TEXT PRIMARY KEY,
  ext_id TEXT,
  created REAL NOT NULL,
  critical INTEGER,
  high INTEGER,
  smoke_ok INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'building',
  detail TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project TEXT NOT NULL,
  kind TEXT NOT NULL,
  what TEXT NOT NULL,
  why TEXT NOT NULL DEFAULT '',
  change TEXT NOT NULL DEFAULT '',
  for_whom TEXT NOT NULL DEFAULT 'operator',
  state TEXT NOT NULL DEFAULT 'open',
  source TEXT NOT NULL DEFAULT 'agent',
  key TEXT,
  note TEXT NOT NULL DEFAULT '',
  by TEXT NOT NULL DEFAULT '',
  created REAL NOT NULL,
  updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS build_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project TEXT NOT NULL,
  target TEXT NOT NULL,
  builder TEXT NOT NULL,
  refname TEXT NOT NULL,
  sha TEXT NOT NULL,
  mode TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'queued',
  result TEXT NOT NULL DEFAULT '{}',
  log TEXT NOT NULL DEFAULT '',
  created REAL NOT NULL,
  started REAL,
  finished REAL
);
CREATE TABLE IF NOT EXISTS runner_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project TEXT NOT NULL,
  job TEXT NOT NULL,
  label TEXT NOT NULL,
  pool TEXT NOT NULL,
  name TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'queued',
  vm INTEGER,
  created REAL NOT NULL,
  started REAL
);
CREATE TABLE IF NOT EXISTS launcher_vms (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pool TEXT NOT NULL,
  host TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'cloning',
  source TEXT NOT NULL DEFAULT '',
  job TEXT NOT NULL DEFAULT '',
  info TEXT NOT NULL DEFAULT '{}',
  created REAL NOT NULL,
  updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS screensaver_keys (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  hash TEXT NOT NULL UNIQUE,
  created REAL NOT NULL,
  last_seen REAL,
  revoked REAL
);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  topic TEXT NOT NULL,
  text TEXT NOT NULL,
  by TEXT NOT NULL DEFAULT '',
  ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
  ts REAL NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  project TEXT,
  detail TEXT
);
CREATE INDEX IF NOT EXISTS audit_ci_job ON audit(detail)
  WHERE actor = 'launcher' AND action IN ('ci-job-started', 'ci-job-finished');
CREATE INDEX IF NOT EXISTS audit_ci_result ON audit(detail, action)
  WHERE actor = 'launcher' AND action IN ('job-passed', 'job-failed');
CREATE INDEX IF NOT EXISTS audit_delivery ON audit(ts)
  WHERE action IN ('merged', 'released', 'release-deployed', 'release-live');
"""


def default_path() -> Path:
    base = os.environ.get("SHIPOPS_STATE") or str(Path.home() / ".local/share/shipops")
    return Path(base) / "registry.db"


# The owner's logged commands in the audit log (merge, release, publish, run).
OWNER_PROMPT = "owner-prompt"
PROMPT_ACTIONS = (OWNER_PROMPT,)

HISTORY_KEEP = 20
HISTORY_FIELDS = ("version", "sha", "state", "failed_at", "error", "built", "buildruns", "build_pr", "pr", "deploy_repo",
                  "live_by", "t_tagged", "t_build_pr", "t_building", "t_built", "t_pr", "t_merged", "t_live", "t_deployed",
                  "t_failed")


def remember_release(history: list[dict], rel: dict) -> list[dict]:
    """Pure: the release history with this release's latest state (one entry per version + commit, newest first,
    the last HISTORY_KEEP). Errors are cut to 300 characters; nothing else from the record is kept."""
    entry = {k: rel[k] for k in HISTORY_FIELDS if rel.get(k) not in (None, "", [])}
    if isinstance(entry.get("error"), str):
        entry["error"] = entry["error"][:300]
    key = (entry.get("version"), entry.get("sha"))
    rest = [h for h in history if (h.get("version"), h.get("sha")) != key]
    return sorted([entry, *rest], key=lambda h: -(h.get("t_tagged") or 0))[:HISTORY_KEEP]


class Registry:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(os.path.expanduser(str(path))) if path else default_path()   # "~/..." from shipops.yaml
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if "handler" not in {c["name"] for c in self.db.execute("PRAGMA table_info(requests)")}:
            self.db.execute("ALTER TABLE requests ADD COLUMN handler TEXT NOT NULL DEFAULT ''")   # requests.handlers
            self.db.commit()
        if "command" not in {c["name"] for c in self.db.execute("PRAGMA table_info(build_jobs)")}:
            self.db.execute("ALTER TABLE build_jobs ADD COLUMN command TEXT NOT NULL DEFAULT ''")   # shipops run
            self.db.commit()

    def get(self, name: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT * FROM projects WHERE name = ?", (name,)).fetchone()
        if not row:
            return None
        out = dict(row)
        out["extra"] = json.loads(out.get("extra") or "{}")
        return out

    def all(self) -> list[dict[str, Any]]:
        rows = self.db.execute("SELECT * FROM projects ORDER BY updated DESC").fetchall()
        return [{**dict(r), "extra": json.loads(r["extra"] or "{}")} for r in rows]

    def create(self, name: str, **fields: Any) -> None:
        if self.get(name):
            raise ValueError(f"project {name} already exists: use `shipops change {name}`")
        now = time.time()
        extra = json.dumps(fields.pop("extra", {}))
        cols = ["name", "created", "updated", "extra", *fields.keys()]
        vals = [name, now, now, extra, *fields.values()]
        self.db.execute(f"INSERT INTO projects ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
        self.db.commit()

    def update(self, name: str, **fields: Any) -> None:
        if "extra" in fields:
            current = (self.get(name) or {}).get("extra", {})
            new = dict(fields["extra"])
            if isinstance(new.get("release"), dict) and "release_history" not in new:   # the Builds page's history
                new["release_history"] = remember_release(current.get("release_history") or [], new["release"])
            fields["extra"] = json.dumps({**current, **new})
        fields["updated"] = time.time()
        sets = ", ".join(f"{k} = ?" for k in fields)
        self.db.execute(f"UPDATE projects SET {sets} WHERE name = ?", [*fields.values(), name])
        self.db.commit()

    def audit(self, actor: str, action: str, project: str | None = None, **detail: Any) -> None:
        self.db.execute("INSERT INTO audit VALUES (?,?,?,?,?)",
                        (time.time(), actor, action, project, json.dumps(detail)))
        self.db.commit()

    @staticmethod
    def _ci_job_detail(job: int, pool: str, unit: int) -> str:
        return json.dumps({"job": job, "pool": pool, "unit": unit})

    def ci_job_action(self, job: int, pool: str, unit: int) -> str | None:
        """Read the last transition through the partial index, including pre-upgrade rows."""
        row = self.db.execute(
            "SELECT action FROM audit WHERE actor = 'launcher' AND action IN ('ci-job-started', 'ci-job-finished') "
            "AND detail = ? ORDER BY rowid DESC LIMIT 1", (self._ci_job_detail(job, pool, unit),)).fetchone()
        return row["action"] if row else None

    def ci_results(self) -> dict[str, dict[str, int]]:
        """Per launcher pool: how many of its CI jobs were observed to end as passed and as failed."""
        out: dict[str, dict[str, int]] = {}
        for row in self.db.execute("SELECT detail, action, COUNT(*) AS n FROM audit WHERE actor = 'launcher' "
                                   "AND action IN ('job-passed', 'job-failed') GROUP BY detail, action"):
            out.setdefault(json.loads(row["detail"])["pool"], {})[row["action"][4:]] = row["n"]
        return out

    def job_counts(self, builder: str) -> dict[str, int]:
        """How many of a shared builder's jobs are in each state."""
        return {r["state"]: r["n"] for r in self.db.execute(
            "SELECT state, COUNT(*) AS n FROM build_jobs WHERE builder = ? GROUP BY state", (builder,))}

    def observe_ci_job(self, job: int, pool: str, unit: int, *, started: bool, completed: bool,
                       result: str | None = None) -> None:
        """Record confirmed execution once per GitHub job and managed runner, even across launcher restarts.

        A completion without evidence of execution can only close a previously observed start. Serialize
        the check and all inserts so concurrent ticks cannot duplicate or split a short job's transitions.
        `result` ("passed" or "failed") is counted per pool, once, with the completion.
        """
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            # Another launcher may have recorded the transition since the tick's read.
            last = self.ci_job_action(job, pool, unit)
            if last == "ci-job-finished" or (not last and not started):
                return
            detail = self._ci_job_detail(job, pool, unit)
            insert = "INSERT INTO audit VALUES (?, 'launcher', ?, NULL, ?)"
            if not last:
                self.db.execute(insert, (time.time(), "ci-job-started", detail))
            if completed:
                self.db.execute(insert, (time.time(), "ci-job-finished", detail))
                if result in ("passed", "failed"):
                    self.db.execute(insert, (time.time(), "job-" + result, json.dumps({"pool": pool})))

    def operator_seen(self, include_steward: bool = False) -> tuple[float, str] | None:
        """(time, actor) of the operator's last sign of life: a request taken/done/rejected/reopened by someone other
        than ShipOps itself or the owner on the dashboard, or a command through the operator door (gate-cli:<label>)."""
        row = self.db.execute(
            "SELECT ts, actor FROM audit WHERE actor LIKE 'gate-cli:%' OR (action IN "
            "('request-taken', 'request-note', 'request-done', 'request-rejected', 'request-open') AND actor NOT IN ('gate', 'shipops', 'apply') AND actor NOT LIKE 'dashboard:%' AND (? OR actor NOT LIKE 'steward:%')) "
            "ORDER BY ts DESC LIMIT 1", (1 if include_steward else 0,)).fetchone()
        return (row["ts"], row["actor"]) if row else None

    def actor_seen(self, name: str) -> float | None:
        """Last sign of life of one request handler: any audited action as `<door>:<name>` (gate-cli:, steward:) or
        under its bare name (not ShipOps' own actors)."""
        row = self.db.execute(
            "SELECT MAX(ts) AS ts FROM audit WHERE actor LIKE ? OR (actor = ? AND actor NOT IN ('shipops', 'gate', 'apply'))",
            ("%:" + name, name)).fetchone()
        return row["ts"] if row and row["ts"] is not None else None

    def audit_log(self, project: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if project:
            rows = self.db.execute("SELECT * FROM audit WHERE project = ? ORDER BY ts DESC LIMIT ?",
                                   (project, limit)).fetchall()
        else:
            rows = self.db.execute("SELECT * FROM audit ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # --- requests: host-side work a project asked for ("Needs you" / the operator) -------------------------------
    def request_add(self, project: str, kind: str, what: str, why: str = "", change: str = "", for_whom: str = "operator",
                    source: str = "agent", key: str | None = None) -> tuple[int, bool]:
        """Returns (id, created). With a key, an open request with the same project+key is reused (needs re-runs)."""
        if key:
            row = self.db.execute("SELECT id FROM requests WHERE project = ? AND key = ? AND state IN ('open', 'taken', 'waiting-owner')",
                                  (project, key)).fetchone()
            if row:
                return int(row["id"]), False
        now = time.time()
        cur = self.db.execute("INSERT INTO requests (project, kind, what, why, change, for_whom, source, key, created, updated) "
                              "VALUES (?,?,?,?,?,?,?,?,?,?)", (project, kind, what, why, change, for_whom, source, key, now, now))
        self.db.commit()
        return int(cur.lastrowid), True

    def requests(self, project: str | None = None, states: tuple[str, ...] | None = None, limit: int = 200) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM requests WHERE 1=1", []
        if project:
            q += " AND project = ?"
            args.append(project)
        if states:
            q += f" AND state IN ({','.join('?' * len(states))})"
            args += list(states)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in self.db.execute(q, args).fetchall()]

    def request_get(self, rid: int) -> dict[str, Any] | None:
        r = self.db.execute("SELECT * FROM requests WHERE id = ?", (rid,)).fetchone()
        return dict(r) if r else None

    def request_why(self, rid: int, why: str) -> None:
        self.db.execute("UPDATE requests SET why = ?, updated = ? WHERE id = ?", (why, time.time(), rid))
        self.db.commit()

    def request_set(self, rid: int, state: str, note: str = "", by: str = "") -> None:
        self.db.execute("UPDATE requests SET state = ?, note = ?, by = ?, updated = ? WHERE id = ?",
                        (state, note, by, time.time(), rid))
        self.db.commit()

    def request_handler(self, rid: int, handler: str) -> None:
        """Give an open request to another handler; its turn starts now."""
        self.db.execute("UPDATE requests SET handler = ?, updated = ? WHERE id = ?", (handler, time.time(), rid))
        self.db.commit()

    # --- operator notes (notes.py) ------------------------------------------------------------------------------------
    def note_add(self, topic: str, text: str, by: str = "") -> int:
        cur = self.db.execute("INSERT INTO notes (topic, text, by, ts) VALUES (?,?,?,?)", (topic, text, by, time.time()))
        self.db.commit()
        return int(cur.lastrowid)

    def notes(self, topic: str | None = None) -> list[dict[str, Any]]:
        q, args = ("SELECT * FROM notes WHERE topic = ? ORDER BY topic, id", (topic,)) if topic else \
            ("SELECT * FROM notes ORDER BY topic, id", ())
        return [dict(r) for r in self.db.execute(q, args).fetchall()]

    def note_rm(self, nid: int) -> dict[str, Any] | None:
        r = self.db.execute("SELECT * FROM notes WHERE id = ?", (nid,)).fetchone()
        if r:
            self.db.execute("DELETE FROM notes WHERE id = ?", (nid,))
            self.db.commit()
        return dict(r) if r else None

    # --- build jobs: builds queued on a shared builder (buildq.py) ----------------------------------------------
    def runner_job_add(self, project: str, job: str, label: str, pool: str, name: str) -> int:
        cur = self.db.execute("INSERT INTO runner_jobs (project, job, label, pool, name, created) VALUES (?,?,?,?,?,?)",
                              (project, job, label, pool, name, time.time()))
        self.db.commit()
        return int(cur.lastrowid)

    def runner_job(self, project: str, job: str) -> dict[str, Any] | None:
        r = self.db.execute("SELECT * FROM runner_jobs WHERE project = ? AND job = ? ORDER BY id DESC LIMIT 1",
                            (project, job)).fetchone()
        return dict(r) if r else None

    def runner_jobs(self, states: tuple[str, ...] | None = None, limit: int = 200) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM runner_jobs", []
        if states:
            q += f" WHERE state IN ({','.join('?' * len(states))})"
            args = list(states)
        return [dict(r) for r in self.db.execute(q + " ORDER BY id ASC LIMIT ?", [*args, limit]).fetchall()]

    def runner_queue(self) -> list[dict[str, Any]]:
        """Oldest 200 requests and counts from one snapshot, including pools outside that window."""
        return [dict(row) for row in self.db.execute("""
            WITH visible AS (SELECT pool, id FROM runner_jobs WHERE state='queued' ORDER BY id LIMIT 200),
                 totals AS (SELECT pool, COUNT(*) AS total FROM runner_jobs WHERE state='queued' GROUP BY pool)
            SELECT totals.pool, visible.id, totals.total
            FROM totals LEFT JOIN visible ON totals.pool = visible.pool ORDER BY visible.id
        """)]

    def runner_job_set(self, rid: int, **kw: Any) -> None:
        cols = {k: v for k, v in kw.items() if k in ("state", "vm", "started")}
        if cols:
            self.db.execute(f"UPDATE runner_jobs SET {', '.join(f'{k} = ?' for k in cols)} WHERE id = ?", [*cols.values(), rid])
            self.db.commit()

    def runner_job_cancel(self, project: str, job: str) -> int | None:
        """A waiting request whose job was cancelled. One that has a runner already ends by itself."""
        row = self.db.execute("UPDATE runner_jobs SET state='cancelled' WHERE project = ? AND job = ? AND state='queued' "
                              "RETURNING id", (project, job)).fetchone()
        self.db.commit()
        return row["id"] if row else None

    def runner_cancelled(self, limit: int = 60) -> list[dict[str, Any]]:
        """The last cancelled requests (pool, id): tells a cancelled one from a started one when it leaves the queue."""
        return [dict(r) for r in self.db.execute("SELECT pool, id FROM runner_jobs WHERE state='cancelled' "
                                                 "ORDER BY id DESC LIMIT ?", (limit,))]

    def vm_add(self, pool: str, name: str, host: str = "", state: str = "cloning") -> int:
        now = time.time()
        cur = self.db.execute("INSERT INTO launcher_vms (pool, host, name, state, created, updated) VALUES (?, ?, ?, ?, ?, ?)",
                              (pool, host, name, state, now, now))
        self.db.commit()
        return cur.lastrowid

    def vm_set(self, vid: int, **kw: Any) -> None:
        cols = {k: (json.dumps(v) if k == "info" else v) for k, v in kw.items() if k in ("host", "name", "state", "source", "job", "info")}
        if not cols:
            return
        sets = ", ".join(f"{k} = ?" for k in cols) + ", updated = ?"
        self.db.execute(f"UPDATE launcher_vms SET {sets} WHERE id = ?", (*cols.values(), time.time(), vid))
        self.db.commit()

    def vms(self, pool: str | None = None, states: tuple[str, ...] | None = None, limit: int = 200) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM launcher_vms WHERE 1=1", []
        if pool:
            q += " AND pool = ?"
            args.append(pool)
        if states:
            q += f" AND state IN ({','.join('?' * len(states))})"
            args += list(states)
        rows = self.db.execute(q + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["info"] = json.loads(d.get("info") or "{}")
            out.append(d)
        return out

    def job_add(self, project: str, target: str, builder: str, refname: str, sha: str, mode: str,
                command: str = "") -> int:
        """Returns the job id. The same job (project, target, commit, mode, command) already queued is reused."""
        row = self.db.execute("SELECT id FROM build_jobs WHERE project = ? AND target = ? AND sha = ? AND mode = ? "
                              "AND command = ? AND state = 'queued'", (project, target, sha, mode, command)).fetchone()
        if row:
            return row["id"]
        cur = self.db.execute("INSERT INTO build_jobs (project, target, builder, refname, sha, mode, command, created) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                              (project, target, builder, refname, sha, mode, command, time.time()))
        self.db.commit()
        return cur.lastrowid

    def jobs(self, project: str | None = None, builder: str | None = None, states: tuple[str, ...] | None = None,
             oldest_first: bool = False, limit: int = 50) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM build_jobs WHERE 1=1", []
        for col, val in (("project", project), ("builder", builder)):
            if val:
                q += f" AND {col} = ?"
                args.append(val)
        if states:
            q += f" AND state IN ({','.join('?' * len(states))})"
            args += list(states)
        q += f" ORDER BY id {'ASC' if oldest_first else 'DESC'} LIMIT ?"
        rows = self.db.execute(q, [*args, limit]).fetchall()
        return [{**dict(r), "result": json.loads(r["result"] or "{}")} for r in rows]

    def job_get(self, jid: int) -> dict[str, Any] | None:
        r = self.db.execute("SELECT * FROM build_jobs WHERE id = ?", (jid,)).fetchone()
        return {**dict(r), "result": json.loads(r["result"] or "{}")} if r else None

    def job_cancel(self, jid: int) -> bool:
        """Cancel a waiting build. False when it is not waiting (any more)."""
        done = self.db.execute("UPDATE build_jobs SET state = 'cancelled', finished = ? WHERE id = ? AND state = 'queued'",
                               (time.time(), jid)).rowcount
        self.db.commit()
        return bool(done)

    def job_set(self, jid: int, **fields: Any) -> None:
        if "result" in fields:
            fields["result"] = json.dumps(fields["result"])
        sets = ", ".join(f"{k} = ?" for k in fields)
        self.db.execute(f"UPDATE build_jobs SET {sets} WHERE id = ?", [*fields.values(), jid])
        self.db.commit()

    # --- golden images --------------------------------------------------------------------------------------
    def image_upsert(self, name: str, **fields) -> None:
        row = self.db.execute("SELECT name FROM images WHERE name = ?", (name,)).fetchone()
        if "detail" in fields:
            fields["detail"] = json.dumps(fields["detail"])
        if row:
            sets = ", ".join(f"{k} = ?" for k in fields)
            self.db.execute(f"UPDATE images SET {sets} WHERE name = ?", [*fields.values(), name])
        else:
            fields.setdefault("created", time.time())
            cols = ["name", *fields]
            self.db.execute(f"INSERT INTO images ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                            [name, *fields.values()])
        self.db.commit()

    def images(self) -> list[dict]:
        rows = self.db.execute("SELECT * FROM images ORDER BY created DESC").fetchall()
        return [{**dict(r), "smoke_ok": bool(r["smoke_ok"])} for r in rows]

    def image_delete(self, name: str) -> None:
        self.db.execute("DELETE FROM images WHERE name = ?", (name,))
        self.db.commit()

    # --- screensaver keys: only the sha256 of each key is stored (shipops/saver.py makes and checks them) ---------
    def saver_key_add(self, name: str, key_hash: str) -> int:
        cur = self.db.execute("INSERT INTO screensaver_keys (name, hash, created) VALUES (?,?,?)",
                              (name, key_hash, time.time()))
        self.db.commit()
        return int(cur.lastrowid)

    def saver_keys(self) -> list[dict[str, Any]]:
        rows = self.db.execute("SELECT id, name, created, last_seen, revoked FROM screensaver_keys ORDER BY id DESC")
        return [dict(r) for r in rows.fetchall()]

    def saver_key_find(self, key_hash: str) -> dict[str, Any] | None:
        """The live (not revoked) key with this hash, or None."""
        row = self.db.execute("SELECT id, name, created, last_seen, revoked FROM screensaver_keys "
                              "WHERE hash = ? AND revoked IS NULL", (key_hash,)).fetchone()
        return dict(row) if row else None

    def saver_key_seen(self, kid: int) -> None:
        self.db.execute("UPDATE screensaver_keys SET last_seen = ? WHERE id = ?", (time.time(), kid))
        self.db.commit()

    def saver_key_revoke(self, kid: int) -> bool:
        cur = self.db.execute("UPDATE screensaver_keys SET revoked = ? WHERE id = ? AND revoked IS NULL",
                              (time.time(), kid))
        self.db.commit()
        return cur.rowcount > 0
