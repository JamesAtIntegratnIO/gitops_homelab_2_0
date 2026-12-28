---
type: Security Posture
title: Identity and sign-in (authentik)
description: authentik SSO as deployed — which apps it fronts, invite-only enrolment, forced MFA, default-deny app bindings, LAN-only admin.
tags: [security, authentik, sso, mfa]
status: stable
generated: { by: claude-code/claude-opus-5-5, at: 2026-12-28T20:40:00Z }
stale_after: 2027-02-20
sources:
  - id: authentik-addon
    resource: ../../../addons/cluster-roles/control-plane/addons/authentik/
    title: authentik addon (values, blueprints, README)
---

Split out of [security posture](/platform/security-posture.md) on 2026-12-27
so authentik changes stop colliding with unrelated security PRs. Public names
and edge protection are in [public access](/platform/public-access.md).

Authentik 2026.11.1 (`auth.cluster.integratn.tech`; one major.minor per
hop with a database dump first, see the comment in `addons.yaml`) provides
OIDC for ArgoCD, Grafana, Open WebUI and Kargo, and proxy auth for the
landing page, Bosun, Specmarshal, Umami and Qdrant (client secrets via
1Password; Google OAuth federated). It wears the IntegratnIO brand (logo,
favicon, CSS, a background per flow) from the generated blueprint and assets
in `hack/authentik-theme/`. Prometheus/Alertmanager/Loki endpoints have **no
auth** (flagged as future work in the docs).

Access model (since 2026-11-25, blueprints `03`, `11`, `12`, `13`, `14` in
`authentik-blueprints-configmap.yaml`):

- **Invite-only.** No public sign-up anywhere. New accounts come only from
  invitations on flow `integratn-invitation`, used one of two ways: the
  invitation link (username + password + MFA), or a Google button on the
  sign-in page with the Google account whose email is in the invite's Fixed
  data (flow `integratn-source-enrollment`, gated by an expression policy
  because authentik loses the invite token across the Google redirect and its
  Source stage is enterprise-only). A Google account with no matching invite
  is refused; an existing account's Google sign-in links to it by email.
- **MFA required.** The brand signs in through `integratn-authentication`
  (password, then TOTP/WebAuthn, enrolment forced if missing); Google sign-ins
  run `integratn-source-authentication`, which trusts Google's own 2FA (no
  second prompt, James's call). Password sign-in is home-network only: a deny
  stage before the password refuses non-private client IPs and anything that
  came through Cloudflare (`Cf-Ray`/`Cf-Connecting-Ip`), so from outside the
  only way in is Google. The stock
  `default-authentication-flow` is bound to a deny-all policy.
- **Default-deny apps.** Every application is bound to a group: `homelab`
  (ArgoCD, Kargo, Grafana, Bosun, Specmarshal, Qdrant, Umami, landing page,
  Open WebUI), `open-webui-users`, `mealie-users`, `authentik Admins` (hermes,
  cq, License desk), `home-family` (bound wherever media-viewer, open-webui-users or
  mealie-users are). `media-management` and `media-viewer` have no apps bound
  yet. Invited accounts start in `media-viewer`.
- **Admin UI LAN-only.** `/if/admin` on `auth.` redirects to
  `auth-admin.cluster.integratn.tech`, which only private client IPs may use
  (pod range 10.244.0.0/16 and anything with Cloudflare headers refused first,
  since the cloudflared connectors are pods) and which must never be published
  on a tunnel.
- **Superusers sign in at home only.** Google sign-in has no authentik MFA, so
  a Google sign-in that came through Cloudflare is refused for superusers
  (deny stage on `integratn-source-authentication`). Policy-gated deny stages
  fail closed (`failure_result: true`). `auth.` sends HSTS.
- **Reputation gates** (blueprint `15-reputation-gates`, PR #924, merged
  2026-12-27): on `integratn-authentication`, before identification, a
  Turnstile CAPTCHA when the client IP's reputation is <= -3 (anyone) and a
  deny when it is <= -10 **and** the request is not from the home network
  (LAN is never denied). Reputation Policies pass at or BELOW the threshold,
  so they are bound un-negated; each (IP, username) row is clamped to -5..+5
  and expires 24h after first write. IP only, never username (would let
  anyone lock out a named user). Turnstile keys from 1Password
  `authentik-turnstile`; without them the CAPTCHA is skipped.
  `AUTHENTIK_LISTEN__TRUSTED_PROXY_CIDRS` is the pod network only. Known
  limit: through Cloudflare the client IP is the leftmost X-Forwarded-For
  entry, which the client can forge, so the public-side gate is evadable and
  a forged LAN address can at most force a CAPTCHA.
- No bootstrap API token. `akadmin` is to be retired in favour of a named admin
  (see the authentik addon README).
- **Dashboard tiles by location** (blueprint `18-tiles-by-location`,
  2026-12-28; needs authentik >= 2026.11, which caches the dashboard per
  client IP). Signed in through Cloudflare (`auth.integratn.tech`), people see
  only tiles that work outside: Sonarr/Radarr/Mealie on `*.integratn.tech`.
  At home (LAN or Tailscale) they see the `*.cluster` tiles as before. LAN-only
  apps carry the `integratn-client-not-home-network` policy negated, under
  mode `all`. Apps under mode `any` (Open WebUI) and Mealie, whose OIDC client
  serves both addresses, are hidden (`meta_hide`) and replaced by bookmark
  tiles (applications with no provider) whose bindings only decide who sees
  them. `blank://blank` no longer hides an app since 2026.5, and `launch_url`
  is read-only in a blueprint (use `meta_launch_url`).
