#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C

mode=${1:-}
port=${2:-}
csr=${3:-}
[[ $mode == check || $mode == install ]] || exit 20
[[ $port =~ ^[1-9][0-9]{3,4}$ && $port -ge 1024 && $port -le 65535 ]] || exit 20
if [[ $mode == install ]]; then
 [[ $csr =~ ^[A-Za-z0-9+/]{200,1536}={0,2}$ ]] || exit 20
fi
[[ $EUID -eq 0 ]] || exit 21
. /etc/os-release
[[ $ID = ubuntu || $ID = debian ]] && [[ -d /run/systemd/system && -c /dev/net/tun ]] || exit 22
for bin in apt-get systemctl ip ss flock base64; do command -v "$bin" >/dev/null || exit 22; done

iface=cxstudio-ovpn
unit=openvpn-server@$iface.service
parent=/etc/openvpn/server
state=$parent/$iface
file=$state.conf
network=10.77.90.0/29

check_conflicts() {
 [[ ! -e $file && ! -L $file && ! -e $state && ! -L $state ]] || return 23
 if ip link show "$iface" >/dev/null 2>&1 || systemctl is-active --quiet "$unit" || systemctl is-enabled --quiet "$unit"; then return 23; fi
 local listeners routes addr
 listeners=$(ss -H -uan "sport = :$port") || return 22
 [[ -z $listeners ]] || return 24
 routes=$(ip -4 route show table all root "$network") || return 22
 [[ -z $routes ]] || return 25
 for addr in 10.77.90.{1..6}; do
  routes=$(ip -4 route show table all match "$addr/32") || return 22
  if grep -qvE '^(default |$)' <<<"$routes"; then return 25; fi
 done
}

check_version() {
 local version
 version=$(openvpn --version) || return 26
 [[ $version =~ ^OpenVPN[[:space:]]+([0-9]+)\.([0-9]+) ]] || return 26
 (( BASH_REMATCH[1] > 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] >= 5) )) || return 26
}

if [[ $mode == install ]]; then
 exec 8>/run/curocx-ovpn-install.lock
 flock -n 8 || exit 23
fi
check_conflicts
if command -v openvpn >/dev/null; then
 check_version
fi
if [[ $mode == check ]]; then printf 'CX_READY %s\n' "$ID"; exit 0; fi

if ! command -v openvpn >/dev/null || ! command -v openssl >/dev/null; then
 # Avoid activating old profiles via OpenVPN package maintenance scripts.
 previous=$(find /etc/openvpn -name '*.conf' -print -quit 2>/dev/null || true)
 [[ -z $previous ]] || exit 26
 export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
 apt-get -q update >/dev/null || exit 26
 apt-get -qy --no-install-recommends --no-remove --no-upgrade install openvpn openssl >/dev/null || exit 26
fi
command -v openssl >/dev/null || exit 26
check_version
systemctl cat openvpn-server@.service >/dev/null 2>&1 || exit 26
check_conflicts

umask 077
temp=$(mktemp -d "$parent/.curocx-ovpn.XXXXXX") || exit 26
created_state=0
created_config=0
cleanup() {
 local status=$?
 trap - EXIT
 if [[ $created_config == 1 ]]; then
  systemctl disable --now "$unit" >/dev/null 2>&1 || status=28
  if systemctl is-active --quiet "$unit" || systemctl is-enabled --quiet "$unit"; then status=28; fi
  if [[ $status != 28 ]]; then rm -f -- "$file" || status=28; fi
 fi
 if [[ $created_state == 1 && $status != 28 ]]; then
  rm -f -- "$state"/{ca.crt,server.crt,server.key,server-tls.key,client.crt,client-tls.key} || status=28
  rmdir -- "$state" || status=28
 fi
 rm -f -- "$temp"/{ca.crt,ca.key,server.crt,server.key,server-tls.key,client.crt,client-tls.key,client.der,server.req,server.ext,client.ext,server.conf} || status=28
 rmdir -- "$temp" || status=28
 exit "$status"
}
trap cleanup EXIT
trap 'exit 27' HUP INT TERM

