"""Run every War Room check: python tools/check_war_room.py [--jobs 2] [--mode tv].

Needs Node with VM module support and the ShipOps Python test environment.
The portable game uses the built-in sample data. No downloads or live calls.
"""
import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

BOTH = """approaches bulletins convoys crew dispatch placement recall rehearsal support""".split()
ALL = """minimap inspect-crew supply-trips warning-source tracks hold-deadline recall-clearance packager standard frame bastions perimeter shipping apron clearance aisle breaker bridge-queue carrier-grade contact courier crew-camera crossing-recall delivery
sizes water raids scouts recap closeup mutter assaults outage evening salvage budget recruits conveyor drones wire export queues officers damage territory realism front frontline growth dispatch-expiry expiry feed-hold heartbeat loaded-return login priority probe radio-freshness
rally refinery selection site-hold slow-poll standby standby-transfer startup suspension ticker
touchdown traffic trip window-alerts withdrawal""".split()
STANDALONE = """broadcast operations exchange command frame_budget fielddesk league frequency roadside bridge sound
tour barracks relay riprap harbour mutter airtime""".split()


def run(case):
    label, command = case
    output = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(("FAIL " if output.returncode else "PASS ") + label, flush=True)
    if output.returncode or label in ("tv", "desktop", "relay"):
        print(output.stdout[-2400:], flush=True)
    return output.returncode


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--jobs", type=int, default=2)
    cli.add_argument("--mode", choices=["desktop", "tv", "relay"])
    args = cli.parse_args()
    flags = ["node", "--experimental-vm-modules"]
    with TemporaryDirectory(dir=".") as folder:
        game = str(Path(folder) / "war-room.html")
        subprocess.run([sys.executable, "tools/portable_war_room.py", game], check=True)
        subprocess.run([*flags, "tools/check_portable.mjs", game], check=True)
        tasks = [(key, ["node", f"tools/check_{key}.mjs"]) for key in STANDALONE]
        source = Path("tools/check_scene.mjs").read_text()
        for check in BOTH + ALL + ["film"]:
            if f'"--{check}"' not in source:
                cli.error(f"missing test flag --{check}")
        for mode in [args.mode] if args.mode else ["tv", "relay", "desktop"]:
            command = [*flags, "tools/check_scene.mjs", game, mode]
            tasks.append((mode, command))
            for check in ALL + ([] if mode == "relay" else BOTH) + (["film"] if mode == "tv" else []):
                tasks.append((f"{mode} {check}", [*command, f"--{check}"]))
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(run, tasks))
        failures = [key for (key, _), result in zip(tasks, results) if result]
        print(len(tasks), "checks, failures", failures)
        return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
