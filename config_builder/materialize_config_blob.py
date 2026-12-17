from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Self, TypeVar

import click
import yaml
from sentry_kafka_schemas import list_topics
from sentry_options import OptionsError, SchemaRegistry

# The sentry-options option that apps read the blob from.
OPTIONS_NAMESPACE = "ops-kafka"
OPTIONS_KEY = "config_blob"

# Per-region client settings a physical topic file may set for its logical topic.
CLIENT_OVERRIDE_KEYS = (
    "producer_config",
    "producer_config_overrides",
    "consumer_config",
    "consumer_config_overrides",
)


def is_yaml_file(f: Path) -> bool:
    """
    Helper function for checking if a path is a yaml file.
    """
    return f.is_file() and (f.name.endswith(".yaml") or f.name.endswith(".yml"))


def get_yaml_files(dir: Path) -> list[Path]:
    """
    Helper function for getting all yaml files in a dir.
    """
    return [f for f in dir.iterdir() if is_yaml_file(f)]


def load_defaults(dir: Path) -> dict[str, Any]:
    """
    Helper function for loading default values from a conf dir.
    """
    default_path = dir / "defaults" / "defaults.yaml"
    try:
        with open(default_path, "r") as f:
            defaults: dict[str, Any] = yaml.safe_load(f) or {}
    except FileNotFoundError:
        return {}
    return defaults


def deep_merge_dicts(d1: dict[Any, Any], d2: dict[Any, Any]) -> dict[Any, Any]:
    """
    Helper function for deep merging 2 dicts. Values from `d2` win.
    """
    merged_dict = dict(d1)
    for key, value in d2.items():
        if key not in merged_dict:
            merged_dict[key] = value
            continue
        type1 = type(merged_dict[key])
        type2 = type(value)
        if type1 != type2:
            raise ValueError(
                f"Tried to merge dict keys with different types, {key=}, {type1=}, {type2=}"
            )
        elif type1 is dict:
            merged_dict[key] = deep_merge_dicts(merged_dict[key], value)
        elif type1 is list:
            merged_dict[key] = merged_dict[key] + value
        else:
            merged_dict[key] = value
    return merged_dict


T = TypeVar("T")


def resolve_default(
    defaults: dict[str, Any],
    overrides: dict[str, Any],
    key: str,
    empty_default: T,
) -> T:
    """
    Helper function which returns:
    - The value of `key` from `overrides`, if it exists
    - Otherwise, the value of `key` from `defaults`, if it exists
    - Otherwise, the provided `empty_default`
    """

    # deepcopy so entries don't share (and yaml doesn't alias) the defaults' dicts
    value: T = deepcopy(overrides.get(key, defaults.get(key, empty_default)))
    return value


@dataclass
class ClusterEntry:
    """A cluster entry in the config blob."""

    config: dict[str, str]
    env_config: dict[str, str] = field(default_factory=dict)
    producer_config: dict[str, str] = field(default_factory=dict)


