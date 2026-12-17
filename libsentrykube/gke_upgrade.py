"""
Serial, verified GKE cluster upgrades.

Lessons from the CVE-2026-98432 rollout (ops#24956) that shape this module:

- A node pool reports the target version as soon as its upgrade operation
  starts, and keeps reporting it if the operation fails. "Done" means every
  node's kubelet is on the target, nothing less.
- gcloud's synchronous upgrade gives up after an hour while the operation
  keeps running server-side. Operations are started with --async and polled
  through the API instead, so a long pool does not need a live gcloud session.
- Re-running an upgrade to the same version only touches the nodes still
  behind, so a failed attempt (zone stockout, autoscaler racing the operation)
  is retried as-is.
- Autoprovisioned pools come and go during a long rollout; a pool that
  disappears is noted and skipped, not an error.
- Fixed-capacity upgrades (max surge 0, max unavailable 1) reimage nodes in
  place and need no spare VM, which is the way through a stockout. The pool's
  original settings are put back once its operation has finished; the API
  refuses the change while one is running. The originals are written down
  before the flip, so a run that dies mid-pool is put right by the next one.
- A rollout takes hours and the APIs it polls have bad minutes. One 503 from
  the GKE API killed a run mid-upgrade, so every read is retried.
- An operation can sit in PENDING for a while after it is started. It holds
  the pool just like a RUNNING one.
- The GCP session ends mid-rollout: every refresh is refused from then on,
  and a login made while the old session was still alive does not outlast it.
  Dying there left a pool flipped to fixed capacity and let a shell loop walk
  into the next cluster. The run now holds on a refused credential, asks for a
  login and carries on from the call that failed.
"""

from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import json
import os
import socket
import ssl
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Protocol, TypeVar

UPGRADE_NODES = "UPGRADE_NODES"
UPGRADE_MASTER = "UPGRADE_MASTER"
INCOMPATIBLE_OPERATION = "incompatible operation"
IN_FLIGHT = ("PENDING", "RUNNING")

T = TypeVar("T")


@dataclass(frozen=True)
class Node:
    name: str
    pool: str
    kubelet_version: str
    unschedulable: bool = False
    # When the node was cordoned (epoch seconds), if it says.
    cordoned_at: Optional[float] = None


