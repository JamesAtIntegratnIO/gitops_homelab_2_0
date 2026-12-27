# CLAUDE.md

Guidance for Claude Code (and any coding agent) working in this repository.

This file is the **operating manual**: how to work here, what will bite you, and
where the real information lives. It deliberately does not restate the
architecture — [AGENTS.md](AGENTS.md) already does that in depth.

## What this repo is

A self-service internal developer platform on bare metal: Talos Linux →
Kubernetes 1.36 → ArgoCD → Kratix promises → vclusters. One physical cluster,
`the-cluster` (API VIP `https://10.0.4.100:6443`, kube context
`admin@the-cluster`), and one tenant vcluster, `vcluster-media`.

**ArgoCD reconciles from `origin/main`.** A commit on a branch changes nothing in
the cluster until it lands on main. Plan verification accordingly.

## Read order

| When | Read |
|---|---|
| First time in the repo | [README.md](README.md) → [AGENTS.md](AGENTS.md) |
| Anything about the live cluster | [docs/okf/](docs/okf/index.md) — the knowledge bundle |
| Before touching a broken thing | [docs/okf/cluster/known-issues.md](docs/okf/cluster/known-issues.md) |
| Addons / ApplicationSets | [docs/addons.md](docs/addons.md), [addons/README.md](addons/README.md) |
| Kratix promises | [docs/promises.md](docs/promises.md) |
| MCP servers | [docs/mcp.md](docs/mcp.md) |
| Image / chart version pins, Kargo | [docs/kargo.md](docs/kargo.md) |
| The gate on PRs, Bosun triage | [docs/delivery.md](docs/delivery.md) |
| Runbooks, backup + restore | [docs/operations.md](docs/operations.md), [docs/game-day.md](docs/game-day.md), [docs/okf/platform/backups.md](docs/okf/platform/backups.md) |

