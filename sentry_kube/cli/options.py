"""Read and make emergency fleet updates for values served by sentry-options.

Normal option changes belong in sentry-options-automator. This command exists
solely for incidents: it patches the already-deployed ConfigMaps directly and
the next normal deployment reconciles them back to the declarative values.
"""

from __future__ import annotations

import hashlib
import json
import math
import shlex
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO, TypeVar

import click

from libsentrykube.cluster import Cluster, list_clusters_for_customer
from libsentrykube.config import Config
from libsentrykube.customer import get_region_config
from libsentrykube.github import GithubFetchError, fetch_raw_file
from libsentrykube.utils import ensure_gcloud_reauthed, ensure_kubectl

if TYPE_CHECKING:
    from sentry_options import OptionValue
else:
    OptionValue = Any

__all__ = ("options",)


DEFAULT_KUBERNETES_NAMESPACE = "default"
DEFAULT_OPTIONS_NAMESPACE = "getsentry"
FEATURES_OPTIONS_NAMESPACE = "getsentry-features"
FEATURE_OPTION_PREFIX = "feature."
CONTROL_SILO_OPTIONS_NAMESPACES = frozenset(
    {DEFAULT_OPTIONS_NAMESPACE, FEATURES_OPTIONS_NAMESPACE}
)
GETSENTRY_SERVICE = "getsentry"
GETSENTRY_CONTROL_SERVICE = "getsentry-control"
CONTROL_SILO_CONFIGMAP_SUFFIX = "control-silo"
SCHEMAS_ENVVAR = "SENTRY_KUBE_OPTIONS_SCHEMAS"
REPOS_CONFIG_ENVVAR = "SENTRY_KUBE_OPTIONS_REPOS_CONFIG"
SCHEMA_CACHE_MAX_AGE = timedelta(hours=1)
# Retired regions may remain in topology files; require explicit inclusion.
DEFAULT_EXCLUDED_REGIONS = frozenset({"us2"})
_OUTPUT_LOCK = threading.Lock()


@dataclass(frozen=True)
class ConfigMapTarget:
    """A ConfigMap mounted by a Getsentry workload in one Kubernetes cluster."""

    region: str
    cluster: str
    service: str
    context: str
    configmap_suffix: str | None = None
    options_namespace: str = DEFAULT_OPTIONS_NAMESPACE

    @property
    def name(self) -> str:
        return f"{self.region}/{self.cluster}/{self.service}"

    @property
    def short_label(self) -> str:
        """The region, plus a `/control-silo` suffix only when needed.

        The cluster is always named `default` and the service is implied by
        the suffix, so neither adds information in the common case: a bare
        region name (`de`) is enough to identify a getsentry ConfigMap. The
        control-silo ConfigMap needs the suffix to disambiguate it from the
        regional one in the same region.
        """

        if self.service == GETSENTRY_SERVICE:
            return self.region
        return f"{self.region}/{CONTROL_SILO_CONFIGMAP_SUFFIX}"


@dataclass(frozen=True)
class PreparedPatch:
    target: ConfigMapTarget
    configmap_name: str
    resource_version: str
    generated_at: str
    values_json: str
    previous_value_description: str


def _resolve_options_namespace(namespace: str | None, option_key: str) -> str:
    if namespace is not None:
        return namespace
    if option_key.startswith(FEATURE_OPTION_PREFIX):
        return FEATURES_OPTIONS_NAMESPACE
    return DEFAULT_OPTIONS_NAMESPACE


def _configmap_name(target: ConfigMapTarget) -> str:
    suffix = f"-{target.configmap_suffix}" if target.configmap_suffix else ""
    return f"sentry-options-{target.options_namespace}{suffix}"


def _find_targets(
    config: Config,
    regions: Iterable[str],
    excluded_regions: Iterable[str],
    services: Iterable[str],
    options_namespace: str = DEFAULT_OPTIONS_NAMESPACE,
) -> list[ConfigMapTarget]:
    """Find mounted Getsentry ConfigMaps from sentry-kube's live topology.

    A control-silo ConfigMap is mounted by ``getsentry-control`` in both the
    US and control clusters. These are separate ConfigMap resources and must
    both be patched for an all-region emergency change.
    """

    wanted_regions = _resolve_regions(config, regions, excluded_regions)
    wanted_services = set(services)
    targets: list[ConfigMapTarget] = []

    for region, region_config in config.silo_regions.items():
        if region not in wanted_regions:
            continue
        for cluster in list_clusters_for_customer(region_config.k8s_config):
            if not wanted_services.intersection(cluster.service_names):
                continue
            context = cluster.services_data.get("context")
            if not isinstance(context, str) or not context:
                raise click.ClickException(
                    f"{region}/{cluster.name}: cluster configuration has no Kubernetes "
                    "context"
                )
            targets.extend(
                _targets_for_cluster(
                    region, cluster, context, wanted_services, options_namespace
                )
            )

    if not targets:
        scope = ", ".join(sorted(wanted_regions))
        raise click.ClickException(f"No sentry-options ConfigMaps found for {scope}")
    return sorted(
        targets,
        key=lambda target: (target.region, target.cluster, target.service),
    )


def _resolve_regions(
    config: Config, regions: Iterable[str], excluded_regions: Iterable[str]
) -> set[str]:
    """Resolve the included or excluded configured region names and aliases.

    Silently dropping one misspelled ``--include`` while changing every other
    requested region is unsafe during an incident, so reject the entire
    invocation before it invokes kubectl.
    """

    requested_regions = set(regions)
    requested_excluded_regions = set(excluded_regions)
    if requested_regions and requested_excluded_regions:
        raise click.UsageError("Use either --include or --exclude, not both.")

    if requested_regions:
        return _resolve_region_names(config, requested_regions)

    selected_regions = set(config.silo_regions) - DEFAULT_EXCLUDED_REGIONS
    if requested_excluded_regions:
        selected_regions.difference_update(
            _resolve_region_names(config, requested_excluded_regions)
        )
    if not selected_regions:
        raise click.UsageError("All configured regions were excluded.")
    return selected_regions


