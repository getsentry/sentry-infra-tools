import json
import subprocess
from unittest.mock import MagicMock, patch

import click
import pytest

from sentry_kube.cli.diff import _run_kubectl_diff


def test_diff_uses_service_flag_when_cli_not_set():
    """When --server-side is not passed, _diff resolves from service flags."""
    from sentry_kube.cli.diff import _diff

    ctx = MagicMock()
    ctx.obj.customer_name = "test-region"
    ctx.obj.cluster_name = "default"
    ctx.obj.context_name = "test-context"

    with (
        patch("sentry_kube.cli.diff._render", return_value=["apiVersion: v1\n"]),
        patch(
            "sentry_kube.cli.diff._diff_kubectl", return_value=(False, [])
        ) as mock_kubectl,
        patch(
            "sentry_kube.cli.diff.resolve_ssa_flags",
            return_value=(True, True),
        ) as mock_resolve,
    ):
        _diff(
            ctx=ctx,
            services=["my-service"],
            filters=None,
            server_side=None,
            force_conflicts=None,
            important_diffs_only=False,
        )
        mock_resolve.assert_called_once_with(
            ["my-service"], None, None, region_name="test-region"
        )
        _, kwargs = mock_kubectl.call_args
        assert kwargs.get("server_side") is True or mock_kubectl.call_args[0][2] is True


def test_diff_passes_cli_flags_to_resolve():
    """When --server-side is explicitly set, it is passed to resolve_ssa_flags."""
    from sentry_kube.cli.diff import _diff

    ctx = MagicMock()
    ctx.obj.customer_name = "test-region"
    ctx.obj.cluster_name = "default"
    ctx.obj.context_name = "test-context"

    with (
        patch("sentry_kube.cli.diff._render", return_value=["apiVersion: v1\n"]),
        patch("sentry_kube.cli.diff._diff_kubectl", return_value=(False, [])),
        patch(
            "sentry_kube.cli.diff.resolve_ssa_flags",
            return_value=(True, False),
        ) as mock_resolve,
    ):
        _diff(
            ctx=ctx,
            services=["my-service"],
            filters=None,
            server_side=True,
            force_conflicts=False,
            important_diffs_only=False,
        )
        mock_resolve.assert_called_once_with(
            ["my-service"], True, False, region_name="test-region"
        )


def test_diff_conflict_raises():
    """When services have conflicting flags, _diff propagates the error."""
    from sentry_kube.cli.diff import _diff

    ctx = MagicMock()
    ctx.obj.customer_name = "test-region"
    ctx.obj.cluster_name = "default"

    with (
        patch(
            "sentry_kube.cli.diff.resolve_ssa_flags",
            side_effect=click.ClickException("conflicting"),
        ),
    ):
        with pytest.raises(click.ClickException, match="conflicting"):
            _diff(
                ctx=ctx,
                services=["svc-a", "svc-b"],
                filters=None,
                server_side=None,
                force_conflicts=None,
                important_diffs_only=False,
            )


def _make_popen(returncode: int, stdout: bytes = b"", stderr: bytes = b""):
    proc = MagicMock()
    proc.communicate.return_value = (stdout, stderr)
    proc.returncode = returncode
    return proc


