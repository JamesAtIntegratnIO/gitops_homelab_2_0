---
type: Security Posture
title: Public access through Cloudflare
description: What is reachable from the internet via the Cloudflare tunnel (auth.integratn.tech, Sonarr/Radarr, Mealie) and the edge protection in front of it.
tags: [security, cloudflare, tunnel, authentik, crowdsec]
status: stable
generated: { by: claude-code/claude-opus-5-5, at: 2026-12-28T22:10:00Z }
stale_after: 2027-02-20
sources:
  - id: cloudflared-addon
    resource: ../../../addons/cluster-roles/control-plane/addons/cloudflared/
    title: cloudflared addon (tunnel connectors, README)
---

Split out of [security posture](/platform/security-posture.md) on 2026-12-27.
Everything here sits on top of the sign-in rules in
[identity](/platform/identity.md). Tunnel and DNS records live in
IntegratnIO/infrastructure `sites`; change both repos together.

One section per published thing, so PRs for different apps touch different
sections.

# Public name `auth.integratn.tech`

Since 2026-11-25. The Cloudflare tunnel first went straight to the
`authentik-server` Service; since #927 it goes through nginx-gateway's
`tunnel` listener (see edge protection below). `/if/admin` and
`/api/v3/admin` answer 404 at the edge. Through it only
Google sign-in of non-admins and invitation sign-up work (password and
superusers are refused on Cloudflare traffic). On the LAN the name stays
`auth.cluster.integratn.tech`. Tunnel and DNS: IntegratnIO/infrastructure
`sites`.

# Sonarr and Radarr away from home

Live since 2026-12-28: #926 here, IntegratnIO/infrastructure `sites`
applied 2026-12-27 21:23Z, then the sign-in fixes #1065 (the OAuth2 provider
needs `grant_types` listed: a blueprint-made provider on authentik 2026.8
starts with none, and Access fails with "Failed to fetch user/group
information"), #1066 (larger proxy buffers on the auth route: authentik's
authorize response overflowed nginx's default, giving a Cloudflare 502) and
#1072. James signed in from outside with a media-management account
2026-12-28: `/api/v3/config/host` answered 404 and Radarr opened without a
second sign-in. The `cloudflare-access` blueprint is conditioned on its env
Secret; if the worker starts first, the blueprint reports "successful" and is
never re-run, so apply it by hand (`ak apply_blueprint
mounted/cm-authentik-blueprints-cloudflare-access/15-cloudflare-access-provider.yaml`
on the worker). Phone apps that use API keys (nzb360, LunaSea) do not work
from outside, by design.
`sonarr.integratn.tech` / `radarr.integratn.tech` through the tunnel, straight to the apps' synced Services (never the vcluster gateway,
whose LAN rule leaves `/api` open to key holders). Cloudflare Access (free
plan) in front, signing in with authentik as OIDC (client `cloudflare-access`,
blueprint `authentik-blueprints-cloudflare-access`), `media-management` only,
checked by authentik's binding AND the Access policy's `groups` claim;
cloudflared re-checks the Access token. Paths that return the apps' API keys,
backups, logs, restart/shutdown and other systems' credentials answer 404 at
the edge. Bazarr and SABnzbd stay LAN-only (Bazarr's UI loads its full
settings, keys and provider passwords included).

# Mealie away from home

`mealie.integratn.tech`, live once IntegratnIO/infrastructure `sites` is applied
after this repo's side. Cloudflare Access in front with the same authentik
client as Sonarr, its own Access application, for `mealie-users` or
`home-family`. The tunnel goes to the gateway's `tunnel-mealie` listener (route
`mealie-public`). Mealie then does its own authentik sign-in as a redirect in the
same session. Three things make two hostnames work: `BASE_URL=/` (callback built
from the name the browser used), `proxy_redirect` on the public route (authentik's
LAN name to its public one), and both callbacks listed on the provider. Site
administration is 404 from outside.