@dataclass
class PhysicalTopicEntry:
    """A physical topic in the config blob."""

    cluster: str
    topic_name_override: str | None = None

    def to_dict(self) -> dict[str, str]:
        # sentry-options doesn't allow null types in option schemas
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class LogicalTopicEntry:
    """A logical topic in the config blob."""

    name: str
    physical_topics: list[PhysicalTopicEntry]
    producer_config: dict[str, str] = field(default_factory=dict)
    producer_config_overrides: dict[str, dict[str, str]] = field(default_factory=dict)
    consumer_config: dict[str, str] = field(default_factory=dict)
    consumer_config_overrides: dict[str, dict[str, str]] = field(default_factory=dict)
    producer_physical_topic_override: list[PhysicalTopicEntry] = field(
        default_factory=list
    )

    def _apply_client_regional_overrides(
        self, physical_topic_data: dict[str, Any]
    ) -> None:
        """
        Overrides this logical topic's producer/consumer configuration with
        per-region overrides read from its physical topic(s).
        `load_physical_topics` ensures every physical topic sets the same overrides.
        """
        for key in [
            "producer_config",
            "producer_config_overrides",
            "consumer_config",
            "consumer_config_overrides",
        ]:
            if override := physical_topic_data.get(key, False):
                merged_val = deep_merge_dicts(getattr(self, key), override)
                setattr(self, key, merged_val)

    def to_dict(self) -> dict[str, Any] | None:
        """
        Helper function for converting this object into a dict.
        We don't include the logical topic name in the config blob, so we use this
        rather than `asdict()`.

        Returns `None` if this logical topic doesn't have any physical topic backends configured.
        """
        if (
            len(self.physical_topics) == 0
            and len(self.producer_physical_topic_override) == 0
        ):
            return None

        topic = {
            "producer_config": self.producer_config,
            "producer_config_overrides": self.producer_config_overrides,
            "consumer_config": self.consumer_config,
            "consumer_config_overrides": self.consumer_config_overrides,
            "physical_topics": [pt.to_dict() for pt in self.physical_topics],
        }
        # Arroyo treats even an empty override as one, so only write it when set
        if self.producer_physical_topic_override:
            topic["producer_physical_topic_override"] = [
                pt.to_dict() for pt in self.producer_physical_topic_override
            ]
        return topic

    def load_physical_topics(self, physical_topic_dir: Path, region: str) -> Self:
        """
        Loads physical topic data for this logical topic from the given path.
        Since physical topics are different per region, the `physical_topic_dir` must have a subfolder
        for the given `region` which will be searched for physical topic(s) which use this logical topic.
        """
        search_dir = physical_topic_dir / region
        if not search_dir.is_dir():
            raise ValueError(
                f"Could not find a directory named {region} in path {physical_topic_dir}."
            )
        topic_files = get_yaml_files(search_dir)
        defaults = load_defaults(search_dir)
        # Used for validating all physical topics in a logical topic have the same client config overrides.
        physical_topic_overrides: dict[str, Any] | None = None
        # FIXME(benm): Is there a way that we can load all physical topics for all logical
        # topics in a region without reading every file everytime?
        for topic in topic_files:
            with open(topic, "r") as f:
                # Physical topic files can be empty
                data = yaml.safe_load(f) or {}
            # `topic_name_override` is only used if the physical topic name differs from the logical topic
            topic_name_override: str | None = (
                topic.stem if topic.stem != self.name else None
            )
            # If there's no explicit logical topic, assume its the physical topic name
            logical_topic_name = data.get("logical_topic", None) or topic.stem
            # Disabled physical topics are not appended to the physical topic backend
            topic_is_disabled = resolve_default(defaults, data, "disabled", False)
            if logical_topic_name != self.name or topic_is_disabled:
                continue

            overrides = {k: data[k] for k in CLIENT_OVERRIDE_KEYS if k in data}
            if physical_topic_overrides is None:
                physical_topic_overrides = overrides
            elif overrides != physical_topic_overrides:
                raise ValueError(
                    f"Logical topics {logical_topic_name} in region "
                    f"{region} has multiple physical topics with different client configs."
                )
            cluster_name = resolve_default(defaults, data, "cluster", "")
            entry = PhysicalTopicEntry(
                cluster=cluster_name, topic_name_override=topic_name_override
            )
            if data.get("producer_logical_topic", False):
                self.producer_physical_topic_override.append(entry)
            else:
                self.physical_topics.append(entry)
        if physical_topic_overrides:
            self._apply_client_regional_overrides(physical_topic_overrides)
        return self