`docs/` is the hand-written deep-dive documentation. `docs/okf/` is the
[OKF](https://github.com/GoogleCloudPlatform/knowledge-catalog) knowledge bundle
— concept-per-file, with provenance and freshness dates, covering both the repo
and the *live* cluster. When the two disagree, the OKF bundle is usually newer.

## Non-negotiables

1. **No `kind: Secret` anywhere near `promises/`.** The Kratix state repo
   (`kratix-platform-state`) is **public**. Use `ExternalSecret` against the
   `onepassword-store` `ClusterSecretStore`. Enforced by
   [.githooks/pre-commit](.githooks/pre-commit) and the
   `validate-promises` GitHub Action.
2. **Git is the source of truth.** Fix things with commits that ArgoCD
   reconciles. Direct `kubectl` mutation is reserved for orphans — resources
   nothing in git manages any more — and you say so explicitly when you do it.
3. **Never push to `main`.** Push a branch and hand the merge to James. The repo
   is otherwise trunk-based and single-committer. The one sanctioned exception
   is Kargo, which merges its own version-bump PRs under the per-target policy
   in [kargo-projects/values.yaml](addons/cluster-roles/control-plane/addons/kargo-projects/values.yaml)
   — see [docs/kargo.md](docs/kargo.md).
4. **Never read or print `secrets.env`.** It is gitignored and contains live
   credentials.
5. **Gateway API, not Ingress.** HTTPRoute everywhere.
6. Small, focused, conventional commits scoped like the existing history
   (`fix(mcp-system): ...`, `docs(okf): ...`).

## Environment

Tooling comes from the Nix flake ([flake.nix](flake.nix)) — `kubectl`, `helm`,
`argocd`, `tofu`, `talosctl`, `k9s`, `kubecm`, `yq`, and the `hctl` CLI. `direnv`
loads it via [.envrc](.envrc).

```bash
nix develop
```

**Gotchas when running as an agent:**

- These tools are **not on the default PATH**. In an agent worktree under
  `.claude/worktrees/*` there is no `secrets.env`, so `nix develop` either warns
  or stalls building `hctl`. The escape hatch:
  ```bash
  source .claude/skills/homelab-toolchain/scripts/tools.sh   # $KUBECTL $HELM $JQ $YQ ...
  ```
  Do **not** hand-roll it as `ls -d /nix/store/*-<pkg>-*/bin/<exe> | sort -V |
  tail -1`: `sort -V` on a full store path sorts by the *hash*, so that returns
  an arbitrary build, which can be outside the supported kubectl skew. `tools.sh` sorts on the version field
  and pins kubectl to the server minor. The bare `*-yq-*` glob is ambiguous the
  same way: it also matches `python3.13-yq`, a different tool with jq syntax.
- The Bash tool runs **zsh** on macOS: unquoted `$var` does not word-split (use
  `${=var}`), and there is no `timeout` binary.
- `~/.talos/config` on this workstation works (context `admin@the-cluster`).
  Machine config changes still bypass GitOps, so say so when you make one. Runbooks
  and scripts live in [matchbox/talos-machineconfigs/](matchbox/talos-machineconfigs/).
- Merging a kubeconfig? Use `kubecm add -cf <file> --context-name admin@<cluster>`
  from the flake. The `-c/--cover` flag is required in non-TTY sessions.

## Repository map (short)

```
addons/       ArgoCD addon definitions -> ApplicationSets
  charts/application-sets/   the factory chart
  environments/ cluster-roles/ clusters/   value layers, in precedence order
platform/     Kratix ResourceRequests (vclusters, http-services)
promises/     Kratix Promise definitions + Go pipelines (_shared/kratixutil)
workloads/    apps deployed *inside* vclusters
terraform/    the one imperative bootstrap step (ArgoCD + Cloudflare DNS)
matchbox/     PXE/Talos machine configs
cli/          hctl (Go, Cobra + Bubbletea)
images/       container image sources (kubectl, git-indexer, status reconciler)
docs/         deep-dive docs + docs/okf/ knowledge bundle
```

Addon value files resolve `environments/{env}` → `cluster-roles/{role}` →
`clusters/{name}`, and **by chart name, not addon key**.

## Traps that have already caused incidents

- **Addon targeting leaks into vclusters.** Two independent mechanisms:
  (1) value folders resolve by `chartName`, so `cert-manager-vcluster` reads the
  *host* `cert-manager/values.yaml` unless you set `valuesFolderName`;
  (2) several production-layer addons (`kyverno`, `external-secrets`) have no
  `cluster_role` exclusion and therefore target every production cluster,
  vclusters included. After any addon change, render both bootstraps and diff
  which clusters each app targets — do not reason from the addon definition alone.
- **The Kyverno `generate-default-deny-netpol` GeneratingPolicy owns every
  namespace's `default-deny-all` NetworkPolicy** with `synchronize` on. It has
  `orphanDownstreamOnPolicyDelete` and `generateExisting` on; drop either and
  deleting or replacing the policy can cascade-delete every default-deny with
  nothing to regenerate them. Nothing else may render `default-deny-all`.
- **Kyverno 1.20 runs CEL policy types only** (`policies.kyverno.io`). Before
  merging a new or changed policy, `kubectl apply --dry-run=server` it: that
  compiles it in Kyverno's policy webhook. It does not run a mutation, and a
  broken MutatingPolicy denied every new pod on 2026-11-26 — use JSONPatch for
  atomic lists, `dyn()` for mixed-type maps, `failurePolicy: Ignore` on
  mutations. See [security posture](docs/okf/platform/security-posture.md).
- **etcd is I/O-starved.** All three nodes put `/var/lib/etcd` on the same disk
  as the OS and containerd. Leader-elected controllers drop their leases
  (`leaderelection lost`) for no local reason. Suspect this before you suspect
  the controller.
- **Pin images.** An unpinned `:latest` in `mcp-system` silently jumped
  grafana-mcp 0.14.0 → 1.1.0 on a rollout. Everything is digest-pinned now; keep
  it that way. And never point a *liveness* probe at an external dependency.
- **A new service behind the gateway needs *two* NetworkPolicy halves.** The
  service's namespace must admit `nginx-gateway`, *and* the gateway data
  plane's egress allow-list in
  [network-policies/nginx-gateway.yaml](addons/cluster-roles/control-plane/addons/network-policies/nginx-gateway.yaml)
  must name the new namespace/port. Missing the second half looks like a
  hang with zero bytes, not an error — Kargo's UI shipped that way.
- **`allow-controller-egress` in `network-policies/kargo.yaml` excepts every
  RFC1918 range.** It permits the Kargo controller `0.0.0.0/0:443` *minus*
  10/8, 172.16/12 and 192.168/16 — which is fine for registries and wrong for
  anything in-cluster. A ClusterIP is RFC1918, so a new service the controller
  must reach needs its own explicit rule there. Same for a host on your LAN.
  The symptom is a hang with zero bytes, not an error.
- **Kargo rewrites pinned lines in place.** Every pin it tracks is listed in
  [kargo-projects/values.yaml](addons/cluster-roles/control-plane/addons/kargo-projects/values.yaml).
  A tracked key must stay in the *first* YAML document of its file, stay a
  scalar, and carry no trailing `# comment` — reordering documents, renaming
  the file, or commenting the line breaks the target silently (the promotion
  fails, the pin goes stale). Add new pins to that list; do not let them rot.

## Skills

Task-shaped operating knowledge lives in [.claude/skills/](.claude/skills/).
Load the one that matches what you are about to do — each carries the failure
modes and the check that catches them, and several ship a script.

| Skill | Use when |
|---|---|
| `homelab-toolchain` | before any `kubectl`/`helm`/`argocd`/`yq`/`talosctl` command — resolves the flake tools without `nix develop` |
| `addon-change` | editing anything under `addons/`; renders both bootstraps and diffs which clusters each app targets |
| `kargo-pins` | adding or moving a pin, or a Stage/Promotion/Warehouse that has silently stopped |
| `gate-triage` | reading or acting on the `addons-gate` verdict and Bosun's report on a PR |
| `cluster-triage` | a live symptom — zero-byte hangs, lost leases, stale config, write loops, empty metrics |
| `ship-change` | branch → commit → PR → merge handoff → post-merge verification → OKF update |
| `hermes-mechanic` | keeping Hermes Agent healthy: the scheduled mechanic review, a `platform.hermes` alert, Hermes answering thin/forgetful, a Hermes skill or MCP server broken, before/after a Hermes upgrade |

## Working with the OKF bundle

The bundle at [docs/okf/](docs/okf/index.md) is the platform's long-term memory —
what is actually running, what is broken, and why decisions were made. Skills
`/okf:okf`, `/okf:validate`, `/okf:visualize` operate on it.

After a change that alters reality (a fix that lands, a version bump, a newly
discovered issue):

1. Update the affected concept file(s) — keep `sources`, `generated`, and
   `stale_after` frontmatter honest.
2. Validate:
   ```bash
   /okf:validate docs/okf --strict
   ```

Do not let the bundle drift; a stale bundle is worse than no bundle because it
gets trusted.

**No changelog, no shared append-only files.** There is no `docs/okf/log.md`
(dropped 2026-12-27): every PR appended to the same spot under the same date,
so any two open PRs conflicted. Git history and PR titles are the change
record. Do not recreate it, and do not add another file that every PR appends
to (a dated list, a running table). Put the change in the concept file it is
about. When one concept keeps collecting edits from unrelated PRs, split it
into one page per feature and leave a short pointer behind.

## MCP servers

Two unrelated things share the name. See [docs/mcp.md](docs/mcp.md) for the full
picture.

- **In-cluster (`mcp-system` namespace)** — MCP tool servers behind
  `mcp.cluster.integratn.tech`, for any external MCP client. Managed as the
  `mcp-system` addon in `addons/cluster-roles/control-plane/addons/mcp-system/`.
- **Editor-side** — [.vscode/mcp.json](.vscode/mcp.json) configures MCP servers
  for VS Code/Copilot. It contains hard-coded `/home/boboysdadda/...` paths from
  the original Linux workstation and does **not** work on macOS as written.

Claude Code in this repo does not need either: use `kubectl` and `argocd` from
the flake directly.

## Verifying a change

```bash
# render an addon's ApplicationSet the way ArgoCD will
helm template addons/charts/application-sets -f <values...>

# Kargo Warehouses/Stages from the target list. The live chart is the OCI
# `kargo-pipelines` from the Bosun repo -- the in-tree addons/charts/kargo-projects
# is its DEPRECATED predecessor, and rendering it verifies nothing.
helm template kargo-projects \
  oci://ghcr.io/integratnio/charts/kargo-pipelines --version <defaultVersion> \
  -f addons/cluster-roles/control-plane/addons/kargo-projects/values.yaml

# promise pipelines (Go) -- no tests here, so it is a build gate.
# Keep the `-o /dev/null`: each module is a single main package, so a bare
# `go build ./...` drops a 54MB binary named after the promise into the source
# tree. CI's validate-go job builds the same way.
cd promises/vcluster-orchestrator-v2/workflows/resource/configure && go build -o /dev/null ./...

# CLI (has real tests)
cd cli && go build -o /dev/null . && go test ./...

# status reconciler
cd images/platform-status-reconciler && go test ./...

# what ArgoCD thinks
kubectl -n argocd get applications
argocd app get <name>
```

A change is not verified because it renders. It is verified when it is on
`main`, ArgoCD reports the app `Synced`/`Healthy`, and the thing it was supposed
to fix stopped happening.
