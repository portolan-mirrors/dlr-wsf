"""Detect DLR changes, mirror them, and rebuild what changed.

One run:

1. Load the states the published catalog was built from (``--from-published``,
   as CI does: the bucket's ``sync/`` folder), or the local ``work/state/``.
2. Re-list DLR's folders and HEAD every file (tools/upstream.py): about 17,000
   requests, paced to DLR's rate limit. A new, replaced or removed file shows
   up as a new ETag, a new name or a missing name.
3. Read the GeoTIFF header of each new or replaced file, then copy and hash
   it (tools/mirror_data.py), refusing a copy larger than ``--max-copy-bytes``.
4. Rebuild a collection's overview and thumbnail when its global mosaic
   changed, or when it has none.
5. When anything changed, stamp ``synced`` on the changed collections and
   rebuild the whole tree (cheap and deterministic).

It also lists DLR's STAC collections and reports any WSF collection this
catalog does not carry (``new_dlr_products`` in the summary): a person decides
whether to add one.

Writes ``changed=true|false`` to ``$GITHUB_OUTPUT`` and a summary to
``work/sync/summary.json``. It uploads only the mirrored data (step 3): the
catalog goes up with tools/publish.py, then the state with
tools/publish_state.py.

    python tools/sync.py --via-proxy            # this VM, local state
    python tools/sync.py --from-published       # CI
    python tools/sync.py --dry-run              # detect only; copy and build nothing
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_catalog  # noqa: E402
import make_overview  # noqa: E402
import upstream  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SUMMARY = ROOT / "work" / "sync" / "summary.json"
PY = sys.executable
DLR_STAC = "https://geoservice.dlr.de/eoc/ogc/stac/v1/collections"
# DLR STAC collections this catalog carries, and WSF ones it knowingly does
# not (out of the scope of portolan-data#120).
KNOWN_DLR = {"WSF_2019", "WSF_Evolution", "WSF_2015", "WSF_TRACKER", "WSF3D_MATSTOCK"}


def new_dlr_products() -> list[str]:
    """WSF collections in DLR's STAC that this catalog has never seen."""
    try:
        r = upstream.request("GET", DLR_STAC, timeout=60)
        r.raise_for_status()
        ids = {c["id"] for c in r.json()["collections"]}
    except Exception as exc:  # noqa: BLE001 - a notice, not a gate
        print(f"note: could not list DLR's STAC collections ({exc})")
        return []
    return sorted(i for i in ids if "WSF" in i.upper() and i not in KNOWN_DLR)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--from-published", action="store_true")
    ap.add_argument("--via-proxy", action="store_true",
                    help="copy through data.source.coop with source-coop CLI credentials")
    ap.add_argument("--dry-run", action="store_true", help="detect only")
    ap.add_argument("--force", action="store_true", help="rebuild the tree even if unchanged")
    ap.add_argument("--full", action="store_true",
                    help="HEAD every DLR file, not only those whose listing date moved")
    ap.add_argument("--max-copy-bytes", default="30e9")
    args = ap.parse_args()

    if args.from_published:
        try:
            build_catalog.download_published()
        except SystemExit as exc:
            # A first run has nothing published; any other failure is fatal.
            if "HTTP 404" not in str(exc):
                raise
            print(f"no published state ({exc}); every file is new")

    summaries, changed = [], set()
    for c in upstream.COLLECTIONS:
        s = upstream.refresh(c, full=args.full)
        if not args.dry_run:
            upstream.fill_headers(c)
        state = upstream.load(upstream.STATE / f"{c}.json")
        todo = upstream.pending(state)
        s.update({k: len(v) for k, v in todo.items()},
                 overview_stale=make_overview.stale(state))
        if s["new"] or s["changed"] or s["removed"] or any(todo.values()) \
                or s["overview_stale"] or "synced" not in state or args.force:
            changed.add(c)
        summaries.append({k: (len(v) if isinstance(v, list) else v) for k, v in s.items()})
        print(json.dumps(summaries[-1]), flush=True)

    extra = new_dlr_products()
    if args.dry_run:
        print(f"dry run: would rebuild {sorted(changed)}; new DLR products {extra}")
        return 0

    if changed:
        cmd = [PY, str(ROOT / "tools" / "mirror_data.py"), *sorted(changed), "--confirm",
               "--max-copy-bytes", args.max_copy_bytes]
        if args.via_proxy:
            cmd.append("--via-proxy")
        subprocess.run(cmd, check=True)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for c in sorted(changed):
            path = upstream.STATE / f"{c}.json"
            if make_overview.stale(upstream.load(path)):
                make_overview.build(c)
                subprocess.run([PY, str(ROOT / "tools" / "make_thumbnail.py"), c], check=True)
            state = upstream.load(path)
            state["synced"] = now
            upstream.write_json(path, state)
        build_catalog.build()

    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps({"changed": bool(changed), "rebuilt": sorted(changed),
                                   "collections": summaries, "new_dlr_products": extra},
                                  indent=1) + "\n")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            out.write(f"changed={'true' if changed else 'false'}\n")
            out.write(f"new_products={','.join(extra)}\n")
    print(f"changed={bool(changed)} rebuilt={sorted(changed)} new DLR products={extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
