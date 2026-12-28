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
