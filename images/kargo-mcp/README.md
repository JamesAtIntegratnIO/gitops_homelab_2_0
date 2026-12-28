# kargo-mcp

Kargo for Hermes Agent, through Kargo's own API server, so a Promotion is
created the way the `kargo` CLI and the UI create one (2026-12-28: a Promotion
written by server-side apply through kubernetes-mcp was stored under the wrong
name and blocked its Stage).

| Tool | Hermes entry | What it does |
|---|---|---|
| `stage_status` | `kargo` (trust full) | a Stage's current Freight, last Promotion and conditions |
| `available_freight` | `kargo` (trust full) | Freight the Stage may take, newest first |
| `promote` | `kargo` (trust full) | promote one Freight to one Stage; refuses an older Freight than the Stage has |

Authenticates with the pod's own ServiceAccount token; ClusterRole `kargo-mcp`
is all it can do. Deployed as
`addons/cluster-roles/control-plane/addons/mcp-system/kargo-mcp.yaml`.
Bump the tag in `.github/workflows/build-kargo-mcp-image.yaml` with every change
to `server.py`, then pin the new digest.
