# Hermes Agent, plus local speech-to-text (faster-whisper).
#
# The upstream image bakes a fixed set of Python extras into a sealed venv and
# leaves the rest to lazy install at run time. We run with
# security.allow_lazy_installs: false, and the venv is root-owned anyway (the
# agent runs as uid 10000), so local STT has to be built in.
#
# Upstream's /opt/hermes, its venv and its package-manager state are left
# exactly as shipped, apart from one added .pth file (step 4). Rebuilding the
# venv instead (the first version of this file) dropped Hermes's source binding
# and put PM's install records out of sync, so the gateway crash-looped at boot
# (2026-11-07, reverted in #676).
#
# Instead:
#   1. Export the stt-whisper extra's requirements from Hermes's own uv.lock
#      (exact pins: faster-whisper 1.2.1, ctranslate2 4.8.3, ...).
#   2. Drop every package the venv already has, so nothing shadows it.
#   3. Install the rest, without resolving (--no-deps: the export is the full
#      closure), into /opt/hermes-stt with upstream's bundled uv.
#   4. Put /opt/hermes-stt on the venv's sys.path with a .pth file in its
#      site-packages. NOT with ENV PYTHONPATH: Hermes's launchers
#      (/opt/hermes/libexec/hermes*) `unset PYTHONPATH` and export their own, so
#      an ENV value never reaches the gateway (found 2026-11-09: local STT
#      reported itself unavailable). The launchers do run site.addsitedir() on
#      the venv's site-packages, and that processes .pth files. The .pth is
#      appended after the venv's own packages, so it cannot shadow them.
#
# cq (github.com/mozilla-ai/cq), Mozilla.ai's shared agent-learning store:
# Hermes's knowledge memory (James, 2026-11-08). Its CLI is the MCP server
# (`cq mcp`, stdio) and keeps the store in SQLite, which the Deployment points
# at the local-NVMe data volume (CQ_LOCAL_DB_PATH). Built from source at the
# cli/v0.19.2 tag's commit: pure Go (modernc sqlite), so CGO off and a static
# binary that runs on the Debian base. Bump CQ_COMMIT and CQ_VERSION together.
FROM docker.io/library/golang:1.27.1-bookworm@sha256:8d48e12ec56735e9358640898b9d9b9fcca110612ed8a5567438c0a1baa24e66 AS cq
ARG CQ_VERSION=0.19.2
ARG CQ_COMMIT=70009d3a8fd7d17682c023cf20bb8b11bb453e00
RUN set -eu; \
    git init -q /src && cd /src; \
    git fetch -q --depth 1 https://github.com/mozilla-ai/cq.git "$CQ_COMMIT"; \
    git checkout -q FETCH_HEAD; \
    cd cli; \
    CGO_ENABLED=0 go build -trimpath \
      -ldflags "-s -w -X github.com/mozilla-ai/cq/cli/internal/version.version=$CQ_VERSION -X github.com/mozilla-ai/cq/cli/internal/version.commit=$CQ_COMMIT" \
      -o /out/cq .; \
    /out/cq --version

# talosctl, read-only Talos access for Hermes (2026-11-08). Hermes calls the
# Talos API through Talos's own Kubernetes API access: a talos.dev
# ServiceAccount in ns hermes with only the os:reader role, so Talos itself
# refuses every write. Taken from Sidero's official static image (amd64+arm64)
# at the cluster's Talos version; bump it with the nodes.
FROM ghcr.io/siderolabs/talosctl:v1.13.12@sha256:9c68c786022cfa4da7672c6379e9b217c2593034ee52be1ff5bd73d6ed8e0131 AS talosctl

# hermes-mobile-app-connector, the official plugin the Hermes mobile apps
# (iOS/Android) pair with for push notifications (2026-12-29). Hermes would
# normally fetch it from its plugin catalog at boot, but we run with
# security.allow_lazy_installs: false, so it is baked in here at the exact
# commit Hermes v1.0.8's own catalog pins (plugin-catalog/
# hermes-mobile-app-connector.yaml: version 2.0.4, sha below). Its one Python
# dependency, cryptography 50.x, is already in the upstream venv (50.0.2).
# The hermes Deployment's init container copies it into /opt/data/plugins at
# every start and config.yaml lists it under plugins.enabled. Bump the commit
# and version together.
FROM docker.io/library/golang:1.27.1-bookworm@sha256:8d48e12ec56735e9358640898b9d9b9fcca110612ed8a5567438c0a1baa24e66 AS mobile
ARG MOBILE_CONNECTOR_VERSION=2.0.4
ARG MOBILE_CONNECTOR_COMMIT=104633dfa7e0f3a8e9fe20462ddc7dd3f16c0060
RUN set -eu; \
    git init -q /src && cd /src; \
    git fetch -q --depth 1 https://github.com/NousResearch/hermes-official-plugins.git "$MOBILE_CONNECTOR_COMMIT"; \
    git checkout -q FETCH_HEAD; \
    grep -qx "version: \"$MOBILE_CONNECTOR_VERSION\"" hermes-mobile-app-connector/plugin.yaml; \
    mkdir -p /out; \
    cp -r hermes-mobile-app-connector /out/; \
    rm -rf /out/hermes-mobile-app-connector/tests

