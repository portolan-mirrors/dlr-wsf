"""Read DLR's download server: what files exist, and what each one is.

download.geoservice.dlr.de serves the three products as nginx fancyindex
directory listings. This module turns those listings into one state file per
collection (``work/state/<collection>.json``) that records, per upstream file:

- ``url``, ``size``, ``etag`` and ``last_modified`` from a HEAD request.
  nginx's ETag is ``<mtime hex>-<size hex>``, so it moves whenever DLR
  replaces a file. It is not a content hash.
- ``kind``: ``copy`` for files this mirror hosts (DLR serves no CORS headers,
  so a browser cannot read DLR's copy): the tiles, mosaics, READMEs and, since
  2026-12-25, DLR's PNG and JPEG thumbnails; ``ref`` for files only a link
  points at (the IDC score, about 0.6 TB, an upstream auxiliary file this
  mirror deliberately does not copy or hash), which carry size and ETag only.
- ``sha256`` and ``hashed_etag``: the digest of the bytes, and the ETag they
  had when hashed (tools/mirror_data.py fills both).
- ``mirrored_etag``: the ETag of the bytes copied to the bucket (``copy`` only).
- ``header``: the raster grid, read from the GeoTIFF header (``.tif`` only),
  with ``header_etag``.

A file whose ETag moved loses nothing: its old digest and header stay until
the next mirror run replaces them, and the ``*_etag`` fields show they are
stale. ``pending(state)`` lists what still needs work.

    python tools/upstream.py            # refresh every collection's state
    python tools/upstream.py wsf-3d     # one collection
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "work" / "state"
HOST = "https://download.geoservice.dlr.de"
WORKERS = 16
# DLR's server answers 429 when one client holds too many connections: a
# header scan and a copy at once (well over 100 requests in flight) tripped
# it on 2026-12-25, while 16 parallel HEADs at 68 requests/s did not. Every
# request to DLR from this process takes one of these slots. The defaults
# (4 slots, 10 requests/s) are close to what the first full copy used
# without a single 429 (4 slots, 5 requests/s, 11 to 18 MB/s).
DLR_SLOTS = threading.BoundedSemaphore(int(os.environ.get("DLR_CONNECTIONS", "4")))
# It also rate-limits: 16 clients at 60 small GETs/s drew a first 429. Every
# request from this process is spaced to at most DLR_RATE per second. GDAL's
# own reads (read_header) bypass this, so headers run on HEADER_WORKERS only.
DLR_RATE = float(os.environ.get("DLR_RATE", "10"))
HEADER_WORKERS = 6
THROTTLE_ATTEMPTS = 8
_pace_lock = threading.Lock()
_next_slot = [0.0]


def pace() -> None:
    """Block until this process may send its next request to DLR.

    Called while holding a connection slot. A worker takes the next send time
    only when it is due; if it is not, it sleeps and looks again, so a
    cooldown imposed while it slept (which moves the send time) holds it too.
    """
    while True:
        with _pace_lock:
            now = time.monotonic()
            wait = _next_slot[0] - now
            if wait <= 0:
                _next_slot[0] = now + 1 / DLR_RATE
                return
        time.sleep(min(wait, 1.0))
USER_AGENT = "portolan-mirrors-dlr-wsf/1 (+https://github.com/portolan-mirrors/dlr-wsf)"

# One row of the fancyindex table: href, size column, date column.
ROW = re.compile(
    r'<a href="(?P<href>[^"?][^"]*)" title="[^"]*">[^<]*</a></td>'
    r'<td class="size">(?P<size>[^<]*)</td><td class="date">(?P<date>[^<]*)</td>')

COLLECTIONS = ("wsf-2019", "wsf-evolution", "wsf-3d")

# WSF2019_v1_<lon>_<lat>.tif and WSFevolution_v1_<lon>_<lat>: lower-left corner
# of a 2 x 2 degree tile (DLR's README).
WSF2019_TILE = re.compile(r"^WSF2019_v1_(-?\d+)_(-?\d+)\.tif$")
EVO_DIR = re.compile(r"^(WSFevolution_v1_(-?\d+)_(-?\d+))/$")
IDC_TILE = re.compile(r"^IDC_Score_(-?\d+)_(-?\d+)\.tif$")
# WSF3D_V02_<e|w><lon>_<n|s><lat>_<e|w><lon>_<n|s><lat>_<layer>.tif: the upper
# left and lower right corners of a 1 x 1 degree tile (DLR's README).
WSF3D_DIR = re.compile(r"^([ew]\d{3}_[ns]\d{2}_[ew]\d{3}_[ns]\d{2})/$")
WSF3D_LAYERS = ("BuildingArea", "BuildingFraction", "BuildingHeight", "BuildingVolume")

_local = threading.local()


def session():
    """One requests session per thread (a Session is not thread-safe)."""
    import requests
    from requests.adapters import HTTPAdapter, Retry

    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers["User-Agent"] = USER_AGENT
        # 429 is left to request(): the shared cooldown must see it, so the
        # adapter neither retries it nor honours its Retry-After itself.
        retry = Retry(total=6, backoff_factor=2, status_forcelist=(500, 502, 503, 504),
                      allowed_methods=("GET", "HEAD"), respect_retry_after_header=False)
        s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=WORKERS))
        _local.session = s
    return s


def request(method: str, url: str, **kwargs):
    """One HTTP request to DLR, holding a connection slot until it is read.

    A 429 pauses every thread of this process (``cooldown``) and retries, up
    to THROTTLE_ATTEMPTS times, with a pause that doubles each time.
    """
    for attempt in range(THROTTLE_ATTEMPTS):
        with DLR_SLOTS:
            pace()
            r = session().request(method, url, **kwargs)
            r.content  # read the body inside the slot  # noqa: B018
        if r.status_code != 429:
            return r
        cooldown(throttle_pause(r, attempt))
    return r


def throttle_pause(r, attempt: int) -> float:
    """Seconds to hold every request after a 429: doubling from 15 s up to
    600 s, or DLR's Retry-After (seconds or an HTTP date) if that is longer."""
    pause = min(600, 15 * 2 ** attempt)
    after = (r.headers.get("Retry-After") or "").strip()
    if after:
        try:
            asked = float(after)
        except ValueError:
            try:
                asked = (parsedate_to_datetime(after) - datetime.now(timezone.utc)).total_seconds()
            except (TypeError, ValueError):
                asked = 0
        pause = max(pause, asked)
    return pause


