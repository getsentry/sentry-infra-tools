#!/bin/sh
# Builds the sentry-kube image for one kubectl version on the Python in .python-version.
# Usage: scripts/cloudbuild-docker-build.sh KUBECTL_VERSION
# Reads PROJECT_ID, COMMIT_SHA, and SENTRY_KUBE_VERSION from the environment.
set -eu

kubectl_version=$1
python_version=$(cat .python-version)

docker build \
  --build-arg "PYTHON_VERSION=${python_version}" \
  --build-arg "SENTRY_KUBE_VERSION=${SENTRY_KUBE_VERSION}" \
  --build-arg "SENTRY_KUBE_KUBECTL_VERSION=${kubectl_version}" \
  -t "us.gcr.io/${PROJECT_ID}/sentry-kube:buildcache" \
  -t "us.gcr.io/${PROJECT_ID}/sentry-kube:${kubectl_version}-${COMMIT_SHA}" \
  -t "europe-west3-docker.pkg.dev/sentry-st-testing/main/sentry-kube:${kubectl_version}-${COMMIT_SHA}" \
  --cache-from "us.gcr.io/${PROJECT_ID}/sentry-kube:buildcache" \
  .
