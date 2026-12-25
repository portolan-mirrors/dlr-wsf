#!/usr/bin/env python3
"""A dry run of tools/sync.py must leave work/state/ unchanged, so the next
real run still sees the change. Offline: DLR's listing and HEADs are faked.

Run: python3 tests/test_sync_dry_run.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_catalog  # noqa: E402
import sync  # noqa: E402
import upstream  # noqa: E402

BASE = "https://download.geoservice.dlr.de/WSF2019/files/"
KEEP, GONE = BASE + "WSF2019_v1_0_0.tif", BASE + "WSF2019_v1_2_0.tif"


def entry(rel):
    return {"kind": "copy", "role": "tile", "signal": "2021-01-01", "tile": rel[-17:-4],
            "url": rel, "size": 10, "etag": "e", "last_modified": "2021-01-01T00:00:00Z",
            "sha256": "0" * 64, "hashed_etag": "e", "mirrored_etag": "e", "header": {}}


tmp = Path(tempfile.mkdtemp())
path = tmp / "wsf-2019.json"
upstream.write_json(path, {"collection": "wsf-2019", "synced": "2026-01-01T00:00:00Z",
                           "files": {KEEP: entry(KEEP), GONE: entry(GONE)}})
before = path.read_bytes()

upstream.STATE = build_catalog.STATE = tmp
upstream.COLLECTIONS = ("wsf-2019",)
upstream.discover = lambda c, known=None: {KEEP: {k: entry(KEEP)[k] for k in
                                                  ("kind", "role", "signal", "tile")}}
upstream.head = lambda rel: {k: entry(rel)[k] for k in ("url", "size", "etag",
                                                        "last_modified")}
sync.new_dlr_products = lambda: []
sync.make_overview.stale = lambda state: False

rc = sync.main(["--dry-run"])
failures = []
if rc != 0:
    failures.append(f"the dry run exited {rc}")
if path.read_bytes() != before:
    failures.append("the dry run rewrote work/state/")
summary = upstream.refresh("wsf-2019", path)
if summary["removed"] != [GONE]:
    failures.append(f"the real run after a dry run did not see the removal: {summary}")
if not json.loads(path.read_text())["files"][GONE].get("removed"):
    failures.append("the removal is not recorded")
for f in failures:
    print(f"error  {f}")
if failures:
    raise SystemExit(1)
print("OK: a dry run leaves the state for the real run")