class RangeChanged(ValueError):
    """A well-formed range answer for a file of another size: DLR replaced it."""


def request_range(url: str, start: int, end: int, size: int,
                  timeout: int = 300) -> tuple:
    """Bytes ``start``..``end`` (inclusive) of ``url``, checked before they are read.

    The response is streamed: its status and Content-Range must name exactly
    the requested range of a ``size``-byte file (and Content-Length, if
    sent, its length) before any of the body is read, and no more than the
    range's length is read, so a server that ignores Range cannot fill memory
    with a whole mosaic. Returns the response headers with the body, as
    ``(headers, body)``. Raises ValueError on a wrong answer.
    """
    want = end - start + 1
    for attempt in range(THROTTLE_ATTEMPTS):
        with DLR_SLOTS:
            pace()
            r = session().get(url, headers={"Range": f"bytes={start}-{end}"},
                              timeout=timeout, stream=True)
            try:
                if r.status_code == 429:
                    pass
                elif r.status_code != 206:
                    raise ValueError(f"HTTP {r.status_code}, not 206")
                else:
                    cr = r.headers.get("Content-Range", "")
                    m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", cr.strip())
                    if not m:
                        raise ValueError(f"Content-Range {cr!r} for bytes {start}-{end}")
                    # The size first: a server clamps a range to a file that
                    # shrank, so a wrong end can mean a replaced file.
                    if int(m[3]) != size:
                        raise RangeChanged(f"the file is {m[3]} bytes, the state has {size}")
                    if int(m[1]) != start or int(m[2]) != end:
                        raise ValueError(f"Content-Range {cr!r} for bytes {start}-{end}")
                    length = r.headers.get("Content-Length")
                    if length is not None and length.strip() != str(want):
                        raise ValueError(f"Content-Length {length} for a {want}-byte range")
                    body = r.raw.read(want + 1, decode_content=False)
                    if len(body) != want:
                        raise ValueError(f"{len(body)} bytes for a {want}-byte range")
                    return r.headers, body
            finally:
                r.close()
        cooldown(throttle_pause(r, attempt))
    raise ValueError(f"DLR answered 429 {THROTTLE_ATTEMPTS} times")


