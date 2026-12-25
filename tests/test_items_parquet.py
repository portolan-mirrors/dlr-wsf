#!/usr/bin/env python3
"""Every collection that has items carries a matching stac-geoparquet index.

For each collection under catalog/:

- If any item JSON sits below it, ``items.parquet`` must exist, be registered
  as a ``collection-mirror`` asset, have the stac-geoparquet columns
  ``stac_version``, ``assets``, ``bbox`` and ``geometry``, and hold exactly
  one row per item id.
- A collection with no items (a single-file collection, which carries its data
  at collection level per PORTO-CORE-017 and rashid PTL-COL-001) is exempt.

Run: python3 tests/test_items_parquet.py
"""
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog"
REQUIRED = {"stac_version", "assets", "bbox", "geometry", "id"}


def item_ids(cdir: Path) -> set[str]:
    ids = set()
    for p in cdir.rglob("*.json"):
        if p.name in ("collection.json", "catalog.json") or "styles" in p.parts:
            continue
        doc = json.loads(p.read_text())
        if doc.get("type") == "Feature":
            ids.add(doc["id"])
    return ids


def problems() -> list[str]:
    out = []
    colls = sorted(CATALOG.glob("*/collection.json"))
    if not colls:
        return ["no collection under catalog/; build the tree first"]
    for cpath in colls:
        cdir = cpath.parent
        coll = json.loads(cpath.read_text())
        ids = item_ids(cdir)
        if not ids:
            print(f"skip {coll['id']}: no items (single-file collection)")
            continue
        asset = coll.get("assets", {}).get("items", {})
        if asset.get("href") != "./items.parquet" or "collection-mirror" not in asset.get(
                "roles", []):
            out.append(f"{coll['id']}: no collection-mirror asset for ./items.parquet")
        path = cdir / "items.parquet"
        if not path.exists():
            out.append(f"{coll['id']}: {len(ids)} items but no items.parquet")
            continue
        table = pq.read_table(path)
        missing = REQUIRED - set(table.column_names)
        if missing:
            out.append(f"{coll['id']}: items.parquet lacks {sorted(missing)}")
            continue
        rows = table.column("id").to_pylist()
        if len(rows) != len(set(rows)):
            out.append(f"{coll['id']}: items.parquet repeats an id")
        if set(rows) != ids:
            out.append(f"{coll['id']}: items.parquet has {len(set(rows))} ids, the tree "
                       f"{len(ids)} ({len(set(rows) ^ ids)} differ)")
        print(f"ok   {coll['id']}: {len(rows)} rows for {len(ids)} items")
    return out


if __name__ == "__main__":
    found = problems()
    for p in found:
        print(f"FAIL {p}")
    sys.exit(1 if found else 0)
