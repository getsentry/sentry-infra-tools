import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, List, Mapping, Optional

import click
import google.auth
import googleapiclient.discovery

from libsentrykube.utils import die


def extract_bastion_user_sa_info() -> Mapping[str, Any]:
    # If GOOGLE_APPLICATION_CREDENTIALS is specified, read the service account
    # credentials from that file path.
    sa_creds_file = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if sa_creds_file:
        return json.loads(Path(sa_creds_file).read_text())

    import sqlite3

    conn = sqlite3.connect(Path("~/.config/gcloud/credentials.db").expanduser())
    c = conn.cursor()
    item = c.execute(
        'SELECT value FROM "credentials" WHERE account_id LIKE '
        '"bastion-user-%@internal-sentry.iam.gserviceaccount.com"'
    ).fetchone()
    if not item:
        raise Exception(
            "Failed to extract credentials for your bastion-user "
            "Service Account from gcloud. "
            "See https://github.com/getsentry/ops/blob/master/docs/gcloud.md"
        )
    return json.loads(item[0])


def lookup_zone(host, project, region):
    out = subprocess.check_output(
        [
            "gcloud",
            "compute",
            "instances",
            "list",
            "--project",
            project,
            "--filter",
            f"name={host}",
            "--format",
            "get(zone)",
        ],
    )

    if out:
        zone = out.decode("utf-8").strip()[-1]
        click.echo(
            f"Looked up zone for `{host}` in project `{project}` and region `{region}`: {zone=}"
        )
        return zone
    else:
        click.echo(
            f"Unable to look up zone for `{host}` in project `{project}` and region `{region}`"
        )
        out = subprocess.check_output(
            [
                "gcloud",
                "compute",
                "instances",
                "list",
                "--project",
                project,
                "--filter",
                f"zone:{region}",
                "--format",
                "get(name)",
            ],
        )

        hosts = sorted(out.decode("utf-8").split())
        filtered_hosts = [h for h in hosts if not h.startswith("gke-")]
        newline = "\n"
        click.echo(f"Did you mean to use one of: \n\n{newline.join(filtered_hosts)}")
        die()


def default_credentials() -> Any:
    """
    Application default credentials, without google.auth's warning that no
    default project is set (every call here passes the project explicitly).
    """
    auth_logger = logging.getLogger("google.auth._default")
    previous_level = auth_logger.level
    auth_logger.setLevel(logging.ERROR)
    try:
        credentials, _ = google.auth.default()
    finally:
        auth_logger.setLevel(previous_level)
    return credentials


def build_api(service: str, version: str) -> Any:
    """
    A Google API client using application default credentials. The discovery
    file cache is off because it logs that it needs oauth2client.
    """
    return googleapiclient.discovery.build(
        service, version, credentials=default_credentials(), cache_discovery=False
    )


def get_all_gke_clusters(project: str) -> List[Any]:
    container_resource = build_api("container", "v1")
    clusters_resource = container_resource.projects().locations().clusters()
    request = clusters_resource.list(parent=f"projects/{project}/locations/-")
    return request.execute()["clusters"]


def get_release_channel(project: str, zone: str, channel: str) -> Mapping[str, Any]:
    """The release channel's server config: defaultVersion, validVersions, ..."""
    container_resource = build_api("container", "v1")
    server_config_request = (
        container_resource.projects()
        .zones()
        .getServerconfig(projectId=project, zone=zone)
    )
    response = server_config_request.execute()
    try:
        return [ch for ch in response["channels"] if ch["channel"] == channel][0]
    except KeyError:
        raise Exception("Bad channel API response")


def get_channel_versions(project: str, zone: str, channel: str) -> List[str]:
    try:
        return get_release_channel(project, zone, channel)["validVersions"]
    except KeyError:
        raise Exception("Bad channel API response")


def get_gke_cluster(project: str, location: str, name: str) -> Mapping[str, Any]:
    container_resource = build_api("container", "v1")
    return (
        container_resource.projects()
        .locations()
        .clusters()
        .get(name=f"projects/{project}/locations/{location}/clusters/{name}")
        .execute()
    )


def list_gke_operations(project: str, location: str) -> List[Mapping[str, Any]]:
    """Recent operations in the location; GKE keeps them for a few days."""
    container_resource = build_api("container", "v1")
    response = (
        container_resource.projects()
        .locations()
        .operations()
        .list(parent=f"projects/{project}/locations/{location}")
        .execute()
    )
    return response.get("operations", [])


def get_reservation_usage(
    project: str, zone: str, reservation: str
) -> Optional[tuple[int, int]]:
    """
    (instances reserved, instances in use) of a Compute Engine reservation.
    `reservation` is a name, or the path of one shared from another project.
    None when it is not a reservation for specific instances.
    """
    parts = reservation.split("/")
    if "projects" in parts:
        project = parts[parts.index("projects") + 1]
    response = (
        build_api("compute", "v1")
        .reservations()
        .get(project=project, zone=zone, reservation=parts[-1])
        .execute()
    )
    specific = response.get("specificReservation")
    if not specific:
        return None
    return int(specific.get("count", 0)), int(specific.get("inUseCount", 0))
