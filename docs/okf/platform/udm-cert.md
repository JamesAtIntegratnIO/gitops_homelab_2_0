---
type: Runbook
title: UniFi console certificate (udm-cert)
description: How the UDM's console and guest-portal certificate is issued by cert-manager and pushed to the UDM daily over a forced-command SSH key, how to run it by hand, and what to do after a UDM firmware update.
tags: [tls, cert-manager, unifi, udm, captive-portal, runbook]
status: draft
generated: { by: claude-code/claude-opus-5-5, at: 2026-12-07T02:15:00Z }
stale_after: 2027-03-07
sources:
  - id: addon
    resource: ../../../addons/cluster-roles/control-plane/addons/udm-cert/cronjob.yaml
    title: udm-cert addon (CronJob, Certificate, ExternalSecret, DNSEndpoint, known_hosts)
  - id: installer
    resource: ../../../addons/cluster-roles/control-plane/addons/udm-cert/udm/install-cert.sh
    title: install-cert.sh, the forced command on the UDM
  - id: netpol
    resource: ../../../addons/cluster-roles/control-plane/addons/network-policies/udm-cert.yaml
    title: udm-cert namespace and egress policy
  - id: udm-survey
    resource: ssh root@192.168.0.1, 2026-12-07 (UniFi OS 6.1.7, unifi-core 6.1.36, Network 11.1.61)
    title: Live observation of the UDM-Pro-Max
---

# What it is

The UniFi console (UDM-Pro-Max, `192.168.0.1`) shipped a self-signed
`CN=unifi.local` certificate. Guests on the GuestAndChill hotspot were sent to
`https://192.168.0.1:8444/guest/s/default/` and got
`NET::ERR_CERT_AUTHORITY_INVALID`, and the travel router's captive-portal probe
(travelmate) read the TLS failure as "no internet".

UniFi OS serves both the console (443) and the hotspot portal (8444) from its
own nginx with one pair of files, `/data/unifi-core/config/unifi-core.crt` and
`.key` (`/data/unifi-core/config/http/local-certs.conf`; 8444 proxies
`/guest/` to the Network app on 8843). Replacing that pair fixes both.

| Piece | Where |
|---|---|
| Certificate `udm-cert` (`guest.integratn.tech`, `unifi.integratn.tech`, ECDSA P-256) | `udm-cert` ns, secret `udm-cert-tls`, ClusterIssuer `letsencrypt-prod` (Cloudflare DNS-01) |
| CronJob `udm-cert-push`, daily 04:40 UTC | streams `tls.crt` + `tls.key` to `root@192.168.0.1` over SSH |
| SSH key | 1Password item `udm-cert-push` (vault homelab), field `private_key_b64` (base64 of the OpenSSH key) → ExternalSecret `udm-cert-push-key` |
| UDM host key pin | ConfigMap `udm-known-hosts` (ED25519 `SHA256:jdCkEfEH46OxMa3VIV/9PnuHHF/YLueXABoV+F9nos8`) |
| Installer on the UDM | `/data/udm-cert/install-cert.sh` (copy of `udm/install-cert.sh` in the addon) |
| Authorized key on the UDM | `/root/.ssh/authorized_keys`: `from="10.0.4.0/24",command="/data/udm-cert/install-cert.sh",restrict ssh-ed25519 … udm-cert-push@the-cluster` |
| Egress | NetworkPolicy `allow-udm-ssh`: `192.168.0.1/32` TCP 22 only, no DNS |
| Names | UniFi local DNS A records `guest.` and `unifi.integratn.tech` → `192.168.0.1`; public DNS-only A `guest.integratn.tech` → `192.168.0.1` via DNSEndpoint (external-dns `crd` source) |

`from="10.0.4.0/24"`: Cilium runs in tunnel mode with IPv4 masquerade, so a
pod reaches the LAN with its node's address (nodes are 10.0.4.101–.106).

## What the installer does

It reads at most 64 KiB of PEM from stdin and refuses unless the leaf is
currently valid, issued by Let's Encrypt, names `guest.integratn.tech`, and the
private key matches it. If the UDM already has and serves that certificate it
prints `unchanged` and exits 0 (the normal daily run). Otherwise it keeps the
original self-signed pair once as `unifi-core.{crt,key}.selfsigned`, the
replaced pair as `.prev`, installs the new pair with the same owner and mode,
runs `nginx -t -c /etc/nginx/nginx.conf`, `systemctl reload nginx`, and checks
that 8444 serves the new fingerprint, restoring `.prev` if any step fails.
`unifi-core-direct.*` (remote access) and the Network app's Java keystore are
not touched. Every run logs to syslog with tag `udm-cert`.

unifi-core regenerates a self-signed pair only when the installed certificate
is missing, unreadable, or within 7 days of expiry (`cAt=6048e5` in
`service.js`). cert-manager renews 30 days ahead, so a broken push has about
three weeks before the console silently falls back to `unifi.local`.

# Run it by hand

```bash
kubectl --context admin@the-cluster -n udm-cert create job \
  --from=cronjob/udm-cert-push udm-cert-push-manual-$(date +%s)
kubectl --context admin@the-cluster -n udm-cert logs -l app.kubernetes.io/name=udm-cert-push --tail=20
```

`unchanged: serial …` or `installed: serial …, notAfter=…` is success. Check
from a LAN client:

```bash
echo | openssl s_client -connect 192.168.0.1:8444 -servername guest.integratn.tech 2>/dev/null \
  | openssl x509 -noout -subject -issuer -enddate
ssh root@192.168.0.1 'SSH_ORIGINAL_COMMAND=status /data/udm-cert/install-cert.sh'
```

# Hotspot portal hostname

The portal only redirects guests by name once **Use hostname / Domain** is set
to `guest.integratn.tech` with HTTPS redirect on, in UniFi Network's hotspot
portal settings. Flip it only after the Let's Encrypt certificate is live on
8444, or guests get a name mismatch instead.

# After a UDM firmware update or factory reset

`/data` is the SSD (`/data -> /ssd1/.data`) and survives firmware updates.
`/root/.ssh` lives on the root overlay (`/mnt/.rwfs/data`); the SSH host key
there dates from 2024-05-13 and survived every update since, so the authorized
key is expected to survive too, but that is observed, not documented by
Ubiquiti. If the Job starts failing:

| Job log | Cause | Fix |
|---|---|---|
| `Host key verification failed` | host key changed (reset) | read the new key on the console, update `known-hosts.yaml` |
| `Permission denied (publickey…)` | authorized_keys line gone | re-add the line above (public key is the `public_key` field of the 1Password item) |
| `…install-cert.sh: not found` | `/data/udm-cert` gone | copy `udm/install-cert.sh` to `/data/udm-cert/install-cert.sh`, `chmod 700` |
| `error: …` from the installer | rejected certificate | the message says which check failed; nothing was changed |
| connection timeout | egress or UDM firewall | `allow-udm-ssh` policy, Homelab VLAN → gateway SSH |

Roll back to the self-signed certificate by hand:

```bash
ssh root@192.168.0.1 'cd /data/unifi-core/config && cp -p unifi-core.crt.selfsigned unifi-core.crt && cp -p unifi-core.key.selfsigned unifi-core.key && nginx -t -c /etc/nginx/nginx.conf && systemctl reload nginx'
```