def _resolve_region_names(config: Config, requested_regions: set[str]) -> set[str]:
    """Use sentry-kube's normal configured-name and alias resolver."""

    resolved_regions = set()
    unknown_regions = []
    for region in sorted(requested_regions):
        try:
            canonical_region, _ = get_region_config(config, region)
        except ValueError:
            unknown_regions.append(region)
        else:
            resolved_regions.add(canonical_region)

    if unknown_regions:
        raise click.ClickException("Unknown region(s): " + ", ".join(unknown_regions))
    return resolved_regions


def _targets_for_cluster(
    region: str,
    cluster: Cluster,
    context: str,
    wanted_services: set[str],
    options_namespace: str,
) -> list[ConfigMapTarget]:
    targets = []
    service_names = set(cluster.service_names)
    if GETSENTRY_SERVICE in wanted_services and GETSENTRY_SERVICE in service_names:
        targets.append(
            ConfigMapTarget(
                region,
                cluster.name,
                GETSENTRY_SERVICE,
                context,
                options_namespace=options_namespace,
            )
        )
    if (
        GETSENTRY_CONTROL_SERVICE in wanted_services
        and GETSENTRY_CONTROL_SERVICE in service_names
    ):
        targets.append(
            ConfigMapTarget(
                region,
                cluster.name,
                GETSENTRY_CONTROL_SERVICE,
                context,
                CONTROL_SILO_CONFIGMAP_SUFFIX,
                options_namespace,
            )
        )
    return targets


def _kubectl_command(kubectl: str, target: ConfigMapTarget, *args: str) -> list[str]:
    return [
        kubectl,
        "--context",
        target.context,
        "--namespace",
        DEFAULT_KUBERNETES_NAMESPACE,
        *args,
    ]


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    _report(f"+ {shlex.join(command)}", fg="bright_black")
    return subprocess.run(command, capture_output=True, check=False, text=True)


_T = TypeVar("_T")


def _fan_out(items: Iterable[_T], work: Callable[[_T], None]) -> None:
    """Run `work(item)` for every item concurrently, one thread per item.

    `work` owns its own success/failure handling and reporting (typically
    catching `click.ClickException` and recording it under a lock); this only
    manages the thread pool and re-raises anything that escapes a worker
    unexpectedly.
    """

    items = list(items)
    context = click.get_current_context(silent=True)

    def run_one(item: _T) -> None:
        if context is None:
            work(item)
            return
        # Click contexts are local to a thread. Give each worker its own
        # context so explicit color settings also govern concurrent output.
        with click.Context(context.command, color=context.color):
            work(item)

    with ThreadPoolExecutor(max_workers=len(items) or 1) as executor:
        futures = [executor.submit(run_one, item) for item in items]
        for future in as_completed(futures):
            future.result()


def _echo(message: str, *, fg: str | None = None, err: bool = False) -> None:
    """Write one line using Click's styles and the active command's color setting."""

    context = click.get_current_context(silent=True)
    color = context.color if context is not None else None
    with _OUTPUT_LOCK:
        if fg is None:
            click.echo(message, err=err, color=color)
        else:
            click.secho(message, fg=fg, err=err, color=color)


def _report(message: str, *, fg: str = "yellow") -> None:
    """Print a progress line to stderr, out of the way of plan/data on stdout."""

    _echo(message, fg=fg, err=True)


class _OptionsError(click.ClickException):
    """Render command failures in red while retaining Click's exit behavior."""

    def show(self, file: TextIO | None = None) -> None:
        click.secho(
            f"Error: {self.format_message()}",
            fg="red",
            err=True,
            file=file,
            color=self.show_color,
        )


class _OptionsUsageError(click.UsageError):
    def format_message(self) -> str:
        return click.style(super().format_message(), fg="red")


class _OptionsCommand(click.Command):
    def make_context(
        self,
        info_name: str | None,
        args: list[str],
        parent: click.Context | None = None,
        **extra: Any,
    ) -> click.Context:
        try:
            return super().make_context(info_name, args, parent=parent, **extra)
        except click.UsageError as exc:
            raise _OptionsUsageError(exc.format_message(), ctx=exc.ctx) from exc

    def invoke(self, ctx: click.Context) -> Any:
        try:
            return super().invoke(ctx)
        except click.UsageError as exc:
            raise _OptionsUsageError(exc.format_message(), ctx=exc.ctx) from exc
        except click.ClickException as exc:
            error = _OptionsError(exc.format_message())
            error.exit_code = exc.exit_code
            raise error from exc


def _fetch_schemas_with_client(config_path: Path, output: Path) -> None:
    try:
        from sentry_options import OptionsError, fetch_schemas
    except ImportError as exc:
        raise click.ClickException(
            "Installed sentry_options does not provide schema fetching; install a "
            "release with fetch_schemas or pass --schemas"
        ) from exc

    try:
        fetch_schemas(config_path, output)
    except OptionsError as exc:
        raise click.ClickException(
            f"Unable to fetch sentry-options schemas: {exc}"
        ) from exc


