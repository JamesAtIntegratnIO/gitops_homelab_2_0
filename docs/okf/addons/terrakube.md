---
type: Workload
title: Terrakube
description: Terrakube on the-cluster runs OpenTofu for IntegratnIO/infrastructure, with authentik sign-in via Dex, state in Cloudflare R2 and 1Password read through a read-only Connect token.
tags: [terrakube, opentofu, infrastructure, 1password]
status: active
generated: { by: claude-code, at: 2026-12-29T03:30:00Z }
stale_after: 2027-03-28
sources:
  - id: values
    resource: ../../../addons/cluster-roles/control-plane/addons/terrakube/values.yaml
    title: Terrakube chart values
  - id: extras
    resource: ../../../addons/cluster-roles/control-plane/addons/terrakube-extras/README.md
    title: Terrakube secrets, routes and runbook
  - id: policies
    resource: ../../../addons/cluster-roles/control-plane/addons/network-policies/terrakube.yaml
    title: Terrakube namespace and network policies
  - id: blueprint
    resource: ../../../addons/clusters/the-cluster/addons/authentik/authentik-blueprints-terrakube.yaml
    title: authentik provider for Terrakube's Dex
---

# Terrakube

Terrakube replaces `tofu apply` on James's Mac for `IntegratnIO/infrastructure`.
Added 2026-12-28 (chart 4.7.20, Terrakube 2.34.3). LAN only.

- **UI** `terrakube.cluster.integratn.tech`; **API** `terrakube-api.cluster.integratn.tech`
  (also Dex at `/dex`, and the host for `tofu login` and `cloud {}` blocks).
- **Sign-in**: authentik → Dex (chart subchart, memory storage) → Terrakube.
  Only `authentik Admins`, which is also Terrakube's admin group.
- **Storage**: Postgres on datacron (`terrakube`), Cloudflare R2 bucket
  `integratn-terrakube` for state, plans and logs, Valkey in memory.
- **1Password in workspaces**: the executor carries `OP_CONNECT_HOST` and a
  read-only `OP_CONNECT_TOKEN` (item `terrakube-op-connect`); OpenTofu inherits
  the executor's environment, so `provider "onepassword" {}` works unchanged.
- **In-pod name**: CoreDNS rewrites `terrakube-api.cluster.integratn.tech` to the
  gateway Service, like `auth.cluster.integratn.tech`; the gateway VIP does not
  hairpin from pods. Dex's issuer and the HTTP state backend URL use that name.

## What runs there

Organization `integratn`, team `authentik Admins` (every permission). The VCS
provider is the GitHub App `terrakube-integratn` (connection STANDALONE, client
id = the App ID). It stays `PENDING` in the UI: in 2.34.3 only the OAuth
callback flips that, and a GitHub App is used through installation tokens
per repository. The app is public so it could be installed on James's
personal account as well as IntegratnIO.

| Project | Workspace | Repo / folder | Tool |
|---|---|---|---|
| infrastructure | `sites`, `dns`, `github-organization` | IntegratnIO/infrastructure `/<name>` | OpenTofu 1.13.11 |
| mexican-train | `mexican-train` | JamesAtIntegratnIO/mexican-train `/terraform` | Terraform 1.15.8 |
| specmarshal-registry | `worker-production` | IntegratnIO/specmarshal-registry `/terraform/worker/production` | OpenTofu 1.13.11 |

Every root reads its token through the 1Password provider (`inra-repo-cloudflare-api-token`,
`github-organization-token`). The states came from GCS / R2 on 2026-12-28; those
copies stay as backups. Terrakube gives an uploaded state a new lineage and
serial 1, so an old copy only goes back with `state push -force`. First real
apply: infrastructure PR 22 (sites, job 12). Out of scope: infrastructure
`bootstrap` (local state, makes the GCS bucket), specmarshal-registry `r2`
(retired) and the registry worker's dev deployment (still GCS, from the Mac).