make_credentials() (
 cd "$temp" || exit 1
 printf '%s' "$csr" | base64 -d > client.der || exit 1
 # Verify proof of possession before using the CSR as a certificate input.
 local proof
 proof=$(openssl req -inform DER -in client.der -noout -verify -subject -nameopt RFC2253 2>&1) || exit 1
 grep -Eq '^(Certificate request self-signature )?verify OK$' <<< "$proof" || exit 1
 grep -Eq '^subject= ?CN=cxstudio-client$' <<< "$proof" || exit 1
 cat > server.ext <<'END'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
END
 cat > client.ext <<'END'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=clientAuth
END
 openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -sha256 -days 825 \
  -subj '/CN=CurocX Studio OpenVPN CA' -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' \
  -addext 'keyUsage=critical,keyCertSign,cRLSign' -keyout ca.key -out ca.crt || exit 1
 openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -sha256 \
  -subj /CN=cxstudio-server -keyout server.key -out server.req || exit 1
 openssl x509 -req -in server.req -CA ca.crt -CAkey ca.key -set_serial "0x$(openssl rand -hex 16)" \
  -extfile server.ext -days 397 -sha256 -out server.crt || exit 1
 openssl x509 -req -inform DER -in client.der -CA ca.crt -CAkey ca.key -set_serial "0x$(openssl rand -hex 16)" \
  -extfile client.ext -days 397 -sha256 -out client.crt || exit 1
 openssl verify -CAfile ca.crt -purpose sslserver server.crt || exit 1
 openssl verify -CAfile ca.crt -purpose sslclient client.crt || exit 1
 openvpn --genkey tls-crypt-v2-server server-tls.key || exit 1
 openvpn --tls-crypt-v2 server-tls.key --genkey tls-crypt-v2-client client-tls.key || exit 1
)
make_credentials >/dev/null 2>&1 || exit 29

transport=udp4
# On Linux OpenVPN's udp6 listener also accepts IPv4-mapped packets.
if grep -q . /proc/net/if_inet6 2>/dev/null; then transport=udp6; fi
cat > "$temp/server.conf" <<END
port $port
proto $transport
dev $iface
dev-type tun
topology subnet
server 10.77.90.0 255.255.255.248
max-clients 1
ca $state/ca.crt
cert $state/server.crt
key $state/server.key
dh none
verify-client-cert require
remote-cert-tls client
verify-x509-name cxstudio-client name
tls-crypt-v2 $state/server-tls.key
tls-version-min 1.2
data-ciphers AES-256-GCM:AES-128-GCM
keepalive 10 60
explicit-exit-notify 1
persist-key
persist-tun
user nobody
group nogroup
verb 3
END
mkdir -- "$state" || exit 23
created_state=1
for name in ca.crt server.crt server.key server-tls.key client.crt client-tls.key; do
 install -m 0600 "$temp/$name" "$state/$name" || exit 27
done
ln -T "$temp/server.conf" "$file" || exit 23
created_config=1
systemctl enable --now "$unit" >/dev/null || exit 27
systemctl is-active --quiet "$unit" || exit 27
ip -4 addr show dev "$iface" | grep -q 'inet 10\.77\.90\.1/29 ' || exit 27
pid=$(systemctl show --value --property=MainPID "$unit") || exit 27
[[ $pid =~ ^[1-9][0-9]*$ ]] || exit 27
listeners=$(ss -H -lunp "sport = :$port") || exit 27
[[ $listeners == *"pid=$pid,"* ]] || exit 27
ca=$(base64 -w0 "$state/ca.crt") || exit 27
cert=$(base64 -w0 "$state/client.crt") || exit 27
tls_key=$(base64 -w0 "$state/client-tls.key") || exit 27
printf 'CX_ACTIVE %s %s %s\n' "$ca" "$cert" "$tls_key" || exit 27
created_config=0
created_state=0