class ConfigBlob:
    """
    Kafka cluster and topic configuration.

    Args:
        cluster_dir: Dir containing cluster config files.
        logical_topic_dir: Dir containing logical topic config files.
        physical_topic_dir: Dir containing physical topic config files.
        region: Production region to use when finding cluster & physical topic config files.
    """

    def __init__(
        self,
        cluster_dir: Path,
        logical_topic_dir: Path,
        physical_topic_dir: Path,
        region: str,
    ) -> None:
        self._topic_schemas = set(list_topics())
        self.clusters = self._load_clusters(cluster_dir, region)
        self.topics = self._load_topics(logical_topic_dir, physical_topic_dir, region)

    def to_dict(self) -> dict[str, Any]:
        """
        Returns the `ConfigBlob` in dict form.
        """
        # FIXME(bmckerry): Delete after slicing is supported by Arroyo reloading clients.
        self._split_sliced_topics()
        self._apply_cluster_client_config()

        dict_clusters = {
            name: asdict(cluster) for name, cluster in self.clusters.items()
        }
        dict_topics = {}
        for name, topic in self.topics.items():
            t_dict = topic.to_dict()
            # Only include logical topics which have a physical topic backend in this region
            if t_dict is not None:
                dict_topics[name] = t_dict
        return {
            "arroyo_config_blob": {"clusters": dict_clusters, "topics": dict_topics}
        }

    def _load_clusters(self, cluster_dir: Path, region: str) -> dict[str, ClusterEntry]:
        """
        Loads the cluster configs for the given region.
        """
        cluster_file = cluster_dir / f"{region}.yaml"
        if not cluster_file.is_file():
            raise ValueError(f"Could not find a cluster file named {cluster_file}.")
        defaults = load_defaults(cluster_dir)
        with open(cluster_file, "r") as f:
            data = yaml.safe_load(f)
        # Per-app client settings for every topic on the cluster
        self._cluster_client_config: dict[str, dict[str, Any]] = {
            cluster: {
                k: resolve_default(defaults, conf, k, {})
                for k in ("producer_config_overrides", "consumer_config_overrides")
            }
            for cluster, conf in data.items()
        }
        return {
            cluster: ClusterEntry(
                config={
                    **resolve_default(defaults, conf, "config", {}),
                    "bootstrap.servers": ",".join(conf["brokers"]),
                },
                env_config=resolve_default(defaults, conf, "env_config", {}),
                producer_config=resolve_default(defaults, conf, "producer_config", {}),
            )
            for cluster, conf in data.items()
        }

    def _apply_cluster_client_config(self) -> None:
        """
        Merges each cluster's client settings into the topics on it: consumer settings
        from the cluster consumers read, producer settings from the cluster producers write to.
        """
        for topic in self.topics.values():
            producer_physical_topics = (
                topic.producer_physical_topic_override or topic.physical_topics
            )
            for key, physical_topics in (
                ("consumer_config_overrides", topic.physical_topics),
                ("producer_config_overrides", producer_physical_topics),
            ):
                if physical_topics:
                    cluster = physical_topics[0].cluster
                    value = self._cluster_client_config.get(cluster, {}).get(key, {})
                    setattr(
                        topic,
                        key,
                        deep_merge_dicts(deepcopy(value), getattr(topic, key)),
                    )

    def _load_topics(
        self,
        logical_topic_dir: Path,
        physical_topic_dir: Path,
        region: str,
    ) -> dict[str, LogicalTopicEntry]:
        """
        Loads logical topic data from the given dir into this `ConfigBlob`'s `topics`
        field.
        """
        defaults = load_defaults(logical_topic_dir)
        logical_topics = get_yaml_files(logical_topic_dir)
        all_topics = {}
        for topic in logical_topics:
            topic_name = topic.stem
            with open(topic, "r") as f:
                data = yaml.safe_load(f)
            # Every topic's schema must be registered in sentry-kafka-schemas
            topic_schema = data.get("schema", None) or topic_name
            if topic_schema not in self._topic_schemas:
                raise ValueError(
                    f"{topic}: schema {topic_schema} is not registered in sentry-kafka-schemas"
                )
            all_topics[topic_name] = LogicalTopicEntry(
                name=topic_name,
                physical_topics=[],
                producer_config=resolve_default(
                    defaults, data, "producer_config", empty_default={}
                ),
                producer_config_overrides=resolve_default(
                    defaults, data, "producer_config_overrides", empty_default={}
                ),
                consumer_config=resolve_default(
                    defaults, data, "consumer_config", empty_default={}
                ),
                consumer_config_overrides=resolve_default(
                    defaults, data, "consumer_config_overrides", empty_default={}
                ),
            ).load_physical_topics(physical_topic_dir, region)
        return all_topics

    def _split_sliced_topics(self) -> None:
        """
        TODO: Delete this shim once Arroyo reloading clients support slicing.

        This checks the ConfigBlob for all logical topics with multiple physical topics,
        and creates a separate logical topic for each physical topic.
        Currently needed because Arroyo reloading clients don't support having multiple physical
        topics in a logical topic, but we want to start implementing these clients in our services.
        """
        topics_to_split = {
            name: topic
            for name, topic in self.topics.items()
            # Ignore `producer_physical_topic_overrides` since we aren't doing cutovers yet
            if len(topic.physical_topics) > 1
        }
        # Delete logical topics from config
        for name in topics_to_split:
            del self.topics[name]
        # Add split logical topics to config
        for name, topic in topics_to_split.items():
            for pt in topic.physical_topics:
                pt_name = pt.topic_name_override or name
                if pt_name in self.topics:
                    raise ValueError(
                        f"Splitting logical topic {name}: {pt_name} is already a logical topic"
                    )
                # We need to make a deepcopy per entry because PyYAML writes
                # shared dicts as YAML anchors
                self.topics[pt_name] = LogicalTopicEntry(
                    name=pt_name,
                    physical_topics=[PhysicalTopicEntry(cluster=pt.cluster)],
                    producer_config=deepcopy(topic.producer_config),
                    producer_config_overrides=deepcopy(topic.producer_config_overrides),
                    consumer_config=deepcopy(topic.consumer_config),
                    consumer_config_overrides=deepcopy(topic.consumer_config_overrides),
                    producer_physical_topic_override=deepcopy(
                        topic.producer_physical_topic_override
                    ),
                )


