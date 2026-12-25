"""Detect DLR changes, mirror them, and rebuild what changed.

One run:

1. Load the states the published catalog was built from (``--from-published``,
   as CI does: the bucket's ``sync/`` folder), or the local ``work/state/``.
2. Re-list DLR's folders (tools/upstream.py) and HEAD the files whose listing
   date moved, or every file with ``--full`` (about 17,000 requests, paced to
   DLR's rate limit). A new, replaced or removed file shows up as a new ETag,
   a new name or a missing name.
3. Read the GeoTIFF header of each new or replaced file, then copy and hash
   it (tools/mirror_data.py), refusing a copy larger than ``--max-copy-bytes``.
4. Rebuild a collection's overview when its global mosaic changed, or when
   it has none, and its thumbnail when the thumbnail is missing or shows an
   older overview.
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


def thumbnail_stale(collection: str, state: dict) -> bool:
    """The thumbnail shows another overview than the state's, or the PNG in
    the checkout is not the one rendered for it (missing, or an older one
    left by a failed commit). False while the state has no overview yet:
    the overview is built first."""
    if not state.get("overview"):
        return False
    if state.get("thumbnail_of") != state["overview"]["sha256"]:
        return True
    png = ROOT / "catalog" / collection / "thumbnail.png"
    return not png.exists() or build_catalog.sha256_file(png) != state.get("thumbnail_sha256")


def fetch_thumbnail(collection: str, state: dict) -> bool:
    """Put the published thumbnail in the checkout if it is the one the state
    names; returns False when it is not (it must be rendered again)."""
    import hashlib
    import urllib.error
    import urllib.request

    if state.get("thumbnail_of") != state["overview"]["sha256"]:
        return False
    try:
        data = urllib.request.urlopen(f"{build_catalog.PUBLIC}/{collection}/thumbnail.png",
                                      timeout=120).read()
    except urllib.error.HTTPError:
        return False
    if hashlib.sha256(data).hexdigest() != state.get("thumbnail_sha256"):
        return False
    (ROOT / "catalog" / collection / "thumbnail.png").write_bytes(data)
    return True


def fetch_overview(collection: str, state: dict) -> None:
    """Put the state's overview at catalog/<c>/overview.tif: it is kept if
    its sha256 matches, else downloaded from the publication (a rebuild from
    the published state has no overview on disk)."""
    import hashlib
    import urllib.request

    path = ROOT / "catalog" / collection / "overview.tif"
    want = state["overview"]["sha256"]
    if path.exists() and build_catalog.sha256_file(path) == want:
        return
    data = urllib.request.urlopen(f"{build_catalog.PUBLIC}/{collection}/overview.tif",
                                  timeout=300).read()
    if hashlib.sha256(data).hexdigest() != want:
        raise SystemExit(f"{collection}: the published overview is not the state's; run "
                         "tools/make_overview.py")
    path.write_bytes(data)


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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--from-published", action="store_true")
    ap.add_argument("--via-proxy", action="store_true",
                    help="copy through data.source.coop with source-coop CLI credentials")
    ap.add_argument("--dry-run", action="store_true", help="detect only")
    ap.add_argument("--force", action="store_true", help="rebuild the tree even if unchanged")
    ap.add_argument("--full", action="store_true",
                    help="HEAD every DLR file, not only those whose listing date moved")
    ap.add_argument("--max-copy-bytes", default="30e9")
    args = ap.parse_args(argv)

    if args.dry_run:
        # Detect against a copy: a dry run must leave work/state/ as it was,
        # or the next real run would see no change.
        import shutil
        import tempfile

        scratch = Path(tempfile.mkdtemp(prefix="dlr-wsf-dry-"))
        if upstream.STATE.exists():
            shutil.copytree(upstream.STATE, scratch, dirs_exist_ok=True)
        upstream.STATE = build_catalog.STATE = scratch
        print(f"dry run: states copied to {scratch}")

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
                 overview_stale=make_overview.stale(state),
                 thumbnail_stale=thumbnail_stale(c, state))
        if s["new"] or s["changed"] or s["removed"] or any(todo.values()) \
                or s["overview_stale"] or s["thumbnail_stale"] or "synced" not in state \
                or args.force:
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
            if thumbnail_stale(c, upstream.load(path)) \
                    and not fetch_thumbnail(c, upstream.load(path)):
                fetch_overview(c, upstream.load(path))
                subprocess.run([PY, str(ROOT / "tools" / "make_thumbnail.py"), c], check=True)
            if (ROOT / "catalog" / c / "overview.tif").exists():
                # An overview on disk is published: it must be the state's.
                # (A metadata-only checkout has none, and needs none.)
                fetch_overview(c, upstream.load(path))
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
