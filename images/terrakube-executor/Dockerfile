# Terrakube's executor with two additions (README.md): opa pre-installed where
# the executor looks for it, and an entrypoint that hands the 1Password
# Connect settings to OpenTofu in an ephemeral executor Job.
#
# Both bases are pinned by digest. Bump EXECUTOR with the api-server and ui
# versions in addons/cluster-roles/control-plane/addons/terrakube/values.yaml,
# and keep OPA_VERSION equal to the executor's default OPA version (1.20.2 in
# 2.34.x), or the executor ignores this binary and downloads its own.
ARG EXECUTOR=docker.io/azbuilder/executor:2.34.3@sha256:815bade5764fad24a293157516ad87f5fb611d129020b6facfdca42c75be82ff
ARG OPA=docker.io/openpolicyagent/opa:1.20.2-static-debug@sha256:b4894f98af98c55d5a08a1534c247a4384b08a03f269451dcfc080b0614d3779

FROM ${OPA} AS opa

# Lay the tree out in an empty stage so that the one COPY below owns every
# directory in it: the executor writes other things under ~/.terrakube, and a
# root-owned ~/.terrakube would stop it.
FROM scratch AS tree
ARG TARGETARCH
ARG OPA_VERSION=1.20.2
COPY --from=opa /opa /.terrakube/bin/opa/${OPA_VERSION}/linux_${TARGETARCH}/opa

FROM ${EXECUTOR}
# cnb is uid 1002, gid 1000, home /home/cnb in the Paketo base.
COPY --from=tree --chown=1002:1000 /.terrakube /home/cnb/.terrakube
COPY --chmod=0755 entrypoint.sh /usr/local/bin/terrakube-executor-entrypoint
ENTRYPOINT ["/usr/local/bin/terrakube-executor-entrypoint"]
