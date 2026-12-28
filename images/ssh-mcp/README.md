# ssh-mcp

SSH to James's servers for Hermes Agent, split so that Hermes can give each half
its own trust level (James, 2026-12-28):

| Tool | Hermes entry | What it does |
|---|---|---|
| `list_hosts` | `servers` (trust full) | the servers and what each one is |
| `ssh_read` | `servers` (trust full) | one read-only command from an allow-list, no shell syntax |
| `ssh_run` | `serversgated` (trust untrusted) | any command; James approves each call |

The allow-list and its reasoning are in `server.py`. Deployed as
`addons/cluster-roles/control-plane/addons/mcp-system/ssh-mcp.yaml`.
Bump the tag in `.github/workflows/build-ssh-mcp-image.yaml` with every change
to `server.py`, then pin the new digest.
