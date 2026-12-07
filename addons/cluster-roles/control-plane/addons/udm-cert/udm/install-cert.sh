#!/bin/sh
# install-cert.sh -- install a Let's Encrypt certificate on the UniFi console.
#
# Lives on the UDM at /data/udm-cert/install-cert.sh (/data is the SSD, it
# survives reboots and firmware updates). It is the forced command of the
# udm-cert-push key in /root/.ssh/authorized_keys, so that key can run this and
# nothing else. The udm-cert-push CronJob in the-cluster streams the certificate
# chain and its private key (PEM, any order) on stdin.
#
# UniFi OS serves the console (443) and the hotspot portal (8444) from nginx
# with /data/unifi-core/config/unifi-core.crt + .key (local-certs.conf), so this
# replaces that pair, checks nginx, reloads it and confirms 8444 serves the new
# certificate. Anything wrong on the way puts the previous pair back.
# unifi-core-direct.* (remote access) and the Network app's Java keystore are
# not touched.
#
# SSH_ORIGINAL_COMMAND "status" prints what is installed and reads no input.
# Source of truth: gitops_homelab_2_0
# addons/cluster-roles/control-plane/addons/udm-cert/udm/install-cert.sh

set -eu
umask 077

CONF=/data/unifi-core/config
CRT="$CONF/unifi-core.crt"
KEY="$CONF/unifi-core.key"
NAME=guest.integratn.tech
WORK=/data/udm-cert
NGINX_CONF=/etc/nginx/nginx.conf

log() { echo "$*"; logger -t udm-cert "$*" 2>/dev/null || :; }
fail() { log "error: $*"; exit 1; }
fp() { openssl x509 -noout -fingerprint -sha256 -in "$1" 2>/dev/null | cut -d= -f2; }
served_fp() {
	echo | openssl s_client -connect 127.0.0.1:8444 -servername "$NAME" 2>/dev/null |
		openssl x509 -noout -fingerprint -sha256 2>/dev/null | cut -d= -f2
}

case "${SSH_ORIGINAL_COMMAND:-install}" in
status)
	openssl x509 -noout -subject -issuer -serial -enddate -in "$CRT"
	echo "served on 8444: $(served_fp)"
	exit 0
	;;
install) ;;
*) fail "unknown command" ;;
esac

mkdir -p "$WORK"
tmp="$(mktemp -d "$WORK/tmp.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

# At most 64 KiB: a chain and a key are a few KiB.
head -c 65536 > "$tmp/in.pem"
awk -v d="$tmp" '
	/^-----BEGIN [A-Z ]*PRIVATE KEY-----$/ { out = d "/key.pem" }
	/^-----BEGIN CERTIFICATE-----$/        { out = d "/chain.pem" }
	out != "" { print >> out }
	/^-----END / { out = "" }
' "$tmp/in.pem"
[ -s "$tmp/key.pem" ] || fail "no private key in input"
[ -s "$tmp/chain.pem" ] || fail "no certificate in input"
openssl x509 -in "$tmp/chain.pem" -out "$tmp/leaf.pem" 2>/dev/null || fail "unreadable certificate"

# The checks: currently valid, from Let's Encrypt, for our name, and the key
# belongs to it.
openssl x509 -noout -checkend 0 -in "$tmp/leaf.pem" >/dev/null || fail "certificate expired"
now="$(date -u +%s)"
nb="$(date -u -d "$(openssl x509 -noout -startdate -in "$tmp/leaf.pem" | cut -d= -f2)" +%s 2>/dev/null || echo 0)"
[ "$nb" -le "$now" ] || fail "certificate not valid yet"
openssl x509 -noout -issuer -in "$tmp/leaf.pem" | grep -q "O *= *Let's Encrypt" || fail "issuer is not Let's Encrypt"
openssl x509 -noout -ext subjectAltName -in "$tmp/leaf.pem" | grep -q "DNS:$NAME\(,\|\$\)" || fail "certificate does not name $NAME"
cpub="$(openssl x509 -noout -pubkey -in "$tmp/leaf.pem" | openssl pkey -pubin -outform DER 2>/dev/null | sha256sum)"
kpub="$(openssl pkey -in "$tmp/key.pem" -pubout -outform DER 2>/dev/null | sha256sum)"
[ "$cpub" = "$kpub" ] || fail "private key does not match the certificate"

new_fp="$(fp "$tmp/leaf.pem")"
serial="$(openssl x509 -noout -serial -in "$tmp/leaf.pem" | cut -d= -f2)"
if [ "$new_fp" = "$(fp "$CRT")" ] && [ "$new_fp" = "$(served_fp)" ]; then
	log "unchanged: serial $serial already installed and served"
	exit 0
fi

# Keep the original self-signed pair once, never overwritten; .prev is the
# pair this run replaces.
if [ ! -e "$CRT.selfsigned" ] && ! openssl x509 -noout -issuer -in "$CRT" 2>/dev/null | grep -q "Let's Encrypt"; then
	cp -p "$CRT" "$CRT.selfsigned"
	cp -p "$KEY" "$KEY.selfsigned"
fi
cp -p "$CRT" "$CRT.prev"
cp -p "$KEY" "$KEY.prev"

restore() {
	cp -p "$CRT.prev" "$CRT"
	cp -p "$KEY.prev" "$KEY"
	nginx -t -c "$NGINX_CONF" >/dev/null 2>&1 && systemctl reload nginx || :
}

# Same owner and mode as the files being replaced; write then rename.
crt_mode="$(stat -c %a "$CRT")"
key_mode="$(stat -c %a "$KEY")"
cat "$tmp/chain.pem" > "$CRT.new"
cat "$tmp/key.pem" > "$KEY.new"
chown root:root "$CRT.new" "$KEY.new"
chmod "$crt_mode" "$CRT.new"
chmod "$key_mode" "$KEY.new"
mv -f "$CRT.new" "$CRT"
mv -f "$KEY.new" "$KEY"

if ! nginx -t -c "$NGINX_CONF" >/dev/null 2>&1; then
	restore
	fail "nginx rejected the new certificate; previous one restored"
fi
systemctl reload nginx

i=0
while [ "$(served_fp)" != "$new_fp" ]; do
	i=$((i + 1))
	if [ "$i" -ge 10 ]; then
		restore
		fail "nginx still serves the old certificate after reload; previous one restored"
	fi
	sleep 1
done
log "installed: serial $serial, $(openssl x509 -noout -enddate -in "$CRT")"
