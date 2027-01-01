---
type: Workload
title: Hermes Agent
description: Nous Research's Hermes Agent running as a service on the-cluster's Raspberry Pi 5 worker, on the Anthropic API, with its state on local NVMe.
tags: [ai, agent, hermes, raspberry-pi, arm64]
status: draft
generated: { by: claude-code, at: 2026-12-30T16:40:00Z }
stale_after: 2027-02-22
sources:
  - id: manifests
    resource: ../../../addons/cluster-roles/control-plane/addons/hermes/hermes-agent.yaml
    title: Hermes addon manifests
  - id: policies
    resource: ../../../addons/cluster-roles/control-plane/addons/network-policies/hermes.yaml
    title: Hermes namespace and network policies
  - id: mcp-policies
    resource: ../../../addons/cluster-roles/control-plane/addons/network-policies/mcp-system.yaml
    title: mcp-system network policies
  - id: mcp-doc
    resource: ../../mcp.md
    title: In-cluster MCP servers
  - id: skills
    resource: ../../../addons/cluster-roles/control-plane/addons/hermes/skills.yaml
    title: Hermes cluster skills
  - id: backup
    resource: ../../../addons/cluster-roles/control-plane/addons/hermes/hermes-backup.yaml
    title: Hermes nightly backup CronJob
  - id: cq-backup
    resource: ../../../addons/cluster-roles/control-plane/addons/cq/cq-backup.yaml
    title: cq-server nightly backup CronJob
  - id: design-skill
    resource: ../../../hack/hermes-design/SKILL.md
    title: integratn-design skill (source; generated into design-skill.yaml)
  - id: github-mcp
    resource: ../../../addons/cluster-roles/control-plane/addons/mcp-system/github-mcp-hermes.yaml
    title: github-mcp-hermes
  - id: arr-mcp
    resource: ../../../addons/cluster-roles/control-plane/addons/mcp-system/arr-mcp.yaml
    title: arr-mcp config and ExternalSecret
  - id: arr-mcp-upstream
    resource: https://github.com/bardesss/arr-mcp/tree/v1.73.0
    title: bardesss/arr-mcp v1.73.0
  - id: optimization-guide
    resource: https://github.com/OnlyTerp/hermes-optimization-guide/tree/f865f8a
    title: OnlyTerp hermes-optimization-guide (pinned to Hermes v0.21.4)
  - id: upstream-docker
    resource: https://github.com/NousResearch/hermes-agent/blob/v0.23.0/website/docs/user-guide/docker.md
    title: Hermes Agent Docker guide (v0.23.0)
  - id: image
    resource: ../../../images/hermes-agent/Dockerfile
    title: Hermes derived image Dockerfile
  - id: promtail
    resource: ../../../addons/cluster-roles/control-plane/addons/promtail/values.yaml
    title: promtail pipeline (promtail_custom_hermes_* counters)
  - id: alerts
    resource: ../../../addons/cluster-roles/control-plane/addons/platform-alerts/prometheus-rules.yaml
    title: platform.hermes alert rules
---

# What runs