**specmarshal-registry worker** (production only; commit-pinned runs since
2026-12-29, registry PRs 82–84): the worker ships a Node-built bundle the
executor can't build, so CI builds it and Terrakube fetches it by commit. The
registry action `.github/actions/terrakube-run` builds the bundle in the pinned
sandbox image, uploads it to R2 bucket `specmarshal-registry-bundles` at
`<commit>/index.js` (30-day expiry), and creates a Terrakube job through the API
with `overrideBranch` and `commitId`. The executor checks out that commit and
writes `commitHash.info` at the clone root. The `production` root reads it and
fetches the bundle with the `aws` provider against R2, so the run records the
real commit. `terrakube-plan.yml` plans each PR (template Plan) and posts a plan
fingerprint. `terrakube-apply.yml` runs on the push to main from the merge button
(template "PR merge apply"), and approves the job only if its plan fingerprint
matches the one posted for the PR head. Otherwise the job waits for a person.
A UI-started run of a commit with no uploaded bundle has nothing to deploy.
Tokens: account token `specmarshal-registry Cloudflare API token` (1Password homelab,
section `tofu`, field `api_token`) deploys. Account token `specmarshal-registry
bundle upload` (R2 object edit on the bundles bucket only; item of the same
name, section `tofu`, and repo secrets `R2_BUNDLES_*`) uploads and reads
bundles. State came from GCS `specmarshal-registry/worker-production` (serial
11, kept as backup). First commit-pinned apply: job 63, commit 777fcb6.

## OPA policy sets

Terrakube's native policy sets (2.34.0+) check every plan, UI and CLI-driven
alike, before apply. The Rego lives in `IntegratnIO/infrastructure`
`policies/` (bundles `guardrails`, `change-safety`, `cloudflare-baseline`,
`github-baseline`, with tests); the sets are global in org `integratn`.
James chose (2026-12-29): guardrails hard_mandatory, change-safety
soft_mandatory (override team `authentik Admins`), both baselines advisory.

- The executor runs `opa` from `~/.terrakube/bin/opa/<version>/linux_<arch>/`
  and downloads it only when missing. Our executor image
  (`images/terrakube-executor`) has 1.20.2 there already, because on a fresh
  pod the parallel first download races and the sets that lose fail with
  "Text file busy". It replaced an init container, which an ephemeral Job
  cannot have.
- A set whose `opa` cannot run is logged as `[ERROR] Failed to run OPA binary`
  and skipped: the plan still passes. A set whose repo cannot be cloned counts
  as a hard violation at any level.
- Shadow enforcement reports 0 on an advisory set (upstream: advisory relabels
  every violation as a warning before the shadow count).
- Re-check a workspace's last plan without running tofu:
  `POST /policy/v1/organization/<org>/workspace/<ws>/evaluation`. A nightly job
  (02:00) does that for every workspace.

## First install gotcha

The authentik worker can start before `authentik-terrakube-oidc` exists. The
env reference is optional, so the blueprint then fails with null client
credentials and Dex crash-loops on a 404. One `rollout restart
deploy/authentik-worker` fixes it.

## API direct memory

The API image's Paketo memory calculator caps Netty's direct memory at 10 MiB
unless told otherwise. Reading the executor's `202 Accepted` reply then fails
with `OutOfDirectMemoryError`, and the API takes that as a failed dispatch. It
marks the job failed and cancels the pending steps, while the executor still
runs the step it was sent. A one-step plan looks fine; a plan, approval, apply
job ("PR merge apply") ends `failed` right after its plan, with the approval
step marked failed and nobody having rejected it (jobs 59 and 60, 2026-12-29).
The step's name is overwritten with "Error sending to executor: … 202
Accepted". `JAVA_TOOL_OPTIONS=-XX:MaxDirectMemorySize=64m` on the API fixes it.

## Ephemeral executors

An executor rollout at 02:27 on 2026-12-29 killed registry job 70 mid-plan:
a run in the executor Deployment dies with its pod, and the chart offers no
grace period or preStop hook. James chose ephemeral executors: the API starts
one Kubernetes Job per step, from the same image, and a rollout no longer
touches a running apply. It is switched on per workspace by Terrakube
variables (`TERRAKUBE_ENABLE_EPHEMERAL_EXECUTOR` and the `EPHEMERAL_CONFIG_*`
set, listed in the extras README), because 2.34.3 ignores the chart's
`configMapName` and `podAnnotations`. The Job gets its Secrets only as files,
so the image's entrypoint lifts `OP_CONNECT_HOST`/`OP_CONNECT_TOKEN` into the
environment for OpenTofu. `backoffLimit` is 0 through an env var, because the
chart drops a falsy value and Kubernetes would otherwise retry an apply six
times.

## Known limits

- No webhook-driven PR plans: 2.34.3 builds webhook URLs from the private
  API hostname. PR plans and merge-triggered applies run from GitHub Actions on
  the homelab runners instead, through Terrakube's job API (IntegratnIO/infrastructure
  README, "Plans and applies from pull requests").
- Dex in memory: a Dex restart signs everyone out.
- One executor replica, one job at a time, for workspaces that are not yet ephemeral.
