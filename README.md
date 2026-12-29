# `sentry-kube`

```
   __                  __
  /  |                /  |
  $$ |   __  __    __ $$ |____    ______
  $$ |  /  |/  |  /  |$$      \  /      \
  $$ |_/$$/ $$ |  $$ |$$$$$$$  |/$$$$$$  |
  $$   $$<  $$ |  $$ |$$ |  $$ |$$    $$ |
  $$$$$$  \ $$ \__$$ |$$ |__$$ |$$$$$$$$/
  $$ | $$  |$$    $$/ $$    $$/ $$       |
  $$/   $$/  $$$$$$/  $$$$$$$/   $$$$$$$/

  Get kubed.
```

## Installation

Run `brew bundle` to install the tools in `Brewfile`, including uv, then `uv sync --locked` to set up `.venv`.

## Releasing a new version

Versioning note: When cutting a new release we should try to follow [SemVer](https://semver.org/).

To cut a new release, we use the `Release` Github Actions Workflow. This can be triggered manually using the [UI](https://github.com/getsentry/sentry-infra-tools/actions/workflows/release.yml)

![image](https://github.com/user-attachments/assets/96fc8c19-4855-4258-8565-c959317d9723)

Or with the [`gh`](https://cli.github.com) CLI:

```
gh workflow run Release --field version=0.0.33
```

## Help

All commands support `--help`, so please reference this.

```shell
sentry-kube --help
```

## Emergency sentry-options changes

`sentry-kube options` reads and makes incident-only changes directly to the
live `sentry-options` ConfigMaps. It does not invoke GoCD or GitHub Actions.
It discovers the relevant clusters from the current sentry-kube configuration:
all clusters running `getsentry`, plus the control-silo ConfigMap in both the
US and control clusters. Run it from the checkout that contains the fleet
configuration (normally `ops`), or pass that checkout with the global
`--root` option.

Options starting with `feature.` are feature flags. They are read from and
written to the `sentry-options-getsentry-features` ConfigMaps, and their value
is a full `Feature` object. The schema accepts any `feature.` name, so check
that a dry run shows the flag's current value rather than `<unset>`.

Pass `--namespace` to target any other `sentry-options` namespace, such as
`seer`. Only `getsentry` and `getsentry-features` have control-silo ConfigMaps,
so other namespaces select the regional ConfigMaps only.

Use `get` to inspect ConfigMap values across the fleet. `<unset>` means the
ConfigMap does not declare the option.

```shell
sentry-kube --root ~/dev/ops options get \
  billing.quotas.exceeded.enabled
```

`set` needs permission to patch the `sentry-options` ConfigMaps in every
selected cluster (normally obtained through a Sentry Sudo escalation). It is a
dry run by default: it verifies patch access and reads every selected ConfigMap
before changing any cluster. It also validates the requested key and strict
JSON value with the native `sentry_options.SchemaRegistry` used by the
application. By default it reuses a matching schema snapshot for one hour,
then fetches a fresh snapshot through the explicit
`sentry_options.fetch_schemas` client API, using the published
`sentry-options-automator/repos.json` (override the URL with
`options_automator_repos_config_url` in `cli_config/configuration.yaml`). Each
successful fetch is cached under `~/.cache/sentry-kube/options-schemas/`, keyed
by the repository configuration checksum. The repository configuration is read
on every run; a changed configuration triggers a fresh schema fetch immediately.
GitHub HTTPS clone URLs in `repos.json` are rewritten to SSH for schema fetches,
so engineers need a GitHub SSH key with access to each listed repository.
Pass `--refresh` to bypass the one-hour cache. If a fetch fails, even with
`--refresh`, the cached snapshot is used and stderr says so. Use
`--repos-config` to choose a different repository list, or `--schemas` (or
`SENTRY_KUBE_OPTIONS_SCHEMAS`) to supply a local snapshot explicitly.

Cached snapshot messages show their age (for example, "fetched 12 minutes ago")
and remind you to pass `--refresh`. The options commands use gray for echoed
commands, yellow for progress and dry-run notices, red for errors, and green
for successful fetches and applies. Color follows terminal detection and the
`FORCE_COLOR` setting (`1` to enable, `0` to disable).

For custom raw GitHub URLs, the ref must occupy a single URL segment. Encode
slashes in branch or tag names as `%2F`, for example
`https://raw.githubusercontent.com/owner/repo/refs/heads/feature%2Fbranch/repos.json`.
`libsentrykube.github.fetch_raw_file` decodes that segment for the GitHub contents
API; an unencoded slash is interpreted as the start of the file path.

For a valid value, the command prints the option's expected type and a diff for
each region:

```text
getsentry.options-dual-read-test (type: integer)
us: getsentry.options-dual-read-test 42 -> 43
```

`<unset>` means the deployed ConfigMap does not declare the option; `null`
is an explicit JSON value. An invalid proposed value fails schema validation
before cluster access or ConfigMap reads. For example, `false` is rejected
because this option requires an integer, so no region diff is printed. Unknown
options and invalid schema snapshots also fail before cluster reads. Fresh and
cached snapshot messages omit checksums.

`--apply` is required to make the change:

```shell
sentry-kube --root ~/dev/ops options set \
  billing.quotas.exceeded.enabled false

sentry-kube --root ~/dev/ops options set \
  --include us \
  billing.quotas.exceeded.enabled false \
  --apply
```

Use `--include` (configured names and aliases are accepted) or `--service`
(`getsentry` or `getsentry-control`) to restrict an invocation only when the
incident is intentionally scoped. Region selection is explicit:

```shell
# Include only US and DE. Repeat --include for every included region.
sentry-kube --root ~/dev/ops options get \
  --include us \
  --include de \
  billing.quotas.exceeded.enabled

# Start with the full fleet and leave out single-tenant regions.
sentry-kube --root ~/dev/ops options set \
  --exclude st0 \
  --exclude st1 \
  --exclude st2 \
  billing.quotas.exceeded.enabled false \
  --apply
```

`--include` and `--exclude` are mutually exclusive. Unknown regions fail
before any `kubectl` call. The default intentionally covers every configured
topology target rather than applying the generic `--stage` filter: the live
control-silo cluster is classified as `build` in the shared sentry-kube
configuration.

Because that default is the entire fleet, `--apply` refuses to run against it
unless the invocation also narrows scope with `--include` or `--exclude`. To
genuinely apply everywhere, confirm that intent explicitly with
`--all-regions`:

```shell
sentry-kube --root ~/dev/ops options set \
  billing.quotas.exceeded.enabled false \
  --all-regions \
  --apply
```

A dry run (no `--apply`) never requires `--all-regions`; it always previews
the full fleet by default so you can inspect the plan before deciding how to
scope the real change.

The tool uses a resource-version JSON Patch, so it refuses to overwrite a
ConfigMap changed after preflight. There is no cross-cluster transaction: a
patch failure after apply starts is reported with its exact cluster, and must
be retried after investigating that cluster. It validates strict JSON input,
the canonical `sentry-options` schema snapshot, and the deployed ConfigMap
structure (including both `generated_at` timestamps). It atomically refreshes
the ConfigMap annotation and the `values.json` timestamp.
Patch payloads are passed to kubectl through temporary files, avoiding command
argument size limits. Each file is removed after its write attempt completes;
local file or process errors are included in the per-target failure summary.

This is intentionally temporary. The next normal `sentry-options-automator`
deployment restores the declarative value from `option-values/`; make the
corresponding normal change if the emergency value should remain in effect.

## GKE cluster upgrades

`sentry-kube cluster` works on the GKE cluster behind the selected region and
cluster (`-C <region> [-c <cluster>]`). Versions are not managed in Terraform,
so this is how control planes and node pools move.

```shell
sentry-kube -C us cluster versions                 # what the release channel offers
sentry-kube -C us cluster upgrade 1.35.9-gke.1505000
sentry-kube -C us cluster watch                    # follow a rollout from another terminal
```

`cluster upgrade` does the control plane first, then node pools one at a
time. Each step is started with `--async` and polled through the API, so
gcloud's one hour wait doesn't matter once a step has started. A pool is only
done when every node's kubelet reports the target version and the pool's own
version does too. That one flips the moment its operation starts, and after a
failed operation it can read either way, so neither is trusted alone. A failed operation (zone
stockout, autoscaler racing it) is retried on the same pool, which only
touches the nodes still behind. Pools that already have an upgrade running
are picked up after the rest, and pools the autoscaler deleted mid-run are
skipped.

Useful flags:

- `--pool NAME` (repeatable) limits the run to those pools, in that order.
  Put the big autoscaled pool first: fixed-capacity drains push pods into
  pools that haven't started yet and the autoscaler grows those on the old
  image.
- `--pools-only` / `--control-plane-only` split the two halves. With
  `--pools-only` the target may be older than the control plane (node pools
  are allowed to trail it), which is how pools on a 1.37 cluster catch up to
  a 1.35 patch.
- `--fixed-capacity` upgrades each pool with max surge 0 / max unavailable 1.
  Nodes are reimaged in place, no spare VM is needed, which is the way
  through a zone stockout. The pool's original surge settings are restored
  after its operation finishes (GKE refuses the change while one runs).
  `--max-unavailable N` takes N nodes of a pool out at once instead of one,
  for pools too big to walk a node at a time.
  Avoid it on one or two node pools that carry a real workload.
  GKE only reuses the VM on CPU pools of standard VMs. On pools with GPUs or
  Spot VMs it deletes and re-creates each node, and a stockout can then cost
  the pool a node unless a reservation holds the capacity. The mode also
  never adds a node, so a pool pinned to a full reservation has nowhere to
  put the pods of the node being upgraded. The plan prints a warning for
  each of these before you confirm.
- `--dry-run` prints the gcloud commands. `--max-attempts` and `--interval`
  tune retries and polling. A failed operation that upgraded at least one
  node does not count as an attempt, so a big autoscaled pool gets through
  as many interruptions as it takes.
- A pool is done when every kubelet reports the target and the pool's own
  version does. If an operation fails after its last node, the pool's
  version stays behind; the run starts one more operation, which replaces
  no nodes and sets it.

A run is built to be left alone and to be resumed:

- Reads of the GKE and Kubernetes APIs are retried with backoff on 5xx, 429
  and network errors, so one bad minute doesn't end an upgrade that takes
  hours.
- An operation that is still `PENDING` holds its pool the same as a running
  one, and is waited on.
- When the GCP session ends, every token refresh is refused. The run holds
  there, rings the bell and asks whether to re-authenticate. `y` runs
  `gcloud auth login --update-adc` (skipped if you already logged in from
  another terminal), checks that both gcloud's and the application default
  credentials refresh, and carries on from the call that failed. `n`, or no
  terminal to ask on, ends the run with how to resume. `--yes` doesn't answer
  this prompt. Operations already started keep running while it waits. A
  login made while the old session is still alive doesn't outlast it, so
  there is no point logging in early: wait for the prompt.
- Every run is logged to `~/.cache/sentry-kube/cluster-upgrade/` (under
  `$XDG_CACHE_HOME` if set), one file per run named for the project,
  location, cluster and start time. It has what the terminal showed plus a
  line for each node that joins, leaves or changes version. It's a record
  for later, not an audit trail.
- Before `--fixed-capacity` changes a pool, its surge settings are saved next
  to the logs. If the run dies mid-pool (Ctrl-C, laptop, auth) the pool is
  left at 0/1. The next `cluster upgrade` on that cluster lists it in the
  plan and, after you confirm, restores it once the pool's operation has
  finished. That works with or without the flag, and also when the cluster
  is already at the target version.
- Several runs can work one cluster at once on different `--pool` sets. Each
  saved record names the run that wrote it, so a run never restores or
  upgrades a pool another live run holds. A rerun picks its own interrupted
  pool back up first and waits on that pool's operation before it starts
  the next one.

If the run is interrupted, operations already started keep going. Re-running
the same command resumes: finished pools are skipped, running ones are waited
on. `cluster watch` shows running operations with elapsed time, live new/old
kubelet counts, cordoned nodes, how long the longest of them has been
cordoned, and PDB delay, plus any pool that reports the target version but
still runs old nodes. PDB delay only moves when a node finishes, so a stuck
drain shows up as a node cordoned for most of an hour (GKE evicts regardless
of PDBs after 60 minutes).

## Environment Variables

`sentry-kube` can be further configured by setting environment variables.

* `SENTRY_KUBE_CONFIG_FILE`: Set this to the full path of the configuration file that contains the clusters and customers configuration for sentry-kube. It defaults to `[workspace_root]/cli_config/configuration.yaml`
* `SENTRY_KUBE_ENABLE_NOTIFICATIONS`: Set `SENTRY_KUBE_ENABLE_NOTIFICATIONS=1` to enable MacOS notifications for things like `sentry-kube connect` bastion connections
* `SENTRY_KUBE_KUBECTL_DIFF_CONCURRENCY`: Set `SENTRY_KUBE_KUBECTL_DIFF_CONCURRENCY` to make `kubectl diff` process objects in parallel
* `SENTRY_KUBE_KUBECTL_VERSION`: Set `SENTRY_KUBE_KUBECTL_VERSION=1.22.17` to configure the kubectl version to use
* `SENTRY_KUBE_NO_CONTEXT`: Set `SENTRY_KUBE_NO_CONTEXT=1` to skip checking for a functional kube context
* `SENTRY_KUBE_ROOT`: Sets the workspace root. It defaults to the git root directory.

## How to use sentry-infra-tools in editable mode (for development) in another environment

Lets assume you have a local working copy of sentry-infra-tools in
`<path-to-local-working-copy>/sentry-infra-tools`. Lets assume that you made some change
in your local copy of sentry-infra-tools. But you would like to validate
the change in a different virtual environment. Here is how you can do it:

1. Remove the existing sentry-infra-tools package from the environment
   where you want to test it out.

```shell
pip uninstall sentry-infra-tools
```

2. Install the local working copy of sentry-infra-tools in editable mode. You can do this either manually as shown below.

```shell
pip install -e <path-to-local-working-copy>/sentry-infra-tools
```

Or if `requirements.txt` is being used, you can remove the existing reference to `sentry-infra-tools` and add a reference to the local working copy.

```shell
# Edit python/requirements.txt
# Remove any existing reference to sentry-infra-tools
# Add the following reference to local working copy
-e <path-to-local-working-copy>/sentry-infra-tools
```

and then run `pip install -r requirements.txt`.

3. Done. You should now be able to use the local working copy of sentry-infra-tools in the other environment.
