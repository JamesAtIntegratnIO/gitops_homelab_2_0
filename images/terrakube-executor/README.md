# Terrakube executor image

Terrakube's own executor (`docker.io/azbuilder/executor`) with two additions,
both needed once every run is its own Kubernetes Job (Terrakube's ephemeral
executors) instead of a step in one long-running executor pod.

**opa is already installed** at `~/.terrakube/bin/opa/<version>/linux_<arch>/opa`,
the first place the executor looks before downloading it. A fresh executor
runs every policy set in parallel, they all download opa at once, and the sets
that start opa while another is still writing it fail with "Text file busy"
and are skipped without failing the plan (seen 2026-12-29). The long-running
executor dodged this with an init container; an ephemeral Job is a fresh pod
every time and Terrakube writes its spec, so there is nowhere to put one.

**The entrypoint hands 1Password Connect to OpenTofu.** The onepassword
provider in a workspace reads `OP_CONNECT_HOST` and `OP_CONNECT_TOKEN` from
the environment OpenTofu inherits from the executor. Terrakube only gives an
ephemeral Job its Secrets as files in `/etc/terrakube/secrets`, which the
executor reads into its own settings and shreds, so the entrypoint reads those
two files into the environment first. When the variables are already set (the
long-running Deployment sets them) it changes nothing.

The token stays where it was: the ExternalSecret `terrakube-op-connect` in
`addons/cluster-roles/control-plane/addons/terrakube-extras/secrets.yaml`. It
is never a Terrakube variable, so it is not in Terrakube's database or in the
Job spec.

## Versions

The `EXECUTOR` and `OPA` bases are pinned by digest in the Dockerfile. Bump
`EXECUTOR` together with the api-server and ui in
`addons/cluster-roles/control-plane/addons/terrakube/values.yaml`. Keep
`OPA_VERSION` equal to the executor's default OPA version (1.20.2 in 2.34.x)
or to the policy sets' `opa_version`, or the executor ignores this copy.

## Building

`.github/workflows/build-terrakube-executor-image.yaml` builds it on a pull
request (no push) and publishes it on a merge to main as
`ghcr.io/jamesatintegratnio/gitops_homelab_2_0/terrakube-executor:<executor>-opa<opa>`,
for amd64 and arm64. Neither build runs anything inside the image, so the
arm64 half needs no emulation. Reference it by digest in the values file.
