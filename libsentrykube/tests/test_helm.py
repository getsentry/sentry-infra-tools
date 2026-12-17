from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from yaml import safe_dump

from libsentrykube.context import init_cluster_context
from libsentrykube.helm import (
    HelmChart,
    HelmRelease,
    HelmStrategyStandard,
    _render_values,
    materialize_values,
    render,
)
from libsentrykube.service import build_helm_materialized_directory
from libsentrykube.utils import pretty


def _release() -> HelmRelease:
    return HelmRelease(
        name="kro",
        chart=HelmChart(
            name="kro",
            repo="oci://registry.k8s.io/kro/charts/kro",
            version="0.7.1",
            dynamic_app_version=False,
            dynamic_version_path="image.tag",
        ),
        namespace="kro-system",
        templates=[],
        strategy=HelmStrategyStandard("standard"),
    )


def _render_helm_params(service_dir: Path, region: str = "us") -> list[str]:
    calls: list[list[str]] = []

    def fake_run_helm(cmd: list[str], raise_on_err: bool = False) -> str:
        calls.append(cmd)
        return ""

    with (
        patch("libsentrykube.service.get_service_path", return_value=service_dir),
        patch(
            "libsentrykube.helm.helm_release_ctx",
            return_value=iter([(_release(), ["values.yaml"])]),
        ),
        patch("libsentrykube.helm._run_helm", side_effect=fake_run_helm),
    ):
        render(region, "kro")

    assert len(calls) == 1
    return calls[0]


@pytest.mark.parametrize(
    "flags, expected",
    [
        (None, False),
        ("jinja_whitespace_easymode: false\n", False),
        ("include_crds: false\n", False),
        ("include_crds: true\n", True),
    ],
)
def test_render_include_crds_flag(tmp_path: Path, flags: str | None, expected: bool):
    if flags is not None:
        (tmp_path / "_sk_flags.yaml").write_text(flags)

    helm_params = _render_helm_params(tmp_path)

    assert helm_params[0] == "template"
    assert ("--include-crds" in helm_params) is expected


def test_render_include_crds_region_override(tmp_path: Path):
    overrides = tmp_path / "region_overrides" / "s4s2"
    overrides.mkdir(parents=True)
    (overrides / "_sk_flags.yaml").write_text("include_crds: true\n")

    assert "--include-crds" in _render_helm_params(tmp_path, region="s4s2")
    assert "--include-crds" not in _render_helm_params(tmp_path, region="us")


RenderedRelease = tuple[SimpleNamespace, list[tuple[str, str]]]
Materialize = tuple[Path, Callable[..., bool]]


def rel(
    name: str, templates: dict[str, str], namespace: str = "default"
) -> RenderedRelease:
    return SimpleNamespace(name=name, namespace=namespace), list(templates.items())


@pytest.fixture
def materialize(tmp_path: Path) -> Materialize:
    service_dir = tmp_path / "my_service"

    def build_dir(
        region_name: str,
        cluster_name: str,
        service_name: str,
        release: str | None = None,
    ) -> Path:
        path = service_dir / release if release else service_dir
        path.mkdir(parents=True, exist_ok=True)
        return path

    def run(
        releases: list[RenderedRelease],
        release: str | None = None,
        namespace: str | None = None,
    ) -> bool:
        def render_values(
            region_name: str,
            service_name: str,
            cluster_name: str,
            release: str | None = None,
            namespace: str | None = None,
        ) -> list[RenderedRelease]:
            return [
                r
                for r in releases
                if (release is None or r[0].name == release)
                and (namespace is None or r[0].namespace == namespace)
            ]

        expected: dict[str | None, set[str]] = {}
        for helm_release, rendered in releases:
            name = None if helm_release.name == "my_service" else helm_release.name
            expected.setdefault(name, set()).update(p for p, _ in rendered)

        with (
            patch("libsentrykube.helm._render_values", side_effect=render_values),
            patch("libsentrykube.helm._expected_values_files", return_value=expected),
            patch(
                "libsentrykube.service.build_helm_materialized_directory",
                side_effect=build_dir,
            ),
        ):
            return materialize_values(
                "customer1",
                "my_service",
                "cluster1",
                release=release,
                namespace=namespace,
            )

    return service_dir, run


def test_materialize_values_renders_and_cleans(
    initialized_config_structure: str,
) -> None:
    init_cluster_context("customer1", "cluster1")
    service_path = (
        Path(initialized_config_structure) / "k8s/helm_services/my_helm_service"
    )
    (service_path / "00.default.yaml").write_text("key1: {{ values.key1 }}\n")
    output_dir = build_helm_materialized_directory(
        "customer1", "cluster1", "my_helm_service"
    )
    (output_dir / "values.yaml").write_text("key1: stale\n")
    (output_dir / "stale-release").mkdir()

    assert materialize_values("customer1", "my_helm_service", "cluster1") is True
    assert sorted(p.name for p in output_dir.iterdir()) == ["00.default.yaml"]
    assert materialize_values("customer1", "my_helm_service", "cluster1") is False