class TestRunKubectlDiff:
    @patch("sentry_kube.cli.diff.subprocess.Popen")
    def test_no_diffs(self, mock_popen):
        mock_popen.return_value = _make_popen(returncode=0)
        result = _run_kubectl_diff(["kubectl", "diff"], important_diffs_only=False)
        assert result == ""

    @patch("sentry_kube.cli.diff.subprocess.Popen")
    def test_diffs_found(self, mock_popen):
        diff_output = b"--- a/foo\n+++ b/foo\n-old\n+new\n"
        mock_popen.return_value = _make_popen(returncode=1, stdout=diff_output)
        result = _run_kubectl_diff(["kubectl", "diff"], important_diffs_only=False)
        assert result == diff_output.decode("utf-8")

    @patch("sentry_kube.cli.diff.subprocess.Popen")
    def test_diffs_found_with_stderr_warnings(self, mock_popen):
        """Exit code 1 with warnings on stderr should return diff output, not raise."""
        diff_output = b"--- a/foo\n+++ b/foo\n-old\n+new\n"
        warnings = b"Warning: Validation failed for ValidatingAdmissionPolicy\n"
        mock_popen.return_value = _make_popen(
            returncode=1, stdout=diff_output, stderr=warnings
        )
        result = _run_kubectl_diff(["kubectl", "diff"], important_diffs_only=False)
        assert result == diff_output.decode("utf-8")

    @patch("sentry_kube.cli.diff.subprocess.Popen")
    def test_no_diffs_with_stderr_warnings(self, mock_popen):
        """Exit code 0 with warnings on stderr should return normally."""
        warnings = b"Warning: some harmless warning\n"
        mock_popen.return_value = _make_popen(returncode=0, stdout=b"", stderr=warnings)
        result = _run_kubectl_diff(["kubectl", "diff"], important_diffs_only=False)
        assert result == ""

    @patch("sentry_kube.cli.diff.subprocess.Popen")
    def test_error_exit_code_raises(self, mock_popen):
        """Exit code >1 is a real error and should raise."""
        mock_popen.return_value = _make_popen(
            returncode=2, stderr=b"error: something went wrong\n"
        )
        with pytest.raises(click.ClickException, match="returned an error"):
            _run_kubectl_diff(["kubectl", "diff"], important_diffs_only=False)

    @patch("sentry_kube.cli.diff.subprocess.Popen")
    def test_error_exit_code_includes_stderr(self, mock_popen):
        error_text = b"error: the server could not find the requested resource\n"
        mock_popen.return_value = _make_popen(returncode=2, stderr=error_text)
        with pytest.raises(click.ClickException) as exc_info:
            _run_kubectl_diff(["kubectl", "diff"], important_diffs_only=False)
        assert "server could not find" in str(exc_info.value)

    @patch("sentry_kube.cli.diff.subprocess.Popen")
    def test_forbidden_raises_kubectl_diff_forbidden(self, mock_popen):
        from sentry_kube.cli.diff import KubectlDiffForbidden

        error_text = (
            b'Error from server (Forbidden): poddisruptionbudgets.policy "x" is '
            b'forbidden: cannot patch resource "poddisruptionbudgets"\n'
        )
        mock_popen.return_value = _make_popen(returncode=2, stderr=error_text)
        with pytest.raises(KubectlDiffForbidden, match="cannot patch"):
            _run_kubectl_diff(["kubectl", "diff"], important_diffs_only=False)

    @patch("sentry_kube.cli.diff.subprocess.Popen")
    def test_signal_killed_raises(self, mock_popen):
        """Negative return code (killed by signal) should raise."""
        mock_popen.return_value = _make_popen(returncode=-9, stderr=b"")
        with pytest.raises(click.ClickException, match="returned an error"):
            _run_kubectl_diff(["kubectl", "diff"], important_diffs_only=False)

    @patch("sentry_kube.cli.diff.subprocess.Popen")
    def test_segfault_raises(self, mock_popen):
        """SIGSEGV (-11) should raise."""
        mock_popen.return_value = _make_popen(
            returncode=-11, stderr=b"segmentation fault\n"
        )
        with pytest.raises(click.ClickException) as exc_info:
            _run_kubectl_diff(["kubectl", "diff"], important_diffs_only=False)
        assert "segmentation fault" in str(exc_info.value)


