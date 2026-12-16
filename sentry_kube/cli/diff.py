import contextlib
import copy
import json
import os
import shlex
import shutil
import subprocess
import tempfile
from typing import Any, Iterator, List, Mapping, Tuple

import click
import yaml

from libsentrykube.kube import resolve_ssa_flags
from libsentrykube.utils import (
    ensure_kubectl,
    macos_notify,
)
from sentry_kube.cli.render import _render
from sentry_kube.cli.util import _set_deployment_image_env, allow_for_all_services

__all__ = ("diff",)


KUBECTL_DIFF_CONCURRENCY: int = int(
    os.environ.get("SENTRY_KUBE_KUBECTL_DIFF_CONCURRENCY", 1)
)


LAST_APPLIED_ANNOTATION = "kubectl.kubernetes.io/last-applied-configuration"
DEFAULT_EXTERNAL_DIFF = "diff -u -N"


def _diff_env(important_diffs_only: bool) -> Mapping[str, str] | None:
    """
    Build the environment for the diff tool, with --important-diffs-only support
    """
    new_env = None
    if important_diffs_only:
        new_env = copy.deepcopy(os.environ)

        # Since we inject our wrapper tool into KUBECTL_EXTERNAL_DIFF env
        # variable, this can conflict when user uses KUBECTL_EXTERNAL_DIFF
        # along with --important-diffs-only
        #
        # To honor user defined KUBECTL_EXTERNAL_DIFF, we need to preserve
        # original KUBECTL_EXTERNAL_DIFF into ORIG_KUBECTL_EXTERNAL_DIFF env
        # variable. This allow us to run user defined diff tool in the wrapper
        #
        orig_kubectl_external_diff = new_env.get("KUBECTL_EXTERNAL_DIFF")
        if orig_kubectl_external_diff:
            new_env["ORIG_KUBECTL_EXTERNAL_DIFF"] = orig_kubectl_external_diff

        # Inject our wrapper into KUBECTL_EXTERNAL_DIFF env to filter out unwanted info

        # Find out where the important-diffs-only script is located
        binary_name = "important-diffs-only"
        kubectl_external_diff_cmd = shutil.which(binary_name)
        if not kubectl_external_diff_cmd:
            raise click.ClickException(f"Could not find {binary_name} in PATH")

        new_env["KUBECTL_EXTERNAL_DIFF"] = kubectl_external_diff_cmd

    return new_env


class KubectlDiffForbidden(click.ClickException):
    """
    kubectl diff was denied, usually because its dry-run patch needs patch
    permissions.
    """


def _run_kubectl_diff(kubectl_cmd: List[str], important_diffs_only: bool) -> str:
    """
    Run kubectl diff with --important-diffs-only support
    """
    try:
        return _run_diff_cmd(kubectl_cmd, _diff_env(important_diffs_only))
    except click.ClickException as e:
        if "(Forbidden)" in e.message:
            raise KubectlDiffForbidden(e.message) from e
        raise


def _run_diff_cmd(cmd: List[str], env: Mapping[str, str] | None) -> str:
    child_process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    stdout, stderr = child_process.communicate()
    child_process_output = stdout.decode("utf-8")
    child_process_error = stderr.decode("utf-8") if stderr else ""

    # kubectl diff (and diff(1)) exit codes:
    #   0 = no differences
    #   1 = differences found (normal)
    #   >1 = actual error
    #   <0 = killed by signal (POSIX)
    if child_process.returncode not in (0, 1):
        error_msg = "'kubectl diff' returned an error"
        if child_process_error:
            error_msg += f"\n{child_process_error}"
        raise click.ClickException(error_msg)

    if child_process_error:
        click.echo(child_process_error, err=True)

    return child_process_output


def should_skip_line(line: str) -> bool:
    return any(
        [keyword in line for keyword in ['"apiVersion"', '"kind"', '"metadata"']]
    ) or any(
        [
            "kubectl.kubernetes.io/last-applied-configuration" in line,
            "diff -u -N" in line,
        ]
    )


