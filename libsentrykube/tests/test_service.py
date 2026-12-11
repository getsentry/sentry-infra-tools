import os
import tempfile
from pathlib import Path
from unittest.mock import Mock, mock_open, patch

import pytest

from libsentrykube.context import init_cluster_context
from libsentrykube.service import (
    MergeConfig,
    get_deployment_image,
    get_hierarchical_value_overrides,
    get_service_ctx,
    get_service_ctx_overrides,
    get_service_data,
    get_service_flags,
    get_service_path,
    get_service_template_files,
    get_service_value_override_path,
    get_service_value_overrides,
    get_service_values,
    get_tools_managed_service_value_overrides,
    merge_values_files_no_conflict,
    offline_image_default,
    write_managed_values_overrides,
)
from libsentrykube.utils import set_workspace_root_start, workspace_root

expected_service_data = {
    "saas": {"customer": {"service1": {}, "service2": {"key3": "three"}}}
}

expected_service_values = {
    "saas": {
        "customer": {
            "service1": {
                "key1": "value1",
                "key2": {
                    "subkey2_1": "value2_1",
                    "subkey2_2": 2,
                    "subkey2_3": ["value2_3_1"],
                },
                "consumer_key1": "value1",
                "consumer_key2": {
                    "subkey2_1": "value2_1",
                    "subkey2_2": 2,
                    "subkey2_3": ["value2_3_1"],
                },
            },
            "service2": {},
        }
    }
}

expected_service_value_overrides = {
    "saas": {
        "customer": {
            "service1": {
                "key2": {
                    "subkey2_3": ["value2_3_1_replaced"],
                    "subkey2_4": ["value2_4_1_replaced"],  # From the managed file
                },
                "consumer_key2": {
                    "subkey2_3": ["value2_3_1_replaced"],
                    "subkey2_4": ["value2_4_1_replaced"],  # From the managed file
                },
            },
            "service2": {},
        }
    }
}

expected_service_value_managed_overrides = {
    "saas": {
        "customer": {
            "service1": {
                "key2": {
                    "subkey2_4": ["value2_4_1_managed_replaced"],
                    "subkey2_5": ["value2_5_1_managed_replaced"],
                },
                "consumer_key2": {
                    "subkey2_4": ["value2_4_1_managed_replaced"],
                    "subkey2_5": ["value2_5_1_managed_replaced"],
                },
            },
            "service2": {},
        }
    }
}

expected_hierarchical_and_regional_cluster_values = {
    "config": {"foo": "not-foo", "baz": "test", "settings": {"abc": 20, "def": "test"}}
}

expected_hierarchical_and_regional_cluster_helmcfg = {"releases": ["production"]}

expected_regional_cluster_values = {
    "config": {
        "foo": "not-foo",
        "settings": {"abc": 20},
    }
}

expected_regional_cluster_helmcfg = {"releases": ["production", "canary"]}


def test_get_service_values_not_external():
    region = "saas"
    cluster = "customer"
    merge_config = MergeConfig.defaults()
    for service in ["service1", "service2"]:
        init_cluster_context(region, cluster)
        returned = get_service_values(
            service_name=service, merge_config=merge_config, external=False
        )
        assert returned == expected_service_values[region][cluster][service]


def test_get_service_values_external():
    region = "saas"
    cluster = "customer"
    merge_config = MergeConfig.defaults()
    for service in ["service1", "service2"]:
        init_cluster_context(region, cluster)
        returned = get_service_values(
            service_name=f"k8s_root/services/{service}",
            merge_config=merge_config,
            external=True,
        )
        assert returned == expected_service_values[region][cluster][service]


def test_service_override_path() -> None:
    region = "saas"
    cluster = "customer"

    init_cluster_context(region, cluster)
    returned = get_service_value_override_path(
        service_name="service1",
        region_name=region,
        external=False,
    )
    # saas is mapped to us
    assert returned == get_service_path("service1") / "region_overrides" / "us"


def test_get_service_value_overrides_present():
    region = "saas"
    cluster = "customer"
    merge_config = MergeConfig.defaults()
    for service in ["service1", "service2"]:
        init_cluster_context(region, cluster)
        returned = get_service_value_overrides(
            service_name=service,
            region_name=region,
            cluster_name=cluster,
            merge_config=merge_config,
            external=False,
        )
        assert returned == expected_service_value_overrides[region][cluster][service]


