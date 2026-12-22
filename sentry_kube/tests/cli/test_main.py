from unittest.mock import patch

from click.testing import CliRunner

from sentry_kube.cli import main


def test_main_runs_group_setup_inside_a_span() -> None:
    with (
        patch("sentry_kube.cli.Config") as config,
        patch("sentry_kube.cli.ensure_datadog_api_key_set"),
    ):
        config.return_value.get_regions.return_value = ["us", "de"]
        result = CliRunner().invoke(main, ["helm"])

    assert result.exit_code == 1, result.output
    assert "Region was not specified" in result.output
    assert isinstance(result.exception, SystemExit)
