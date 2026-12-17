from __future__ import annotations

from devenv.constants import DARWIN, homebrew_bin
from devenv.lib import brew, fs, gcloud, proc, uv


def main(context: dict[str, str]) -> int:
    reporoot = context["reporoot"]

    # gcloud comes from brew now; remove the copy devenv used to install.
    gcloud.uninstall(fs.ensure_binroot(reporoot))

    if DARWIN:
        brew.install()
        proc.run((f"{homebrew_bin}/brew", "bundle"), cwd=reporoot)

    # uv creates .venv on the Python in .python-version.
    print("syncing .venv ...")
    proc.run((uv.find(), "sync", "--frozen", "--quiet", "--active"), cwd=reporoot)

    return 0
