"""Upload GitHub Release assets with bounded retries for transient HTTP 5xx errors.

Each asset is uploaded separately so a transient failure only retries the affected
file. --clobber makes a retry safe when GitHub accepted an upload before returning
a server-side error.
"""
import argparse
import re
import subprocess
import sys
import time


_TRANSIENT_SERVER_ERROR = re.compile(r"\\bHTTP\\s+(?:500|502|503|504)\\b", re.IGNORECASE)
_DEFAULT_MAX_ATTEMPTS = 4
_DEFAULT_BASE_DELAY_SECONDS = 5


def upload_release_assets(
    tag,
    assets,
    *,
    max_attempts=_DEFAULT_MAX_ATTEMPTS,
    base_delay_seconds=_DEFAULT_BASE_DELAY_SECONDS,
    runner=None,
    sleeper=None,
):
    """Upload assets one by one, retrying only transient GitHub HTTP 5xx errors."""
    runner = runner or subprocess.run
    sleeper = sleeper or time.sleep
    if not tag:
        raise ValueError("A GitHub Release tag is required")
    if not assets:
        return 0
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")

    for asset in assets:
        for attempt in range(1, max_attempts + 1):
            result = runner(
                ["gh", "release", "upload", str(tag), str(asset), "--clobber"],
                check=False,
                capture_output=True,
                text=True,
            )
            output = "\\n".join(
                part for part in (result.stdout or "", result.stderr or "") if part
            )
            if output:
                stream = sys.stdout if result.returncode == 0 else sys.stderr
                print(output, file=stream)

            if result.returncode == 0:
                break
            if attempt >= max_attempts or not _TRANSIENT_SERVER_ERROR.search(output):
                return result.returncode or 1

            delay = base_delay_seconds * (2 ** (attempt - 1))
            print(
                "[GitHub Release] transient server error for "
                + str(asset)
                + "; retrying attempt "
                + str(attempt + 1)
                + "/"
                + str(max_attempts)
                + " in "
                + str(delay)
                + "s.",
                file=sys.stderr,
            )
            sleeper(delay)

    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Upload GitHub Release assets with bounded transient-error retries."
    )
    parser.add_argument("tag", help="GitHub Release tag")
    parser.add_argument("assets", nargs="+", help="Files to upload")
    args = parser.parse_args(argv)
    return upload_release_assets(args.tag, args.assets)


if __name__ == "__main__":
    raise SystemExit(main())