class TestPruneToShape:
    def test_drops_status_defaults_and_server_metadata(self):
        from sentry_kube.cli.diff import _prune_to_shape

        live = {
            "apiVersion": "policy/v1",
            "kind": "PodDisruptionBudget",
            "metadata": {
                "name": "symbolicator-js",
                "namespace": "default",
                "uid": "abc",
                "resourceVersion": "123",
                "labels": {"service": "symbolicator"},
            },
            "spec": {
                "maxUnavailable": 1,
                "unhealthyPodEvictionPolicy": "IfHealthyBudget",
            },
            "status": {"currentHealthy": 3},
        }
        local = {
            "apiVersion": "policy/v1",
            "kind": "PodDisruptionBudget",
            "metadata": {"name": "symbolicator-js", "labels": {"service": "x"}},
            "spec": {"maxUnavailable": 2},
        }

        assert _prune_to_shape(live, local) == {
            "apiVersion": "policy/v1",
            "kind": "PodDisruptionBudget",
            "metadata": {
                "name": "symbolicator-js",
                "labels": {"service": "symbolicator"},
            },
            "spec": {"maxUnavailable": 1},
        }

    def test_keeps_fields_from_last_applied(self):
        """Fields that were applied before but are gone locally show as removals."""
        from sentry_kube.cli.diff import _prune_to_shape

        live = {
            "spec": {"replicas": 3, "minReadySeconds": 10, "revisionHistoryLimit": 10}
        }
        local = {"spec": {"replicas": 3}}
        last_applied = {"spec": {"replicas": 3, "minReadySeconds": 10}}

        assert _prune_to_shape(live, local, last_applied) == {
            "spec": {"replicas": 3, "minReadySeconds": 10}
        }

    def test_lists_match_by_position(self):
        from sentry_kube.cli.diff import _prune_to_shape

        live = {
            "containers": [
                {"name": "a", "image": "a:1", "imagePullPolicy": "IfNotPresent"},
                {"name": "b", "image": "b:1", "imagePullPolicy": "IfNotPresent"},
            ]
        }
        local = {"containers": [{"name": "a", "image": "a:2"}]}

        assert _prune_to_shape(live, local) == {
            "containers": [
                {"name": "a", "image": "a:1"},
                {"name": "b", "image": "b:1", "imagePullPolicy": "IfNotPresent"},
            ]
        }


def test_mask_secret_data():
    from sentry_kube.cli.diff import _mask_secret_data

    live = {
        "kind": "Secret",
        "data": {"same": "eA==", "changed": "eQ==", "gone": "eg=="},
    }
    local = {
        "kind": "Secret",
        "data": {"same": "eA==", "changed": "dw==", "new": "dg=="},
    }

    _mask_secret_data(live, local)

    assert live["data"] == {
        "same": "***",
        "changed": "*** (before)",
        "gone": "*** (before)",
    }
    assert local["data"] == {
        "same": "***",
        "changed": "*** (after)",
        "new": "*** (after)",
    }


def test_find_live_object_matches_group_kind_name_namespace():
    from sentry_kube.cli.diff import _find_live_object

    live_objects = [
        {
            "apiVersion": "v1",
            "kind": "Service",
            "metadata": {"name": "foo", "namespace": "default"},
        },
        {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {"name": "foo", "namespace": "other"},
        },
        {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {"name": "foo", "namespace": "default"},
        },
    ]

    found = _find_live_object(
        live_objects,
        {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {"name": "foo", "namespace": "default"},
        },
    )
    assert found is live_objects[2]
    assert (
        _find_live_object(
            live_objects,
            {
                "apiVersion": "apps/v1",
                "kind": "Deployment",
                "metadata": {"name": "bar"},
            },
        )
        is None
    )


