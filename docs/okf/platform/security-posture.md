---
type: Security Posture
title: Security posture
description: Defense-in-depth as actually deployed — Talos hardening, enforced Cilium/NetworkPolicies, Kyverno policies, Trivy scanning, VPA governance; identity and public access have their own pages.
tags: [security, kyverno, cilium, network-policy, trivy, authentik]
status: stable
generated: { by: claude-code/claude-opus-5-5, at: 2027-01-01T19:10:00Z }
stale_after: 2027-02-20
sources:
  - id: live-kyverno-1126
    resource: kubectl get validatingpolicies,mutatingpolicies,generatingpolicies,deletingpolicies,policyexceptions -A on the-cluster, 2026-11-26
    title: Live Kyverno CEL policy state after the 1.20 migration
  - id: live-sec
    resource: kubectl get clusterpolicies,netpol,cnp -A on the-cluster, 2026-08-20
    title: Live policy state
  - id: alert-sweep-0901
    resource: Prometheus /api/v1/alerts + kubectl sweep of the-cluster, 2026-09-01
    title: Alert triage sweep 2026-09-01
  - id: prod-readiness
    resource: ../../production-readiness-plan.md
    title: docs/production-readiness-plan.md (phases + completion history)
  - id: netpol-addon
    resource: ../../../addons/cluster-roles/control-plane/addons/network-policies/
    title: network-policies addon (100 NetPols + 26 CNPs + Kyverno policies)
---

# Layers

**OS**: Talos — immutable, no SSH, API-only, kernel hardening boot flags
(`pti=on`, `init_on_alloc/free`, `slab_nomerge`).

**Network**: Cilium policy in **enforce mode** (since 2026-02-18, commit
ee491b2). Every namespace ships `default-deny-all` plus scoped allows —
~130 NetworkPolicies and 29 CiliumNetworkPolicies live today, delivered by
the `network-policies` manifest addon. CNPs handle what vanilla netpol can't:
`allow-kube-api` per namespace (`toEntities: kube-apiserver`), metrics-server
from apiserver, vcluster LB SNAT.[^live-sec]