@dataclass(frozen=True)
class PoolNodes:
    new: int = 0
    old: int = 0
    cordoned: int = 0
    # When the longest-cordoned node was cordoned (epoch seconds).
    cordoned_since: Optional[float] = None

    @property
    def total(self) -> int:
        return self.new + self.old

    def cordoned_minutes(self, now: float) -> Optional[int]:
        if self.cordoned_since is None:
            return None
        return max(0, int((now - self.cordoned_since) // 60))


def pool_nodes(nodes: Iterable[Node], pool: str, version: str) -> PoolNodes:
    target = version if version.startswith("v") else f"v{version}"
    new = old = cordoned = 0
    since: Optional[float] = None
    for node in nodes:
        if node.pool != pool:
            continue
        if node.kubelet_version == target:
            new += 1
        else:
            old += 1
        if node.unschedulable:
            cordoned += 1
            if node.cordoned_at is not None:
                since = (
                    node.cordoned_at if since is None else min(since, node.cordoned_at)
                )
    return PoolNodes(new=new, old=old, cordoned=cordoned, cordoned_since=since)


def op_target(op: Mapping[str, Any]) -> str:
    return op.get("targetLink", "").rsplit("/", 1)[-1]


def op_metrics(op: Mapping[str, Any]) -> dict[str, int]:
    return {
        m["name"]: int(m.get("intValue", 0))
        for m in op.get("progress", {}).get("metrics", [])
    }


def op_failed(op: Mapping[str, Any]) -> bool:
    return bool(op.get("error") or op.get("statusMessage"))


def op_failure(op: Mapping[str, Any]) -> str:
    error = op.get("error")
    if isinstance(error, Mapping) and error.get("message"):
        return str(error["message"])
    return str(op.get("statusMessage", "")) or "unknown error"


def running_pool_ops(
    ops: Iterable[Mapping[str, Any]], cluster: str
) -> dict[str, Mapping[str, Any]]:
    """
    Node pool upgrade operations of `cluster` that are pending or running,
    keyed by pool name.
    """
    return {
        op_target(op): op
        for op in ops
        if op.get("status") in IN_FLIGHT
        and op.get("operationType") == UPGRADE_NODES
        and f"/clusters/{cluster}/" in op.get("targetLink", "")
    }


def surge_settings(pool: Mapping[str, Any]) -> dict[str, Any]:
    settings = pool.get("upgradeSettings", {})
    return {
        "strategy": settings.get("strategy", "SURGE"),
        "maxSurge": int(settings.get("maxSurge", 0)),
        "maxUnavailable": int(settings.get("maxUnavailable", 0)),
    }


SPECIFIC_RESERVATION = "SPECIFIC_RESERVATION"


def fixed_capacity_risks(
    pool: Mapping[str, Any],
    reservation_usage: Optional[Callable[[str, str], Optional[tuple[int, int]]]] = None,
) -> list[str]:
    """
    Why max surge 0 may not keep this pool's capacity, or its pods running.

    GKE reuses the VM only on CPU pools of standard VMs. It deletes and
    re-creates the VM on pools with accelerators or Spot VMs, and that
    capacity is gone in a stockout unless a reservation holds it. A pool
    pinned to a reservation that is full cannot grow either, so the pods of
    the node being upgraded have nowhere to go unless other nodes have room.
    `reservation_usage(reservation, zone)` gives (count, in use), None if
    unknown.
    """
    config = pool.get("config", {})
    affinity = config.get("reservationAffinity", {})
    pinned = affinity.get("consumeReservationType") == SPECIFIC_RESERVATION
    risks = []
    recreated = "GKE deletes and re-creates each node instead of reusing its VM"
    if config.get("spot") or config.get("preemptible"):
        risks.append(f"Spot VMs: {recreated}, and nothing holds the capacity")
    elif config.get("accelerators") and not pinned:
        risks.append(
            f"GPUs without a specific reservation: {recreated}, "
            "so a stockout can cost the pool a node"
        )
    if pinned:
        for reservation in affinity.get("values", []):
            for location in pool.get("locations", []):
                usage = reservation_usage and reservation_usage(reservation, location)
                if usage and usage[1] >= usage[0]:
                    risks.append(
                        f"reservation {reservation.rsplit('/', 1)[-1]} is full "
                        f"({usage[1]} of {usage[0]} in {location}): the pool cannot "
                        "add a node, so pods of the node being upgraded stay Pending "
                        "unless other nodes have room, and a PDB can then hold each "
                        "drain for up to an hour"
                    )
    return risks


def _http_status(exc: BaseException) -> int:
    """The HTTP status an API error carries, 0 if none; the clients differ."""
    status = getattr(getattr(exc, "resp", None), "status", None)
    if status is None:
        status = getattr(exc, "status", None)
    try:
        return int(status)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


# What gcloud and google.auth say when the session has ended and a token
# refresh is refused.
AUTH_FAILURE_TEXT = (
    "reauthentication failed",
    "reauthentication is needed",
    "reauthentication required",
    "problem refreshing your current auth tokens",
    "invalid_grant",
    "invalid_rapt",
)


SESSION_ENDED = (
    "GCP credentials expired. Operations already started keep running. "
    "Log in (`gcloud auth login --update-adc`) and re-run the same command to "
    "resume; that also restores any surge settings this run left flipped."
)


class SessionEnded(RuntimeError):
    """The credentials are refused and nobody logged in again."""

    def __init__(self) -> None:
        super().__init__(SESSION_ENDED)


def is_auth_failure_text(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in AUTH_FAILURE_TEXT)


def is_auth_failure(exc: BaseException) -> bool:
    """
    Whether an error means the GCP credentials are no longer accepted: a
    refused token refresh from google.auth, or a 401 from the GKE or
    Kubernetes API. The Kubernetes client swallows a failing token plugin and
    sends its expired token, so there the 401 is all that shows.
    """
    seen: set[int] = set()
    current: Optional[BaseException] = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if _http_status(current) == 401:
            return True
        if type(current).__name__ in ("RefreshError", "ReauthFailError"):
            return True
        if is_auth_failure_text(str(current)):
            return True
        current = current.__cause__ or current.__context__
    return False


def is_transient(exc: BaseException) -> bool:
    """
    Whether an API error is worth retrying: a 5xx or 429 from the GKE or
    Kubernetes API (their clients carry the status in different places), or
    the network giving out underneath them.
    """
    code = _http_status(exc)
    if code:
        return code == 429 or code >= 500
    if isinstance(exc, (ConnectionError, TimeoutError, socket.gaierror, ssl.SSLError)):
        return True
    if type(exc).__name__ == "TransportError":  # google.auth wraps the socket error
        return True
    return type(exc).__module__.split(".")[0] in ("urllib3", "httplib2", "requests")


class SurgeStore(Protocol):
    """Where a pool's original surge settings wait while it runs fixed-capacity."""

    def get(self, pool: str) -> Optional[dict[str, int]]: ...

    def put(self, pool: str, settings: Mapping[str, int]) -> None: ...

    def drop(self, pool: str) -> None: ...

    def pools(self) -> list[str]: ...

    def owned_elsewhere(self, pool: str) -> bool: ...


def process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class FileSurgeStore:
    """
    A SurgeStore in one JSON file, one per cluster. Several runs on one
    cluster share it, so every change is made under a file lock, and each
    record carries the pid of the run that wrote it: a record whose run is
    still alive belongs to that run and is not a leftover to put right.
    """

    def __init__(
        self,
        path: Path,
        owner: Optional[int] = None,
        alive: Callable[[int], bool] = process_alive,
    ) -> None:
        self.path = path
        self.owner = os.getpid() if owner is None else owner
        self.alive = alive

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(f"{self.path}.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _load(self) -> dict[str, dict[str, int]]:
        try:
            return dict(json.loads(self.path.read_text()))
        except (FileNotFoundError, ValueError):
            return {}

    def _save(self, data: Mapping[str, Mapping[str, int]]) -> None:
        if not data:
            self.path.unlink(missing_ok=True)
            return
        scratch = self.path.with_name(f"{self.path.name}.{self.owner}.tmp")
        scratch.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        os.replace(scratch, self.path)

    def get(self, pool: str) -> Optional[dict[str, int]]:
        record = self._load().get(pool)
        if record is None:
            return None
        return {
            "maxSurge": int(record["maxSurge"]),
            "maxUnavailable": int(record["maxUnavailable"]),
        }

    def put(self, pool: str, settings: Mapping[str, int]) -> None:
        with self._locked():
            data = self._load()
            data[pool] = {
                "maxSurge": int(settings["maxSurge"]),
                "maxUnavailable": int(settings["maxUnavailable"]),
                "pid": self.owner,
            }
            self._save(data)

    def drop(self, pool: str) -> None:
        with self._locked():
            data = self._load()
            if data.pop(pool, None) is not None:
                self._save(data)

    def pools(self) -> list[str]:
        return sorted(self._load())

    def owned_elsewhere(self, pool: str) -> bool:
        pid = self._load().get(pool, {}).get("pid")
        return pid is not None and int(pid) != self.owner and self.alive(int(pid))


@dataclass
class PoolResult:
    name: str
    outcome: str  # done, gone, failed, skipped
    attempts: int = 0
    detail: str = ""


@dataclass
class Clients:
    """
    Everything the runner needs from the outside world, so tests can drive it
    without GCP. `gcloud` runs an argv and returns (returncode, stderr).
    `reauth` is asked to get working credentials back when they are refused;
    it returns whether it did.
    """

    get_cluster: Callable[[], Mapping[str, Any]]
    list_ops: Callable[[], Sequence[Mapping[str, Any]]]
    list_nodes: Callable[[], Sequence[Node]]
    gcloud: Callable[[Sequence[str]], tuple[int, str]]
    log: Callable[[str], None] = print
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.monotonic
    wall: Callable[[], float] = time.time
    reauth: Optional[Callable[[], bool]] = None


def with_retries(clients: Clients, attempts: int = 8) -> Clients:
    """
    `clients` with its three reads retried on transient errors, backing off
    from 5s to a minute between tries (about four minutes in all by default).

    Refused credentials are not a retry: the reads and `gcloud` hold there,
    hand over to `clients.reauth` and make the same call again once it says
    the credentials are back. If it says they are not, that call and every
    later one end in SessionEnded without asking again, so cleanup on the way
    out does not prompt a second time. Without a `reauth` the failure stands.
    """
    gave_up = False

    def reauthenticated(what: str, detail: str) -> bool:
        nonlocal gave_up
        if clients.reauth is None:
            clients.log(f"GCP credentials refused while {what} ({detail})")
            return False
        if not gave_up:
            clients.log(f"GCP credentials refused while {what} ({detail})")
            gave_up = not clients.reauth()
        if gave_up:
            raise SessionEnded()
        return True

    def retried(what: str, fn: Callable[[], T]) -> Callable[[], T]:
        def call() -> T:
            delay = 5.0
            attempt = 1
            while True:
                try:
                    return fn()
                except Exception as e:
                    summary = " ".join(str(e).split())[:160]
                    if is_auth_failure(e):
                        if reauthenticated(what, f"{type(e).__name__}: {summary}"):
                            continue
                        raise
                    if attempt == attempts or not is_transient(e):
                        raise
                    clients.log(
                        f"{what} failed ({type(e).__name__}: {summary}), "
                        f"retry {attempt}/{attempts - 1} in {int(delay)}s"
                    )
                    clients.sleep(delay)
                    delay = min(delay * 2, 60.0)
                    attempt += 1

        return call

    def gcloud(argv: Sequence[str]) -> tuple[int, str]:
        # A command refused for its credentials changed nothing, so it is
        # safe to run again.
        while True:
            code, err = clients.gcloud(argv)
            if code == 0 or not is_auth_failure_text(err):
                return code, err
            if not reauthenticated("running gcloud", " ".join(err.split())[:160]):
                return code, err

    return dataclasses.replace(
        clients,
        get_cluster=retried("reading the cluster", clients.get_cluster),
        list_ops=retried("listing operations", clients.list_ops),
        list_nodes=retried("listing nodes", clients.list_nodes),
        gcloud=gcloud,
    )


@dataclass
class UpgradeRunner:
    clients: Clients
    project: str
    location: str
    cluster: str
    version: str
    interval: float = 60
    max_attempts: int = 3
    fixed_capacity: bool = False
    max_unavailable: int = 1
    dry_run: bool = False
    surge_store: Optional[SurgeStore] = None
    results: list[PoolResult] = field(default_factory=list)

    # gcloud --------------------------------------------------------------

    def _upgrade_argv(self, *extra: str) -> list[str]:
        return [
            "gcloud",
            "container",
            "clusters",
            "upgrade",
            self.cluster,
            "--project",
            self.project,
            "--location",
            self.location,
            "--cluster-version",
            self.version,
            "--quiet",
            "--async",
            *extra,
        ]

    def _settings_argv(self, pool: str, surge: int, unavailable: int) -> list[str]:
        return [
            "gcloud",
            "container",
            "node-pools",
            "update",
            pool,
            "--cluster",
            self.cluster,
            "--project",
            self.project,
            "--location",
            self.location,
            "--max-surge-upgrade",
            str(surge),
            "--max-unavailable-upgrade",
            str(unavailable),
            "--quiet",
        ]

    def _run(self, argv: Sequence[str]) -> tuple[int, str]:
        self.clients.log("run: " + " ".join(argv))
        if self.dry_run:
            return 0, ""
        return self.clients.gcloud(argv)

    # control plane -------------------------------------------------------

    def _running_master_op(self) -> Optional[Mapping[str, Any]]:
        return next(
            (
                op
                for op in self.clients.list_ops()
                if op.get("status") in IN_FLIGHT
                and op.get("operationType") == UPGRADE_MASTER
                and op_target(op) == self.cluster
            ),
            None,
        )

    def upgrade_control_plane(self) -> None:
        cluster = self.clients.get_cluster()
        current = cluster["currentMasterVersion"]
        if current == self.version:
            self.clients.log(f"control plane already at {self.version}")
            return
        running = self._running_master_op()
        if running is not None:
            self.clients.log(
                f"control plane upgrade {running.get('name')} already running, waiting"
            )
            if self.dry_run:
                return
        else:
            self.clients.log(f"control plane {current} -> {self.version}")
            code, err = self._run(self._upgrade_argv("--master"))
            if code != 0:
                raise RuntimeError(
                    f"control plane upgrade failed to start: {err.strip()}"
                )
            if self.dry_run:
                return
        started = self.clients.now()
        # The operation can take a moment to show up after --async returns.
        grace = 6
        while True:
            running = self._running_master_op()
            got = self.clients.get_cluster()["currentMasterVersion"]
            if running is None and got == self.version:
                self.clients.log(f"control plane done in {self._elapsed(started)}")
                return
            if running is None:
                if grace:
                    grace -= 1
                    self.clients.sleep(5)
                    continue
                raise RuntimeError(
                    f"control plane is {got} after upgrade, expected {self.version}"
                )
            grace = 0
            self.clients.log(f"control plane upgrading, {self._elapsed(started)}")
            self.clients.sleep(self.interval)

    # node pools ----------------------------------------------------------

    def upgrade_pools(self, pools: Sequence[str]) -> list[PoolResult]:
        """
        Upgrade `pools` in the given order (all pools behind the target when
        empty). A pool with another upgrade already running is moved to the
        back of the queue and picked up later.
        """
        queue = list(pools) if pools else self._pools_behind()
        deferred: set[str] = set()
        while queue:
            name = queue.pop(0)
            current = {
                p["name"]: p for p in self.clients.get_cluster().get("nodePools", [])
            }
            if name not in current:
                self._record(
                    name, "gone", detail="pool no longer exists (autoscaler removed it)"
                )
                continue
            busy = running_pool_ops(self.clients.list_ops(), self.cluster)
            if (
                name in busy
                and (queue and name not in deferred)
                and not self._resumable(name)
            ):
                self.clients.log(
                    f"pool {name}: upgrade already running, coming back to it"
                )
                deferred.add(name)
                queue.append(name)
                continue
            self._upgrade_pool(current[name], adopt=busy.get(name))
        return self.results

    def _resumable(self, name: str) -> bool:
        """An earlier run of ours flipped this pool and stopped mid-upgrade."""
        store = self.surge_store
        return (
            store is not None
            and not self.dry_run
            and store.get(name) is not None
            and not store.owned_elsewhere(name)
        )

    def pending_surge_restores(self) -> list[str]:
        """Pools whose surge settings an earlier run flipped and never restored."""
        store = self.surge_store
        if store is None:
            return []
        return [name for name in store.pools() if not store.owned_elsewhere(name)]

    def restore_surge_settings(self) -> None:
        """
        Put back surge settings a previous run flipped and never restored
        (interrupted, or crashed, while the pool's operation was running).
        Pools still being upgraded are left for `_upgrade_pool`.
        """
        if self.surge_store is None or self.dry_run:
            return
        saved_pools = self.pending_surge_restores()
        if not saved_pools:
            return
        live = {p["name"]: p for p in self.clients.get_cluster().get("nodePools", [])}
        busy = running_pool_ops(self.clients.list_ops(), self.cluster)
        for name in saved_pools:
            saved = self.surge_store.get(name)
            if saved is None:
                continue
            if name not in live:
                self.surge_store.drop(name)
                continue
            if name in busy:
                self.clients.log(
                    f"pool {name}: surge settings from an earlier run are still "
                    "flipped and its upgrade is still running. They are put back "
                    "when this run upgrades the pool, or by a later run once "
                    "the upgrade has finished"
                )
                continue
            self._restore_surge(name, saved, surge_settings(live[name]))

    def _restore_surge(
        self, name: str, saved: Mapping[str, int], live: Mapping[str, Any]
    ) -> None:
        wanted = (int(saved["maxSurge"]), int(saved["maxUnavailable"]))
        if self.dry_run or (live["maxSurge"], live["maxUnavailable"]) != wanted:
            argv = self._settings_argv(name, *wanted)
            code, err = self._run(argv)
            if code != 0:
                self.clients.log(
                    f"pool {name}: could not restore surge settings "
                    f"({' '.join(err.split())[:160]}). The next run retries, or run: "
                    + " ".join(argv)
                )
                return
        if self.surge_store is not None and not self.dry_run:
            self.surge_store.drop(name)

    def _pools_behind(self) -> list[str]:
        nodes = self.clients.list_nodes()
        behind = []
        for pool in self.clients.get_cluster().get("nodePools", []):
            counts = pool_nodes(nodes, pool["name"], self.version)
            if pool["version"] != self.version or counts.old:
                behind.append(pool["name"])
        return behind

    def _upgrade_pool(
        self, pool: Mapping[str, Any], adopt: Optional[Mapping[str, Any]] = None
    ) -> None:
        name = pool["name"]
        live = surge_settings(pool)
        original = dict(live)
        saved = (
            self.surge_store.get(name)
            if self.surge_store is not None and not self.dry_run
            else None
        )
        if saved is not None and self.surge_store is not None:
            if self.surge_store.owned_elsewhere(name):
                self._record(name, "skipped", detail="another run is upgrading it")
                return
            # An earlier run flipped this pool and died before restoring it.
            original.update(saved)
            self.surge_store.put(name, saved)
        flip = (
            self.fixed_capacity
            and live["strategy"] == "SURGE"
            and (live["maxSurge"], live["maxUnavailable"]) != (0, self.max_unavailable)
        )
        counts = pool_nodes(self.clients.list_nodes(), name, self.version)
        if adopt is None and not counts.old and pool["version"] == self.version:
            self._record(name, "done", detail="all nodes already on target")
            if saved is not None:
                self._restore_surge(name, saved, live)
            return
        self.clients.log(
            f"pool {name}: {pool['version']} -> {self.version}, "
            f"{counts.new} new / {counts.old} old nodes"
        )
        if not counts.old:
            # Only the pool's version is behind (its last operation failed
            # after the nodes were done). No node is replaced, so no flip.
            flip = False
        attempts = 0
        # An attempt that upgraded a node is not counted, so a big pool gets
        # through any number of interruptions. Each such attempt takes a node
        # off the list, which bounds the starts.
        starts_left = self.max_attempts + counts.total
        flipped = saved is not None
        try:
            if adopt is not None:
                self.clients.log(
                    f"pool {name}: waiting on operation {adopt.get('name')}"
                )
                op = self._wait_for_op(name, adopt["name"])
                if op_failed(op):
                    self.clients.log(
                        f"pool {name}: that operation failed: {op_failure(op)}"
                    )
            while attempts < self.max_attempts and starts_left > 0:
                if not self._pool_exists(name):
                    self._record(
                        name,
                        "gone",
                        attempts,
                        "pool no longer exists (autoscaler removed it)",
                    )
                    return
                if self._verified(name):
                    self._record(name, "done", attempts)
                    return
                if flip:
                    flip = False
                    if self.surge_store is not None and not self.dry_run:
                        if saved is None:
                            self.surge_store.put(name, original)
                    code, err = self._run(
                        self._settings_argv(name, 0, self.max_unavailable)
                    )
                    # A failed call may still have landed (timeout, 503), so
                    # the record stays and the restore below checks the pool.
                    flipped = True
                    if code != 0:
                        self.clients.log(
                            f"pool {name}: could not set fixed capacity "
                            f"({' '.join(err.split())[:160]}), upgrading with "
                            "its current surge settings"
                        )
                attempts += 1
                before = pool_nodes(self.clients.list_nodes(), name, self.version).new
                started = self._start_pool_op(name)
                if started is None:
                    if self.dry_run:
                        self._record(name, "skipped", attempts, "dry run")
                        return
                    self.clients.log(
                        f"pool {name}: another operation holds the pool, waiting"
                    )
                    self.clients.sleep(self.interval)
                    attempts -= 1
                    continue
                starts_left -= 1
                op = self._wait_for_op(name, started)
                if op_failed(op):
                    self.clients.log(
                        f"pool {name}: attempt {attempts} failed: {op_failure(op)}"
                    )
                    gained = (
                        pool_nodes(self.clients.list_nodes(), name, self.version).new
                        - before
                    )
                    if gained > 0:
                        self.clients.log(
                            f"pool {name}: it upgraded {gained} node(s) first, "
                            "so it is not counted as a failed attempt"
                        )
                        attempts -= 1
                    if attempts < self.max_attempts:
                        self.clients.sleep(self.interval)
            if self._verified(name):
                self._record(name, "done", attempts)
            else:
                counts = pool_nodes(self.clients.list_nodes(), name, self.version)
                behind = (
                    f"{counts.old} nodes still behind"
                    if counts.old
                    else f"pool version still reads {self._pool(name).get('version')}"
                )
                self._record(
                    name, "failed", attempts, f"{behind} after {attempts} attempts"
                )
        finally:
            if flipped:
                if self._pool_exists(name):
                    self._restore_surge(
                        name, original, surge_settings(self._pool(name))
                    )
                elif self.surge_store is not None and not self.dry_run:
                    self.surge_store.drop(name)

    def _start_pool_op(self, name: str) -> Optional[str]:
        """Start the pool's upgrade; the operation name, or None if the pool is busy."""
        code, err = self._run(self._upgrade_argv("--node-pool", name))
        if self.dry_run:
            return None
        if code != 0:
            if INCOMPATIBLE_OPERATION in err:
                return None
            raise RuntimeError(f"pool {name} upgrade failed to start: {err.strip()}")
        for _ in range(6):
            op = running_pool_ops(self.clients.list_ops(), self.cluster).get(name)
            if op is not None:
                return str(op["name"])
            self.clients.sleep(5)
        # The operation can finish before we see it on a tiny pool.
        return ""

    def _wait_for_op(self, pool: str, op_name: str) -> Mapping[str, Any]:
        started = self.clients.now()
        seen = self._pool_versions(pool, self.clients.list_nodes())
        while True:
            ops = self.clients.list_ops()
            op = next((o for o in ops if o.get("name") == op_name), None)
            if op is None and not op_name:
                op = running_pool_ops(ops, self.cluster).get(pool)
            nodes = self.clients.list_nodes()
            seen = self._log_node_changes(pool, seen, nodes)
            if op is None or op.get("status") not in IN_FLIGHT:
                return op or {}
            self.clients.log(self.progress_line(pool, op, started, nodes))
            self.clients.sleep(self.interval)

    @staticmethod
    def _pool_versions(pool: str, nodes: Iterable[Node]) -> dict[str, str]:
        return {n.name: n.kubelet_version for n in nodes if n.pool == pool}

    def _log_node_changes(
        self, pool: str, before: Mapping[str, str], nodes: Iterable[Node]
    ) -> dict[str, str]:
        after = self._pool_versions(pool, nodes)
        for name in sorted(after):
            if name not in before:
                self.clients.log(f"pool {pool}: node {name} joined on {after[name]}")
            elif after[name] != before[name]:
                self.clients.log(
                    f"pool {pool}: node {name} {before[name]} -> {after[name]}"
                )
        for name in sorted(set(before) - set(after)):
            self.clients.log(f"pool {pool}: node {name} removed (was {before[name]})")
        return after

    def progress_line(
        self,
        pool: str,
        op: Mapping[str, Any],
        started: float,
        nodes: Optional[Iterable[Node]] = None,
    ) -> str:
        metrics = op_metrics(op)
        if nodes is None:
            nodes = self.clients.list_nodes()
        counts = pool_nodes(nodes, pool, self.version)
        total = metrics.get("NODES_TOTAL", 0)
        done = min(metrics.get("NODES_COMPLETE", 0), total)
        state = "pending, " if op.get("status") == "PENDING" else ""
        line = (
            f"pool {pool}: {self._elapsed(started)}, {state}op {done}/{total}, "
            f"live {counts.new} new / {counts.old} old, {counts.cordoned} cordoned"
        )
        cordoned_for = counts.cordoned_minutes(self.clients.wall())
        if cordoned_for is not None:
            line += f" (longest {cordoned_for}m)"
        pdb = metrics.get("NODE_PDB_DELAY_SECONDS", 0)
        if pdb:
            line += f", pdb delay {pdb // 60}m"
        return line

    def _pool(self, pool: str) -> Mapping[str, Any]:
        return next(
            (
                p
                for p in self.clients.get_cluster().get("nodePools", [])
                if p["name"] == pool
            ),
            {},
        )

    def _pool_exists(self, pool: str) -> bool:
        return bool(self._pool(pool))

    def _verified(self, pool: str) -> bool:
        """
        Every node on the target, and the pool's own version too. That stays
        behind when an operation fails after its last node, and nodes the
        autoscaler adds later then come up on the old image.
        """
        counts = pool_nodes(self.clients.list_nodes(), pool, self.version)
        if counts.old:
            return False
        versions = {
            p["name"]: p["version"]
            for p in self.clients.get_cluster().get("nodePools", [])
        }
        return versions.get(pool) == self.version

    def _record(
        self, name: str, outcome: str, attempts: int = 0, detail: str = ""
    ) -> None:
        self.results.append(PoolResult(name, outcome, attempts, detail))
        suffix = f" ({detail})" if detail else ""
        self.clients.log(f"pool {name}: {outcome}{suffix}")

    def _elapsed(self, started: float) -> str:
        return f"{int((self.clients.now() - started) // 60)}m"


def watch_report(
    cluster: Mapping[str, Any],
    ops: Sequence[Mapping[str, Any]],
    nodes: Sequence[Node],
    version: str,
    now: float,
    op_started: Callable[[Mapping[str, Any]], float],
) -> str:
    """
    One screen of rollout state: running pool operations with live node
    counts, pools that report the target but still run old nodes, and pools
    not started yet.
    """
    name = cluster["name"]
    pools = cluster.get("nodePools", [])
    running = running_pool_ops(ops, name)
    counts = {p["name"]: pool_nodes(nodes, p["name"], version) for p in pools}
    done = [
        p["name"]
        for p in pools
        if p["version"] == version
        and p["name"] not in running
        and not counts[p["name"]].old
    ]
    stale = [
        p["name"]
        for p in pools
        if p["version"] == version
        and p["name"] not in running
        and counts[p["name"]].old
    ]
    waiting = [
        p["name"]
        for p in pools
        if p["name"] not in running and p["name"] not in done and p["name"] not in stale
    ]
    lines = [
        f"{name}: {len(done)}/{len(pools)} pools on {version}, "
        f"{len(running)} running, {len(waiting) + len(stale)} waiting"
    ]
    if running:
        lines.append("")
        lines.append(
            f"{'RUNNING':<36} {'ELAPSED':>7} {'OP':>9} {'LIVE new/old':>13} "
            f"{'CORDONED':>8} {'LONGEST':>7}  PDB DELAY"
        )
        for pool, op in sorted(running.items(), key=lambda kv: op_started(kv[1])):
            m = op_metrics(op)
            c = counts.get(pool, PoolNodes())
            total = m.get("NODES_TOTAL", 0)
            elapsed = int((now - op_started(op)) // 60)
            pdb = m.get("NODE_PDB_DELAY_SECONDS", 0)
            cordoned_for = c.cordoned_minutes(now)
            longest = "-" if cordoned_for is None else f"{cordoned_for}m"
            lines.append(
                f"{pool:<36} {elapsed:>6}m {min(m.get('NODES_COMPLETE', 0), total):>4}/{total:<4} "
                f"{c.new:>6}/{c.old:<6} {c.cordoned:>8} {longest:>7}  "
                f"{str(pdb // 60) + 'm' if pdb else ''}"
            )
    if stale:
        lines.append("")
        lines.append(
            "pool reports target but still has old nodes: "
            + ", ".join(f"{p}={counts[p].old}" for p in stale)
        )
    if waiting:
        lines.append("")
        lines.append(
            f"waiting ({len(waiting)}): "
            + ", ".join(f"{p} [{counts[p].total}n]" for p in waiting)
        )
    return "\n".join(lines)