def _repos_config_for_ssh(repos_bytes: bytes) -> bytes:
    """Rewrite GitHub HTTPS clone URLs to SSH for the native schema fetcher."""

    try:
        config = json.loads(repos_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return repos_bytes

    if not isinstance(config, dict) or not isinstance(config.get("repos"), dict):
        return repos_bytes

    for repo in config["repos"].values():
        if isinstance(repo, dict) and isinstance(repo.get("url"), str):
            repo["url"] = repo["url"].replace(
                "https://github.com/", "git@github.com:", 1
            )

    return json.dumps(config).encode()


def _repos_config_bytes(repos_config: Path | None) -> tuple[bytes, str]:
    """Return repos.json's bytes and a human-readable description of their source."""

    if repos_config is not None:
        return repos_config.read_bytes(), f"--repos-config {repos_config}"

    # Published repos.json URL, overridable per-repo via
    # `options_automator_repos_config_url` in cli_config/configuration.yaml.
    url = Config().options_automator_repos_config_url
    try:
        return fetch_raw_file(url), f"published repos.json ({url})"
    except GithubFetchError as exc:
        raise click.ClickException(str(exc)) from exc


def _options_cache_root() -> Path:
    return Path.home() / ".cache" / "sentry-kube" / "options-schemas"


def _cache_entry_dir(cache_root: Path, checksum: str) -> Path:
    return cache_root / "by-checksum" / checksum


def _read_latest_cached_checksum(cache_root: Path) -> str | None:
    latest_path = cache_root / "latest.json"
    if not latest_path.is_file():
        return None
    try:
        return json.loads(latest_path.read_text())["checksum"]
    except (OSError, ValueError, KeyError):
        return None


def _cache_schema_snapshot(cache_root: Path, checksum: str, schemas_dir: Path) -> None:
    entry_dir = _cache_entry_dir(cache_root, checksum)
    if entry_dir.exists():
        shutil.rmtree(entry_dir)
    entry_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(schemas_dir, entry_dir / "snapshot")
    meta = {
        "checksum": checksum,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (entry_dir / "meta.json").write_text(json.dumps(meta))
    (cache_root / "latest.json").write_text(json.dumps({"checksum": checksum}))


def _schema_snapshot_age(fetched_at: object) -> timedelta | None:
    if not isinstance(fetched_at, str):
        return None
    try:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(fetched_at)
    except (TypeError, ValueError):
        return None
    return age if age >= timedelta(0) else None


def _describe_schema_age(age: timedelta | None) -> str:
    if age is None:
        return "of unknown age"
    seconds = int(age.total_seconds())
    if seconds == 0:
        return "fetched just now"
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        count = seconds // size
        if count:
            return f"fetched {count} {unit}{'s' if count != 1 else ''} ago"
    return f"fetched {seconds} second{'s' if seconds != 1 else ''} ago"


def _use_cached_schemas(
    cache_root: Path, checksum: str | None, output: Path, *, fresh_only: bool = False
) -> bool:
    """Copy a cached schema snapshot into `output`. Returns whether one was used."""

    candidates: list[tuple[str, bool]] = []
    if checksum is not None:
        candidates.append((checksum, True))
    latest_checksum = None if fresh_only else _read_latest_cached_checksum(cache_root)
    if latest_checksum is not None and latest_checksum != checksum:
        candidates.append((latest_checksum, False))

    for candidate_checksum, matches_current in candidates:
        entry_dir = _cache_entry_dir(cache_root, candidate_checksum)
        snapshot_dir = entry_dir / "snapshot"
        if not snapshot_dir.is_dir():
            continue

        meta_path = entry_dir / "meta.json"
        try:
            meta = json.loads(meta_path.read_text()) if meta_path.is_file() else {}
        except (OSError, ValueError):
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        fetched_at = meta.get("fetched_at", "an unknown time")
        age = _schema_snapshot_age(fetched_at)
        if fresh_only:
            # Repository refs can move without changing repos.json; bound the
            # snapshot's age even when its configuration checksum still matches.
            if age is None or age >= SCHEMA_CACHE_MAX_AGE:
                continue
        qualifier = "" if matches_current else " (fetched for a different repos.json)"

        try:
            # `output` may already exist and be partially populated by a
            # failed fetch attempt; copytree refuses to write into an
            # existing directory, so clear it first.
            if output.exists():
                shutil.rmtree(output)
            shutil.copytree(snapshot_dir, output)
        except OSError as exc:
            _report(f"Cached snapshot at {entry_dir} is unusable: {exc}", fg="red")
            continue

        action = "Using" if fresh_only else "Falling back to"
        hint = " Pass --refresh to fetch fresh schemas." if fresh_only else ""
        _report(
            f"{action} cached schema snapshot {_describe_schema_age(age)}{qualifier}.{hint}"
        )
        return True

    return False


def _fetch_schemas(
    repos_config: Path | None, output: Path, *, refresh: bool = False
) -> None:
    cache_root = _options_cache_root()

    try:
        repos_bytes, source = _repos_config_bytes(repos_config)
    except (click.ClickException, OSError) as exc:
        _report(f"Unable to read repos.json: {exc}", fg="red")
        if _use_cached_schemas(cache_root, checksum=None, output=output):
            return
        raise click.ClickException(
            "Unable to read repos.json and no cached schema snapshot is "
            "available. Check network connectivity or pass --schemas with a "
            "local snapshot."
        ) from exc

    checksum = hashlib.sha256(repos_bytes).hexdigest()
    if not refresh and _use_cached_schemas(
        cache_root, checksum, output, fresh_only=True
    ):
        return

    with tempfile.TemporaryDirectory(prefix="sentry-kube-options-") as temp_dir:
        config_path = Path(temp_dir) / "repos.json"
        try:
            config_path.write_bytes(_repos_config_for_ssh(repos_bytes))
            _report(f"Fetching latest sentry-options schemas over SSH from {source}...")
            _fetch_schemas_with_client(config_path, output)
        except click.ClickException as exc:
            _report(f"Fetch failed: {exc}", fg="red")
            if _use_cached_schemas(cache_root, checksum, output):
                return
            raise click.ClickException(
                "Unable to fetch sentry-options schemas and no cached "
                "snapshot is available. Check network connectivity or pass "
                "--schemas with a local snapshot."
            ) from exc

    try:
        _cache_schema_snapshot(cache_root, checksum, output)
    except OSError as exc:
        # Caching is an optimization; a failure here shouldn't discard an
        # otherwise-successful fetch that's already sitting in `output`.
        _report(f"Fetched fresh schemas, but failed to cache them: {exc}", fg="red")
    else:
        _report("Fetched and cached fresh schema snapshot.", fg="green")


@contextmanager
def _schema_directory(
    schemas_dir: Path | None, repos_config: Path | None, *, refresh: bool = False
) -> Iterator[Path]:
    """Yield a schema snapshot, fetching one when no local snapshot is supplied."""

    if schemas_dir is not None:
        _report(f"Using local schema snapshot at {schemas_dir}")
        yield schemas_dir
        return

    with tempfile.TemporaryDirectory(prefix="sentry-kube-schemas-") as temp_dir:
        fetched_schemas = Path(temp_dir) / "schemas"
        _fetch_schemas(repos_config, fetched_schemas, refresh=refresh)
        yield fetched_schemas


def _command_error(
    target: ConfigMapTarget, action: str, result: subprocess.CompletedProcess[str]
) -> click.ClickException:
    detail = result.stderr.strip() or result.stdout.strip() or "no output"
    return click.ClickException(f"{target.name}: unable to {action}: {detail}")


def _require_patch_permission(
    kubectl: str, target: ConfigMapTarget, configmap_name: str
) -> None:
    result = _run(
        _kubectl_command(
            kubectl,
            target,
            "auth",
            "can-i",
            "patch",
            f"configmap/{configmap_name}",
        )
    )
    if result.returncode != 0:
        raise _command_error(
            target, f"check patch access to ConfigMap {configmap_name}", result
        )
    if result.stdout.strip().lower() != "yes":
        raise click.ClickException(
            f"{target.name}: cannot patch ConfigMap {configmap_name}"
        )


def _read_values(
    kubectl: str,
    target: ConfigMapTarget,
    configmap_name: str,
) -> tuple[str, dict[str, Any], bool]:
    result = _run(
        _kubectl_command(
            kubectl,
            target,
            "get",
            "configmap",
            configmap_name,
            "--output=json",
        )
    )
    if result.returncode != 0:
        raise _command_error(target, f"read ConfigMap {configmap_name}", result)

    try:
        configmap = json.loads(result.stdout)
        metadata = configmap["metadata"]
        resource_version = metadata["resourceVersion"]
        values = json.loads(configmap["data"]["values.json"])
        annotations = metadata.get("annotations", {})
    except (AttributeError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise click.ClickException(
            f"{target.name}: ConfigMap {configmap_name} does not contain a valid "
            "values.json"
        ) from exc

    if not isinstance(resource_version, str):
        raise click.ClickException(
            f"{target.name}: ConfigMap {configmap_name} has no resourceVersion"
        )
    if not isinstance(values, dict) or not isinstance(values.get("options"), dict):
        raise click.ClickException(
            f"{target.name}: ConfigMap {configmap_name} values.json must contain an "
            "options object"
        )
    if not isinstance(values.get("generated_at"), str):
        raise click.ClickException(
            f"{target.name}: ConfigMap {configmap_name} values.json has no generated_at "
            "timestamp"
        )
    has_generated_at_annotation = isinstance(annotations, dict) and isinstance(
        annotations.get("generated_at"), str
    )
    return resource_version, values, has_generated_at_annotation


def _prepare_patch(
    kubectl: str,
    target: ConfigMapTarget,
    option: str,
    value: OptionValue,
) -> PreparedPatch:
    configmap_name = _configmap_name(target)

    # Reading the ConfigMap below proves read access. Check patch access up
    # front too, so a successful dry run has the permissions needed to apply.
    _require_patch_permission(kubectl, target, configmap_name)
    resource_version, values, has_generated_at_annotation = _read_values(
        kubectl, target, configmap_name
    )
    if not has_generated_at_annotation:
        raise click.ClickException(
            f"{target.name}: ConfigMap {configmap_name} has no generated_at annotation"
        )

    previous_value_description = _describe_option(values["options"], option)
    values["options"][option] = value
    # Mounted ConfigMap updates trigger a reload by mtime. Keeping generated_at
    # current also lets the client report meaningful propagation delay.
    values["generated_at"] = _generated_at()
    return PreparedPatch(
        target=target,
        configmap_name=configmap_name,
        resource_version=resource_version,
        generated_at=values["generated_at"],
        values_json=json.dumps(values, separators=(",", ":"), ensure_ascii=False),
        previous_value_description=previous_value_description,
    )


def _generated_at() -> str:
    """Return a source-compatible, unique-enough timestamp for reload metrics."""

    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _apply_patch(kubectl: str, prepared: PreparedPatch) -> None:
    patch = json.dumps(
        [
            {
                "op": "test",
                "path": "/metadata/resourceVersion",
                "value": prepared.resource_version,
            },
            {
                "op": "replace",
                "path": "/data/values.json",
                "value": prepared.values_json,
            },
            {
                "op": "replace",
                "path": "/metadata/annotations/generated_at",
                "value": prepared.generated_at,
            },
        ],
        separators=(",", ":"),
    )
    # ConfigMap payloads can exceed the OS limit for a single argv entry.
    # Each concurrent write owns its file until kubectl finishes reading it.
    try:
        with tempfile.TemporaryDirectory(prefix="sentry-kube-options-patch-") as tmp:
            patch_path = Path(tmp) / "patch.json"
            patch_path.write_text(patch, encoding="utf-8")
            result = _run(
                _kubectl_command(
                    kubectl,
                    prepared.target,
                    "patch",
                    "configmap",
                    prepared.configmap_name,
                    "--type=json",
                    "--patch-file",
                    str(patch_path),
                )
            )
    except OSError as exc:
        raise click.ClickException(
            f"{prepared.target.name}: cannot patch ConfigMap "
            f"{prepared.configmap_name}: {exc}"
        ) from exc
    if result.returncode != 0:
        raise _command_error(
            prepared.target, f"patch ConfigMap {prepared.configmap_name}", result
        )


def _apply_patches(kubectl: str, prepared: list[PreparedPatch]) -> None:
    """Apply every prepared patch in parallel, reporting all failures together.

    Each patch's `test` op is scoped to its own ConfigMap's resourceVersion,
    so one target's write can never affect another's; applying them
    concurrently is as safe as applying them one at a time, just faster.
    """

    report_lock = threading.Lock()
    errors: list[str] = []

    def apply_one(patch: PreparedPatch) -> None:
        try:
            _apply_patch(kubectl, patch)
        except click.ClickException as exc:
            with report_lock:
                errors.append(exc.message)
            return

    _fan_out(prepared, apply_one)

    if errors:
        raise click.ClickException(
            "Some ConfigMaps were not patched:\n" + "\n".join(errors)
        )


def _preflight_patches(
    kubectl: str,
    targets: Iterable[ConfigMapTarget],
    option: str,
    value: OptionValue,
) -> list[PreparedPatch]:
    """Prepare every patch in parallel, reporting all failures together.

    Each target's preflight (permission check + read) only touches that
    target's own ConfigMap, so targets are independent and safe to run
    concurrently. Results are collected keyed by target and replayed in the
    original, sorted target order, so the returned list (and the plan it
    drives) stays deterministic even though the work ran out of order.
    """

    targets = list(targets)
    report_lock = threading.Lock()
    results: dict[ConfigMapTarget, PreparedPatch] = {}
    errors: list[str] = []

    def preflight_one(target: ConfigMapTarget) -> None:
        try:
            patch = _prepare_patch(kubectl, target, option, value)
        except click.ClickException as exc:
            with report_lock:
                errors.append(exc.message)
            return
        with report_lock:
            results[target] = patch

    _fan_out(targets, preflight_one)

    if errors:
        raise click.ClickException(
            "Preflight failed; no ConfigMaps were patched:\n" + "\n".join(errors)
        )
    return [results[target] for target in targets]


def _validate_option_key(
    _ctx: click.Context, _param: click.Parameter, option_key: str
) -> str:
    if not option_key or option_key != option_key.strip():
        raise click.BadParameter("must not be blank or have surrounding whitespace")
    return option_key


def _parse_json_value(value_json: str) -> OptionValue:
    """Parse VALUE as JSON, treating unquoted text as a string.

    `foo` is accepted as shorthand for the JSON string `"foo"` so callers
    do not need to shell-quote plain strings. Anything that parses as JSON
    (numbers, booleans, null, quoted strings, objects, arrays) keeps its
    JSON meaning; only text that fails to parse falls back to being a
    literal string. Schema validation still rejects it if the option
    expects a different type.
    """

    def reject_nonstandard_constant(constant: str) -> None:
        raise ValueError(f"{constant} is not valid JSON")

    def parse_finite_float(number: str) -> float:
        value = float(number)
        if not math.isfinite(value):
            raise ValueError(f"{number} is not a finite JSON number")
        return value

    try:
        return json.loads(
            value_json,
            parse_constant=reject_nonstandard_constant,
            parse_float=parse_finite_float,
        )
    except json.JSONDecodeError:
        # Not JSON-shaped at all (for example `foo` or `on`): treat the raw
        # text as a JSON string so callers do not have to shell-quote it.
        return value_json
    except ValueError as exc:
        # JSON-shaped but explicitly disallowed (NaN, Infinity, overflow):
        # this is almost certainly a mistake, so reject it rather than
        # silently turning it into a string.
        raise click.BadParameter(
            "must be valid JSON; quote strings, for example '\"disabled\"'",
            param_hint="VALUE",
        ) from exc


def _describe_option(values: dict[str, Any], option_key: str) -> str:
    if option_key not in values:
        return "<unset>"
    return json.dumps(values[option_key], separators=(",", ":"), ensure_ascii=False)


def _report_option_type(schemas_dir: Path, namespace: str, option_key: str) -> None:
    schema = json.loads((schemas_dir / namespace / "schema.json").read_text())
    # getsentry-features declares its flags with patternProperties only.
    property_schema = schema.get("properties", {}).get(option_key)
    if property_schema is None:
        return
    # Namespace schemas use local references for shared property definitions.
    visited: set[str] = set()
    while "$ref" in property_schema:
        reference = property_schema["$ref"]
        if not reference.startswith("#/") or reference in visited:
            break
        visited.add(reference)
        property_schema = schema
        for token in reference[2:].split("/"):
            key = token.replace("~1", "/").replace("~0", "~")
            property_schema = property_schema[key]
    expected_type = property_schema.get("type", "schema-defined")
    if isinstance(expected_type, list):
        expected_type = " | ".join(expected_type)
    _echo(f"{option_key} (type: {expected_type})")


def _validate_against_schema(
    schemas_dir: Path,
    option_key: str,
    value: OptionValue,
    namespace: str = DEFAULT_OPTIONS_NAMESPACE,
) -> None:
    """Validate one prospective write with sentry-options' canonical validator.

    This deliberately loads only schemas. Loading a runtime `Options` instance
    would also require a values tree and process-global initialization, neither
    of which belongs in a fleet-management CLI.
    """

    try:
        from sentry_options import OptionsError, SchemaError, SchemaRegistry
    except ImportError as exc:
        raise click.ClickException(
            "sentry-options schema validation is unavailable; install "
            "sentry_options>=1.2.11"
        ) from exc

    try:
        registry = SchemaRegistry.from_directory(schemas_dir)
    except OptionsError as exc:
        raise click.ClickException(
            "Schema validation failed for "
            f"{option_key}: {exc}. "
            "No clusters were contacted."
        ) from exc

    try:
        registry.validate_option(namespace, option_key, value)
    except SchemaError as exc:
        _report_option_type(schemas_dir, namespace, option_key)
        raise click.ClickException(
            f"Schema validation failed for {option_key}: {exc}. "
            "No ConfigMaps were read or patched."
        ) from exc
    except OptionsError as exc:
        raise click.ClickException(
            f"Schema validation failed for {option_key}: {exc}. "
            "No clusters were contacted."
        ) from exc
    else:
        _report_option_type(schemas_dir, namespace, option_key)
    finally:
        # Exceptions retain this frame through their tracebacks. Release the
        # registry now so later garbage collection in a worker cannot drop it.
        del registry


OPTIONS_HELP = """\
\b
Read deployed sentry-options values or make a temporary, incident-only update.

`set` talks directly to the selected Kubernetes ConfigMaps. It never starts a
GoCD pipeline or GitHub Action. It is a dry run by default and requires
`--apply` after every selected ConfigMap has passed preflight. It validates the
requested JSON value with the same native validator the application uses
before contacting clusters, prints the expected type, and previews the current
and proposed values for each region when the value is valid.

When `--schemas` (or `SENTRY_KUBE_OPTIONS_SCHEMAS`) is not supplied, the
command reads `--repos-config` when supplied or the automator's published
`repos.json` otherwise. A matching cached snapshot less than one hour old is
reused; otherwise it fetches through the explicit `sentry_options` client API.
GitHub HTTPS repository URLs in `repos.json` are rewritten to SSH for this
fetch, so the engineer running the command must have a GitHub SSH key with
access to each repository.
Pass `--refresh` to force a fetch. Every successful fetch is cached under
`~/.cache/sentry-kube/options-schemas/`, keyed by a checksum of the
`repos.json` used. If the fetch fails (network down, timeout, etc.), the
cached snapshot for that checksum is used instead, falling back further to the
most recently cached snapshot if needed; each case is reported on stderr so
it's clear whether the validation used fresh or cached schemas.

Scope defaults to every configured Getsentry ConfigMap except retired `us2`,
including both control-silo ConfigMaps. Explicit `--include us2` overrides
that default exclusion. Use either repeated `--include` to include only named
regions, or repeated `--exclude` to start with the fleet and omit named
regions. Configured aliases (such as `saas` for `us`) are accepted. A dry run
always previews this default fleet-wide scope, but `set --apply` refuses to
run against it unless `--include`, `--exclude`, or the explicit
`--all-regions` confirmation flag is also given.

The target is fixed to the Getsentry values ConfigMaps in Kubernetes'
`default` namespace: `sentry-options-getsentry`, plus
`sentry-options-getsentry-control-silo` for control workloads. Options starting
with `feature.` are feature flags and use `sentry-options-getsentry-features`
and `sentry-options-getsentry-features-control-silo` instead. Pass `--namespace`
for any other sentry-options namespace, such as `seer`. Those have no
control-silo ConfigMaps, so only the regional ConfigMaps are selected.

Examples:

\b
# Inspect a value everywhere. Each line includes the region and value.
$ sentry-kube --root ~/dev/ops options get billing.quotas.exceeded.enabled

\b
# Preview a fleet-wide emergency change (the default; no write occurs).
$ sentry-kube --root ~/dev/ops options set \\
    billing.quotas.exceeded.enabled false

\b
# Apply only to US and DE after inspecting the generated plan.
$ sentry-kube --root ~/dev/ops options set \\
    --include us --include de billing.quotas.exceeded.enabled false \\
    --apply

\b
# Apply to all configured regions except a few single tenants.
$ sentry-kube --root ~/dev/ops options set \\
    --exclude st0 --exclude st1 --exclude st2 \\
    billing.quotas.exceeded.enabled false --apply

\b
# Apply to the entire fleet; --all-regions confirms the wide blast radius.
$ sentry-kube --root ~/dev/ops options set \\
    billing.quotas.exceeded.enabled false --all-regions --apply

\b
# Inspect a feature flag. Its value is a full Feature object.
$ sentry-kube --root ~/dev/ops options get feature.organizations:my-flag

\b
# Inspect an option in another namespace.
$ sentry-kube --root ~/dev/ops options get --namespace seer my.option
"""


SET_HELP = """\
\b
Set OPTION in every selected live sentry-options ConfigMap.

Retired `us2` is excluded by default, including with `--all-regions`.
Explicit `--include us2` overrides that default exclusion.

This is an incident-only override. Before contacting a cluster, it validates
OPTION and VALUE against a local snapshot supplied by `--schemas` (or
`SENTRY_KUBE_OPTIONS_SCHEMAS`), or fetches one with
the explicit `sentry_options.fetch_schemas` client API when no snapshot is
supplied. It prints the expected type and uses the native sentry-options
validator. Invalid values, unknown options, and invalid schema snapshots fail
before cluster access or ConfigMap reads. For valid values, it reads every
selected ConfigMap and confirms patch access before the first write.
Without `--apply`, it announces the dry run up front, prints each region's
OPTION old -> new diff (`<unset>` means absent), and makes no changes. If neither `--include` nor `--exclude` narrows the
scope, `--apply` also requires `--all-regions` to confirm the fleet-wide blast
radius; a dry run never requires it. Each write uses the ConfigMap resource
version read during preflight, so it refuses to overwrite a concurrent
change. Every kubectl invocation (preflight and apply alike) is echoed to
stderr as it runs, prefixed with `+`.

VALUE is parsed as JSON when possible (numbers, `true`/`false`/`null`,
quoted strings, objects, arrays). Anything else, such as `on`, is treated
as a plain string, equivalent to `'"on"'`. The option and value must be
valid for the supplied schema snapshot.

A `feature.` option is a feature flag, and VALUE must be its full Feature
object. The schema accepts any `feature.` name, so a misspelled flag is not
rejected: check that the plan shows the flag's current value, not `<unset>`.

Examples:

\b
# Dry run across the entire fleet.
$ sentry-kube --root ~/dev/ops options set \\
    billing.quotas.exceeded.enabled false

\b
# Apply only to a pair of named regions.
$ sentry-kube --root ~/dev/ops options set \\
    --include us --include de billing.quotas.exceeded.enabled false \\
    --apply

\b
# Apply everywhere except one region.
$ sentry-kube --root ~/dev/ops options set \\
    --exclude st0 billing.quotas.exceeded.enabled false \\
    --apply

\b
# Apply to the entire fleet; --all-regions confirms the wide blast radius.
$ sentry-kube --root ~/dev/ops options set \\
    billing.quotas.exceeded.enabled false --all-regions --apply
"""


GET_HELP = """\
\b
Read OPTION from every selected live sentry-options ConfigMap.

Retired `us2` is excluded by default. Explicit `--include us2` overrides
that default exclusion.

`<unset>` means the ConfigMap does not declare the option. The command
requires read access to every selected ConfigMap and does not change anything.
Each output line is `<region>: <value>` (for example `de: 42`). A
control-silo ConfigMap adds a `/control-silo` suffix to the region to tell it
apart from the regional ConfigMap in the same region (for example
`us/control-silo: 0`). Pass `--verbose` to also print each line's ConfigMap
name and kubectl context. Every kubectl invocation is echoed to stderr as it
runs, prefixed with `+`.

Examples:

\b
# Read from the full fleet. Each line shows the region and value.
$ sentry-kube --root ~/dev/ops options get billing.quotas.exceeded.enabled

\b
# Read only the control-silo ConfigMaps in US and control.
$ sentry-kube --root ~/dev/ops options get \\
    --include us --include control --service getsentry-control \\
    billing.quotas.exceeded.enabled
"""


def _target_scope_options(command: Callable[..., Any]) -> Callable[..., Any]:
    """Apply the shared fleet-targeting interface to an options subcommand."""

    command = click.option(
        "--namespace",
        "options_namespace",
        help=(
            "sentry-options namespace to target (default: getsentry-features for "
            "`feature.` options, otherwise getsentry)."
        ),
    )(command)
    command = click.option(
        "--service",
        "services",
        type=click.Choice((GETSENTRY_SERVICE, GETSENTRY_CONTROL_SERVICE)),
        multiple=True,
        help=(
            "Limit targets to a service (default: both). `getsentry` selects "
            "regional ConfigMaps; `getsentry-control` selects the control-silo "
            "ConfigMaps in US and control."
        ),
    )(command)
    command = click.option(
        "--exclude",
        "excluded_regions",
        multiple=True,
        help=(
            "Start with the default fleet (excluding retired us2) and omit this "
            "configured region or alias; "
            "repeat to omit several. Cannot be combined with --include."
        ),
    )(command)
    command = click.option(
        "--include",
        "regions",
        multiple=True,
        help=(
            "Include only this configured region or alias; repeat to include "
            "several. Cannot be combined with --exclude."
        ),
    )(command)
    return command


def _selected_targets(
    regions: Iterable[str],
    excluded_regions: Iterable[str],
    services: Iterable[str],
    options_namespace: str = DEFAULT_OPTIONS_NAMESPACE,
) -> list[ConfigMapTarget]:
    if options_namespace in CONTROL_SILO_OPTIONS_NAMESPACES:
        selected_services = services or (GETSENTRY_SERVICE, GETSENTRY_CONTROL_SERVICE)
    elif GETSENTRY_CONTROL_SERVICE in services:
        raise click.UsageError(
            f"Namespace {options_namespace} has no control-silo ConfigMaps."
        )
    else:
        selected_services = (GETSENTRY_SERVICE,)
    return _find_targets(
        Config(), regions, excluded_regions, selected_services, options_namespace
    )


def _ensure_cluster_access() -> str:
    """Resolve kubectl and warm gcloud auth once, before any concurrent work.

    Fanning out kubectl calls across many threads without warming auth first
    could have every worker trigger its own gcloud token refresh at once,
    racing on gcloud's local credential cache.
    """

    kubectl = str(ensure_kubectl())
    ensure_gcloud_reauthed()
    return kubectl


@click.group(help=OPTIONS_HELP)
def options() -> None:
    pass


@options.command("set", help=SET_HELP, cls=_OptionsCommand)
@click.argument("option_key", metavar="OPTION", callback=_validate_option_key)
@click.argument("value_json", metavar="VALUE")
@click.option(
    "--schemas",
    "schemas_dir",
    type=click.Path(path_type=Path, file_okay=False, dir_okay=True, readable=True),
    required=False,
    envvar=SCHEMAS_ENVVAR,
    help=(
        "Optional schema snapshot root containing {namespace}/schema.json. If omitted, "
        "uses a snapshot cached for up to one hour or fetches one with sentry_options."
    ),
)
@click.option(
    "--repos-config",
    type=click.Path(path_type=Path, dir_okay=False, readable=True),
    envvar=REPOS_CONFIG_ENVVAR,
    help=(
        "repos.json to use when fetching schemas (default: published automator "
        "config; ignored with --schemas)."
    ),
)
@click.option(
    "--refresh",
    is_flag=True,
    help=(
        "Bypass the one-hour schema cache and fetch a fresh snapshot "
        "(ignored with --schemas). Failed fetches still fall back to cached schemas."
    ),
)
@_target_scope_options
@click.option(
    "--apply",
    is_flag=True,
    help="Apply the patches. Without this flag, only preflight and show the plan.",
)
@click.option(
    "--all-regions",
    is_flag=True,
    help=(
        "Confirm applying to the entire fleet when neither --include nor "
        "--exclude is given. Required together with --apply in that case; a "
        "dry run (no --apply) always previews the full fleet without it."
    ),
)
def set_option(
    option_key: str,
    value_json: str,
    schemas_dir: Path | None,
    repos_config: Path | None,
    refresh: bool,
    regions: tuple[str, ...],
    excluded_regions: tuple[str, ...],
    services: tuple[str, ...],
    options_namespace: str | None,
    apply: bool,
    all_regions: bool,
) -> None:
    if apply and not regions and not excluded_regions and not all_regions:
        raise click.UsageError(
            "Refusing to apply to the entire fleet without confirmation. Pass "
            "--include or --exclude to scope the change, or pass --all-regions "
            "to confirm applying everywhere."
        )

    if not apply:
        _report("dry-run; no changes will be made (pass --apply to apply)")

    value = _parse_json_value(value_json)
    namespace = _resolve_options_namespace(options_namespace, option_key)

    # Invalid values should fail before cluster access or ConfigMap reads.
    with _schema_directory(schemas_dir, repos_config, refresh=refresh) as schema_path:
        _validate_against_schema(schema_path, option_key, value, namespace)

    kubectl = _ensure_cluster_access()
    targets = _selected_targets(regions, excluded_regions, services, namespace)
    value_description = json.dumps(value, separators=(",", ":"), ensure_ascii=False)

    _report(f"Preflighting {len(targets)} ConfigMap target(s)")
    prepared = _preflight_patches(
        kubectl,
        targets,
        option_key,
        value,
    )

    configmap_count = f"{len(prepared)} ConfigMap{'s' if len(prepared) != 1 else ''}"
    mode = "APPLYING" if apply else "DRY RUN"
    verb = "will set" if apply else "would set"
    _echo(
        f"{mode}: {verb} {option_key}={value_description} in {configmap_count}",
        fg="yellow",
    )
    for patch in prepared:
        if patch.previous_value_description == value_description:
            change = "no changes"
        else:
            previous = click.style(
                patch.previous_value_description, fg="red", bold=True
            )
            proposed = click.style(value_description, fg="green", bold=True)
            change = f"{previous} -> {proposed}"
        _echo(
            f"  {patch.target.short_label}: {option_key} {change} "
            f"({patch.target.name}; {patch.configmap_name}; {patch.target.context})"
        )

    if not apply:
        return

    _apply_patches(kubectl, prepared)
    _echo(
        f"APPLIED: set {option_key}={value_description} in {configmap_count}",
        fg="green",
    )


def _read_one_option(
    kubectl: str, target: ConfigMapTarget, option_key: str, verbose: bool
) -> str:
    """Read one option from one target and format it as a ready-to-print line."""

    configmap_name = _configmap_name(target)
    _, values, _ = _read_values(kubectl, target, configmap_name)

    value_description = _describe_option(values["options"], option_key)
    if verbose:
        return (
            f"{target.name}: {value_description} ({configmap_name}; {target.context})"
        )
    return f"{target.short_label}: {value_description}"


def _read_and_print_option(
    kubectl: str,
    targets: Iterable[ConfigMapTarget],
    option_key: str,
    verbose: bool,
) -> None:
    """Read one option from every target in parallel, printing as results land.

    Each target is printed as soon as it is read, so slow or failing targets
    never hold up or hide results from targets that finished first. Printing
    is serialized with a lock so concurrent worker threads never interleave
    partial lines.
    """

    print_lock = threading.Lock()
    errors: list[str] = []

    def read_one(target: ConfigMapTarget) -> None:
        try:
            line = _read_one_option(kubectl, target, option_key, verbose)
        except click.ClickException as exc:
            with print_lock:
                errors.append(exc.message)
            return
        _echo(line)

    _fan_out(targets, read_one)

    if errors:
        raise click.ClickException(
            "Could not read every selected ConfigMap:\n" + "\n".join(errors)
        )


@options.command("get", help=GET_HELP, cls=_OptionsCommand)
@click.argument("option_key", metavar="OPTION", callback=_validate_option_key)
@_target_scope_options
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Also print each target's ConfigMap name and kubectl context.",
)
def get_option(
    option_key: str,
    regions: tuple[str, ...],
    excluded_regions: tuple[str, ...],
    services: tuple[str, ...],
    options_namespace: str | None,
    verbose: bool,
) -> None:
    namespace = _resolve_options_namespace(options_namespace, option_key)
    targets = _selected_targets(regions, excluded_regions, services, namespace)
    kubectl = _ensure_cluster_access()
    _report(f"Reading {len(targets)} ConfigMap target(s)")
    _read_and_print_option(kubectl, targets, option_key, verbose)
