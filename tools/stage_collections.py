# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage collection checks during a Galaxy outage (Richard-Lynch/template-core#542)."""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Source:
    repo: str
    commit: str
    sha256: str


# Exact public GitHub source archives verified against the Git trees in
# https://github.com/Richard-Lynch/template-core/issues/538. Keep the full closure.
SOURCES = (
    Source(  # community.general 13.5.2
        "community.general",
        "f48609fcd539cb4dbecddbaaec4f3e1bcca86225",
        "37166047b47bb6bfcf6d88b6ba125bc11324faa2f641ea55ea116264a14ee549",
    ),
    Source(  # community.library_inventory_filtering_v1 1.1.5
        "community.library_inventory_filtering",
        "5f70dd8678885157cb186e8b64382a30cab3e12f",
        "7f90a2c9cf4d7835a2339bad700be5771020fff37e7ac6dc9879cff86a58e0cc",
    ),
)


def source_tree(source: Source, scratch: Path) -> Path:
    """Authenticate the entire archive before extracting anything from it."""
    url = f"https://codeload.github.com/ansible-collections/{source.repo}/legacy.tar.gz/{source.commit}"
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read(16 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != source.sha256:
        raise SystemExit(f"Source digest mismatch for {source.repo} at {source.commit}")
    directory = scratch / source.repo
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(directory, filter="data")
    (tree,) = directory.iterdir()
    return tree


def main() -> None:
    # Limit cleanup to the devcontainer's own dedicated scratch directory.
    workspace = Path.home() / ".cache" / "ansible-common-check"
    if os.environ.get("ANSIBLE_WORKSPACE") != str(workspace):
        raise SystemExit("Use make ansible-stage with this checkout's collection workspace")
    if workspace.is_symlink() or (workspace.exists() and not (workspace / ".staged").is_file()):
        raise SystemExit(f"Refusing to replace an unmanaged directory: {workspace}")
    dependencies = yaml.safe_load((ROOT / "galaxy.yml").read_text())["dependencies"]
    wanted = [f"{name}:{constraint}" for name, constraint in dependencies.items()]
    with tempfile.TemporaryDirectory() as tmp:
        sources = [str(source_tree(source, Path(tmp))) for source in SOURCES]
        if workspace.exists():
            shutil.rmtree(workspace)
        workspace.mkdir(parents=True, mode=0o700)
        (workspace / ".staged").touch()
        install = ["ansible-galaxy", "collection", "install", "--offline", "-p", str(workspace)]
        # Install all sources together for transitive resolution, then confirm
        # the collection's original ranges against the isolated installation.
        subprocess.run([*install, *sources], check=True)
        if wanted:
            subprocess.run([*install, *wanted], check=True)


if __name__ == "__main__":
    main()