def print_diff_string(line: str) -> None:
    if "---" in line:
        click.echo("\n")

    if line.startswith("+"):
        click.secho(line, fg="green")
    elif line.startswith("-"):
        click.secho(line, fg="red")
    else:
        click.echo(line)


def print_diff(output: List[str]) -> None:
    for line in output:
        if should_skip_line(line):
            continue
        print_diff_string(line)


@contextlib.contextmanager
def _dump_yaml_docs_to_tmpdir(yaml_docs: List[str]) -> Iterator[str]:
    with tempfile.TemporaryDirectory() as tmpdirname:
        for yaml_doc in yaml_docs:
            with tempfile.NamedTemporaryFile(
                delete=False, prefix=f"{tmpdirname}/", suffix=".yaml"
            ) as f:
                f.write(yaml_doc.encode("utf-8"))

        yield tmpdirname


def _diff_kubectl(
    ctx,
    definitions,
    server_side: bool = False,
    force_conflicts: bool = False,
    important_diffs_only: bool = False,
) -> Tuple[bool, List[str]]:
    """
    Run kubectl-based diff concurrently and print out the results in color.
    """
    # Handle scenarios where an empty definitions is passed in, like when filters
    # don't have any matches
    if not definitions:
        return (False, [])

    click.echo("Waiting on kubectl diff.")
    cmd = [
        f"{ensure_kubectl()}",
        "--context",
        ctx.obj.context_name,
        "diff",
        f"--server-side={str(bool(server_side)).lower()}",
    ]
    if server_side and force_conflicts:
        cmd.append("--force-conflicts")

    # kubectl diff --concurrency won't have any effect if the input is STDIN
    # (due to its internal visitor implementation).
    # It needs multiple files to fully utilize concurrency implementation.
    yaml_docs = [
        yaml.dump(yaml_doc)
        for yaml_doc in yaml.load_all(
            definitions.decode("utf-8"), Loader=yaml.SafeLoader
        )
    ]

    cmd.append(f"--concurrency={KUBECTL_DIFF_CONCURRENCY}")
    with _dump_yaml_docs_to_tmpdir(yaml_docs) as tmpdirname:
        output = _run_kubectl_diff(
            cmd + ["-f", tmpdirname],
            important_diffs_only=important_diffs_only,
        )

    return _report_diff_output(output)


def _report_diff_output(output: str) -> Tuple[bool, List[str]]:
    if not output or output.isspace():
        return (False, [])

    lines = output.split("\n")
    print_diff(lines)
    macos_notify("sentry-kube diff", "Diff complete.")

    has_diffs = len(lines) > 0
    return (has_diffs, lines)


def _api_group(api_version: str) -> str:
    return api_version.rpartition("/")[0]


def _object_filename(doc: dict[str, Any]) -> str:
    """
    Mirror kubectl diff's file naming: <group>.<version>.<kind>.<namespace>.<name>
    """
    metadata = doc.get("metadata") or {}
    parts = [
        doc["apiVersion"].replace("/", "."),
        doc["kind"],
        metadata.get("namespace"),
        metadata["name"],
    ]
    return ".".join(part for part in parts if part)


def _find_live_object(
    live_objects: List[dict[str, Any]], local: dict[str, Any]
) -> dict[str, Any] | None:
    local_metadata = local.get("metadata") or {}
    local_namespace = local_metadata.get("namespace")
    for live in live_objects:
        live_metadata = live.get("metadata") or {}
        if (
            _api_group(live["apiVersion"]) == _api_group(local["apiVersion"])
            and live["kind"] == local["kind"]
            and live_metadata.get("name") == local_metadata.get("name")
            and (
                local_namespace is None
                or live_metadata.get("namespace") == local_namespace
            )
        ):
            return live
    return None


