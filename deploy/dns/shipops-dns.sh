#!/bin/bash
# shipops-dns.sh: runs on the DNS server (dnsmasq) as the forced command of ShipOps' SSH key. It accepts ONLY lines
# "host-record=<name>.<domain>,<IPv4>" on stdin, writes them to ONE file, restarts DNS, verifies every name and a
# public name resolve, and rolls back if not. The key can do nothing else (no shell, no other file).
# Install: deploy/dns/install (copies this script, adds the key with command="...",restrict).
set -u
FILE=${SHIPOPS_DNS_FILE:-/home/pi/.firewalla/config/dnsmasq_local/shipops.conf}
RESTART=${SHIPOPS_DNS_RESTART:-"sudo systemctl restart firerouter_dns"}
DOMAIN=${SHIPOPS_DNS_DOMAIN:-lan}
case "${SSH_ORIGINAL_COMMAND:-sync}" in sync) ;; show) cat "$FILE" 2>/dev/null; exit 0 ;; *) echo "refused: only sync or show"; exit 2 ;; esac
tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
n=0
while IFS= read -r line; do
  [ -z "$line" ] && continue
  if [[ "$line" =~ ^host-record=([a-z0-9][a-z0-9-]{0,62})\.${DOMAIN},((25[0-5]|2[0-4][0-9]|1?[0-9]?[0-9])(\.(25[0-5]|2[0-4][0-9]|1?[0-9]?[0-9])){3})$ ]]; then
    echo "$line" >> "$tmp"; n=$((n+1))
  else
    echo "refused line: $line"; exit 2
  fi
done
[ "$n" -le 200 ] || { echo "refused: too many records"; exit 2; }
if [ -f "$FILE" ] && cmp -s "$tmp" "$FILE"; then echo "unchanged ($n records)"; exit 0; fi
sudo mkdir -p "$(dirname "$FILE")"
[ -f "$FILE" ] && sudo cp "$FILE" "$FILE.bak" || sudo rm -f "$FILE.bak"
sudo install -m 644 "$tmp" "$FILE"
$RESTART
for i in $(seq 1 30); do dig +short +time=1 +tries=1 @127.0.0.1 google.com A 2>/dev/null | grep -q . && break; sleep 1; done
ok=1
while IFS= read -r line; do
  name=${line#host-record=}; ip=${name#*,}; name=${name%,*}
  got=$(dig +short +time=2 +tries=2 @127.0.0.1 "$name" A 2>/dev/null | tail -1)
  [ "$got" = "$ip" ] || { echo "WRONG $name -> ${got:-none} (want $ip)"; ok=0; }
done < "$FILE"
dig +short +time=2 +tries=2 @127.0.0.1 google.com A 2>/dev/null | grep -q . || { echo "public names stopped resolving"; ok=0; }
if [ $ok = 1 ]; then echo "updated ($n records)"; exit 0; fi
echo "verification failed - rolling back"
if [ -f "$FILE.bak" ]; then sudo cp "$FILE.bak" "$FILE"; else sudo rm -f "$FILE"; fi
$RESTART
exit 1