def test_get_service_value_managed_overrides():
    region = "saas"
    cluster = "customer"

    init_cluster_context(region, cluster)
    for service in ["service1", "service2"]:
        returned = get_tools_managed_service_value_overrides(
            service_name=service,
            region_name=region,
            cluster_name=cluster,
            external=False,
        )
        assert (
            returned
            == expected_service_value_managed_overrides[region][cluster][service]
        )


def test_get_service_value_overrides_missing():
    region = "saas"
    cluster = "customer"
    service = "service2"
    merge_config = MergeConfig.defaults()
    init_cluster_context(region, cluster)
    returned = get_service_value_overrides(
        service_name=service,
        region_name=region,
        cluster_name=cluster,
        merge_config=merge_config,
        external=False,
    )
    assert returned == expected_service_value_overrides[region][cluster][service]


def test_get_service_data_present():
    region = "saas"
    cluster = "customer"
    service = "service2"
    init_cluster_context(region, cluster)
    service_data, _ = get_service_data(
        customer_name=region, service_name=service, cluster_name=cluster
    )
    assert service_data == expected_service_data[region][cluster][service]


def test_write_managed_file(config_structure) -> None:
    # TODO: Refactor the other tests to use a temporary dir as config
    # and follow this pattern, then remove the autouse fixture.
    start_workspace_root = workspace_root().as_posix()
    set_workspace_root_start(config_structure)
    os.environ["SENTRY_KUBE_CONFIG_FILE"] = str(
        workspace_root() / "cli_config/configuration.yaml"
    )
    init_cluster_context("customer1", "cluster1")

    write_managed_values_overrides(
        {"key2": "value2"}, "my_service", "customer1", "cluster1"
    )
    assert get_tools_managed_service_value_overrides(
        service_name="my_service",
        region_name="customer1",
        cluster_name="cluster1",
        external=False,
    ) == {
        "key2": "value2",
    }

    path = (
        get_service_value_override_path(
            service_name="my_service",
            region_name="customer1",
            external=False,
        )
        / "cluster1.managed.yaml"
    )
    assert path.exists()
    assert path.is_file()

    set_workspace_root_start(start_workspace_root)


def test_get_hierarchical_value_overrides(hierarchical_override_structure: str) -> None:
    set_workspace_root_start(hierarchical_override_structure)
    os.environ["SENTRY_KUBE_CONFIG_FILE"] = str(
        workspace_root() / "cli_config/configuration.yaml"
    )
    init_cluster_context("customer1", "cluster1")

    returned = get_hierarchical_value_overrides(
        service_name="my_service", region_name="customer1", cluster_name="cluster1"
    )

    assert returned == expected_hierarchical_and_regional_cluster_values


def test_get_helm_hierarchical_value_overrides(
    hierarchical_override_structure: str,
) -> None:
    set_workspace_root_start(hierarchical_override_structure)
    os.environ["SENTRY_KUBE_CONFIG_FILE"] = str(
        workspace_root() / "cli_config/configuration.yaml"
    )
    init_cluster_context("customer1", "cluster1")

    returned_values = get_hierarchical_value_overrides(
        service_name="my_helm_service",
        region_name="customer1",
        cluster_name="cluster1",
        namespace="helm",
    )
    returned_helmcfg = get_hierarchical_value_overrides(
        service_name="my_helm_service",
        region_name="customer1",
        cluster_name="cluster1",
        namespace="helm",
        src_files_prefix="_helm",
    )

    assert returned_values == expected_hierarchical_and_regional_cluster_values
    assert returned_helmcfg == expected_hierarchical_and_regional_cluster_helmcfg


def test_regional_cluster_value_overrides(
    regional_cluster_specific_override_structure: str,
) -> None:
    set_workspace_root_start(regional_cluster_specific_override_structure)
    os.environ["SENTRY_KUBE_CONFIG_FILE"] = str(
        workspace_root() / "cli_config/configuration.yaml"
    )
    init_cluster_context("customer1", "cluster1")
    merge_config = MergeConfig.defaults()

    returned = get_service_value_overrides(
        service_name="my_service",
        region_name="customer1",
        cluster_name="cluster1",
        merge_config=merge_config,
    )

    assert returned == expected_regional_cluster_values


