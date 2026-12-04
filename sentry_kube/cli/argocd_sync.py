from datetime import datetime, timezone
from typing import Any, Optional

import click
from kubernetes import client
from kubernetes.client.rest import ApiException

from libsentrykube.cluster import Cluster
from libsentrykube.utils import die, kube_get_client

__all__ = ("argocd_sync",)

APPLICATION = {
    "group": "argoproj.io",
    "version": "v1alpha1",
    "namespace": "argocd",
    "plural": "applications",
}

# Entries in the Application's spec.info. The root ApplicationSet ignores
# /spec/info, so they stay until this command changes them.
OFF_REASON = "autosync_off_reason"
OFF_ACTOR = "autosync_off_actor"
OFF_TIME = "autosync_off_time"
ON_ACTOR = "autosync_on_actor"
ON_TIME = "autosync_on_time"


def argocd_app_name(service: str, cluster: Cluster, hub_context: str) -> str:
    context = cluster.services_data["context"]
    if context == hub_context:
        return service
    tail = context.rsplit("_", 1)[-1] if context.startswith("gke_") else None
    return (
        f"{cluster.services_data.get('cluster_name') or tail or cluster.name}-{service}"
    )


def autosync_enabled(automated: Optional[dict[str, Any]]) -> bool:
    return automated is not None and automated.get("enabled", True)


def sync_patch(
    automated: Optional[dict[str, Any]],
    autosync: Optional[bool],
    selfheal: Optional[bool],
) -> dict[str, Any]:
    patch: dict[str, Any] = {
        "enabled": autosync_enabled(automated) if autosync is None else autosync
    }
    if selfheal is not None:
        patch["selfHeal"] = selfheal
    return {"spec": {"syncPolicy": {"automated": patch}}}


def autosync_info(
    info: list[dict[str, str]],
    actor: str,
    time: str,
    off_reason: Optional[str],
) -> list[dict[str, str]]:
    """
    Record who turned autosync off or on, and when, in spec.info.

    A reason means autosync is being turned off; None means on. Turning it on
    clears the off entries. The on entries stay through an off, so an
    Application that was turned on here and later turned off without a reason
    stands out. Other entries are kept.
    """
    if off_reason is None:
        fields = {ON_ACTOR: actor, ON_TIME: time}
        drop = {OFF_REASON, OFF_ACTOR, OFF_TIME, *fields}
    else:
        fields = {OFF_REASON: off_reason, OFF_ACTOR: actor, OFF_TIME: time}
        drop = set(fields)
    kept = [entry for entry in info if entry["name"] not in drop]
    return kept + [{"name": name, "value": value} for name, value in fields.items()]


def current_user() -> str:
    """The user that the Kubernetes API server authenticated, such as an email."""
    review = client.AuthenticationV1Api(kube_get_client()).create_self_subject_review(
        client.V1SelfSubjectReview()
    )
    user = review.status.user_info if review.status else None
    if user is None or not user.username:
        raise click.ClickException("Could not tell which user you are signed in as.")
    username: str = user.username
    return username


def describe(app: dict[str, Any]) -> str:
    automated = (app["spec"].get("syncPolicy") or {}).get("automated")
    enabled = autosync_enabled(automated)
    autosync = "on" if enabled else "off"
    self_heal = "on" if (automated or {}).get("selfHeal") else "off"
    line = f"{app['metadata']['name']}: autosync={autosync} self-heal={self_heal}"
    info = {e["name"]: e["value"] for e in app["spec"].get("info") or []}
    if not enabled and OFF_REASON in info:
        line += (
            f" (off by {info.get(OFF_ACTOR)} at {info.get(OFF_TIME)}:"
            f" {info[OFF_REASON]})"
        )
    return line


def on_off(ctx, param, value: Optional[str]) -> Optional[bool]:
    return None if value is None else value == "on"


@click.command()
@click.argument("service")
@click.option(
    "--autosync",
    type=click.Choice(["on", "off"]),
    callback=on_off,
    help="Toggle automated sync.",
)
@click.option(
    "--selfheal",
    type=click.Choice(["on", "off"]),
    callback=on_off,
    help="Toggle self-heal.",
)
@click.option(
    "--reason",
    help="Why autosync is being turned off, such as an incident ID. "
    "Required with --autosync off.",
)
@click.pass_context
def argocd_sync(
    ctx: click.Context,
    service: str,
    autosync: Optional[bool],
    selfheal: Optional[bool],
    reason: Optional[str],
) -> None:
    """
    Show or toggle ArgoCD autosync and self-heal for a service.

    Targets the Application for SERVICE on the cluster selected with -c.
    With no toggles, prints the current state.

    Toggling autosync records who did it and when in the Application's
    info fields, which show in the Argo CD UI.
    """
    if autosync is False and not reason:
        raise click.UsageError("--reason is required with --autosync off.")
    if reason is not None and autosync is not False:
        raise click.UsageError("--reason only applies with --autosync off.")

    api = client.CustomObjectsApi(kube_get_client())
    name = argocd_app_name(service, ctx.obj.cluster, ctx.obj.context_name)

    try:
        app = api.get_namespaced_custom_object(name=name, **APPLICATION)
        if autosync is not None or selfheal is not None:
            automated = (app["spec"].get("syncPolicy") or {}).get("automated")
            body = sync_patch(automated, autosync, selfheal)
            if autosync is not None:
                body["spec"]["info"] = autosync_info(
                    app["spec"].get("info") or [],
                    current_user(),
                    datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    reason,
                )
            app = api.patch_namespaced_custom_object(
                name=name, body=body, **APPLICATION
            )
    except ApiException as e:
        if e.status == 404:
            die(f"ArgoCD Application '{name}' not found.")
        raise

    click.echo(describe(app))