def test_materialize_values_removes_stale_files(materialize: Materialize) -> None:
    service_dir, run = materialize
    service_dir.mkdir()
    (service_dir / "values.yaml").write_text("stale: true\n")
    (service_dir / "old.yml.j2").write_text("stale: true\n")

    assert run([rel("my_service", {"00.default.yaml": "a: 1\n"})]) is True

    assert sorted(p.name for p in service_dir.iterdir()) == ["00.default.yaml"]


def test_materialize_values_unchanged_returns_false(materialize: Materialize) -> None:
    service_dir, run = materialize
    releases = [
        rel("my_service", {"00.default.yaml": "a: 1\n", "50.us.yaml": "b: 2\n"})
    ]
    assert run(releases) is True
    mtimes = {p.name: p.stat().st_mtime_ns for p in service_dir.iterdir()}

    assert run(releases) is False

    assert {p.name: p.stat().st_mtime_ns for p in service_dir.iterdir()} == mtimes


def test_materialize_values_stale_removal_only_returns_true(
    materialize: Materialize,
) -> None:
    service_dir, run = materialize
    releases = [rel("my_service", {"00.default.yaml": "a: 1\n"})]
    run(releases)
    (service_dir / "values.yaml").write_text("stale: true\n")

    assert run(releases) is True

    assert not (service_dir / "values.yaml").exists()


def test_materialize_values_filtered_release_leaves_others_alone(
    materialize: Materialize,
) -> None:
    service_dir, run = materialize
    run(
        [
            rel("my_service", {"values.yaml": "root: 1\n"}),
            rel("canary", {"values.yaml": "canary: 1\n"}),
            rel("production", {"values.yaml": "prod: 1\n", "extra.yaml": "x: 1\n"}),
        ]
    )

    assert run(
        [
            rel("my_service", {"00.default.yaml": "root: 2\n"}),
            rel("canary", {"00.default.yaml": "canary: 2\n"}),
            rel("production", {"00.default.yaml": "prod: 2\n"}),
        ],
        release="canary",
    )

    assert sorted(p.name for p in (service_dir / "canary").iterdir()) == [
        "00.default.yaml"
    ]
    assert sorted(p.name for p in (service_dir / "production").iterdir()) == [
        "extra.yaml",
        "values.yaml",
    ]
    assert sorted(p.name for p in service_dir.iterdir() if p.is_file()) == [
        "values.yaml"
    ]
    assert (service_dir / "values.yaml").read_text() == pretty("root: 1\n")


def test_materialize_values_root_cleanup_leaves_release_dirs(
    materialize: Materialize,
) -> None:
    service_dir, run = materialize
    run(
        [
            rel("my_service", {"values.yaml": "root: 1\n"}),
            rel("canary", {"values.yaml": "canary: 1\n"}),
        ]
    )

    run(
        [
            rel("my_service", {"00.default.yaml": "root: 1\n"}),
            rel("canary", {"values.yaml": "canary: 1\n"}),
        ]
    )

    assert not (service_dir / "values.yaml").exists()
    assert (service_dir / "00.default.yaml").exists()
    assert (service_dir / "canary" / "values.yaml").exists()


def test_materialize_values_same_name_releases_share_directory(
    materialize: Materialize,
) -> None:
    service_dir, run = materialize
    releases = [
        rel("pop", {"00.default.yaml": "a: 1\n", "50.us.yaml": "us: 1\n"}, "us"),
        rel("pop", {"00.default.yaml": "a: 1\n", "50.de.yaml": "de: 1\n"}, "de"),
    ]
    assert run(releases) is True

    assert run(releases) is False
    assert run(releases, namespace="de") is False
    assert sorted(p.name for p in (service_dir / "pop").iterdir()) == [
        "00.default.yaml",
        "50.de.yaml",
        "50.us.yaml",
    ]


def test_materialize_values_prunes_removed_release_dirs(
    materialize: Materialize,
) -> None:
    service_dir, run = materialize
    run(
        [
            rel("production", {"values.yaml": "prod: 1\n"}),
            rel("canary", {"values.yaml": "canary: 1\n"}),
        ]
    )

    assert run([rel("production", {"values.yaml": "prod: 1\n"})]) is True

    assert sorted(p.name for p in service_dir.iterdir()) == ["production"]


def test_materialize_values_filtered_run_keeps_unrendered_release_dirs(
    materialize: Materialize,
) -> None:
    service_dir, run = materialize
    run(
        [
            rel("production", {"values.yaml": "prod: 1\n"}),
            rel("canary", {"values.yaml": "canary: 1\n"}),
        ]
    )

    assert (
        run([rel("production", {"values.yaml": "prod: 1\n"})], release="production")
        is False
    )

    assert (service_dir / "canary" / "values.yaml").exists()