def test_helm_regional_cluster_value_overrides(
    regional_cluster_specific_override_structure: str,
) -> None:
    set_workspace_root_start(regional_cluster_specific_override_structure)
    os.environ["SENTRY_KUBE_CONFIG_FILE"] = str(
        workspace_root() / "cli_config/configuration.yaml"
    )
    init_cluster_context("customer1", "cluster1")
    merge_config = MergeConfig.defaults()

    returned_values = get_service_ctx_overrides(
        service_name="my_helm_service",
        region_name="customer1",
        merge_config=merge_config,
        cluster_name="cluster1",
        namespace="helm",
        cluster_as_folder=True,
    )
    returned_helmcfg = get_service_ctx_overrides(
        service_name="my_helm_service",
        region_name="customer1",
        merge_config=merge_config,
        cluster_name="cluster1",
        namespace="helm",
        src_files_prefix="_helm",
        cluster_as_folder=True,
    )

    assert returned_values == expected_regional_cluster_values
    assert returned_helmcfg == expected_regional_cluster_helmcfg


def test_get_service_template_files():
    # Create mock files
    mock_files = [
        Path("template1.yaml"),
        Path("template2.yml"),
        Path("template3.yaml.j2"),
        Path("template4.yml.j2"),
        Path("_values.yaml"),  # should be ignored (starts with _)
        Path("other.txt"),  # should be ignored (wrong extension)
    ]

    mock_service_dir = Mock()
    mock_service_dir.is_dir.return_value = True
    mock_service_dir.iterdir.return_value = mock_files

    with patch("libsentrykube.service.get_service_path", return_value=mock_service_dir):
        # Convert generator to list for testing
        templates = list(get_service_template_files("test-service"))

        # Verify we got the expected templates
        assert len(templates) == 4
        assert Path("template1.yaml") in templates
        assert Path("template2.yml") in templates
        assert Path("template3.yaml.j2") in templates
        assert Path("template4.yml.j2") in templates


def test_get_service_ctx_merges_files_in_filename_order(tmp_path):
    (tmp_path / "_values_z.yaml").write_text("setting: z\n")
    (tmp_path / "_values_a.yaml").write_text("setting: a\n")
    merge_config = MergeConfig({"default": "overwrite"})

    with patch("libsentrykube.service.get_service_path", return_value=tmp_path):
        result = get_service_ctx("test-service", merge_config)

    assert result == {"setting": "z"}


def test_verify_values_files_no_conflict_no_conflict():
    merge_config = MergeConfig.defaults()
    base = {"workers": {"rabbit-worker-1": {"some": "data"}}}
    new = {"consumer_groups": {"consumer-1": {"other": "data"}}}
    expected = {
        "workers": {"rabbit-worker-1": {"some": "data"}},
        "consumer_groups": {"consumer-1": {"other": "data"}},
    }
    result = merge_values_files_no_conflict(
        base.copy(), new, "_values_consumers.yaml", merge_config
    )
    assert result == expected


def test_verify_values_files_no_conflict_with_conflict():
    base = {"workers": {"rabbit-worker-1": {"some": "data"}}}
    new = {"workers": {"rabbit-worker-2": {"other": "data"}}}
    merge_config = MergeConfig.defaults()
    with pytest.raises(ValueError) as excinfo:
        merge_values_files_no_conflict(
            base.copy(), new, "_values_consumers.yaml", merge_config
        )

    assert "Conflict detected when merging file" in str(excinfo.value)
    assert "duplicate key 'workers'" in str(excinfo.value)


def test_verify_values_files_no_conflict_with_conflict_overwrite():
    base = {"workers": {"rabbit-worker-1": {"some": "data"}}}
    new = {"workers": {"rabbit-worker-2": {"other": "data"}}}
    merge_config = MergeConfig({"default": "reject", "paths": {"workers": "overwrite"}})
    expected = {
        "workers": {
            "rabbit-worker-2": {
                "other": "data",
            },
        },
    }
    result = merge_values_files_no_conflict(
        base.copy(), new, "_values_consumers.yaml", merge_config
    )
    assert result == expected


def test_verify_values_files_no_conflict_with_conflict_append():
    base = {"workers": {"rabbit-worker-1": {"some": "data"}}}
    new = {"workers": {"rabbit-worker-2": {"other": "data"}}}
    merge_config = MergeConfig({"default": "append"})
    expected = {
        "workers": {
            "rabbit-worker-1": {
                "some": "data",
            },
            "rabbit-worker-2": {
                "other": "data",
            },
        },
    }
    result = merge_values_files_no_conflict(
        base.copy(), new, "_values_consumers.yaml", merge_config
    )
    assert result == expected


