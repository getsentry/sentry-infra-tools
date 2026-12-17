import subprocess
from pathlib import Path
from typing import Sequence

import click

from libsentrykube.config import Config
from libsentrykube.context import init_cluster_context
from libsentrykube.kube import render_services
from libsentrykube.lint import lint_and_print
from libsentrykube.reversemap import build_index
from libsentrykube.service import get_service_path
from libsentrykube.utils import workspace_root


@click.command()
@click.argument("filename", nargs=-1)
@click.option("--skip-region", multiple=True)
@click.option("--include-region", multiple=True)
@click.option(
    "--stage",
    type=str,
    default=None,
    help="Stage to operate on. Only regions with matching stage will be validated.",
    envvar="SENTRY_KUBE_STAGE",
)
@click.option(
    "--combine",
    is_flag=True,
    help="Use combined service evaluation",
)
def test_services(
    filename: Sequence[str],
    skip_region: Sequence[str],
    include_region: Sequence[str],
    stage: str | None,
    combine: bool = False,
) -> None:
    """
    Identifies the sentry-kube k8s services that may have been modified
    by the PR based on the changeset and lints/tests each of them.

    We lint/test only the relevant services in order to avoid having to render
    every single service for all clusters as that would take several
    minutes.
    """
    # Ensure --skip-region and --include-region are mutually exclusive
    if skip_region and include_region:
        raise click.ClickException(
            "--skip-region and --include-region are mutually exclusive"
        )

    # reversemap.build_index builds a Trie like data structure that
    # keeps a reverse mapping between files on disk and services
    # impacted by changes to those files.
    # We use it to identify services from the changeset.
    index = build_index(stage=stage)
    resources_to_render = set()

    for file in filename:
        path = Path(file)
        resources_to_render.update(index.get_resources_for_path(path))

    lint_errors_count = 0

    for resource in resources_to_render:
        # Skip specified regions
        if skip_region and resource.customer_name in skip_region:
            click.echo(f"Skipping {resource.customer_name} {resource.cluster_name}")
            continue

        # Only include specified regions if --include-region is used
        if include_region and resource.customer_name not in include_region:
            click.echo(f"Skipping {resource.customer_name} {resource.cluster_name}")
            continue

        click.echo(
            f"Validating {resource.customer_name} {resource.cluster_name}", err=True
        )
        init_cluster_context(resource.customer_name, resource.cluster_name)

        if resource.service_name is not None:
            service_path = get_service_path(resource.service_name)
            config_root = Config().silo_regions[resource.customer_name].k8s_config.root
            root_config = workspace_root() / config_root
            policies_paths = [
                Path(root_config) / "policy",
                Path(service_path) / "policy",
            ]

            rendered_lint = render_services(
                resource.customer_name, resource.cluster_name, [resource.service_name]
            )
            click.echo(f"Linting resource {resource.service_name}")
            lint_errors_count += lint_and_print(
                resource.customer_name,
                resource.cluster_name,
                resource.service_name,
                rendered_lint,
            )

            rendered_validate = list(
                render_services(
                    resource.customer_name,
                    resource.cluster_name,
                    [resource.service_name],
                )
            )
            click.echo(f"Testing resource {resource.service_name}")
            for path in policies_paths:
                if path.exists() and path.is_dir():
                    click.echo(f"Evaluating policies in {path}")
                    if combine:
                        rendered_docs = "\n---\n".join(rendered_validate)
                        cmd = [
                            "conftest",
                            "test",
                            "--policy",
                            str(path),
                            "--combine",
                            "-",
                        ]
                        result = subprocess.run(
                            cmd, input=rendered_docs, capture_output=True, text=True
                        )
                        click.echo(result.stdout)
                        if not result.stdout or result.returncode != 0:
                            raise click.ClickException("Validation failed")
                    else:
                        for doc in rendered_validate:
                            cmd = ["conftest", "test", "--policy", str(path), "-"]
                            result = subprocess.run(
                                cmd, input=doc, capture_output=True, text=True
                            )
                            click.echo(result.stdout)
                            if not result.stdout or result.returncode != 0:
                                raise click.ClickException("Validation failed")

    if lint_errors_count > 0:
        raise click.ClickException(f"{lint_errors_count} Lint violations")


if __name__ == "__main__":
    test_services()