def cooldown(seconds: float) -> None:
    """Hold back every request of this process for ``seconds`` from now."""
    with _pace_lock:
        _next_slot[0] = max(_next_slot[0], time.monotonic() + seconds)
    print(f"  DLR answered 429; pausing all requests for {seconds:.0f} s", flush=True)


def listing(path: str) -> list[tuple[str, str]]:
    """(name, date) for each entry of one directory listing; subdirectories end in '/'."""
    r = request("GET", f"{HOST}/{path}", timeout=120)
    r.raise_for_status()
    rows = [(html.unescape(m["href"]), m["date"]) for m in ROW.finditer(r.text)]
    if not rows:
        raise RuntimeError(f"{HOST}/{path} lists nothing; has the page layout changed?")
    return rows


def head(rel: str) -> dict:
    """Size, ETag and Last-Modified of one file, from a HEAD request."""
    r = request("HEAD", f"{HOST}/{rel}", timeout=60, allow_redirects=False)
    r.raise_for_status()
    size = int(r.headers["Content-Length"])
    etag = r.headers.get("ETag", "").strip('"')
    if not etag or size <= 0:
        raise RuntimeError(f"{rel}: HEAD gave size {size} and ETag {etag!r}")
    modified = parsedate_to_datetime(r.headers["Last-Modified"]).astimezone(timezone.utc)
    return {"url": f"{HOST}/{rel}", "size": size, "etag": etag,
            "last_modified": modified.strftime("%Y-%m-%dT%H:%M:%SZ")}


def discover(collection: str, known: dict[str, dict] | None = None) -> dict[str, dict]:
    """Every upstream file of one collection: rel path -> {kind, role, signal, ...}.

    ``role`` says what the file is to the catalog: ``tile`` (an item's data),
    ``idc`` (an item's IDC score), ``thumb`` (an item's thumbnail), ``global``
    (a collection-level mosaic) or ``doc`` (a README).

    ``signal`` is the date the listing shows for the file, or for the folder
    that holds it when the file is not listed on its own: refresh() sends a
    HEAD only where the signal moved. ``known`` (the previous state's files)
    lets a WSF 3D tile folder whose date did not move skip its own listing.
    """
    known = known or {}
    files: dict[str, dict] = {}

    def add(rel, kind, role, signal, tile=None, layer=None):
        files[rel] = {"kind": kind, "role": role, "signal": signal,
                      **({"tile": tile} if tile else {}), **({"layer": layer} if layer else {})}

    if collection == "wsf-2019":
        base = "WSF2019/files/"
        rows = dict(listing(base))
        for n in sorted(rows):
            if WSF2019_TILE.match(n):
                tile = n[:-4]
                add(base + n, "copy", "tile", rows[n], tile)
                thumb = f"{tile}_thumbnail.png"
                if thumb in rows:
                    add(base + thumb, "copy", "thumb", rows[thumb], tile)
        for n in ("WSF2019_cog.tif", "WSF2019_README.txt"):
            if n in rows:
                add(base + n, "copy", "global" if n.endswith(".tif") else "doc", rows[n])
    elif collection == "wsf-evolution":
        base = "WSF_EVO/files/"
        rows = dict(listing(base))
        # DLR keeps two copies of each tile: WSFevolution_v1_<x>_<y>.tif at the
        # top (2021, 256 px blocks) and WSFevolution_v1_<x>_<y>/<same>.tif (2022,
        # GDAL COG driver, the file DLR's STAC items point at). The pixels are
        # the same; the mirror carries the 2022 copy and its thumbnail. Their
        # names are derived from the folder name, whose date is the signal, so
        # the 5,138 folders need no listing of their own.
        for n in sorted(rows):
            if m := EVO_DIR.match(n):
                tile = m[1]
                add(f"{base}{tile}/{tile}.tif", "copy", "tile", rows[n], tile)
                add(f"{base}{tile}/{tile}_thumbnail.png", "copy", "thumb", rows[n], tile)
        for n in ("WSFevolution_cog.tif", "WSFevolution_README.txt"):
            if n in rows:
                add(base + n, "copy", "global" if n.endswith(".tif") else "doc", rows[n])
        if "idcscore/" in rows:
            idc = dict(listing(base + "idcscore/"))
            for n in sorted(idc):
                if m := IDC_TILE.match(n):
                    add(f"{base}idcscore/{n}", "ref", "idc", idc[n],
                        f"WSFevolution_v1_{m[1]}_{m[2]}")
            if "IDCScore_README.txt" in idc:
                add(base + "idcscore/IDCScore_README.txt", "copy", "doc",
                    idc["IDCScore_README.txt"])
    elif collection == "wsf-3d":
        base = "WSF3D/files/"
        dirs = {m[1]: date for name, date in listing(base + "tiles/")
                if (m := WSF3D_DIR.match(name))}
        by_dir: dict[str, list[tuple[str, dict]]] = {}
        for rel, e in known.items():
            if rel.startswith(base + "tiles/") and not e.get("removed"):
                by_dir.setdefault(rel.split("/")[3], []).append((rel, e))
        stale = sorted(d for d, date in dirs.items()
                       if not by_dir.get(d) or any(e.get("signal") != date
                                                   for _, e in by_dir[d]))
        with ThreadPoolExecutor(WORKERS) as pool:
            listed = dict(zip(stale, pool.map(lambda d: dict(listing(f"{base}tiles/{d}/")),
                                              stale)))
        for d, date in sorted(dirs.items()):
            if d not in listed:
                for rel, e in by_dir[d]:
                    # A thumbnail recorded as "link" before thumbnails were copied.
                    kind = "copy" if e["role"] == "thumb" else e["kind"]
                    add(rel, kind, e["role"], date, e.get("tile"), e.get("layer"))
                continue
            names = listed[d]
            for layer in WSF3D_LAYERS:
                n = f"WSF3D_V02_{d}_{layer}.tif"
                if n in names:
                    add(f"{base}tiles/{d}/{n}", "copy", "tile", date, d, layer)
            n = f"WSF3D_V02_{d}_BuildingArea_thumbnail.jpg"
            if n in names:
                add(f"{base}tiles/{d}/{n}", "copy", "thumb", date, d)
        for n, date in listing(base + "global/"):
            if n.startswith("WSF3D_V02_") and n.endswith(".tif"):
                add(f"{base}global/{n}", "copy", "global", date,
                    layer=n[len("WSF3D_V02_"):-4])
        for n, date in listing(base + "READMEs/"):
            if n.endswith(".txt"):
                add(f"{base}READMEs/{n}", "copy", "doc", date)
    else:
        raise ValueError(collection)
    return files