def test_get_service_flags_file_exists():
    """Test get_service_flags when the _sk_flags.yaml file exists."""
    expected_flags = {"feature_enabled": True, "max_instances": 5, "timeout": 30}

    # Create a mock service directory with the flags file
    mock_service_dir = Mock()
    mock_service_dir.is_dir.return_value = True
    mock_flags_file = Mock()
    mock_flags_file.exists.return_value = True

    # Mock the path concatenation
    def mock_truediv(self, other):
        if other == "_sk_flags.yaml":
            return mock_flags_file
        return Mock()

    mock_service_dir.__truediv__ = mock_truediv

    with (
        patch("libsentrykube.service.get_service_path", return_value=mock_service_dir),
        patch(
            "builtins.open",
            mock_open(read_data="feature_enabled: true\nmax_instances: 5\ntimeout: 30"),
        ),
        patch("yaml.safe_load", return_value=expected_flags),
    ):
        result = get_service_flags("test-service")
        assert result == expected_flags


def test_get_service_flags_file_not_exists():
    """Test get_service_flags when the _sk_flags.yaml file doesn't exist."""
    # Create a mock service directory without the flags file
    mock_service_dir = Mock()
    mock_service_dir.is_dir.return_value = True
    mock_flags_file = Mock()
    mock_flags_file.exists.return_value = False

    # Mock the path concatenation
    def mock_truediv(self, other):
        if other == "_sk_flags.yaml":
            return mock_flags_file
        return Mock()

    mock_service_dir.__truediv__ = mock_truediv

    with patch("libsentrykube.service.get_service_path", return_value=mock_service_dir):
        result = get_service_flags("test-service")
        assert result == {}


def test_get_service_flags_service_directory_not_exists():
    """Test get_service_flags when the service directory doesn't exist."""
    import click

    # Create a mock service directory that doesn't exist
    mock_service_dir = Mock()
    mock_service_dir.is_dir.return_value = False

    with (
        patch("libsentrykube.service.get_service_path", return_value=mock_service_dir),
        patch("click.echo") as mock_echo,
    ):
        with pytest.raises(click.Abort):
            get_service_flags("test-service")
        mock_echo.assert_called_once()


def test_get_service_flags_with_namespace():
    """Test get_service_flags with a specific namespace."""
    expected_flags = {"namespace_flag": True}

    # Create a mock service directory with the flags file
    mock_service_dir = Mock()
    mock_service_dir.is_dir.return_value = True
    mock_flags_file = Mock()
    mock_flags_file.exists.return_value = True

    # Mock the path concatenation
    def mock_truediv(self, other):
        if other == "_sk_flags.yaml":
            return mock_flags_file
        return Mock()

    mock_service_dir.__truediv__ = mock_truediv

    with (
        patch("libsentrykube.service.get_service_path", return_value=mock_service_dir),
        patch("builtins.open", mock_open(read_data="namespace_flag: true")),
        patch("yaml.safe_load", return_value=expected_flags),
    ):
        result = get_service_flags("test-service", namespace="helm")
        assert result == expected_flags


def test_get_service_flags_empty_yaml():
    """Test get_service_flags when the YAML file is empty or contains only comments."""
    # Create a mock service directory with the flags file
    mock_service_dir = Mock()
    mock_service_dir.is_dir.return_value = True
    mock_flags_file = Mock()
    mock_flags_file.exists.return_value = True

    # Mock the path concatenation
    def mock_truediv(self, other):
        if other == "_sk_flags.yaml":
            return mock_flags_file
        return Mock()

    mock_service_dir.__truediv__ = mock_truediv

    with (
        patch("libsentrykube.service.get_service_path", return_value=mock_service_dir),
        patch(
            "builtins.open",
            mock_open(read_data="# This is a comment\n# Another comment"),
        ),
        patch("yaml.safe_load", return_value=None),
    ):
        result = get_service_flags("test-service")
        assert result == {}


def test_get_service_flags_invalid_yaml():
    """Test get_service_flags when the YAML file is invalid."""
    # Create a mock service directory with the flags file
    mock_service_dir = Mock()
    mock_service_dir.is_dir.return_value = True
    mock_flags_file = Mock()
    mock_flags_file.exists.return_value = True

    # Mock the path concatenation
    def mock_truediv(self, other):
        if other == "_sk_flags.yaml":
            return mock_flags_file
        return Mock()

    mock_service_dir.__truediv__ = mock_truediv

    with (
        patch("libsentrykube.service.get_service_path", return_value=mock_service_dir),
        patch("builtins.open", mock_open(read_data="invalid: yaml: content:")),
        patch("yaml.safe_load", side_effect=Exception("Invalid YAML")),
    ):
        with pytest.raises(Exception, match="Invalid YAML"):
            get_service_flags("test-service")


