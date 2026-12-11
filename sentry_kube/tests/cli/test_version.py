from unittest.mock import patch

from click.testing import CliRunner

from sentry_kube.cli import main


def test_version_exits_before_group_setup() -> None:
    with (
        patch("importlib.metadata.version", return_value="1.2.3") as version,
        patch("sentry_kube.cli.Config") as config,
    ):
        result = CliRunner().invoke(main, ["--version"], prog_name="sentry-kube")

    assert result.exit_code == 0, result.output
    assert result.output == "sentry-kube, version 1.2.3\n"
    version.assert_called_once_with("sentry-infra-tools")
    config.assert_not_called()