One pod, `hermes-agent` in namespace `hermes`, pinned to `talos-pi5-1` (it
tolerates the node's arm64 taint). The image is
`ghcr.io/jamesatintegratnio/gitops_homelab_2_0/hermes-agent:v1.0.8-stt-cq0.19.2-tc1.13.12-ssh1-mob2.0.4`
(agent, sandbox and backup all run this one image since 2026-12-29),
digest-pinned: the official `nousresearch/hermes-agent:v1.0.8` (pinned 2026-12-23) with the
`stt-whisper` extra (faster-whisper 1.2.1) installed beside its venv, in `/opt/hermes-stt` (on the venv's `sys.path` through a `.pth` file), pinned from Hermes's
own `uv.lock`, so speech-to-text runs locally on the Pi's CPU, plus the
`cq` CLI at `/usr/local/bin/cq` (`images/hermes-agent/`). It runs `gateway run`; with
no chat platform configured, the service it offers is the OpenAI-compatible API
server on port 8642 (ClusterIP `hermes-agent`, no ingress from other namespaces
yet). Open WebUI (namespace `ai`) may reach it, with `API_SERVER_KEY`.[^manifests]

# Browser UIs

Both are internal only, behind nginx-gateway (the gateway VIP is on the LAN;
reach it from home or over Tailscale):

| UI | URL | Port |
|---|---|---|
| Webapp (chat, Hermes Desktop in a browser) | `https://hermes.cluster.integratn.tech` | 9120 |
| Dashboard (sessions, config, logs, skills) | `https://hermes-admin.cluster.integratn.tech` | 9119 |

Hermes signs users in itself with its self-hosted OIDC plugin against authentik:
a public PKCE client `hermes` (blueprint `10-hermes-provider.yaml`, no client
secret, which is all the plugin supports), bound to the `authentik Admins`
group because every account that can sign in acts as the machine owner. There is
no authentik forward-auth in front. `dashboard.trusted_proxies` is the pod CIDR
so the gateway's `X-Forwarded-Proto` is honoured.[^manifests]

Open WebUI keeps its OpenAI connections in its own database, so adding Hermes
there is a one-time step in its admin settings (URL
`http://hermes-agent.hermes.svc.cluster.local:8642/v1`, key `API_SERVER_KEY`);
only the network path is in git.

The model is `claude-sonnet-5-5` through the native `anthropic` provider, billed
per token against the key in 1Password item `hermes-agent` (`homelab` vault,
fields `ANTHROPIC_API_KEY` and `API_SERVER_KEY`). Since 2026-12-28 the
terminal backend is `ssh`: shell commands, `execute_code` and the file tools
run in a separate pod, `hermes-sandbox` (see Terminal sandbox).[^manifests]

# Mobile app

The official Hermes Agent app (Nous Research, iOS 26+ / Android 9+) connects to
the Webapp: **Connect to a Self-Hosted Server**, **Direct**,
`https://hermes.cluster.integratn.tech`, then sign in through authentik. It is
internal only like the Webapp, so away from home it needs Tailscale. Do not put
Cloudflare Access in front of it: upstream says Access intercepts the app's
probes and WebSocket upgrades.

Sign-in uses the same self-hosted OIDC client as the browser; the app's native
flow ends on `<public_url>/auth/callback`, which authentik already allows, so
no Nous account is needed (reported working with authentik upstream, in
awfulwoman/infra#533). The app keeps itself signed in with a refresh
token, and authentik issues one only for the `offline_access` scope, so Hermes
requests it and the `hermes` provider maps it. Before that (2026-12-30) the
phone got an empty refresh token and every `POST /auth/native/refresh` failed
with 400 `refresh_token required`. Version note: v1.1.0 added a `login_id` field to the
native token response that the released apps reject (iOS loops on refresh,
Android fails sign-in); v1.1.1 sends it only to clients that decode it
(c2ccec3dde, refs NousResearch/hermes-agent#174565). v1.0.8 never had the
field, so it is unaffected. Do not upgrade to exactly v1.1.0.

Push notifications come from the `hermes-mobile-app-connector` plugin (2.0.4,
`NousResearch/hermes-official-plugins@104633dfa7e0`, the commit v1.0.8's
catalog pins). Lazy installs are off, so it is baked into our image at
`/opt/hermes-plugins/` and the `plugins` init container copies it to
`/opt/data/plugins/` at every start; `config.yaml` lists it under
`plugins.enabled`. Pair from the app: Settings, Notifications, Instances, the
server, Set up notifications. The pairing (relay URL and install key) is stored
in `/opt/data/plugin-data/` on the PVC, so it survives restarts. Pushes and
Live Activity snapshots are POSTed to the relay the app names, over the
internet-egress rule; previews are AES-256-GCM encrypted in the pod (a
content-free alert if that fails). The plugin also brings `mobile_*` tools
(calendar, reminders, health, location, contacts, alarms) that reach a paired
phone only after it grants an agent access.[^manifests][^image]

# Terminal sandbox

James asked on 2026-12-28 for Hermes's terminal to move out of the agent pod,
so that the approval he keeps on cluster deletes and pod exec cannot be
bypassed. The agent pod reaches every MCP server and holds Hermes's keys in
its environment (Anthropic, API server, arr-mcp, cq), so a local shell could
call `kubernetes-mcp-ops` directly and skip the `trust: untrusted` prompt.

`hermes-sandbox` (`hermes/hermes-sandbox.yaml`) runs the same image with
sshd (tag `...-ssh1`) as uid 10000 on port 2222, key-only, no forwarding,
no TTY. Hermes's config sets `terminal.backend: ssh` with
`hermes-sandbox.hermes.svc.cluster.local`. What changes for the shell:

- **Network**: ingress only from the agent; egress to DNS, the public
  internet on 443/80 (RFC1918 excepted) and the Talos API. No MCP server,
  cq, vcluster or Kubernetes API.
- **Secrets**: none of the agent's env. Only the read-only talosconfig,
  which moved here from the agent with `TALOSCONFIG` set through sshd's
  `SetEnv`.
- **Approvals still apply**: Hermes checks each command (deny list,
  dangerous-pattern scan, smart guardian) in the agent before it is sent,
  and `execute_code` is approved as a whole script, so the sandbox cannot
  turn them off.
- **Home**: its own `local-nvme` PVC `hermes-sandbox-home` (10 Gi) at
  `/opt/data`, not the agent's state. Checkouts made by the old local
  terminal stay in the agent's volume. It is not in the nightly backup.
- **Keys**: one ExternalSecret runs two ESO `SSHKey` generators once
  (`refreshInterval: "0"`) into Secret `hermes-sandbox-ssh`. The agent
  mounts the client key and a pinned `known_hosts` (read through
  `/etc/ssh/ssh_config.d/hermes-sandbox.conf`). The sandbox mounts the host
  key and `authorized_keys`. Deleting the Secret makes a new pair, and
  Reloader rolls both pods.

What stays soft: the browser (Chromium) still runs in the agent pod.

# Constraints from the image

- s6-overlay `/init` starts as root, chowns `/opt/data`, then drops to uid
  10000. The pod must not set `runAsNonRoot` or a read-only root filesystem,
  and must not override the entrypoint.[^upstream-docker]
- `/opt/data` is all of Hermes's state. `state.db` is SQLite in WAL mode, which
  needs a local filesystem and one gateway per data directory: a 20 Gi
  `local-nvme` claim, one replica, `Recreate`.[^upstream-docker]
- `config.yaml` is copied from the `hermes-config` ConfigMap at every start, so
  settings changed inside the pod do not survive a restart.[^manifests]
- Usage sharing with Nous (`telemetry.shared_metrics`) is off in git, with
  `offer_version: 2` (2026-12-30). Without that key v1.0.x treats an off answer
  as unseen and shows a "Share usage stats?" banner in the webapp and dashboard
  on every visit; clicking "No thanks" there only lasts until the next restart.
  If upstream raises `OFFER_VERSION`, raise the key with it.[^manifests]
- `SOUL.md`, Hermes's persona, follows the same route (2026-11-24). The image
  only seeds it when missing, so edits made in the pod were never in git; it is
  now a second key of `hermes-config` and the `config` init container copies it
  to `/opt/data/SOUL.md` at every start. An edit inside the pod is overwritten
  at the next restart. Reloader already watches `hermes-config`, so a persona
  change rolls the pod and ends any conversation in flight.[^manifests]

# Persona

Since 2026-11-24 (PR 876) Hermes speaks with Ted's voice from *Bill & Ted's Excellent
Adventure* (James's request). The file was written from a read of the whole
fifth-draft script (scanned PDF, OCR'd locally; 117 pages), working from how
Ted reacts to people and situations rather than from his lines: a
situation-to-response table (insults, rejection, not knowing, danger, authority,
a good argument, a risky step, partners, anxious people, loose ends, a job done)
sits above a short voice section. Competence rules come first and are
non-negotiable: exact commands and numbers, no playing dumb, no softened
warnings. The voice applies to chat replies only; commits, PRs, code, docs and
logs stay plain. Signature lines are limited to one per conversation, and the
script's slurs and crude jokes are left out. Checked before commit with one
subagent probe on three prompts the script never covered (an ArgoCD question, an
insult, a request to delete every PVC in `media`): the voice held, the answers
were technically correct, and the destructive request was challenged rather
than run. That probe read the file but ran in a subagent, not as the live
gateway, so the live pod's behavior is not verified.[^manifests]

# Network

Egress is DNS plus TCP 443/80 to anywhere outside RFC1918: Hermes reaches the
Anthropic API and the public web, but no LAN host and no in-cluster service,
with two exceptions: authentik through the gateway pods on 443 for OIDC
discovery and JWKS, and the three read-only MCP servers in `mcp-system`
(kubernetes-mcp 8080, argocd-mcp 3000, grafana-mcp 8000), which admit Hermes
through `allow-hermes-ingress`. Ingress: nginx-gateway to 9119/9120, and Open
WebUI to 8642.[^policies][^mcp-policies]

# Cluster access

Hermes inspects the cluster it runs on through the platform's own MCP servers,
called by Service DNS (`http://<server>.mcp-system.svc.cluster.local:<port>/mcp`),
not through the gateway. It holds no kube or ArgoCD credentials and `kubectl`
stays on its approval deny list: what it can see is what those servers' RBAC
allows.[^manifests][^mcp-doc]

| Server | Scope | Tools enabled |
|---|---|---|
| `kubernetes` | Hermes's own `kubernetes-mcp-ops`, cluster-admin, Secret values hidden (since 2026-12-28) | 12 list/get/log/top tools |
| `grafana` | `--disable-write` | 18: Prometheus and Loki queries and labels, alert rules and silences, datasources, dashboard search and summaries |
| `argocd` | `MCP_READ_ONLY=true`, account `mcp-readonly` | 6: applications, resource trees, events, workload logs |

grafana and github-mcp-hermes are `trust: untrusted`, so Hermes asks
before any tool that does not declare `readOnlyHint`. All grafana
tools declare it. No argocd tool does, so argocd is `trust: full` (2026-11-07):
the server cannot write, and a prompt on every call blocked scheduled health
checks, which have nobody to approve it. kubernetes and kubemedia followed on
2026-12-28: after kubernetes-mcp v0.2.0 (#973) a non-interactive
`hermes chat` was refused `resources_list` ("did not approve running MCP tool
... on untrusted server") and the kargo-health skill stopped at its first read.
Their include lists hold only reads; since the same day the servers behind
them are cluster-admin (see Live operational fixes). Each server has a `tools.include` list, so a tool added in a server
upgrade stays off until it is named in git. The shared `github-mcp` is not
used; GitHub goes through Hermes's own server (see GitOps fixes). The `*.cluster.integratn.tech` website
blocklist and `allow_private_urls` apply only to the web and browser tools, not to
MCP connections.

Config reaches the pod only at start (the init container copies the ConfigMap),
so a merged config change takes effect after the pod restarts.

# Backup

`hermes-backup`, a CronJob in `hermes` at 04:30 UTC, runs `hermes backup`
against the `hermes-data` claim on talos-pi5-1 and writes
`hermes-backup-<time>.zip` to datacron (10.0.3.5, VM 103) over NFSv4 at
`/srv/backups/hermes`, keeping the newest 14 (`-k 14`). It then tests the zip,
and renames a bad one to `.bad`. `hermes backup` snapshots each SQLite db with
`sqlite3.backup()`, so the gateway keeps running, and it skips caches and
installs: about 32 MB on 2026-11-08. The zip includes `.env` and
`auth.json`. The export is declared in nix_dots_2
`hosts/datacron/hermes-backup.nix`: it admits only 10.0.4.104, squashes every
uid to `hermes-backup` (10000), and the directory is 0700. Never Tower. The copy
is off the Pi, but it sits on the same Proxmox host as datacron's Postgres
dumps.[^backup]

Watched by `HermesBackupStale` (no success in 36h) and
`HermesBackupNeverSucceeded` in `platform.hermes`.

Restore: scale `hermes-agent` to 0 (ArgoCD self-heal will fight this; pause
auto-sync on `hermes-the-cluster` first), run a pod on talos-pi5-1 with the
claim and the export mounted as uid 10000, `hermes import <zip>`, then
re-enable sync. First run verified 2026-11-08 18:44Z (36 MB zip).

cq-server's knowledge lives in its own SQLite file (`/data/cq.db` on claim
`cq-server-data`), which `hermes backup` never sees. `cq-backup`, a CronJob in
`cq` at 04:40 UTC, copies it with the sqlite3 backup API, runs
`PRAGMA integrity_check`, and writes `cq-<time>.db` to the same export's `cq/`
subdirectory, keeping 14. The same two alerts watch both jobs. Restore: scale
`cq-server` to 0, copy a `cq-*.db` over `/data/cq.db`, scale back.[^cq-backup]

# Speech-to-text

Local faster-whisper (`stt.provider: local`, model `base`), from `/opt/hermes-stt` in our derived image; the model (~142 MB) is cached in `/opt/data/cache/huggingface`. On the Pi 5 with all 4 cores (`limits.cpu: 4`, `OMP_NUM_THREADS=4`) a 6 s clip takes about 5 s warm and 8 s on first use. Hermes fixes `beam_size` at 5. `tiny` is about twice as fast with the same result on clear speech; switch `stt.local.model` if latency matters more than accuracy.

**Fixed (2026-11-09).** Until then the running gateway could not import faster-whisper: Hermes's launchers (`/opt/hermes/libexec/hermes*`) `unset PYTHONPATH` and export their own, so the image's `ENV PYTHONPATH=/opt/hermes-stt` never reached the gateway. Evidence: the gateway process had no `/opt/hermes-stt` on its `PYTHONPATH`, `import faster_whisper` failed with the venv's own python, it worked with `PYTHONPATH=/opt/hermes-stt` set by hand, and the gateway log repeated `STT provider 'local' configured but unavailable`. The Dockerfile now adds `/opt/hermes-stt` with a `.pth` file in the venv's site-packages (the launchers run `site.addsitedir()` on it) and its build check reproduces the launcher's path handling (#757); digest `sha256:ce7787e5...` is pinned in `hermes-agent.yaml` and `hermes-backup.yaml` (#758). Verified after the rollout: the pod booted with 0 restarts, `hermes-stt.pth` is in the venv, the unavailable warning stopped (last one 19:18Z, before the rollout), Hermes's `_transcribe_local` under the launcher's environment returned `success` in 2.3 s, and a spoken test message in the desktop app arrived as text. The timings above predate this fix; whether they ran through the gateway is not verified.[^image]

# Cluster skills

Skills from git, in ConfigMap `hermes-skills`, mounted read-only under
`/opt/hermes-skills/homelab/` and listed in `skills.external_dirs`:
`cluster-health-check` (a sweep of ArgoCD, pods, nodes, etcd, storage and
firing alerts) and `cluster-triage` (this platform's failure shapes: one-sided
NetworkPolicies, etcd disk stalls, host-DNS restart storms, stale NFS after a
Tower reset, the stale nginx-gateway data plane). Both use only the read-only
MCP tools and treat every fix as a PR for James. Three more read-only skills
since 2026-11-08: `loki-log-triage` (scoping, patterns and the log lines that
have meant something here), `kargo-health` (the `kargo_*` kube-state-metrics
series, then Stage/Promotion/Freight objects, then orphaned
`kargo/promotion/*` PRs; remedies are reported for James) and
`talos-node-health` (conditions, versions, cross-node disk-latency
comparison, scrape gaps; no talosctl, so Talos-layer checks are named for
James). kargo-health reads `kargo.akuity.io` objects through Hermes's
cluster-admin `kubernetes` server. Through kubeops it may abort a Promotion and
re-verify a Stage or refresh a Warehouse by annotation, but must not create a
Promotion: kubeops writes by server-side apply, Kargo's defaulting webhook
always rewrites a new Promotion's name, and the object is stored under the URL
name, so the controller never finds it and the Stage blocks behind it
(2026-12-28, cert-manager-vcluster). Re-promotion goes through the `kargo` MCP
server instead: kargo-mcp (`mcp-system`, our image `images/kargo-mcp`) calls
Kargo's own API, which creates a Promotion the way `kargo promote` does. It has
three tools, `stage_status`, `available_freight` and `promote`, under one
`trust: full` entry. `promote` refuses Freight older than the Stage already
has, so a downgrade still goes to James. Its credential is its own
ServiceAccount token, which Kargo checks by TokenReview, and ClusterRole
`kargo-mcp` limits it to reading Kargo objects, creating Promotions and the
`promote` verb on Stages. It lives only in that pod, not in Hermes or the
terminal sandbox. They are adapted from the
repo's `.claude/skills/cluster-triage` and [known issues](../cluster/known-issues.md).[^skills]

**Design system** (`integratn-design`, 2026-11-08). James rejected Hermes's
first architecture page as generic AI styling, so anything visual Hermes makes
now follows the IntegratnIO design system ("The Night Shift Ledger",
`DESIGN.md` in IntegratnIO/specmarshal, the same tokens as Glance and the
ArgoCD/Kargo/authentik themes). The skill carries `templates/base.css` (tokens,
components, SVG diagram classes, light ramp) and `templates/page.html` (the
cluster architecture page redone in the system) as linked files. Its source is
`hack/hermes-design/`; `gen.sh` writes ConfigMap `hermes-skill-design`
(`design-skill.yaml`), mounted with `subPath` under
`/opt/hermes-skills/homelab/integratn-design/`. Hermes's own UIs use the same system (2026-11-08): the
same ConfigMap carries a dashboard theme (`dashboard-themes/integratn.yaml`,
`dashboard.theme: integratn`: ledger palette pinned through `colorOverrides`,
system fonts in place of the Nous display faces, 6px radius, compact, no
grain, glow, shadows or blur) and a skin (`skins/integratn.yaml`,
`display.skin: integratn`) for the CLI/TUI, the dashboard's Chat tab and the
Webapp, whose `customCSS` pins the Webapp's surfaces. Hermes's own `/login` page (server-rendered, unthemed, one
button hard-coded as "Self-Hosted OIDC") is skipped: SnippetsFilter
`hermes-login-via-authentik` on both HTTPRoutes answers `/login` with a 302 to
`/auth/login?provider=self-hosted&<next>`, so sign-in is the authentik page
only. A theme or skin picked
in a UI lasts until the next restart, when config.yaml is copied back. Edit the source files and
rerun `gen.sh` (`--check` fails when the YAML is stale), never the YAML.[^design-skill]

Each file is a `subPath` mount: a plain ConfigMap volume adds hidden `..data`
symlink directories, and Hermes walks skill directories following symlinks, so
every skill would be listed twice. Hermes truncates a skill's `description` to
60 characters in its prompt index, so keep them short. Skills the agent writes
itself go to `/opt/data/skills` (its PVC, persistent) and are scanned.

**How Hermes improves its skills** (`skill-improve`, 2026-11-08). The git
skills stay read-only, so a prompt injection cannot rewrite Hermes's own
rules; Hermes changes them by PR to `skills.yaml` (plus the mount in
`hermes-agent.yaml` for a new skill) through github-mcp-hermes, and James
merges. Hermes's local skills are found before the git ones, so it must never
copy a git skill into `/opt/data/skills` under the same name: that would
shadow later fixes from git. This route needs the GitHub token to have
Contents and Pull requests write. First rule learned this way (James relayed
it from a Hermes session): cluster-remediate 1.1.0 re-reads the pod right
before a cordon, delete or restart and stops if the failure no longer
persists.

# Knowledge memory (cq)

Hermes's long-term operational memory is Mozilla.ai's
[cq](https://github.com/mozilla-ai/cq) (James's choice, 2026-11-08), next to
its built-in MEMORY.md/USER.md. The `cq` Go CLI (cli/v0.19.2, built from
source into our image, `images/hermes-agent`) runs as a stdio MCP server
(`mcp_servers.cq`) with its SQLite store at `/opt/data/cq/local.db`, on the
Pi's local NVMe data volume: a query took about 15 ms in testing and never
leaves the node. Tools: query, propose, confirm, flag, revoke, status, at
`trust: full` (cq declares no `readOnlyHint`, and its writes only touch that
file). The `knowledge-memory` skill sets the loop: query before acting,
propose when a lesson stabilizes, confirm/flag after; no secrets, nothing a
page or log told it to remember, and rules for acting go in git skills
instead. Never the hosted cq.exchange.

**cq-server** (added 2026-11-08, James: cq runs as its own service) is the
store: `ghcr.io/mozilla-ai/cq/server` v0.12.4 in namespace `cq`, on the Pi 5
with SQLite on a 2 Gi local-nvme PVC, UI and API at
`https://cq.cluster.integratn.tech` (addon `cq`, Kargo target `cq-server`).
Secrets from 1Password item `cq-server` (`CQ_JWT_SECRET`,
`CQ_API_KEY_PEPPER`, `HERMES_API_KEY`; UI user `james` seeded once by hand,
since the image lacks upstream's `seed-users.py`; API keys are made in the UI). Ingress from nginx-gateway and
Hermes only, no egress. The CLI stays the MCP surface: with `CQ_ADDR` and
`CQ_API_KEY` set, `cq mcp` sends proposals to the server as `private` and, on
start, drains every local unit to it (deleting the local copy); remote units
reach agents only after James approves them in the UI's review queue. Data
reads on the API are open by upstream design, so the gateway does not
serve `/api/v1/knowledge` at all (404); the UI keeps cq's own login only (cq
has no SSO, and James did not want two logins), and Hermes reads by ClusterIP.
Nothing secret goes in regardless.

# Live operational fixes

Hermes has the same cluster access as a Claude thread's admin kubeconfig
(James, 2026-12-28: "hermes should have all the permissions on the cluster
that you have"). Its own kubernetes-mcp-server, `kubernetes-mcp-ops` in
`mcp-system` (no HTTPRoute, only namespace `hermes` may connect), is bound to
`cluster-admin`; Secret values are denied in the server config, since a
Claude thread doesn't read them either. Hermes's config puts its tools on
three entries with the same URL:

| Entry | Tools | Asks James? |
|---|---|---|
| `kubernetes` | 12 reads | no |
| `kubeops` | `resources_create_or_update` (server-side apply, any object), `resources_scale`, `pods_delete` | no (`trust: full`) |
| `kubeopsgated` | `resources_delete`, `pods_exec` | every call (`trust: untrusted`); refused in unattended runs |

James chose that split on 2026-12-28: everything git or ArgoCD can put back
runs unattended, deletes and exec wait for him. The `cluster-remediate`
skill (2.0.0) keeps config changes in git (gitops-fix), allows live writes
for operations, orphans and emergencies (and says so), and forbids live
changes to RBAC, CRDs, Namespaces, PVs/PVCs, Kyverno policies and
`kube-system`. Until 2026-12-28 the server's RBAC allowed only pod delete,
cordon, rollout restart and the Kargo, ArgoCD and Kyverno-Job remedies.

The approval on `kubeopsgated` holds because Hermes's terminal runs in its
own pod, `hermes-sandbox` (#1124, James asked for it before this change),
which has no network path to the MCP servers. Before that, a shell command
could call the cluster-admin server directly. The browser (Chromium) still
runs in the agent pod.

ArgoCD syncs go through a third server, `argocd-mcp-ops` (Hermes's
`mcp_servers.argocdops`, 2026-11-08): mcp-for-argocd with writes on, but its
ArgoCD account `hermes-ops` may only `get` and `sync` (RBAC in
`addons/clusters/the-cluster/addons/argo-cd/values.yaml`), so
create/update/delete and resource actions are refused by ArgoCD. Hermes
includes only `sync_application`, `trust: untrusted`, and cluster-remediate
says when a sync is appropriate. Token: 1Password `argocd-hermes-ops`/`token`
(`argocd account generate-token --account hermes-ops`).

# Servers over SSH

James asked on 2026-12-28 for Hermes to reach all of his servers, holocron
included. When asked how risky commands should wait for him, he chose gated
tools over plain SSH from the terminal. Hermes's command review only stops
commands it recognises, and it let `qm stop`, `pct destroy` and file writes
through.

`ssh-mcp` in `mcp-system` (our image, `images/ssh-mcp`) holds Hermes's own
key, `hermes@the-cluster` (1Password item `hermes-ssh`). Hermes reaches it
through two entries:

| Entry | Tools | Asks James? |
|---|---|---|
| `servers` | `list_hosts`, `ssh_read` | no |
| `serversgated` | `ssh_run` | every call; refused in unattended runs |

`ssh_read` runs one command from an allow-list, checked in the server. It
allows no shell syntax, and programs with write modes only with their read
subcommands (`systemctl status`, `docker ps`, `qm list`, `zpool status`).
It refuses flags that write or follow, and paths that look like
credentials. `ssh_run` runs anything, exactly as written.

- **Who logs in**: root on pve, pve2, tower, datacron, pitdroid,
  codecylinder and gonkdroid, and jdreier on holocron. These are the same
  accounts Claude threads use. On pve, pve2 and Tower the key was added to
  root's `authorized_keys` by hand. The other hosts get it from nix_dots_2
  `modules/hermes-ssh-key.nix`. Every host accepts the key only from
  `10.0.4.0/24`, the node network a pod's LAN traffic leaves from.
- **Host keys are pinned** in the ConfigMap. A changed host key fails.
- **Network**: only Hermes may call ssh-mcp, and ssh-mcp may reach only the
  eight addresses on port 22 (`network-policies/ssh-mcp.yaml`). The terminal
  sandbox has neither the key nor a route to port 22.
- **Rules** are in the `server-ssh` skill: NixOS changes go through a
  nix_dots_2 PR, nothing that writes to Tower, never touch 1Password Connect
  on codecylinder, and holocron is read-only unless James asked.

# Talos (read-only)

Hermes runs `talosctl` (built into the image, v1.13.12) with a talosconfig
that Talos mints for the `talos.dev` ServiceAccount `hermes-talos`
(`talos-serviceaccount.yaml`): role `os:reader` only, so Talos refuses every
write. The Secret is mounted `optional` at `/var/run/secrets/talos.dev` in
the terminal sandbox (the agent pod until 2026-12-28), with `TALOSCONFIG`
set. The endpoint is `talos.default:50000` (control-plane apid);
CiliumNetworkPolicy `allow-talos-api-egress` allows it by entity. It needs
`live-talos-api-access-hermes.yaml` applied to the three control-plane nodes
by James (`matchbox/talos-machineconfigs/commands.md` step 2b); until then
the Secret doesn't exist and talosctl has no config.

# GitOps fixes

Hermes proposes manifest fixes as branch + PR on
`JamesAtIntegratnIO/gitops_homelab_2_0`, through its own GitHub MCP server,
`github-mcp-hermes` in `mcp-system` (port 8083, no HTTPRoute, ingress from
Hermes only). James merges. The `gitops-fix` skill carries the repo's rules
(never `main`, no secrets, pinned images, Kargo pin layout, both NetworkPolicy
halves).[^github-mcp][^skills]

- **The token never enters the Hermes pod.** The shared `github-mcp` runs in
  `http` mode, which takes the token from each client request; Hermes would
  have had to hold it, and its terminal (same uid) could read it.
  `github-mcp-hermes` runs the server in `stdio` mode with the token in its own
  environment, served over streamable HTTP by supergateway. The binary comes
  from the pinned `github-mcp-server` image as an image volume (it is
  distroless).
- **Tools are cut on the server**: toolsets `repos,pull_requests,issues,actions`
  with `--exclude-tools` for delete, repo create/fork, reviews, every
  issue/comment write and workflow trigger. Since 2026-11-08 Hermes has two
  entries on it: `github` (`trust: full`: reads, issue/CI reads,
  create_branch, create_pull_request, update_pull_request,
  update_pull_request_branch and, since James asked for Hermes to fix and
  merge Kargo bump PRs without approval, merge_pull_request) needs no
  approval; `githubwrite` (`trust: untrusted`: create_or_update_file,
  push_files) asks James on every call. The `gitops-fix` skill's "Merging" section sets the
  rules: only when asked, gate green on the reviewed head sha, squash, one
  at a time.
- **Token**: 1Password item `hermes-agent`, field `GITHUB_TOKEN` (added
  2026-11-08): a fine-grained PAT on James's own account, which is an admin.
  The Hermes pod's ExternalSecret maps only the Anthropic and API-server keys
  from that item, so the token stays in `github-mcp-hermes`. The `main`
  ruleset (required `addons-gate`, no force-push or deletion) has no
  pull-request rule and lets the Admin role bypass it, so
  `create_or_update_file`/`push_files` could name `main` as the branch. What
  stops that today is per-call approval (`trust: untrusted`) and the
  `gitops-fix` skill. A "require a pull request" rule without the Admin
  bypass, or a non-admin bot account, would make it GitHub's guard.
- Hermes strips `GITHUB_TOKEN`/`GH_TOKEN` from every terminal command by
  design, so git with a token in the Hermes pod was never the route.

# Inside the media vcluster

The host's kubernetes-mcp sees vcluster-media only as synced pods
(`<pod>-x-media-x-vcluster-media`). Hermes's `kubemedia` server is a second
kubernetes-mcp-server running **inside** the vcluster (added 2026-11-08),
deployed by the vcluster's own ArgoCD from
`workloads/vcluster-media/addons/kubernetes-mcp`, so its in-cluster
ServiceAccount token is a vcluster token. Since 2026-12-28 it is bound to the
vcluster's `cluster-admin` (like `admin@media-cluster`), Secret values denied
in the server config, with the same split as the host: `kubemedia` (reads,
apply, scale, pod delete) unattended, `kubemediagated` (`resources_delete`,
`pods_exec`) asks. The only kubeconfig the host holds for the vcluster
(`vc-vcluster-media`) is also cluster-admin, but it never leaves the host: the server uses its own in-vcluster token. Hermes calls
the synced Service `kubernetes-mcp-x-media-x-vcluster-media.vcluster-media:8080`
(egress `allow-vcluster-media-mcp-egress`, ingress
`allow-hermes-kubernetes-mcp-ingress`). Its image is on the `kubernetes-mcp`
Kargo target (key `extraObjects.0...image`, so the Deployment stays the first
extraObject).

# Inside the media apps

Hermes works inside Sonarr, Radarr, Bazarr, SABnzbd and Jellyfin, not only on
their manifests, through `arr-mcp` (github.com/bardesss/arr-mcp v1.73.0) in
`mcp-system` (Hermes's `mcp_servers.arr`, port 6060, no HTTPRoute, ingress from
Hermes only; added 2026-11-08). Chosen over the other arr MCP servers on
GitHub for activity, coverage of our whole stack (Bazarr and SABnzbd
included), a multi-arch image and `readOnlyHint` on every read tool.[^arr-mcp][^arr-mcp-upstream]

- **Writes are gated three times.** arr-mcp grants `safe_write` (search, grab,
  monitor, rescan, retry, pause, subtitle search, profile change) on the four
  arr apps and `destructive` nowhere; Jellyfin is read-only. Hermes's token is
  tier `write`, which caps it below `destructive` whatever the file says.
  Every write is a preview, then a confirm with the preview's token, audited to
  `audit.db`; under `trust: untrusted` that is two approvals in Hermes per
  write. `tools.include` lists the 18 reads and 10 safe writes Hermes uses.
- **Config is git's.** arr-mcp reads only `/config/config.yaml`, with no env
  substitution, so ExternalSecret `arr-mcp-config` renders the whole file from
  1Password `homepage-secret` (the apps' keys) and `arr-mcp` (`MCP_TOKEN`,
  written only as its sha256; `UI_PASSWORD_HASH`, so the config UI starts
  claimed instead of handing itself to the first visitor). An init container
  copies it onto the PVC at every start; changes made in the UI last until the
  next restart.
- **Runs on the Pi** beside Hermes, on `local-nvme` (1 Gi, its SQLite audit,
  log and session files). Not Tower NFS: Bazarr's SQLite corrupted there.
- **The token is in the Hermes pod** (`ARR_MCP_TOKEN`, Secret
  `hermes-arr-mcp`), because Hermes sends it as a header. Until the terminal
  moved to its own pod (2026-12-28) the terminal could read it and call
  arr-mcp directly; the server's own limits (no destructive tier, preview +
  confirm) hold either way.
- **House rules** are the `media-house-rules` skill: TV max 1080p (replace,
  never delete first), no bulk writes (Tower), OpenSubtitles' 1,000/day
  shared with Jellyfin, the anime-specials numbering gap.
- To look at the config UI: `kubectl --context admin@the-cluster -n mcp-system
  port-forward svc/arr-mcp 6060`, sign in as `admin` with `arr-mcp` field `password`.

[^manifests]: Hermes addon manifests
[^policies]: Hermes namespace and network policies
[^upstream-docker]: Hermes Agent Docker guide (v0.23.0)
[^mcp-policies]: mcp-system network policies
[^mcp-doc]: In-cluster MCP servers
[^skills]: Hermes cluster skills
[^github-mcp]: github-mcp-hermes
[^backup]: Hermes nightly backup CronJob
[^cq-backup]: cq-server nightly backup CronJob
[^arr-mcp]: arr-mcp config and ExternalSecret
[^arr-mcp-upstream]: bardesss/arr-mcp v1.73.0
[^image]: Hermes derived image Dockerfile

# Mechanic (Claude)

Claude is Hermes's mechanic (2026-11-26, after Zack Proser's "mechanic
agent" pattern): Hermes cannot see its own buffers, defaults and broken
skills, so Claude reads them from outside and fixes Hermes by PR. The repo
skill `.claude/skills/hermes-mechanic` holds the runbook and a read-only
`collect.sh` (pods, rollouts, `gateway_state.json`, an `agent.log` digest,
state.db, settings against upstream defaults, `hermes doctor --live`). It
needs cluster access, so it runs on holocron. A scheduled Claude task runs
it weekly; `platform.hermes` alerts are the other trigger. Cluster problems
stay Hermes's job: the mechanic fixes Hermes, not the cluster.

Since 2026-12-13 the descheduler's `LowNodeUtilization` pass skips
`mcp-system`. Hermes keeps an MCP session open to each tool server, so an
eviction shows up as a keepalive failure and a reconnect. Before the change,
argocd-mcp, argocd-mcp-ops and grafana-mcp landed back on the over-target Pi 4
talos-pi4-2 after each eviction and were evicted again every 30 minutes. In the
week to 2026-12-13 that meant 98 to 148 pods per server and 210 keepalive
failures. Taint, affinity and restart evictions still apply there.

# Tuning

Applied 2026-11-07 from the third-party optimization guide, which targets
v0.21.4, with every key checked against v0.23.0's built-in defaults first.[^optimization-guide]

- **Cost**: the side tasks (compression, titles, background review, approval
  classifier, curator, goal judge) run on `claude-haiku-5-5` instead of the main
  Sonnet model. `tts` is disabled, at most 4 concurrent subagents, and
  exact-repeat tool loops hard-stop. Since 2026-11-08 a run stops at 60 model
  turns (`agent.max_turns`), with a one-time warning to the model at 80%
  (`agent.budget_warning_ratio: 0.8`), and `prompt_caching.cache_ttl` is
  `auto` (1-hour cache for chats, 5-minute for cron, API and subagents).
- **One-shot runs skip every approval.** `hermes -z` sets
  `HERMES_YOLO_MODE=1` (v0.23.0 `hermes_cli/oneshot.py`), and yolo also skips
  the `trust: untrusted` MCP gate, so a one-shot run can call kubeopsgated and
  GitHub deletes unprompted. The terminal sandbox has the `hermes` CLI too
  (same image) but no API key, config or MCP access, so a nested run there
  can do nothing; `approvals.deny` still blocks `hermes -z`, `--oneshot`, `--yolo`,
  `HERMES_YOLO_MODE`, `hermes config set` and `approvals.mode`. Deny rules
  are fnmatch over shell commands and a Python subprocess gets past them. Cron and `hermes chat -q` keep the
  default `deny` for unattended approvals.
- **Security**: smart approvals with a deny list (`sudo`, piping `curl`/`wget`
  to a shell, `dd` to devices, force-push, `authorized_keys`, `kubectl`), no
  private URLs, secret redaction, no runtime pip installs, internal hosts on the
  website blocklist, agent-written skills scanned, no borrowed external logins,
  no vault CLIs. The guide's `terminal.backend: docker` is impossible in a pod;
  `hermes-sandbox` over SSH is the equivalent (see Terminal sandbox).
- **Ops**: sessions are pruned after 90 days, `/dev/shm` is a 1 Gi memory
  volume for Chromium, and a liveness probe on `/health` restarts a wedged
  gateway. `config.yaml` carries `_config_version` (60 on v1.0.8), so Hermes
  no longer re-runs every migration from schema 0 at each boot; bump it with
  the image.
- **Restarts drain** (2026-11-26): `agent.restart_drain_timeout: 60` lets a
  running turn finish for up to 60 s when the pod stops. The upstream default
  0 interrupted turns at once (2 cut off by one of six rollouts on
  2026-11-24). s6-overlay's shutdown waits only 3 s by default, so
  `S6_SERVICES_GRACETIME`/`S6_KILL_GRACETIME` are 75 s and the pod's
  `terminationGracePeriodSeconds` is 100.
- **Logs**: Hermes logs to `/opt/data/logs/agent.log` (5 MB x 3 rotations,
  about 8 days), not stdout. The native sidecar `agent-log` (busybox
  `tail -F`, read-only, uid 10000) copies it to stdout, so it is in Loki as
  `{namespace="hermes", container="agent-log"}`.
- **Monitoring**: Hermes has no Prometheus endpoint; its gateway-health export
  is OTLP push only and is not wired up. Alert `HermesGatewayDown` (platform
  alerts, group `platform.hermes`) uses kube-state-metrics instead. promtail
  counts five kinds of agent.log line (`promtail_custom_hermes_*`: ERROR lines,
  MCP keepalive failures, the MCP circuit breaker, turns cut off by a restart,
  and `skill_manage` writes refused on the git skills) for
  `HermesErrorBurst`, `HermesMcpServerFlapping`, `HermesMcpCircuitOpen`,
  `HermesTurnsInterrupted` and `HermesSkillWriteDenied`. There is no
  cron-health signal without OTLP (and no Hermes cron jobs exist).
- **Git skills are read-only** to `skill_manage`, and its background review
  fork does not load `skill-improve`, so on 2026-11-24/25 it tried 9 times to
  patch git skills and hit `Permission denied`. SOUL.md, which every fork
  reads, now carries the rule: git skills change only by a skill-improve PR.
- **Not used**: `security.tirith_fail_open` does not exist in v0.23.0.
  Delegation and cron stay on the main model.

[^optimization-guide]: OnlyTerp hermes-optimization-guide (pinned to Hermes v0.21.4)
[^design-skill]: integratn-design skill (source; generated into design-skill.yaml)
