from unittest.mock import patch

import pytest
from click.testing import CliRunner

from libsentrykube.reversemap import ResourceReference
from sentry_kube.render_helm_services import render_helm_services

FLAGS = {"helm-argo": {"legacy_materialization": False}}


@pytest.fixture
def materialized_dir(tmp_path):
    with (
        patch(
            "sentry_kube.render_services.get_service_flags",
            side_effect=lambda s, namespace=None, region_name=None: FLAGS.get(s, {}),
        ),
        patch(
            "sentry_kube.render_services.get_service_names",
            return_value=["helm-a", "helm-argo"],
        ),
        patch(
            "sentry_kube.render_services._materialized_directory",
            side_effect=lambda customer, cluster, service, namespace: tmp_path
            / namespace
            / cluster
            / service,
        ),
        patch("sentry_kube.render_helm_services.build_helm_index"),
        patch(
            "sentry_kube.render_helm_services.extract_clusters",
            return_value=[ResourceReference("cust1", "cluster-a", None)],
        ),
        patch("sentry_kube.render_helm_services.init_cluster_context"),
    ):
        yield tmp_path / "helm" / "cluster-a"


@patch("sentry_kube.render_helm_services.materialize_values", return_value=False)
def test_skips_opted_out_service(mock_materialize, materialized_dir):
    result = CliRunner().invoke(render_helm_services, ["some-file"])

    assert result.exit_code == 0
    mock_materialize.assert_called_once_with(
        region_name="cust1", service_name="helm-a", cluster_name="cluster-a"
    )
    assert "Service skipped" in result.output


@patch("sentry_kube.render_helm_services.materialize_values", return_value=False)
def test_removes_values_of_opted_out_service(mock_materialize, materialized_dir):
    stale = materialized_dir / "helm-argo"
    stale.mkdir(parents=True)
    (stale / "values.yaml").write_text("key: value\n")

    result = CliRunner().invoke(render_helm_services, ["some-file"])

    assert result.exit_code != 0
    assert not stale.exists()
    assert "I made changes to the materialized config" in result.output
