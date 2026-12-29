#!/bin/sh
# Entrypoint for the Terrakube executor image (README.md).
#
# OpenTofu inherits the executor's environment, and that is how every
# `provider "onepassword" {}` in a workspace finds 1Password Connect.
#
# The long-running executor Deployment gets OP_CONNECT_HOST and
# OP_CONNECT_TOKEN as real environment variables (terrakube/values.yaml,
# executor.env), so nothing happens here. An ephemeral executor Job cannot be
# given those: Terrakube writes that pod spec itself, and the only Secrets it
# passes are copied as files into /etc/terrakube/secrets, which the executor
# reads into its own settings and then shreds. So for just these two keys,
# read the file into the environment before the JVM starts. The executor still
# shreds the files straight after.
set -eu

dir="${ExecutorSecretsDirectory:-/etc/terrakube/secrets}"
for key in OP_CONNECT_HOST OP_CONNECT_TOKEN; do
  eval "current=\${$key:-}"
  if [ -z "$current" ] && [ -f "$dir/$key" ]; then
    value=$(cat "$dir/$key")
    export "$key=$value"
  fi
done

exec /cnb/process/web "$@"