def test_materialize_values_removes_root_files_without_root_release(
    materialize: Materialize,
) -> None:
    service_dir, run = materialize
    service_dir.mkdir()
    (service_dir / "values.yaml").write_text("stale: true\n")

    assert run([rel("production", {"values.yaml": "prod: 1\n"})]) is True

    assert sorted(p.name for p in service_dir.iterdir()) == ["production"]


def test_materialize_values_keeps_non_values_files(materialize: Materialize) -> None:
    service_dir, run = materialize
    (service_dir / ".hidden").mkdir(parents=True)
    (service_dir / ".hidden" / "values.yaml").write_text("keep: true\n")
    (service_dir / ".gitkeep").write_text("")
    (service_dir / ".old.yaml").write_text("keep: true\n")
    (service_dir / "README.md").write_text("notes\n")
    (service_dir / "values.yaml").write_text("stale: true\n")

    assert run([rel("my_service", {"00.default.yaml": "a: 1\n"})]) is True

    assert sorted(p.name for p in service_dir.iterdir()) == [
        ".gitkeep",
        ".hidden",
        ".old.yaml",
        "00.default.yaml",
        "README.md",
    ]
    assert (service_dir / ".hidden" / "values.yaml").exists()


def test_materialize_values_removes_stale_dirs_only_when_empty(
    materialize: Materialize,
) -> None:
    service_dir, run = materialize
    (service_dir / "old").mkdir(parents=True)
    (service_dir / "old" / "values.yaml").write_text("stale: true\n")
    (service_dir / "notes").mkdir()
    (service_dir / "notes" / "values.yaml").write_text("stale: true\n")
    (service_dir / "notes" / "README.md").write_text("notes\n")

    assert run([rel("my_service", {"00.default.yaml": "a: 1\n"})]) is True

    assert sorted(p.name for p in service_dir.iterdir()) == [
        "00.default.yaml",
        "notes",
    ]
    assert sorted(p.name for p in (service_dir / "notes").iterdir()) == ["README.md"]


@pytest.fixture
def pop_service(initialized_config_structure: str) -> Path:
    init_cluster_context("customer1", "cluster1")
    service_path = (
        Path(initialized_config_structure) / "k8s/helm_services/my_helm_service"
    )
    (service_path / "_helm.yaml").write_text(
        safe_dump(
            {
                "releases": [
                    {
                        "name": "pop",
                        "namespace": "us",
                        "use": ["00.default.yaml", "50.us.yaml"],
                    },
                    {
                        "name": "pop",
                        "namespace": "de",
                        "use": ["00.default.yaml", "50.de.yaml"],
                    },
                ]
            }
        )
    )
    (service_path / "00.default.yaml").write_text(
        "release: {{ _helm.release }}\nkey1: {{ values.key1 }}\n"
    )
    (service_path / "50.us.yaml").write_text("region: us\n")
    (service_path / "50.de.yaml").write_text("region: {{ values.only_in_de }}\n")
    return service_path


def test_materialize_values_namespace_run_skips_other_namespaces(
    pop_service: Path,
) -> None:
    output_dir = build_helm_materialized_directory(
        "customer1", "cluster1", "my_helm_service", release="pop"
    )
    (output_dir / "50.de.yaml").write_text("region: de\n")
    (output_dir / "old.yaml").write_text("stale: true\n")

    # 50.de.yaml would raise UndefinedError if the de release were rendered.
    assert (
        materialize_values("customer1", "my_helm_service", "cluster1", namespace="us")
        is True
    )

    assert sorted(p.name for p in output_dir.iterdir()) == [
        "00.default.yaml",
        "50.de.yaml",
        "50.us.yaml",
    ]


def test_same_name_releases_render_identical_shared_templates(
    pop_service: Path,
) -> None:
    (pop_service / "50.de.yaml").write_text("region: de\n")
    rendered = {
        namespace: dict(
            _render_values(
                "customer1", "my_helm_service", "cluster1", namespace=namespace
            )[0][1]
        )
        for namespace in ("us", "de")
    }

    assert rendered["us"]["00.default.yaml"] == rendered["de"]["00.default.yaml"]


def test_materialize_values_skips_releases_that_render_nothing(
    materialize: Materialize,
) -> None:
    service_dir, run = materialize
    releases = [
        rel("production", {"values.yaml": "prod: 1\n"}),
        rel("canary", {}),
    ]

    assert run(releases, release="canary") is False
    assert not (service_dir / "canary").exists()

    (service_dir / "canary").mkdir(parents=True)
    (service_dir / "canary" / "values.yaml").write_text("stale: true\n")

    assert run(releases) is True
    assert sorted(p.name for p in service_dir.iterdir()) == ["production"]