def test_merge_config_typical():
    document = """
    default: reject
    paths:
        worker_groups: append
    """

    config = MergeConfig(MergeConfig.load(document))
    assert config.default == MergeConfig.MergeStrategy.REJECT
    assert config.paths["worker_groups"] == MergeConfig.MergeStrategy.APPEND


def test_merge_config_no_paths():
    document = """
    default: overwrite
    """

    config = MergeConfig(MergeConfig.load(document))
    assert config.default == MergeConfig.MergeStrategy.OVERWRITE
    assert len(config.paths) == 0


def test_merge_config_no_defaults():
    document = """
    paths:
        worker_groups: append
    """

    config = MergeConfig(MergeConfig.load(document))
    assert config.default == MergeConfig.MergeStrategy.REJECT
    assert len(config.paths) == 1


def test_merge_config_invalid():
    document = """
    default: foobar
    paths:
        worker_groups: append
    """

    with pytest.raises(Exception, match="is not a valid"):
        _config = MergeConfig(MergeConfig.load(document))


def test_get_service_ctx_breaks_anchor_references():
    yaml_content = """
primary_config: &primary_config
  replicas: 2
  settings:
    memory: "4Gi"
    cpu: "1"

consumer_groups:
  consumer-a: *primary_config
  consumer-b: *primary_config
  consumer-c: *primary_config
"""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        values_file = tmp_path / "_values.yaml"
        values_file.write_text(yaml_content)

        with patch("libsentrykube.service.get_service_path", return_value=tmp_path):
            ctx = get_service_ctx("test-service", MergeConfig.defaults())

        # Resources do not reference the same underlying object
        assert (
            ctx["consumer_groups"]["consumer-a"]
            is not ctx["consumer_groups"]["consumer-b"]
        )
        assert (
            ctx["consumer_groups"]["consumer-a"]
            is not ctx["consumer_groups"]["consumer-c"]
        )
        assert (
            ctx["consumer_groups"]["consumer-b"]
            is not ctx["consumer_groups"]["consumer-c"]
        )

        # Modifying one consumer object should not affect the others
        ctx["consumer_groups"]["consumer-a"]["replicas"] = 10
        ctx["consumer_groups"]["consumer-a"]["settings"]["memory"] = "8Gi"
        assert ctx["consumer_groups"]["consumer-b"]["replicas"] == 2
        assert ctx["consumer_groups"]["consumer-b"]["settings"]["memory"] == "4Gi"
        assert ctx["consumer_groups"]["consumer-c"]["replicas"] == 2
        assert ctx["consumer_groups"]["consumer-c"]["settings"]["memory"] == "4Gi"


def test_get_service_ctx_nested_anchor_references_are_independent():
    yaml_content = """
base_worker: &base_worker
  replicas: 3
  resources:
    requests:
      memory: "2Gi"
      cpu: "500m"
    limits:
      memory: "4Gi"
      cpu: "1"
  env_vars:
    - name: LOG_LEVEL
      value: INFO
    - name: WORKERS
      value: "4"

workers:
  worker-primary: *base_worker
  worker-secondary: *base_worker
"""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        values_file = tmp_path / "_values.yaml"
        values_file.write_text(yaml_content)

        with patch("libsentrykube.service.get_service_path", return_value=tmp_path):
            ctx = get_service_ctx("test-service", MergeConfig.defaults())

        # Nested dicts are independent
        assert (
            ctx["workers"]["worker-primary"]["resources"]
            is not ctx["workers"]["worker-secondary"]["resources"]
        )
        assert (
            ctx["workers"]["worker-primary"]["resources"]["requests"]
            is not ctx["workers"]["worker-secondary"]["resources"]["requests"]
        )

        # Nested lists are independent
        assert (
            ctx["workers"]["worker-primary"]["env_vars"]
            is not ctx["workers"]["worker-secondary"]["env_vars"]
        )

        # Modify nested structures in worker-primary
        ctx["workers"]["worker-primary"]["resources"]["requests"]["memory"] = "8Gi"
        ctx["workers"]["worker-primary"]["env_vars"].append(
            {"name": "NEW_VAR", "value": "test"}
        )

        # worker-secondary should be unaffected
        assert (
            ctx["workers"]["worker-secondary"]["resources"]["requests"]["memory"]
            == "2Gi"
        )
        assert len(ctx["workers"]["worker-secondary"]["env_vars"]) == 2