**Admission (Kyverno v1.20, chart 3.10.0, since 2026-11-26)** — CEL policy
types (`policies.kyverno.io/v1`) only. Kyverno 1.20 no longer executes
`ClusterPolicy`, `ClusterCleanupPolicy` or the `kyverno.io` PolicyException,
so every policy was migrated (#894, #902, #907) before the bump (#788).
Files: `addons/cluster-roles/control-plane/addons/network-policies/kyverno-*.yaml`.

| Policy | Kind | Mode |
|---|---|---|
| `disallow-default-namespace` | ValidatingPolicy | **Deny** (Kratix pipeline pods/Jobs exempt) |
| `disallow-privileged-containers` | ValidatingPolicy | **Deny** (kube-system excluded) |
| `restrict-pushsecret` | ValidatingPolicy | **Deny** |
| `require-default-deny-netpol` | ValidatingPolicy | Audit |
| `restrict-image-registries` | ValidatingPolicy | Audit (discovery mode) |
| `audit-arm64-images` | ValidatingPolicy | Audit |
| `generate-default-deny-netpol` | GeneratingPolicy | generate + synchronize, `orphanDownstreamOnPolicyDelete` (creates and owns `default-deny-all` in every namespace) |
| `mutate-restrict-escalation` | MutatingPolicy | mutate, JSONPatch, `failurePolicy: Ignore` (drops capabilities — the reason root-requiring images fail; see [http-service](/promises/http-service.md)) |
| `mutate-seccomp-default` | MutatingPolicy | mutate |
| `schedule-arm64-images` | MutatingPolicy | mutate, `failurePolicy: Ignore` |
| 4 cleanup policies | DeletingPolicy | hourly / 15-min schedules |

PolicyExceptions are enabled but **only honoured in `monitoring`**
(`features.policyExceptions` in the kyverno values; the chart's default is
off, which silently ignores every exception). The one exception is
`etcd-cert-extractor-privileged-cel` for the etcd-secret-writer Job.

Writing CEL policies here — what bit us on 2026-11-26 (see
[known issues](/cluster/known-issues.md)):

- Dry-run every new or changed policy server-side first
  (`kubectl apply --dry-run=server`). Kyverno's `validate-policy.kyverno.svc`
  webhook compiles it and rejects CEL errors. That does **not** run a mutation.
- A MutatingPolicy `ApplyConfiguration` may not set an atomic list
  (`capabilities.drop`, …): it fails at runtime, per pod. Use JSONPatch.
- CEL map literals need one value type: wrap mixed values in `dyn()`.
  On 1.19, `resource.List(...).items` is typed `any`; wrap the call in `dyn()`
  before `exists()`.
- Give mutations `failurePolicy: Ignore` unless failing closed is the point.

Plus `mutate-ns-vpa-auto-mode`, which labels new namespaces for VPA.

**Scanning**: Trivy operator scans workloads (kube-system excluded), with a
Grafana dashboard, explorer UI (`trivy.cluster.integratn.tech`), and CVE
alerts. Chart pinned at 0.35.0. Caveat: **scan coverage is not itself
monitored**, and on 2026-09-01 it was found to have fallen to 2
VulnerabilityReports cluster-wide with every health signal green — one report
4% over the 2 MiB apiserver limit had wedged the queue since 2026-08-28. Fixed
by `trivy.ignoreUnfixed: true`; the missing coverage alert is still open. Since 2026-10-18 scans run in ClientServer mode against the chart's built-in Trivy server (DB on an NFS PVC), with failed scans retried hourly. See
[known issues](/cluster/known-issues.md).

What the findings mostly trace back to (2027-01-01 pass: 207 reports, 160
critical, 2,200 high): images that no Kargo target updates (Mealie, the cq
backup CronJob, a second supergateway), Kargo `host` stages with
`autoPromotion: false` that nobody promotes (host Argo CD sat on chart 10.4.0
while the vcluster ran 10.20.15; host kube-prometheus-stack is on 88.x against
96.x), and version constraints left behind by an upgrade (talosctl pinned to
1.11 after the nodes went to 1.13). Check those three first when the counts
climb. The exposed-secret reports are public values, not secrets of ours: API
tokens hard-coded in Mealie's yt-dlp site extractors, the test TLS keys in
python-ldap's `slapdtest`, and a snakeoil cert in timescaledb-ha. Mealie's are
skipped per workload with the `trivy-operator.aquasecurity.github.io/skip-files`
annotation on its Deployment, which names exact files (22 on v3.33.0). Use the
same annotation for any other image's known false positives, never a
cluster-wide `trivy.skipFiles`/`skipDirs`, so a real secret elsewhere is still
reported. The value is comma-separated with no spaces (Trivy keeps spaces as
part of the path). A changed annotation takes effect at the next scan of that
workload, within the 24h `scannerReportTTL`; it triggers no rescan.

**Identity**: authentik SSO (OIDC and proxy auth for every UI, invite-only,
MFA required, default-deny app bindings, LAN-only admin). Details in
[identity](/platform/identity.md). What is published to the internet through
the Cloudflare tunnel, and the edge protection in front of it, is in
[public access](/platform/public-access.md).

**Secrets**: see [secret management](/platform/secret-management.md) — the
no-Secrets-in-git chain.

**Resource governance**: Goldilocks + VPA in **Auto mode** across ~all
namespaces (107 VPA objects at rollout); ArgoCD globally ignores
container-resources drift so VPA and self-heal don't fight. ResourceQuota /
LimitRange remain open items (production-readiness Phase 3).[^prod-readiness]

**Supply chain**: promise pipeline pods run non-root 65532, read-only rootfs,
drop-ALL, seccomp RuntimeDefault; CI images push with ephemeral tokens.
Weak spots: several `:latest` image tags (pipelines, mcp servers, an etcd
merge job using `bitnami/kubectl:latest`), and the broken local pre-commit
hook (see [CI workflows](/tooling/ci-workflows.md)).

# Roadmap context

Production-readiness phases 1.1–1.3 (Cilium enforce, Trivy, Kyverno enforce)
and 2.5 (VPA/Goldilocks) are complete; open items include ResourceQuotas,
OpenCost, tracing (Tempo/OTel), long-term metrics, alert-channel redundancy,
CI hardening, and Falco as a stretch goal.[^prod-readiness]

[^live-sec]: Live policy state
[^prod-readiness]: docs/production-readiness-plan.md (phases + completion history)
[^netpol-addon]: network-policies addon (100 NetPols + 26 CNPs + Kyverno policies)
