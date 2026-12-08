"""Fail-fast checks for immutable production runtime dependencies.

The production container is the single source of truth for Revideo versions.
Workflows must verify that contract, not run apt/npm installs on every render.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


REVIDEO_PACKAGES = {
    "@revideo/core": "0.11.0",
    "@revideo/2d": "0.11.0",
    "@revideo/telemetry": "0.11.0",
    "@revideo/ffmpeg": "0.11.0",
    "@revideo/renderer": "0.11.0",
    "@revideo/ui": "0.11.0",
    "@revideo/vite-plugin": "0.11.0",
    "mp4-wasm": "1.0.6",
    "vite": "8.1.2",
    "typescript": "6.0.3",
}


class RuntimeContractError(RuntimeError):
    """The immutable production image does not satisfy its runtime contract."""


def _command_version(command):
    result = subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=20
    )
    return (result.stdout or result.stderr).strip().splitlines()[0]


def check_revideo_runtime():
    missing_commands = [
        name for name in ("node", "npm", "nscd", "vite", "tsc")
        if shutil.which(name) is None
    ]
    if missing_commands:
        raise RuntimeContractError(
            "Production image is missing required commands: "
            + ", ".join(missing_commands)
        )

    try:
        global_root = Path(_command_version(["npm", "root", "-g"]))
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeContractError("Unable to resolve global npm root") from error

    mismatches = []
    for package, expected in REVIDEO_PACKAGES.items():
        package_json = global_root.joinpath(*package.split("/"), "package.json")
        try:
            actual = json.loads(package_json.read_text(encoding="utf-8")).get("version")
        except (OSError, json.JSONDecodeError):
            actual = None
        if actual != expected:
            mismatches.append(
                "{} expected={} actual={}".format(package, expected, actual or "missing")
            )
    if mismatches:
        raise RuntimeContractError(
            "Pinned Revideo packages are inconsistent: " + "; ".join(mismatches)
        )

    env = dict(os.environ)
    env["NODE_PATH"] = str(global_root)
    resolve = subprocess.run(
        [
            "node", "-e",
            "const path=require('node:path');"
            "const plugin=require.resolve('@revideo/vite-plugin');"
            "const wasm=require.resolve('mp4-wasm',{paths:[path.dirname(plugin)]});"
            "console.log(JSON.stringify({plugin,wasm}));",
        ],
        check=True, capture_output=True, text=True, timeout=20, env=env,
    )
    print("[Production Runtime] Revideo module resolution: " + resolve.stdout.strip())
    print("[Production Runtime] " + _command_version(["node", "--version"]))
    print("[Production Runtime] " + _command_version(["vite", "--version"]))
    print("[Production Runtime] " + _command_version(["tsc", "--version"]))
    print("[Production Runtime] nscd available")
    print("[Production Runtime] Revideo pinned runtime contract: PASS")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--revideo", action="store_true",
        help="verify the pinned headless Revideo production runtime",
    )
    args = parser.parse_args(argv)
    if args.revideo:
        try:
            check_revideo_runtime()
        except (RuntimeContractError, OSError, subprocess.SubprocessError) as error:
            print("[Production Runtime] FAIL: {}".format(error), file=sys.stderr)
            return 1
    else:
        parser.error("select at least one runtime contract to verify")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