def _prune_to_shape(live: Any, *shapes: Any) -> Any:
    """
    Keep only the parts of a live object that appear in at least one of
    `shapes`. This drops status, server-managed metadata and API server
    defaults, so they don't show up as diffs against the local manifest.

    Lists are matched by position. Live list items with no counterpart in any
    shape are kept whole, since applying would remove them.
    """
    if isinstance(live, dict):
        dict_shapes = [shape for shape in shapes if isinstance(shape, dict)]
        if not dict_shapes:
            return live
        return {
            key: _prune_to_shape(value, *(shape.get(key) for shape in dict_shapes))
            for key, value in live.items()
            if any(key in shape for shape in dict_shapes)
        }
    if isinstance(live, list):
        list_shapes = [shape for shape in shapes if isinstance(shape, list)]
        if not list_shapes:
            return live
        return [
            _prune_to_shape(
                item, *(shape[index] for shape in list_shapes if index < len(shape))
            )
            for index, item in enumerate(live)
        ]
    return live


def _mask_secret_data(live: dict[str, Any] | None, local: dict[str, Any]) -> None:
    """
    Hide Secret values the same way kubectl diff does.
    """
    for field in ("data", "stringData"):
        live_data = (live or {}).get(field) or {}
        local_data = local.get(field) or {}
        for key in live_data.keys() | local_data.keys():
            if live_data.get(key) == local_data.get(key):
                live_data[key] = local_data[key] = "***"
                continue
            if key in live_data:
                live_data[key] = "*** (before)"
            if key in local_data:
                local_data[key] = "*** (after)"


