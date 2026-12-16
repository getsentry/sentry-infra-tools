#!/bin/sh
# Sets the package version in pyproject.toml and in the matching uv.lock entry.
# Usage: scripts/bump-version.sh OLD_VERSION NEW_VERSION
set -eu

old_version=$1
new_version=$2

echo "Current version: ${old_version}"
echo "Bumping version: ${new_version}"

export NEW_VERSION="${new_version}"
perl -0pi -e 's/^(\[project\]\nname = "sentry-infra-tools"\nversion = )"[^"]*"/$1"$ENV{NEW_VERSION}"/m' pyproject.toml
perl -0pi -e 's/^(name = "sentry-infra-tools"\nversion = )"[^"]*"/$1"$ENV{NEW_VERSION}"/m' uv.lock

# Fail when a pattern above stopped matching.
grep -qxF "version = \"${new_version}\"" pyproject.toml
grep -qxF "version = \"${new_version}\"" uv.lock
