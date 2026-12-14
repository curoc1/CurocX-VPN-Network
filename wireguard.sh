#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
mode=$1
port=$2
[[ $port =~ ^[0-9]+$ && $port -ge 1024 && $port -le 65535 ]] || exit 20
[[ $EUID -eq 0 ]] || exit 21
. /etc/os-release
[[ $ID = ubuntu || $ID = debian ]] && [[ -d /run/systemd/system ]] || exit 22
for bin in apt-get systemctl ip ss flock; do command -v "$bin" >/dev/null || exit 22; done
iface=cxstudio
unit=wg-quick@$iface.service
file=/etc/wireguard/$iface.conf
if [[ $mode == install ]]; then
 exec 8>/run/curocx-wg-install.lock
 flock -n 8 || exit 23
fi
[[ ! -e $file && ! -L $file ]] || exit 23
if ip link show "$iface" >/dev/null 2>&1 || systemctl is-active --quiet "$unit" || systemctl is-enabled --quiet "$unit"; then exit 23; fi
listeners=$(ss -H -lun "sport = :$port")
[[ -z $listeners ]] || exit 24
routes=$(ip -4 route show table all root 10.77.89.0/30)
[[ -z $routes ]] || exit 25
for addr in 10.77.89.1 10.77.89.2; do
 routes=$(ip -4 route show match "$addr/32")
 if grep -qvE '^(default |$)' <<<"$routes"; then exit 25; fi
done
if [[ $mode = check ]]; then echo "CX_READY $ID"; exit 0; fi
[[ $mode = install && $3 =~ ^[A-Za-z0-9+/]{43}=$ ]] || exit 20
peer=$3
if ! command -v wg >/dev/null || ! command -v wg-quick >/dev/null; then
 export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
 apt-get -q update >/dev/null || exit 26
 apt-get -qy --no-install-recommends --no-remove install wireguard-tools >/dev/null || exit 26
fi
umask 077
mkdir -p /etc/wireguard
temp=$(mktemp /etc/wireguard/.cxstudio.XXXXXX)
created=0
cleanup(){
 rm -f -- "$temp"
 if [[ $created == 1 ]]; then
  systemctl disable --now "$unit" >/dev/null 2>&1 || true
  rm -f -- "$file"
 fi
}
trap cleanup EXIT
{
 printf '[Interface]\nAddress = 10.77.89.1/30\nListenPort = %s\nPrivateKey = ' "$port"
 wg genkey
 printf '\n[Peer]\nPublicKey = %s\nAllowedIPs = 10.77.89.2/32\n' "$peer"
} > "$temp"
ln -T "$temp" "$file" || exit 23
created=1
systemctl enable --now "$unit" >/dev/null || exit 27
systemctl is-active --quiet "$unit" || exit 27
[[ $(wg show "$iface" listen-port) = "$port" && $(wg show "$iface" peers) = "$peer" ]] || exit 27
pub=$(wg show "$iface" public-key)
[[ $pub =~ ^[A-Za-z0-9+/]{43}=$ ]] || exit 27
created=0
printf 'CX_ACTIVE %s\n' "$pub"