def _get_live_objects(context_name: str, manifests_dir: str) -> List[dict[str, Any]]:
    result = subprocess.run(
        [
            ensure_kubectl(),
            "--context",
            context_name,
            "get",
            "-f",
            manifests_dir,
            "--ignore-not-found",
            "-o",
            "json",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise click.ClickException(f"'kubectl get' returned an error\n{result.stderr}")
    if result.stderr:
        click.echo(result.stderr, err=True)
    if not result.stdout.strip():
        return []

    data = json.loads(result.stdout)
    if data.get("kind") == "List":
        return data.get("items") or []
    return [data]


def _diff_read_only(
    ctx,
    definitions,
    important_diffs_only: bool = False,
) -> Tuple[bool, List[str]]:
    """
    Diff local manifests against live objects using only `get` permissions.

    `kubectl diff` sends a dry-run patch to the API server, which needs patch
    permissions. Instead, fetch the live objects, prune them to the fields that
    the local manifest or the last applied configuration set, and diff the two
    with the same external diff tool that `kubectl diff` would use.
    """
    if not definitions:
        return (False, [])

    local_docs = [
        doc
        for doc in yaml.load_all(definitions.decode("utf-8"), Loader=yaml.SafeLoader)
        if doc
    ]

    click.echo("Waiting on kubectl get.")
    with _dump_yaml_docs_to_tmpdir([yaml.dump(doc) for doc in local_docs]) as tmpdir:
        live_objects = _get_live_objects(ctx.obj.context_name, tmpdir)

    with (
        tempfile.TemporaryDirectory(prefix="LIVE-") as live_dir,
        tempfile.TemporaryDirectory(prefix="MERGED-") as merged_dir,
    ):
        for local in local_docs:
            filename = _object_filename(local)
            live = _find_live_object(live_objects, local)
            if live is not None:
                annotations = live.get("metadata", {}).get("annotations") or {}
                last_applied = annotations.get(LAST_APPLIED_ANNOTATION)
                live = _prune_to_shape(
                    live, local, json.loads(last_applied) if last_applied else None
                )
            if local["kind"] == "Secret":
                _mask_secret_data(live, local)

            if live is not None:
                with open(os.path.join(live_dir, filename), "w") as f:
                    yaml.safe_dump(live, f)
            with open(os.path.join(merged_dir, filename), "w") as f:
                yaml.safe_dump(local, f)

        env = _diff_env(important_diffs_only)
        external_diff = (env or os.environ).get(
            "KUBECTL_EXTERNAL_DIFF", DEFAULT_EXTERNAL_DIFF
        )
        output = _run_diff_cmd(shlex.split(external_diff) + [live_dir, merged_dir], env)

    return _report_diff_output(output)


def _diff(
    ctx,
    services,
    filters,
    server_side: bool | None = None,
    force_conflicts: bool | None = None,
    important_diffs_only: bool = False,
    use_canary: bool = False,
    allow_jobs: bool = False,
    deployment_image: str | None = None,
    read_only: bool = False,
) -> Tuple[bool, List[str]]:
    if read_only:
        if server_side is not None or force_conflicts is not None:
            raise click.UsageError(
                "--read-only can't be combined with --server-side or --force-conflicts."
            )
        if not ctx.obj.quiet_mode:
            click.echo("Using read-only diff.")
    else:
        effective_server_side, effective_force_conflicts = resolve_ssa_flags(
            services, server_side, force_conflicts, region_name=ctx.obj.customer_name
        )

        if not ctx.obj.quiet_mode:
            mode = "server-side" if effective_server_side else "client-side"
            if effective_server_side and effective_force_conflicts:
                mode += " (force-conflicts)"
            click.echo(f"Using {mode} apply.")

    _set_deployment_image_env(services, deployment_image)

    click.echo(f"Rendering services: {', '.join(services)}")
    skip_kinds = ("Job",) if not allow_jobs else None
    definitions = "".join(
        _render(
            ctx,
            services,
            skip_kinds=skip_kinds,
            filters=filters,
            use_canary=use_canary,
        ),
    ).encode("utf-8")

    if use_canary:
        click.secho(
            "--use-canary specificed, limiting to canaries.",
            fg="red",
        )

    if read_only:
        return _diff_read_only(
            ctx=ctx,
            definitions=definitions,
            important_diffs_only=important_diffs_only,
        )

    try:
        return _diff_kubectl(
            ctx=ctx,
            definitions=definitions,
            server_side=effective_server_side,
            force_conflicts=effective_force_conflicts,
            important_diffs_only=important_diffs_only,
        )
    except KubectlDiffForbidden as e:
        click.secho(e.message, fg="yellow", err=True)
        click.secho(
            "kubectl diff was forbidden, falling back to a read-only diff.",
            fg="yellow",
            err=True,
        )
        return _diff_read_only(
            ctx=ctx,
            definitions=definitions,
            important_diffs_only=important_diffs_only,
        )


@click.command()
@click.pass_context
@click.option("--filter", "filters", multiple=True)
# NOTE(dfedorov): Should be flag, but not sure where
# it is used, so keeping it this way to avoid breaking changes.
@click.option(
    "--server-side/--no-server-side",
    is_flag=True,
    default=None,
    help="Use server-side diff (overrides service-level flag)",
)
@click.option(
    "--force-conflicts/--no-force-conflicts",
    is_flag=True,
    default=None,
    help="Force conflicts resolution during server-side diff (overrides service-level flag)",
)
@click.option(
    "--important-diffs-only",
    "-i",
    is_flag=True,
    help="Ignore diffs which consist only of generation, image, and configVersion",
)
@click.option("--use-canary", is_flag=True, default=False)
@click.option(
    "--allow-jobs",
    "-j",
    is_flag=True,
    help="Allows regular diff/apply to spawn Jobs",
)
@click.option(
    "--deployment-image",
    type=str,
    help="Override the deployment image for the services",
)
@click.option(
    "--read-only",
    is_flag=True,
    help=(
        "Diff against live objects with only read permissions, instead of a "
        "server dry-run. Approximate: values the API server normalizes (such as "
        "resource quantities) can show up as diffs, and admission webhooks and "
        "validation don't run."
    ),
)
@allow_for_all_services
def diff(
    ctx,
    services,
    filters,
    server_side: bool | None,
    force_conflicts: bool | None,
    important_diffs_only: bool,
    use_canary: bool,
    allow_jobs: bool,
    deployment_image: str | None = None,
    read_only: bool = False,
):
    """
    Render a diff between production and local configs, using a wrapper around
    "kubectl diff".

    This is non-destructive and tells you what would be applied, if
    anything, with your current changes.
    """

    (has_diffs, _) = _diff(
        ctx=ctx,
        services=services,
        filters=filters,
        server_side=server_side,
        force_conflicts=force_conflicts,
        important_diffs_only=important_diffs_only,
        use_canary=use_canary,
        allow_jobs=allow_jobs,
        deployment_image=deployment_image,
        read_only=read_only,
    )
    ctx.exit(has_diffs)