def read_header(url: str) -> dict:
    """The raster grid of one GeoTIFF, read over HTTPS (header and IFDs only)."""
    import rasterio

    with DLR_SLOTS, rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="5",
                      GDAL_HTTP_RETRY_DELAY="2", GDAL_HTTP_USERAGENT=USER_AGENT):
        with rasterio.open(url) as src:
            return {
                "epsg": src.crs.to_epsg() if src.crs else None,
                "shape": [src.height, src.width],
                "transform": [round(v, 15) for v in list(src.transform)[:6]],
                "bounds": [round(v, 9) for v in src.bounds],
                "dtypes": list(src.dtypes),
                "nodata": src.nodata,
                "scales": list(src.scales),
                "offsets": list(src.offsets),
                "descriptions": [d or "" for d in src.descriptions],
                "blocks": list(src.block_shapes[0]),
                "overviews": src.overviews(1),
            }


def load(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def write_json(path: Path, data: dict) -> None:
    """Write atomically, so a killed run never leaves half a state file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)


def refresh(collection: str, path: Path | None = None, full: bool = False) -> dict:
    """Re-list one collection and HEAD what moved; returns a change summary.

    A file gets a HEAD when it is new, when its listing ``signal`` moved, or
    always with ``full``. (A file overwritten in place inside a folder leaves
    the folder's date alone, so sync.py runs a full pass once a month.)

    The state keeps a file DLR removed (``removed: true``), so a removal is
    reported and never silently drops an item from the catalog. A derived
    thumbnail name that DLR does not serve is kept as ``absent``.
    """
    path = path or STATE / f"{collection}.json"
    old = load(path)
    files = old.get("files", {})
    found = discover(collection, files)
    if not found:
        raise RuntimeError(f"{collection}: the listing shows no file")
    probe = [rel for rel, info in found.items()
             if full or rel not in files or files[rel].get("removed")
             or files[rel].get("signal") != info["signal"]]
    with ThreadPoolExecutor(WORKERS) as pool:
        heads = dict(zip(probe, pool.map(_head_or_none, probe)))
    summary = {"collection": collection, "probed": len(probe), "new": [], "changed": [],
               "removed": []}
    for rel, info in found.items():
        entry = files.get(rel)
        if rel not in heads:
            entry.update(info)
            continue
        h = heads[rel]
        if h is None:
            if info["role"] != "thumb":
                raise RuntimeError(f"{rel} is listed but answers 404")
            if entry is not None and not entry.get("absent") and not entry.get("removed"):
                summary["removed"].append(rel)  # a live thumbnail is gone
            files[rel] = {**info, "absent": True}
            continue
        if entry is None or entry.get("absent") or entry.get("removed"):
            summary["new"].append(rel)
            # A key this file was ever copied to stays taken: a reappearing
            # file is copied to a new key (mirror_data.candidate_keys).
            entry = {k: entry[k] for k in ("used_keys",) if entry and k in entry}
        elif entry.get("etag") != h["etag"] or entry.get("size") != h["size"]:
            summary["changed"].append(rel)
        entry.pop("absent", None)
        entry.pop("removed", None)
        entry.update(info, **h)
        files[rel] = entry
    for rel, entry in files.items():
        if rel not in found and not entry.get("removed") and not entry.get("absent"):
            summary["removed"].append(rel)
            entry["removed"] = True
    state = dict(old, collection=collection,
                 checked=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 files=dict(sorted(files.items())))
    write_json(path, state)
    return summary


def _head_or_none(rel: str) -> dict | None:
    import requests

    try:
        return head(rel)
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return None
        raise


def live(state: dict):
    """(rel, entry) for every file DLR still serves."""
    return ((rel, e) for rel, e in state["files"].items()
            if not e.get("removed") and not e.get("absent"))


def pending(state: dict) -> dict[str, list[str]]:
    """What each live file still needs: hash, copy, header (``ref`` files: nothing).

    Every thumbnail needs a copy, whatever its recorded kind."""
    todo = {"hash": [], "copy": [], "header": []}
    for rel, e in live(state):
        if e["kind"] == "ref":
            continue
        if e.get("hashed_etag") != e["etag"]:
            todo["hash"].append(rel)
        # A thumbnail is always mirrored, also one a state written before
        # 2026-12-25 still records as kind "link": the items point at the copy.
        if (e["kind"] == "copy" or e["role"] == "thumb") and e.get("mirrored_etag") != e["etag"]:
            todo["copy"].append(rel)
        if e["kind"] == "copy" and rel.endswith(".tif") and e.get("header_etag") != e["etag"]:
            todo["header"].append(rel)
    return todo


def fill_headers(collection: str, path: Path | None = None) -> int:
    """Read the header of every GeoTIFF whose header is missing or stale."""
    path = path or STATE / f"{collection}.json"
    state = load(path)
    rels = pending(state)["header"]
    if not rels:
        return 0
    lock = threading.Lock()
    done = 0

    def one(rel):
        nonlocal done
        e = state["files"][rel]
        for attempt in range(6):
            try:
                pace()
                hdr = read_header(e["url"])
                break
            except Exception:  # noqa: BLE001 - retried, then raised
                if attempt == 5:
                    raise
                time.sleep(15 * (attempt + 1))
        with lock:
            e["header"], e["header_etag"] = hdr, e["etag"]
            done += 1
            if done % 500 == 0:
                print(f"  {collection}: {done}/{len(rels)} headers", flush=True)
                write_json(path, state)

    with ThreadPoolExecutor(HEADER_WORKERS) as pool:
        list(pool.map(one, rels))
    write_json(path, state)
    return len(rels)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("collections", nargs="*", default=list(COLLECTIONS))
    ap.add_argument("--full", action="store_true", help="HEAD every file, not only what moved")
    args = ap.parse_args()
    for c in args.collections:
        if c not in COLLECTIONS:
            ap.error(f"unknown collection {c}")
        s = refresh(c, full=args.full)
        n = fill_headers(c)
        print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in s.items()}
                         | {"headers_read": n}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