@click.command()
@click.option(
    "--cluster-dir",
    "-c",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Dir containing cluster config files.",
)
@click.option(
    "--logical-topic-dir",
    "-l",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Dir containing logical topic config files.",
)
@click.option(
    "--physical-topic-dir",
    "-p",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Dir containing physical topic config files for each region.",
)
@click.option(
    "--output-dir",
    "-o",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Dir to write the output materialized config file to.",
)
@click.option(
    "--schema-dir",
    "-s",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Dir containing the schema for the config blob.",
)
def materialize_config_blob(
    cluster_dir: Path,
    logical_topic_dir: Path,
    physical_topic_dir: Path,
    output_dir: Path,
    schema_dir: Path,
) -> None:
    # We derive our prod regions from the cluster config files we have
    regions = [f.stem for f in get_yaml_files(cluster_dir)]

    registry = SchemaRegistry.from_directory(schema_dir)

    blobs: dict[str, dict[str, Any]] = {}
    for region in regions:
        blob_dict = ConfigBlob(
            cluster_dir,
            logical_topic_dir,
            physical_topic_dir,
            region,
        ).to_dict()
        # Validate the schema of the output config blob
        try:
            registry.validate_option(
                OPTIONS_NAMESPACE, OPTIONS_KEY, blob_dict["arroyo_config_blob"]
            )
        except OptionsError as e:
            raise click.ClickException(
                f"Config blob for region {region} fails the "
                f"{OPTIONS_NAMESPACE} sentry-options schema:\n{e}"
            ) from e
        blobs[region] = blob_dict

    for region, blob_dict in blobs.items():
        regional_output = output_dir / region
        regional_output.mkdir(exist_ok=True)
        with open(regional_output / "_arroyo_config_generated.yaml", "w") as f:
            f.write("# This is a generated file. Please do not edit directly.\n")
            yaml.safe_dump(blob_dict, f)
