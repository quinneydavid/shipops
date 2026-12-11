#!/usr/bin/env bash
# Install the War Room screensaver for Hyprland (Omarchy): run on your own laptop, from this folder.
#   ./install.sh https://shipops.example.org     install, point it at your dashboard, hook it into hypridle
#   ./install.sh https://saver.example.org ssk_… same, with a screensaver key (the dashboard's installer download
#                                                fills both in): no sign-in on this laptop
#   ./install.sh --uninstall                     put hypridle back (from the backup) and remove the script
# Changes: ~/.local/bin/shipops-screensaver, ~/.config/shipops/screensaver.env, and in ~/.config/hypr/hypridle.conf
# the screensaver listener's on-timeout (omarchy-launch-screensaver -> shipops-screensaver). No on-resume: you can
# click around in the War Room while it runs; its Close button ends it. An on-resume left by an older install is
# removed. Backup: hypridle.conf.before-shipops. Lock and screen-off timeouts are left as they are.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BIN="$HOME/.local/bin/shipops-screensaver"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/shipops/screensaver.env"
IDLE="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/hypridle.conf"
BAK="$IDLE.before-shipops"

restart_idle() { pkill -x hypridle 2>/dev/null || true; (setsid hypridle >/dev/null 2>&1 &) ; }

if [ "${1:-}" = "--uninstall" ]; then
  [ -f "$BAK" ] && mv "$BAK" "$IDLE" && echo "hypridle.conf restored" && restart_idle
  "$BIN" stop 2>/dev/null || true; rm -f "$BIN"; echo "removed $BIN (sign-in profile kept: ~/.local/share/shipops-screensaver)"
  exit 0
fi

URL="${1:-}"; URL="${URL%/}"; KEY="${2:-}"
case "$URL" in https://*|http://*) ;; *) echo "usage: ./install.sh https://<your shipops dashboard> [screensaver key]"; exit 2 ;; esac
case "$KEY" in ""|ssk_*) ;; *) echo "that is not a screensaver key (ssk_...)"; exit 2 ;; esac

install -D -m 755 "$HERE/shipops-screensaver" "$BIN"
mkdir -p "$(dirname "$CONF")"
if [ -f "$CONF" ] && grep -q '^SHIPOPS_URL=' "$CONF"; then sed -i "s|^SHIPOPS_URL=.*|SHIPOPS_URL=$URL|" "$CONF"
else echo "SHIPOPS_URL=$URL" >> "$CONF"; fi
if [ -n "$KEY" ]; then
  if grep -q '^SHIPOPS_SCREENSAVER_KEY=' "$CONF"; then sed -i "s|^SHIPOPS_SCREENSAVER_KEY=.*|SHIPOPS_SCREENSAVER_KEY=$KEY|" "$CONF"
  else echo "SHIPOPS_SCREENSAVER_KEY=$KEY" >> "$CONF"; fi
fi
chmod 600 "$CONF"
echo "installed $BIN, config $CONF"

if [ ! -f "$IDLE" ]; then
  echo "no $IDLE: add to your idle daemon:  on-timeout = shipops-screensaver"
elif grep -q 'on-resume = shipops-screensaver stop' "$IDLE"; then
  # older install closed it on any input: drop that line so the War Room stays up until its Close button
  [ -f "$BAK" ] || cp "$IDLE" "$BAK"
  sed -i '/on-resume = shipops-screensaver stop/d' "$IDLE"
  echo "hypridle.conf: removed the close-on-input line (Close button in the War Room now ends it)"
  restart_idle
elif grep -q 'shipops-screensaver' "$IDLE"; then
  echo "hypridle already uses shipops-screensaver"
elif grep -q 'omarchy-launch-screensaver' "$IDLE"; then
  cp "$IDLE" "$BAK"
  # in the listener that launches the screensaver: swap the command
  sed '/on-timeout/s/omarchy-launch-screensaver/shipops-screensaver/' "$BAK" > "$IDLE"
  echo "hypridle.conf updated (backup $BAK):"; diff "$BAK" "$IDLE" || true
  restart_idle
else
  echo "hypridle.conf has no omarchy-launch-screensaver line: add to the listener you want:"
  echo "    on-timeout = shipops-screensaver"
fi
echo
if [ -n "$KEY" ]; then echo "Screensaver key saved: no sign-in needed (revoke it on the dashboard's Settings page)."
else echo "Next: sign in once in the screensaver's own browser profile:  shipops-screensaver setup"; fi
echo "Try it now:  shipops-screensaver   (click around freely; close it with its Close button, or: shipops-screensaver stop)"