class TestDiffReadOnly:
    LOCAL = (
        "apiVersion: policy/v1\n"
        "kind: PodDisruptionBudget\n"
        "metadata:\n"
        "  name: symbolicator-js\n"
        "  namespace: default\n"
        "spec:\n"
        "  maxUnavailable: 2\n"
        "---\n"
        "apiVersion: v1\n"
        "kind: ConfigMap\n"
        "metadata:\n"
        "  name: brand-new\n"
        "  namespace: default\n"
        "data:\n"
        "  key: value\n"
    )
    LIVE = {
        "apiVersion": "policy/v1",
        "kind": "PodDisruptionBudget",
        "metadata": {
            "name": "symbolicator-js",
            "namespace": "default",
            "resourceVersion": "1",
            "annotations": {
                "kubectl.kubernetes.io/last-applied-configuration": "{}",
            },
        },
        "spec": {"maxUnavailable": 1, "unhealthyPodEvictionPolicy": "IfHealthyBudget"},
        "status": {"currentHealthy": 3},
    }

    def _run(self, live_stdout: str, monkeypatch):
        from sentry_kube.cli.diff import _diff_read_only

        monkeypatch.delenv("KUBECTL_EXTERNAL_DIFF", raising=False)
        ctx = MagicMock()
        ctx.obj.context_name = "test-context"
        get_result = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=live_stdout, stderr=""
        )
        with (
            patch("sentry_kube.cli.diff.ensure_kubectl", return_value="kubectl"),
            patch(
                "sentry_kube.cli.diff.subprocess.run", return_value=get_result
            ) as mock_run,
            patch("sentry_kube.cli.diff.macos_notify"),
        ):
            result = _diff_read_only(ctx, self.LOCAL.encode("utf-8"))
        return result, mock_run

    def test_only_reads_from_the_cluster(self, monkeypatch):
        _, mock_run = self._run(json.dumps(self.LIVE), monkeypatch)

        cmd = mock_run.call_args[0][0]
        assert cmd[:4] == ["kubectl", "--context", "test-context", "get"]
        assert "--ignore-not-found" in cmd

    def test_diffs_changed_and_new_objects(self, monkeypatch):
        (has_diffs, lines), _ = self._run(json.dumps(self.LIVE), monkeypatch)

        assert has_diffs
        assert "-  maxUnavailable: 1" in lines
        assert "+  maxUnavailable: 2" in lines
        assert "+  key: value" in lines
        output = "\n".join(lines)
        assert "unhealthyPodEvictionPolicy" not in output
        assert "currentHealthy" not in output
        assert "resourceVersion" not in output
        assert "last-applied-configuration" not in output

    def test_no_diffs(self, monkeypatch):
        live = {
            "kind": "List",
            "items": [
                {**self.LIVE, "spec": {**self.LIVE["spec"], "maxUnavailable": 2}},
                {
                    "apiVersion": "v1",
                    "kind": "ConfigMap",
                    "metadata": {
                        "name": "brand-new",
                        "namespace": "default",
                        "uid": "x",
                    },
                    "data": {"key": "value"},
                },
            ],
        }
        (has_diffs, lines), _ = self._run(json.dumps(live), monkeypatch)

        assert (has_diffs, lines) == (False, [])

    def test_rejects_server_side_flags(self):
        from sentry_kube.cli.diff import _diff

        ctx = MagicMock()
        with pytest.raises(click.UsageError):
            _diff(
                ctx=ctx,
                services=["my-service"],
                filters=None,
                server_side=True,
                read_only=True,
            )


def test_diff_falls_back_to_read_only_when_forbidden():
    from sentry_kube.cli.diff import KubectlDiffForbidden, _diff

    ctx = MagicMock()
    ctx.obj.customer_name = "test-region"
    ctx.obj.context_name = "test-context"

    with (
        patch("sentry_kube.cli.diff._render", return_value=["apiVersion: v1\n"]),
        patch("sentry_kube.cli.diff.resolve_ssa_flags", return_value=(False, False)),
        patch(
            "sentry_kube.cli.diff._diff_kubectl",
            side_effect=KubectlDiffForbidden("Error from server (Forbidden)"),
        ),
        patch(
            "sentry_kube.cli.diff._diff_read_only", return_value=(True, ["+x"])
        ) as mock_read_only,
    ):
        result = _diff(ctx=ctx, services=["my-service"], filters=None)

    assert result == (True, ["+x"])
    mock_read_only.assert_called_once()


def test_diff_does_not_fall_back_on_other_errors():
    from sentry_kube.cli.diff import _diff

    ctx = MagicMock()
    ctx.obj.customer_name = "test-region"

    with (
        patch("sentry_kube.cli.diff._render", return_value=["apiVersion: v1\n"]),
        patch("sentry_kube.cli.diff.resolve_ssa_flags", return_value=(False, False)),
        patch(
            "sentry_kube.cli.diff._diff_kubectl",
            side_effect=click.ClickException("'kubectl diff' returned an error"),
        ),
        patch("sentry_kube.cli.diff._diff_read_only") as mock_read_only,
        pytest.raises(click.ClickException),
    ):
        _diff(ctx=ctx, services=["my-service"], filters=None)

    mock_read_only.assert_not_called()
