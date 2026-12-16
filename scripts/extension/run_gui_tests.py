"""Launch fresh disposable Blender sessions with a display (use xvfb-run in CI)."""
import argparse
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender", default=os.environ.get("BLENDER"), required=not os.environ.get("BLENDER"))
    args = parser.parse_args()
    for stem in ("gui", "gui_pose"):
        summary = ROOT / "outputs/underwhere" / f"{stem}_summary.json"
        summary.unlink(missing_ok=True)
        subprocess.run([args.blender, "--gpu-backend", "opengl", "-p", "10", "10", "1000", "720",
                        "--factory-startup", "--offline-mode", "--python-exit-code", "1",
                        "--python", f"tests/extension/{stem}_smoke.py"], cwd=ROOT, check=True, timeout=150)
        # Timer callbacks can report an exception then exit Blender with code zero.
        result = json.loads(summary.read_text(encoding="utf-8"))
        if result.get("status") != "PASS" or not result.get("checks"):
            raise RuntimeError(result.get("traceback", f"{stem} failed"))
        print(f"{stem} passed {len(result['checks'])} checks")


if __name__ == "__main__":
    main()