def test_write_managed_file_invalidates_the_values_cache(config_structure) -> None:
    # quickpatch writes this file and renders from the same process.
    from libsentrykube.kube import _consolidate_variables

    start_workspace_root = workspace_root().as_posix()
    set_workspace_root_start(config_structure)
    os.environ["SENTRY_KUBE_CONFIG_FILE"] = str(
        workspace_root() / "cli_config/configuration.yaml"
    )
    init_cluster_context("customer1", "cluster1")

    before = _consolidate_variables("customer1", "my_service", "cluster1")
    assert "patched" not in before

    write_managed_values_overrides(
        {"patched": "value"}, "my_service", "customer1", "cluster1"
    )

    after = _consolidate_variables("customer1", "my_service", "cluster1")
    assert after["patched"] == "value"

    set_workspace_root_start(start_workspace_root)


def _write_flags(path: Path, text: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "_sk_flags.yaml").write_text(text)


@pytest.mark.parametrize(
    "region, expected",
    [
        (None, {"server_side_apply": False, "jinja_whitespace_easymode": False}),
        ("us", {"server_side_apply": False, "jinja_whitespace_easymode": False}),
        ("s4s2", {"server_side_apply": True, "jinja_whitespace_easymode": False}),
        ("de", {"server_side_apply": False, "jinja_whitespace_easymode": True}),
    ],
)
def test_get_service_flags_region_overrides(tmp_path, region, expected):
    """A region's _sk_flags.yaml overrides individual service-wide flags."""
    _write_flags(
        tmp_path, "server_side_apply: false\njinja_whitespace_easymode: false\n"
    )
    _write_flags(tmp_path / "region_overrides" / "s4s2", "server_side_apply: true\n")
    _write_flags(
        tmp_path / "region_overrides" / "saas" / "de",
        "jinja_whitespace_easymode: true\n",
    )

    with patch("libsentrykube.service.get_service_path", return_value=tmp_path):
        assert get_service_flags("test-service", region_name=region) == expected


def test_get_service_flags_region_override_without_service_flags(tmp_path):
    _write_flags(tmp_path / "region_overrides" / "us", "include_crds: true\n")

    with patch("libsentrykube.service.get_service_path", return_value=tmp_path):
        assert get_service_flags("test-service", region_name="us") == {
            "include_crds": True
        }
        assert get_service_flags("test-service", region_name="de") == {}


@pytest.mark.parametrize(
    "default,expected",
    [
        (
            "us-docker.pkg.dev/sentryio/snuba-mr/image:latest",
            "us-docker.pkg.dev/sentryio/snuba-mr/image:_TAG_DOES_NOT_EXIST",
        ),
        (
            "us-docker.pkg.dev/sentryio/snuba-mr/image:_TAG_DOES_NOT_EXIST",
            "us-docker.pkg.dev/sentryio/snuba-mr/image:_TAG_DOES_NOT_EXIST",
        ),
        ("localhost:5000/vroom", "localhost:5000/vroom:_TAG_DOES_NOT_EXIST"),
        ("gcr.io/x/y@sha256:" + "a" * 64, "gcr.io/x/y:_TAG_DOES_NOT_EXIST"),
    ],
)
def test_offline_image_default_with_placeholder_mode(monkeypatch, default, expected):
    monkeypatch.setenv("SENTRY_KUBE_IMAGE_PLACEHOLDER", "1")
    assert offline_image_default(default) == expected


def test_offline_image_default_without_placeholder_mode(monkeypatch):
    monkeypatch.delenv("SENTRY_KUBE_IMAGE_PLACEHOLDER", raising=False)
    assert offline_image_default("r/x:latest") == "r/x:latest"


def test_helpers_use_placeholder_mode_offline(monkeypatch):
    from libsentrykube.ext import CronJobImage, StatefulSetImage

    monkeypatch.setenv("KUBERNETES_OFFLINE", "1")
    monkeypatch.setenv("SENTRY_KUBE_IMAGE_PLACEHOLDER", "1")
    assert (
        get_deployment_image("d", "c", "r/x:latest", quiet=True)
        == "r/x:_TAG_DOES_NOT_EXIST"
    )
    assert (
        StatefulSetImage.run(None, "s", "c", "r/x:latest") == "r/x:_TAG_DOES_NOT_EXIST"
    )
    assert CronJobImage.run(None, "j", "c", "r/x:latest") == "r/x:_TAG_DOES_NOT_EXIST"
