"""deploy/screensaver/install.sh against an Omarchy-style hypridle.conf in a temporary HOME."""
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "shipops" / "screensaver"
OMARCHY = """general {
    lock_cmd = omarchy-lock-screen
}

listener {
    timeout = 150
    on-timeout = pidof hyprlock || omarchy-launch-screensaver
}

listener {
    timeout = 300
    on-timeout = loginctl lock-session
}
"""


def run(home: Path, *args):
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    return subprocess.run(["bash", str(HERE / "install.sh"), *args], env=env, capture_output=True, text=True, check=True)


def test_install_swaps_screensaver_and_uninstall_restores(tmp_path):
    idle = tmp_path / ".config" / "hypr" / "hypridle.conf"
    idle.parent.mkdir(parents=True)
    idle.write_text(OMARCHY)
    run(tmp_path, "https://shipops.example.org/")
    got = idle.read_text()
    assert "on-timeout = pidof hyprlock || shipops-screensaver" in got
    assert "on-resume = shipops-screensaver stop" not in got    # clicking around must not close it
    assert "loginctl lock-session" in got                       # lock listener untouched
    assert (tmp_path / ".config/shipops/screensaver.env").read_text() == "SHIPOPS_URL=https://shipops.example.org\n"
    assert os.access(tmp_path / ".local/bin/shipops-screensaver", os.X_OK)
    run(tmp_path, "https://shipops.example.org")                # second run: no double edit
    assert idle.read_text() == got
    idle.write_text(got.replace("shipops-screensaver\n", "shipops-screensaver\n    on-resume = shipops-screensaver stop\n", 1))
    run(tmp_path, "https://shipops.example.org")                # older install: close-on-input line removed
    assert idle.read_text() == got
    run(tmp_path, "--uninstall")
    assert idle.read_text() == OMARCHY
    assert not (tmp_path / ".local/bin/shipops-screensaver").exists()


def test_launcher_syntax():
    subprocess.run(["bash", "-n", str(HERE / "shipops-screensaver")], check=True)


def test_downloaded_bundle_installs_with_the_dashboard_address(tmp_path):
    from shipops import screensaver
    idle = tmp_path / ".config" / "hypr" / "hypridle.conf"
    idle.parent.mkdir(parents=True)
    idle.write_text(OMARCHY)
    script = tmp_path / "dl.sh"
    script.write_text(screensaver.bundle("https://shipops.example.org"))
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    subprocess.run(["bash", str(script)], env=env, check=True, capture_output=True)
    assert "shipops-screensaver" in idle.read_text()
    assert (tmp_path / ".config/shipops/screensaver.env").read_text() == "SHIPOPS_URL=https://shipops.example.org\n"
    assert (tmp_path / ".local/bin/shipops-screensaver").read_text() == (screensaver.HERE / "shipops-screensaver").read_text()
    subprocess.run(["bash", str(script), "--uninstall"], env=env, check=True, capture_output=True)
    assert idle.read_text() == OMARCHY


def test_base_url_prefers_setting_then_proxy_and_rejects_odd_hosts():
    from shipops.screensaver import base_url
    assert base_url("https://ops.example.org/", {}, "http", "x") == "https://ops.example.org"
    assert base_url(None, {"x-forwarded-host": "ops.example.org", "x-forwarded-proto": "https"}, "http", "pod:8740") == "https://ops.example.org"
    assert base_url(None, {}, "http", "192.0.2.5:8740") == "http://192.0.2.5:8740"
    assert base_url(None, {"x-forwarded-host": "evil.org/$(id)"}, "https", "") is None


def test_dashboard_serves_the_installer():
    from starlette.testclient import TestClient
    from shipops import dashboard
    r = TestClient(dashboard.build_app(demo=True)).get("/screensaver/install.sh", headers={"x-forwarded-host": "ops.example.org", "x-forwarded-proto": "https"})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert "bash \"$D/install.sh\" https://ops.example.org" in r.text


def test_launcher_any_key_closes_through_a_temporary_submap_and_always_resets_it():
    text = (HERE / "shipops-screensaver").read_text()
    assert "keyword bind ,catchall,exec,$0 stop" in text and "keyword submap reset" in text
    stop = text[text.index("  stop)"):text.index("  setup)")]
    assert stop.index("keys_off") < stop.index("pkill")          # the key mode ends even when nothing is running
    assert "SHIPOPS_SCREENSAVER_KEY_CLOSES" in text and "while running; do sleep 1; done" in text
    assert "~/.config/hypr" not in text.split("set -uo pipefail")[1]   # runtime only, no config file written