Phone apps and other API clients can't do that browser sign-in. They get through
Access with the service token "Mealie phone app" (IntegratnIO/infrastructure
`sites`, Service Auth policy on the Mealie application only), sent as
`CF-Access-Client-Id` / `CF-Access-Client-Secret` on every request; the org has
strict service token auth on, so no cookie is issued. Then Mealie wants its own
sign-in: a Mealie API token from the profile page, since authentik users have no
Mealie password. Nothing changes on this side: nginx passes `Authorization`
through, and the country check and admin 404s still apply. Pair in 1Password
`mealie-app-cloudflare-access` (homelab).
The route carries `external-dns.alpha.kubernetes.io/controller: none`, or
external-dns would publish the LAN address under the public name.

authentik's Access client now lets in the groups of every app behind it, so the
per-app Access policy is what separates Sonarr/Radarr from Mealie.

# Edge protection for auth.integratn.tech

Both sides live since 2026-12-27: #927 here, and IntegratnIO/infrastructure
`sites` applied 21:23Z (rules, ban list and tunnel route read back from the
Cloudflare API). The tunnel goes through nginx-gateway (listener `tunnel`,
plain HTTP in-cluster); the direct cloudflared-to-authentik path is gone
(#1062). Layers: (1) Cloudflare WAF custom rules: non-US
countries blocked, plus account-level IP Access rules for banned addresses;
(2) the gateway: `rewriteClientIP` (XForwardedFor, recursive,
trusts only 10.244.0.0/16) makes `$remote_addr` the real client, and the
route's SnippetsFilter refuses non-pod peers, requests without Cf-Ray and
`Cf-Ipcountry` other than US, and 404s the admin paths; (3) CrowdSec
(addon `crowdsec`) reads the gateway access log from Loki and bans; its
`ban-sync` Deployment turns local bans into those IP Access rules, on every
zone in the account (the Worker bouncer needs a paid Workers plan in
practice). LAPI state is an
emptyDir. Allowed countries: US only (James); change both repos together.

The `tunnel` listener is plain HTTP, so any route on it must set
`X-Forwarded-Proto: https` itself (RequestHeaderModifier; it replaces the
gateway's own `$scheme` value). Without it authentik put http:// API addresses
in the sign-in page and browsers blocked them: the page loaded, then failed
with "interceptors did not return an alternative response" (2026-12-28). A 200
for the page does not prove sign-in works.

The integratn.tech zone is on the **Pro** plan, not Free. Its Super Bot Fight
Mode blocks non-browser user agents, so test with a browser one: a 403 for
plain curl is not the geoblock. A skip rule exempts the OAuth back-channel
(`token`, `userinfo`, `jwks`) from it, because Cloudflare Access calls those.
The zone's custom ruleset also holds two older dashboard rules (a wider
country block and a verified-bot block), now managed in `sites`.

CrowdSec's agent reads Loki through `loki-gateway`, which has no `/ready`
route, so both sources need `no_ready_check: true` or the agent exits at
start. Until that landed the agent had never run, so nothing had been banned
(first real ban: 2026-12-28 03:46Z).

**Do not feed bans through a Cloudflare IP list.** `ban-sync` first replaced
the items of the list `crowdsec_bans`. The first ban of the day got through;
the next change was refused with 429 (2026-12-28 05:13Z). Cloudflare
[documents](https://developers.cloudflare.com/waf/tools/lists/lists-api/) one
bulk update per 24 hours for lists kept up to date from CrowdSec, and bans last
4 hours. IP Access rules change one address at a time. `ban-sync` only deletes
rules whose note is `crowdsec ban-sync`. A test ban was added and removed at
Cloudflare within a minute each (2026-12-28); the old list and its WAF rule are
gone.

The sign-in CAPTCHA (Cloudflare Turnstile, widget `authentik sign-in`) is on
since 2026-12-28: authentik shows it at IP reputation -3, and refuses
off-network clients at -10. Keys: 1Password `authentik-turnstile`; authentik
reads them at pod start only.
