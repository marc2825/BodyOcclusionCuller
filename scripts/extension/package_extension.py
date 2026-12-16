#!/usr/bin/env python3
"""Use Blender's official validator and builder; no homebrew fallback ZIP."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import zipfile
import tomllib

ROOT = Path(__file__).resolve().parents[2]


# Review changes to this list separately from adding a source file. A broad
# suffix filter could ship a local script or diagnostics with the extension.
PACKAGE_FILES = frozenset("""
LICENSE
README.md
THIRD_PARTY_NOTICES.md
__init__.py
analysis.py
blender_adapter.py
blender_manifest.toml
core/__init__.py
core/contracts.py
core/reports.py
core/texts_ja.py
health.py
health_ui.py
i18n.py
inspection_job.py
occlusion.py
occlusion_ui.py
output_ui.py
overlay.py
poses.py
poses_ui.py
preservation.py
recheck.py
recheck_ui.py
regions.py
regions_ui.py
selection.py
sightlines.py
timeline.py
ui.py
vendor/__init__.py
vendor/angular_cover.py
vendor/surface_cover.py
workflow.py
""".split())


def verify_archive(archive, source):
    names = archive.namelist()
    if len(names) != len(PACKAGE_FILES) or set(names) != PACKAGE_FILES:
        raise ValueError("Unexpected, missing or duplicate extension files")
    for name in names:
        path = source / name
        if (path.is_symlink() or not path.resolve().is_relative_to(source.resolve())
                or archive.read(name) != path.read_bytes()):
            raise ValueError(f"Extension source mismatch: {name}")
    return len(names)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender", default=os.environ.get("BLENDER"), required=not os.environ.get("BLENDER"))
    args = parser.parse_args()
    version = tomllib.loads((ROOT / "addon/underwhere/blender_manifest.toml").read_text())["version"]
    package = ROOT / "dist" / f"underwhere-{version}.zip"
    (ROOT / "dist").mkdir(exist_ok=True)
    for arguments in [
        ["validate", "addon/underwhere"],
        ["build", "--source-dir", "addon/underwhere", "--output-dir", "dist"],
        ["validate", str(package.relative_to(ROOT))],
    ]:
        subprocess.run([args.blender, "--command", "extension", *arguments],
                       cwd=ROOT, check=True)
    with zipfile.ZipFile(package) as archive:
        count = verify_archive(archive, ROOT / "addon/underwhere")
    checksum = hashlib.sha256(package.read_bytes()).hexdigest()
    package.with_suffix(".zip.sha256").write_text(f"{checksum}  {package.name}\n")
    print(f"Built and validated {package} ({count} files); SHA256 {checksum}")


if __name__ == "__main__":
    main()
