# terrakube

[Terrakube](https://terrakube.io) runs OpenTofu for
`IntegratnIO/infrastructure`, so applies happen in the cluster instead of on a
laptop with a 1Password desktop prompt per run. Added 2026-12-28.

| | |
|---|---|
| UI | https://terrakube.cluster.integratn.tech (LAN only) |
| API, `tofu login`, `cloud {}` host | `terrakube-api.cluster.integratn.tech` |
| Sign-in | authentik → Dex → Terrakube. `authentik Admins` only; that group is Terrakube's admin group |
| Chart | `terrakube` 4.7.20 from charts.terrakube.io, Terrakube 2.34.3, images digest-pinned |
| Database | datacron Postgres `10.0.3.1`, database and role `terrakube` |
| State, plans, logs | Cloudflare R2 bucket `integratn-terrakube` (account IntegratnIO), off-site |
| Queue | the chart's Valkey, in memory |

| File | What it is |
|---|---|
| `../terrakube/values.yaml` | chart values: Dex, R2, executor environment, routes |
| `secrets.yaml` | every Secret the pods read (ExternalSecrets, generators, two create-only PushSecrets) |
| `routes.yaml` | the http→https redirect and the API's upload-size policy (the https routes are the chart's) |
| `../network-policies/terrakube.yaml` | the namespace and its NetworkPolicies, including the gateway's egress half |
| `../coredns/configmap.yaml` | `rewrite` for `terrakube-api.cluster.integratn.tech`, so pods reach the API's public name |
| `clusters/the-cluster/addons/authentik/authentik-blueprints-terrakube.yaml` | the authentik provider and application Dex signs in with |

## How a workspace gets its secrets

OpenTofu runs as a child process of the executor and inherits its
environment. The executor has `OP_CONNECT_HOST=https://connect.integratn.tech`
and `OP_CONNECT_TOKEN` (from the 1Password item `terrakube-op-connect`), so a
plain `provider "onepassword" {}` reads 1Password through Connect: no desktop
app, no `OP_ACCOUNT`, no change to the `.tf` files, no secret copied into
Terrakube variables. That token is **read-only** on the vault `homelab`; it
is not External Secrets' token, which can write.

The executor's own secrets (R2 keys, signing keys) are mounted as files the
executor reads at start and then deletes (`emptyDirSecret`), so OpenTofu
cannot read those.

An ephemeral executor Job (below) cannot be given environment variables, so
it gets `terrakube-op-connect` as files with the rest of its Secrets, and the
executor image's entrypoint reads `OP_CONNECT_HOST` and `OP_CONNECT_TOKEN`
into the environment before the executor starts and shreds the files
(`images/terrakube-executor`). The token is never a Terrakube variable.

## Ephemeral executors: one Kubernetes Job per run

A run inside the executor Deployment dies with that pod, so a rollout in the
middle of an apply kills the apply. With ephemeral execution the API starts a
Job for each step (plan, apply) from the same executor image, and nothing
restarts it. `api.ephemeralExecution` in `terrakube/values.yaml` sets the
chart side: RBAC for the API, the image, the Secrets, `backoffLimit` 0 (a
retried pod would run an apply twice), a one-hour deadline, and 15 minutes
before a finished Job is deleted.

Terrakube 2.34.3 reads the rest from Terrakube **variables** (category ENV),
on a workspace or as organization global variables. They also reach
OpenTofu's environment, which is harmless. None of them is secret:

| Variable | Value | Why |
| --- | --- | --- |
| `TERRAKUBE_ENABLE_EPHEMERAL_EXECUTOR` | `true` | switches the workspace to Jobs |
| `EPHEMERAL_CONFIG_ENVFROM_CONFIG_MAP` | `terrakube-executor-config` | the executor's settings (API URL, R2 bucket, Valkey) |
| `EPHEMERAL_CONFIG_LABELS` | `app.kubernetes.io/component=terrakube-ephemeral-executor` | the network policies select on it |
| `EPHEMERAL_CONFIG_SERVICE_ACCOUNT` | `terrakube-ephemeral-executor` | no Kubernetes token in a pod that runs PR code |
| `EPHEMERAL_CPU_REQUEST` | `100m` | |
| `EPHEMERAL_MEMORY_REQUEST` | `768Mi` | same as the Deployment |
| `EPHEMERAL_MEMORY_LIMIT` | `2Gi` | same as the Deployment |

A workspace without `TERRAKUBE_ENABLE_EPHEMERAL_EXECUTOR` still runs in the
Deployment. Watch a run with
`kubectl --context admin@the-cluster -n terrakube get jobs -l terrakube.io/workspace=<id>`.
Two things will not work: the label must not be `terrakube-executor` (the
Deployment's Service would send the API's calls to the Job), and an
ephemeral pod is not restarted on failure, so a node going away mid-apply
still fails that run, but it is the only thing that does.

## Before merging

Merging is the deploy; the API migrates its database on start and crashloops
until these exist. Nothing else is affected meanwhile.

1. **Database.** nix_dots_2 `hosts/datacron/postgresql.nix`: role and database
   `terrakube`. Deploy datacron.
2. **Role password.** The PushSecret here creates `generated-terrakube-db`
   (fields `username`, `password`) on the first sync. Then, on datacron:
   `ALTER ROLE terrakube PASSWORD '<password from that item>';`
3. **`terrakube-r2`**, fields `access-key-id`, `secret-access-key`: an R2 API
   token with Object Read & Write on `integratn-terrakube` only.
4. **`terrakube-op-connect`**, field `token`:
   `op connect token create terrakube-executor --server <Connect server> --vault homelab,r`

`generated-terrakube-oidc` (Dex's client at authentik) needs nothing: the
PushSecret creates it, authentik and Dex both read it back. authentik applies
its blueprint on its own timer (up to an hour).

## First run

1. Sign in at the UI. Create organization `integratn`, and in it a team named
   `authentik Admins` with every permission.
2. **VCS provider**: a GitHub App on the IntegratnIO organization
   (Settings → VCS Providers → GitHub App in Terrakube; permissions Contents
   read, Commit statuses read/write, Pull requests read/write, Webhooks
   read/write), installed on `infrastructure` only. Its private key goes into
   the Terrakube UI, not into git or 1Password.
3. **Workspace** `sites`: VCS, repository `IntegratnIO/infrastructure`, folder
   `/sites`, branch `main`, IaC OpenTofu, version as `sites/versions.tf`
   requires.
4. **State.** The workspace starts empty. Move the GCS state in with the
   infrastructure repo's own steps (`sites/README.md`); never let a first plan
   run against an empty state, it would try to create everything.

## Running it

- `kubectl --context admin@the-cluster -n terrakube logs deploy/terrakube-api`:
  database, Dex and R2 errors show here.
- `kubectl --context admin@the-cluster -n terrakube logs deploy/terrakube-executor`:
  a job that fails before OpenTofu starts (clone, tool download).
- A job that cannot read 1Password: check the `terrakube-op-connect`
  ExternalSecret, then that the executor pod is newer than the token (Reloader
  restarts it on a change).

## Not done yet

- **PR plans and comments.** GitHub has to reach the API's webhook endpoint.
  2.34.3 builds webhook URLs from the API hostname, which is LAN only;
  2.35 adds `TerrakubeWebhookPublicUrl`, which lets only `/webhook/` go out
  through the Cloudflare tunnel. Until then runs are started from the UI.
- **Kargo tracking** of the chart and images.
- **OKF.** `docs/okf/addons/addon-inventory.md` entry.
