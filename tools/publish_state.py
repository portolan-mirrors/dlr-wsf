#!/usr/bin/env python3
"""Upload the collection states the published catalog was built from.

Writes work/state/<collection>.json to <write_prefix>/sync/<collection>.json,
beside the catalog: every DLR file with its size, ETag, sha256, copy mark and
GeoTIFF header, plus the overview's digest. tools/sync.py compares the next
DLR listing with them, and tools/build_catalog.py --from-published rebuilds the
tree from them. Run it only after tools/publish.py --confirm succeeded: the
state must never get ahead of the published catalog, or the next sync would
see no change and skip a republish.

    python tools/publish_state.py [--via-proxy] --confirm
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish  # noqa: E402
import upstream  # noqa: E402
from build_catalog import check_state  # noqa: E402


def state_files() -> list[Path]:
    """Every collection's state, checked complete. Exits before any upload otherwise."""
    files = []
    for c in upstream.COLLECTIONS:
        path = upstream.STATE / f"{c}.json"
        state = upstream.load(path)
        if not state:
            sys.exit(f"missing {path}; run tools/sync.py first")
        if state.get("collection") != c:
            sys.exit(f"{path.name} describes {state.get('collection')!r}, not {c!r}")
        check_state(c, state)
        if "overview" not in state:
            sys.exit(f"{path.name} has no overview; run tools/sync.py")
        files.append(path)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--confirm", action="store_true", help="actually upload")
    parser.add_argument("--via-proxy", action="store_true",
                        help="write through data.source.coop (see publish.py)")
    args = parser.parse_args()
    config = publish.load_config()
    if args.via_proxy:
        config = publish.via_proxy(config)
    bucket, prefix = publish.split_s3_uri(config["write_prefix"])
    files = state_files()
    for path in files:
        print(f"  {'upload' if args.confirm else 'would upload'}  "
              f"s3://{bucket}/{prefix}/sync/{path.name}")
    if not args.confirm:
        print("dry run. re-run with --confirm to upload.")
        return 0
    client = publish.s3_client(publish.aws_session(config), config)
    for path in files:
        client.upload_file(str(path), bucket, f"{prefix}/sync/{path.name}",
                           ExtraArgs={"ContentType": "application/json"})
    print(f"uploaded {len(files)} state file(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