# The base is pinned by digest; bump it together with the tag in the hermes
# Deployment's comments (addons/cluster-roles/control-plane/addons/hermes/).
FROM docker.io/nousresearch/hermes-agent:v1.0.8@sha256:9e2becbb852d515be0261ae813bffbfc5bd0389446e90e7518f93b4d58be90a0

USER root
WORKDIR /opt/hermes

# HERMES_HOME is /opt/data in the base image. Point it at a throwaway dir for
# this step: running Hermes code at build time otherwise creates root-owned
# directories in /opt/data, which then seed the data volume and make the boot
# fail with "Permission denied" on /opt/data/logs.
#
# The last two checks run Python the way the launcher does (PYTHONPATH unset
# and rebuilt, -P, site.addsitedir on the venv), not with PYTHONPATH set by
# hand: that is what hid the missing path in the first version of step 4.
RUN set -eu; \
    export HERMES_HOME=/tmp/hermes-build-home; mkdir -p "$HERMES_HOME"; \
    python3 -m pm.build_env --source /opt/hermes --python /usr/local/bin/python3 \
      --no-install-project --extra stt-whisper --export-requirements /tmp/stt-all.txt; \
    /opt/hermes/.venv/bin/python -c 'import re, sys; from importlib.metadata import distributions; norm = lambda n: re.sub(r"[-_.]+", "-", n).lower(); have = {norm(d.metadata["Name"]) for d in distributions()}; keep = [l for l in open(sys.argv[1]) if l.strip() and not l.startswith(("#", " ")) and norm(l.split("==")[0]) not in have]; open(sys.argv[2], "w").writelines(keep); print("stt packages to add:", len(keep))' /tmp/stt-all.txt /tmp/stt.txt; \
    uv=$(ls /opt/hermes/tools/uv-*/uv); \
    "$uv" pip install --no-deps --no-cache --target /opt/hermes-stt \
      --python /opt/hermes/.venv/bin/python -r /tmp/stt.txt; \
    rm -rf /tmp/stt-all.txt /tmp/stt.txt; \
    chmod -R a+rX,go-w /opt/hermes-stt; \
    site=$(/opt/hermes/.venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))'); \
    echo /opt/hermes-stt > "$site/hermes-stt.pth"; \
    chmod 644 "$site/hermes-stt.pth"; \
    env -u PYTHONPATH HERMES_SITE="$site" PYTHONPATH="/opt/hermes/.:$site" \
      /opt/hermes/.venv/bin/python -P -c "import os, site; site.addsitedir(os.environ['HERMES_SITE']); import faster_whisper, ctranslate2, av, onnxruntime, hermes_cli; print('faster-whisper', faster_whisper.__version__)"; \
    env -u PYTHONPATH /opt/hermes/.venv/bin/hermes --version; \
    rm -rf "$HERMES_HOME" /root/.cache

COPY --from=cq /out/cq /usr/local/bin/cq
RUN /usr/local/bin/cq --version

COPY --from=talosctl /talosctl /usr/local/bin/talosctl
RUN /usr/local/bin/talosctl version --client --short

# The mobile connector (stage `mobile` above), root-owned and read-only. The
# check loads it the way the gateway does, from a throwaway HERMES_HOME with
# lazy installs off, and fails the build unless Hermes lists it as enabled.
COPY --from=mobile /out/hermes-mobile-app-connector /opt/hermes-plugins/hermes-mobile-app-connector
RUN set -eu; \
    chmod -R a+rX,go-w /opt/hermes-plugins; \
    export HERMES_HOME=/tmp/hermes-plugin-check; mkdir -p "$HERMES_HOME/plugins"; \
    cp -r /opt/hermes-plugins/hermes-mobile-app-connector "$HERMES_HOME/plugins/"; \
    printf 'security:\n  allow_lazy_installs: false\nplugins:\n  enabled:\n    - hermes-mobile-app-connector\n' > "$HERMES_HOME/config.yaml"; \
    env -u PYTHONPATH COLUMNS=200 /opt/hermes/.venv/bin/hermes plugins list > /tmp/plugins.txt 2>&1 || { cat /tmp/plugins.txt; exit 1; }; \
    grep -E 'hermes-mobile-app-connector +│ +enabled' /tmp/plugins.txt; \
    rm -rf "$HERMES_HOME" /tmp/plugins.txt /root/.cache

# sshd for the terminal sandbox (addons/.../hermes/hermes-sandbox.yaml,
# 2026-12-28): the same image runs a second pod, where Hermes's terminal runs
# over SSH, so the shell keeps every tool above but none of the agent pod's
# network access or secrets. The package's own host keys are removed: the
# sandbox brings its key from a Secret, and the agent container never starts
# sshd.
RUN set -eu; \
    apt-get update; \
    apt-get install -y --no-install-recommends openssh-server; \
    rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_*; \
    /usr/sbin/sshd -V 2>&1 | head -1

# Upstream's ENTRYPOINT (s6-overlay via entrypoint-dispatch.sh), CMD, USER and
# WORKDIR are inherited unchanged.
