from __future__ import annotations

import shutil

from devenv.constants import SYSTEM_MACHINE
from devenv.lib import config, gcloud, proc, uv, venv


def main(context: dict[str, str]) -> int:
    repo = context["repo"]
    reporoot = context["reporoot"]

    cfg = config.get_repo(reporoot)
    gcloud.install(
        cfg["gcloud"]["version"],
        cfg["gcloud"][SYSTEM_MACHINE],
        cfg["gcloud"][f"{SYSTEM_MACHINE}_sha256"],
        reporoot,
    )

    # .python-version is the single source of the Python version; uv downloads it.
    with open(f"{reporoot}/.python-version") as f:
        python_version = f.read().strip()
    venv_dir = f"{reporoot}/.venv"
    if venv.check(venv_dir, python_version) != venv.VenvStatus.OK:
        print(f"creating {repo} venv at {venv_dir} with python {python_version}...")
        shutil.rmtree(venv_dir, ignore_errors=True)
        proc.run((uv.find(), "venv", "--python", python_version, venv_dir), exit=True)

    print(f"syncing {repo} with requirements-dev.txt...")
    venv.sync(reporoot, venv_dir, f"{reporoot}/requirements-dev.txt", (reporoot,))

    return 0
