"""Standalone VM client for shipops render and shipops gpu-job. The gate independently parses every argument."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path, PurePosixPath

RUN = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
ASSET = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
SHA = re.compile(r"[0-9a-f]{40}")


class RenderError(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise RenderError(message)


def parse(args):
    parser = Parser(prog="shipops render", allow_abbrev=False, add_help=False)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--rev", required=True)
    parser.add_argument("--asset", required=True)
    parser.add_argument("--subdir", default="")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--turntable", action="store_true")
    parser.add_argument("--frames")
    parser.add_argument("--no-stills", action="store_true")
    parser.add_argument("--allow-cpu", action="store_true")
    parser.add_argument("--allow-unmerged", action="store_true")
    parser.add_argument("--samples", type=int, default=64)
    parser.add_argument("--timeout", type=int, default=3600)
    a = parser.parse_args(args)
    if not SHA.fullmatch(a.rev):
        raise RenderError("--rev requires a full 40-character lowercase commit SHA")
    if not ASSET.fullmatch(a.asset):
        raise RenderError("invalid asset name")
    if a.subdir and any(not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", part) for part in a.subdir.split("/")):
        raise RenderError("--subdir must be a relative directory in the repository")
    if not 1 <= a.timeout <= 21600 or not 1 <= a.samples <= 4096:
        raise RenderError("timeout must be 1..21600 seconds and samples 1..4096")
    if a.frames:
        match = re.fullmatch(r"([0-9]{1,3})-([0-9]{1,3})", a.frames)
        if not match or not 1 <= int(match[1]) <= int(match[2]) <= 120:
            raise RenderError("--frames requires A-B within 1..120")
    if (a.frames or a.no_stills) and not a.turntable:
        raise RenderError("--frames and --no-stills require --turntable")
    if (a.turntable or a.allow_cpu) and not a.preview:
        raise RenderError("--turntable and --allow-cpu require --preview")
    return a


def parse_job(args):
    parser = Parser(prog="shipops gpu-job", allow_abbrev=False, add_help=False)
    parser.add_argument("target")
    parser.add_argument("--rev", required=True)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    a = parser.parse_args(args)
    if not SHA.fullmatch(a.rev):
        raise RenderError("--rev requires a full 40-character lowercase commit SHA")
    if not ASSET.fullmatch(a.target):
        raise RenderError("invalid target name")
    if len(a.set) > 30 or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,60}=.{0,1000}", s) for s in a.set):
        raise RenderError("--set takes key=value")
    return a


def ssh(args, command="render"):
    return ["ssh", "-o", "BatchMode=yes", "shipops-gate", shlex.join([command, *args])]


def request(args, command="render"):
    proc = subprocess.run(ssh(args, command), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
    if not proc.stdout:
        raise RenderError("gate returned no response")
    result = json.loads(proc.stdout)
    if proc.returncode or not result.get("ok"):
        raise RenderError(result.get("error", "render request failed"))
    return result


def unpack(archive, target, run, command="render"):
    """Extract only regular files in an empty temporary tree. Validate before publishing the directory."""
    seen = {}
    with tarfile.open(fileobj=archive, mode="r|") as tar:
        for member in tar:
            rel = PurePosixPath(member.name)
            if rel.is_absolute() or ".." in rel.parts or not (member.isfile() or member.isdir()):
                raise RenderError("invalid artifact path or file type")
            if member.isdir():
                continue
            path = target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            with tar.extractfile(member) as src, path.open("xb") as dst:
                while block := src.read(1024 * 1024):
                    digest.update(block)
                    dst.write(block)
            seen[str(rel)] = {"sha256": digest.hexdigest(), "bytes": member.size}
    if command == "render":
        return verify(target, "", seen, run)
    parts = {name.split("/")[0] + "/" for name in seen}          # one folder per target of the run
    if not parts:
        raise RenderError("the run has no files")
    for part in sorted(parts):
        verify(target, part, {k[len(part):]: v for k, v in seen.items() if k.startswith(part)}, run)


def verify(target, part, seen, run):
    """The folder holds exactly the files its manifest names, with their checksums."""
    seen = {k: v for k, v in seen.items() if k not in ("manifest.json", "job.json") and not k.startswith("manifest.d/")}
    path = target / part / "manifest.json"
    manifest = json.loads(path.read_text()) if path.is_file() else {}
    if (manifest.get("run_id") != run or manifest.get("files") != seen or not seen
            or not SHA.fullmatch(str(manifest.get("source_revision", "")))
            or ("asset" in manifest and f"{manifest['asset']}.glb" not in seen)):
        raise RenderError(f"{part}manifest or file checksums do not match (did the run finish?)")


def fetch(run, dest, command="render"):
    if not RUN.fullmatch(run):
        raise RenderError("invalid run ID")
    if dest.is_symlink() or (dest.exists() and (not dest.is_dir() or any(dest.iterdir()))):
        raise RenderError("choose a new or empty output directory")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        # Stream the archive over SSH. No encoded turntable in the JSON response or shell memory.
        with subprocess.Popen(ssh(["fetch", run], command), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as child:
            try:
                unpack(child.stdout, Path(tmp), run, command)
            finally:
                child.stdout.close()
            if child.wait():
                raise RenderError("gate could not finish the transfer")
        os.replace(tmp, dest)
    print(f"Fetched {dest} and verified artifacts")


USAGE = {
    "render": "shipops render --repo OWNER/REPO --rev SHA --asset NAME [--subdir DIR] [--preview [--turntable "
              "[--frames A-B] [--no-stills]] [--samples N] [--allow-cpu]] [--timeout SECONDS]",
    "gpu-job": "shipops gpu-job TARGET --rev SHA [--preview] [--set KEY=VALUE ...]   (targets: gpu_jobs: in project.yaml)"}
VERBS = "\nshipops {0} status RUN [--wait]\nshipops {0} fetch RUN DEST\nshipops {0} log RUN\nshipops {0} cancel RUN"


def main(command, args):
    if not args or args[0] in ("-h", "--help"):
        print(USAGE[command] + VERBS.format(command))
        return
    if args[0] == "fetch":
        if len(args) != 3:
            raise RenderError(f"usage: shipops {command} fetch RUN DEST")
        return fetch(args[1], Path(args[2]), command)
    if args[0] in ("log", "cancel"):
        if len(args) != 2:
            raise RenderError(f"usage: shipops {command} {args[0]} RUN")
        print(request(args, command)["text"])
        return
    if args[0] == "status":
        if len(args) not in (2, 3) or (len(args) == 3 and args[2] != "--wait"):
            raise RenderError(f"usage: shipops {command} status RUN [--wait]")
        wait = len(args) == 3
        result = request(args[:2], command)
    else:
        (parse if command == "render" else parse_job)(args)
        wait = True
        result = request(args, command)
    run = result["run"]
    previous = None
    while True:
        if result["text"] != previous:
            print(result["text"], flush=True)
            previous = result["text"]
        if result["state"] in ("failed", "cancelled"):
            raise RenderError(f"job {result['state']} (shipops {command} log {run})")
        if result["state"] == "done":
            print(f"shipops {command} fetch {run} ./out")
            return
        if not wait:
            return
        time.sleep(10)
        result = request(["status", run], command)


if __name__ == "__main__":
    try:
        main(sys.argv[1], sys.argv[2:])
    except (RenderError, OSError, ValueError, tarfile.TarError) as exc:
        sys.exit(f"shipops {sys.argv[1]}: {exc}")
