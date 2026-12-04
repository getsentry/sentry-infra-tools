from types import SimpleNamespace
from unittest.mock import patch

import pytest
from click.testing import CliRunner
from kubernetes.client.rest import ApiException

from sentry_kube.cli.argocd_sync import (
    argocd_app_name,
    argocd_sync,
    autosync_info,
    describe,
    sync_patch,
)

HUB = "gke_sentry-eu-west3_europe-west3_primary"


def cluster(name, **services_data):
    return SimpleNamespace(name=name, services_data=services_data)


def app(name, automated=None, info=None):
    sync_policy = {} if automated is None else {"automated": automated}
    spec = {"syncPolicy": sync_policy}
    if info is not None:
        spec["info"] = info
    return {"metadata": {"name": name}, "spec": spec}


def entry(name, value):
    return {"name": name, "value": value}


OFF = [
    entry("autosync_off_reason", "INC-1"),
    entry("autosync_off_actor", "old@sentry.io"),
    entry("autosync_off_time", "2026-12-01T00:00:00Z"),
]
ON = [
    entry("autosync_on_actor", "old@sentry.io"),
    entry("autosync_on_time", "2026-11-30T00:00:00Z"),
]
OTHER = entry("owner", "team-ops")
NOW = "2026-12-03T21:04:00Z"


@pytest.mark.parametrize(
    "c, expected",
    [
        (cluster("default", context=HUB), "relay"),
        (cluster("seer-sandbox", context="gke_p_r_seer-sandbox"), "seer-sandbox-relay"),
        (
            cluster("pop-au", context="gke_p_r_x", cluster_name="pop-au-1"),
            "pop-au-1-relay",
        ),
        (cluster("local", context="colima"), "local-relay"),
    ],
)
def test_argocd_app_name(c, expected):
    assert argocd_app_name("relay", c, HUB) == expected


@pytest.mark.parametrize(
    "automated, autosync, self_heal, expected",
    [
        (None, True, None, {"enabled": True}),
        ({"prune": True, "selfHeal": True}, False, None, {"enabled": False}),
        (None, None, True, {"enabled": False, "selfHeal": True}),
        ({}, None, False, {"enabled": True, "selfHeal": False}),
        ({"enabled": False}, True, True, {"enabled": True, "selfHeal": True}),
    ],
)
def test_sync_patch(automated, autosync, self_heal, expected):
    assert sync_patch(automated, autosync, self_heal) == {
        "spec": {"syncPolicy": {"automated": expected}}
    }


def test_autosync_info_off_keeps_on_entries_and_others():
    assert autosync_info([OTHER, *ON, *OFF], "me@sentry.io", NOW, "INC-2") == [
        OTHER,
        *ON,
        entry("autosync_off_reason", "INC-2"),
        entry("autosync_off_actor", "me@sentry.io"),
        entry("autosync_off_time", NOW),
    ]


def test_autosync_info_on_clears_off_entries():
    assert autosync_info([OTHER, *ON, *OFF], "me@sentry.io", NOW, None) == [
        OTHER,
        entry("autosync_on_actor", "me@sentry.io"),
        entry("autosync_on_time", NOW),
    ]


def test_describe_shows_off_reason():
    assert describe(app("relay", {"enabled": False}, OFF)) == (
        "relay: autosync=off self-heal=off"
        " (off by old@sentry.io at 2026-12-01T00:00:00Z: INC-1)"
    )


def test_describe_hides_stale_reason_when_on():
    assert describe(app("relay", {"selfHeal": True}, OFF)) == (
        "relay: autosync=on self-heal=on"
    )


@pytest.fixture
def api():
    with (
        patch("sentry_kube.cli.argocd_sync.kube_get_client"),
        patch("sentry_kube.cli.argocd_sync.client.CustomObjectsApi") as mock,
        patch("sentry_kube.cli.argocd_sync.current_user", return_value="me@sentry.io"),
        patch("sentry_kube.cli.argocd_sync.datetime") as clock,
    ):
        clock.now.return_value.strftime.return_value = NOW
        yield mock.return_value


def invoke(*args):
    obj = SimpleNamespace(cluster=cluster("default", context=HUB), context_name=HUB)
    return CliRunner().invoke(argocd_sync, ["relay", *args], obj=obj)


def test_status_does_not_patch(api):
    api.get_namespaced_custom_object.return_value = app(
        "relay", {"prune": True, "selfHeal": True}
    )

    result = invoke()

    assert result.exit_code == 0
    assert result.output == "relay: autosync=on self-heal=on\n"
    api.patch_namespaced_custom_object.assert_not_called()


def test_toggle_patches_and_prints_result(api):
    api.get_namespaced_custom_object.return_value = app("relay", {"prune": True})
    api.patch_namespaced_custom_object.return_value = app(
        "relay", {"enabled": False, "prune": True}
    )

    result = invoke("--autosync", "off", "--reason", "INC-2")

    assert result.exit_code == 0
    assert result.output == "relay: autosync=off self-heal=off\n"
    assert api.patch_namespaced_custom_object.call_args.kwargs["body"] == {
        "spec": {
            "syncPolicy": {"automated": {"enabled": False}},
            "info": [
                entry("autosync_off_reason", "INC-2"),
                entry("autosync_off_actor", "me@sentry.io"),
                entry("autosync_off_time", NOW),
            ],
        }
    }


def test_autosync_on_records_actor(api):
    api.get_namespaced_custom_object.return_value = app(
        "relay", {"enabled": False}, OFF
    )
    api.patch_namespaced_custom_object.return_value = app("relay", {"enabled": True})

    result = invoke("--autosync", "on")

    assert result.exit_code == 0
    assert api.patch_namespaced_custom_object.call_args.kwargs["body"]["spec"][
        "info"
    ] == [entry("autosync_on_actor", "me@sentry.io"), entry("autosync_on_time", NOW)]


def test_selfheal_only_leaves_info_alone(api):
    api.get_namespaced_custom_object.return_value = app("relay", {}, OFF)
    api.patch_namespaced_custom_object.return_value = app("relay", {})

    result = invoke("--selfheal", "on")

    assert result.exit_code == 0
    assert (
        "info"
        not in api.patch_namespaced_custom_object.call_args.kwargs["body"]["spec"]
    )


@pytest.mark.parametrize(
    "args, message",
    [
        (["--autosync", "off"], "--reason is required with --autosync off."),
        (["--autosync", "off", "--reason", ""], "--reason is required"),
        (["--autosync", "on", "--reason", "x"], "--reason only applies"),
        (["--reason", "x"], "--reason only applies"),
    ],
)
def test_reason_usage(api, args, message):
    result = invoke(*args)

    assert result.exit_code == 2
    assert message in result.output
    api.get_namespaced_custom_object.assert_not_called()


def test_missing_app(api):
    api.get_namespaced_custom_object.side_effect = ApiException(status=404)

    result = invoke()

    assert result.exit_code != 0
    assert "ArgoCD Application 'relay' not found." in result.output


def test_rejects_invalid_toggle(api):
    result = invoke("--self-heal", "maybe")

    assert result.exit_code == 2
    api.get_namespaced_custom_object.assert_not_called()
