"""Build the catalog tree from the collection states.

Inputs: ``work/state/<collection>.json`` (tools/upstream.py and
tools/mirror_data.py write them; ``--from-published`` downloads the copies the
published catalog was built from), the facts in tools/products.py, and the
hand-written AGENTS.md files.

Outputs under catalog/:

- tracked in git: ``catalog.json``, ``README.md``, and per collection
  ``collection.json``, ``README.md`` and ``styles/default.json``;
- git-ignored, published: the subcatalogs, the item JSON and
  ``items.parquet``. They are rebuilt from the state on every run.

The build is deterministic: the same states give the same bytes, so CI can
rebuild the tree and diff it against git.

    python tools/build_catalog.py                    # from work/state
    python tools/build_catalog.py --from-published   # CI
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import products as P  # noqa: E402
import upstream  # noqa: E402
from mirror_data import data_key  # noqa: E402
from publish import load_config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog"
STATE = upstream.STATE
PUBLIC = load_config()["public_base"].rstrip("/")
REPO = "https://github.com/portolan-mirrors/dlr-wsf"
HOSTING = "https://source.coop/portolan-mirrors/dlr-wsf"
BROWSER = "https://browser.portolan-sdi.org/#/external/"
GHSL = "https://data.source.coop/nlebovits/ghsl/catalog.json"
PORTOLAN = "https://schemas.portolan-sdi.org/portolan/v0.3.0/schema.json"
COG = "image/tiff; application=geotiff; profile=cloud-optimized"
EXT = {k: f"https://stac-extensions.github.io/{v}/schema.json" for k, v in {
    "proj": "projection/v2.0.0", "file": "file/v2.1.0", "raster": "raster/v2.0.0",
    "classification": "classification/v2.0.0", "sci": "scientific/v1.0.0",
    "item_assets": "item-assets/v1.0.0", "contacts": "contacts/v1.0.0",
    "render": "render/v2.0.0",
}.items()}
# Per-layer colormap and rescale for the year and building layers, measured by
# tools/render_ranges.py: a browser draws an int16 or int32 COG only through
# a render. The 0/255 WSF 2019 mask draws through its classification classes.
RENDERS = json.loads((Path(__file__).resolve().parent / "renders.json").read_text())


def item_renders(collection: str, slugs: dict[str, str]) -> dict:
    """One single-band render per data asset (slug -> layer name), `default`
    first: building height for WSF 3D, the years for WSF Evolution."""
    out = {}
    order = sorted(slugs, key=lambda s: (slugs[s] != "BuildingHeight", s))
    for i, slug in enumerate(order):
        r = RENDERS[collection][slugs[slug]]
        layer = P.PRODUCTS[collection]["layers"][slugs[slug]]
        unit = f" ({layer['unit']})" if layer.get("unit") else ""
        gain = r.get("gain", 1)
        # The real range the ramp spans, in the unit (the rescale is stored values).
        lo, hi = r.get("lowest", r["rescale"][0]) * gain, r["rescale"][1] * gain
        span = f", {lo:g} to {hi:g}{' ' + layer['unit'] if layer.get('unit') else ''}"
        render = {"title": f"{layer['title']}{unit}, {r['colormap_name']}{span}",
                  "assets": [slug], "colormap_name": r["colormap_name"],
                  "rescale": [r["rescale"]], "nodata": r["nodata"]}
        if i == 0:
            out["default"] = render
        out[slug] = render
    return out
# Subcatalog grouping: a block of BLOCK degrees holds cells of CELL degrees;
# a cell holds the items (16 at most), under rashid's fan-out threshold of 20.
BLOCK = 40
CELL = {"wsf-2019": 8, "wsf-evolution": 8, "wsf-3d": 4}
GENERATED_DIR = re.compile(r"^[ns]\d{2}[ew]\d{3}$")
CATALOG_TITLE = "DLR World Settlement Footprint (WSF)"


# ------------------------------------------------------------------ helpers

def dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip("\n") + "\n")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def multihash(hexdigest: str) -> str:
    return "1220" + hexdigest


def file_fields(entry: dict) -> dict:
    return {"file:size": entry["size"], "file:checksum": multihash(entry["sha256"])}


def nav(rel_path: str) -> list[dict]:
    """The four navigation links of the catalog-navigation contract."""
    url = f"{PUBLIC}/{rel_path}"
    return [
        {"rel": "alternate", "href": BROWSER + url.split("://", 1)[1], "type": "text/html",
         "title": "Open in the data browser"},
        {"rel": "vcs", "href": REPO, "type": "text/html", "title": "Source repository"},
        {"rel": "issues", "href": f"{REPO}/issues", "type": "text/html",
         "title": "Report a problem"},
        {"rel": "about", "href": HOSTING, "type": "text/html",
         "title": "Hosting repository on Source Cooperative"},
    ]


def nav_line(rel_path: str) -> str:
    url = f"{PUBLIC}/{rel_path}"
    return (f"[Open in data browser]({BROWSER}{url.split('://', 1)[1]}) · "
            f"[Source repository]({REPO}) · [Report a problem]({REPO}/issues) · "
            f"[Hosting repository]({HOSTING})")


def label(lon: float, lat: float) -> str:
    return (f"{'n' if lat >= 0 else 's'}{abs(int(lat)):02d}"
            f"{'e' if lon >= 0 else 'w'}{abs(int(lon)):03d}")


def cell_of(lon: float, lat: float, size: int) -> tuple[int, int]:
    """Lower-left corner of the size-degree cell holding (lon, lat)."""
    return (-180 + size * int((lon + 180) // size), -90 + size * int((lat + 90) // size))


def clamp_bbox(b: list[float]) -> list[float]:
    w, s, e, n = b
    return [max(-180.0, round(w, 6)), max(-90.0, round(s, 6)),
            min(180.0, round(e, 6)), min(90.0, round(n, 6))]


def polygon(b: list[float]) -> dict:
    w, s, e, n = b
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def tile_center(collection: str, tile: str) -> tuple[float, float]:
    """Centre of a tile from its DLR name (see upstream.py for the patterns)."""
    if collection == "wsf-3d":
        m = re.fullmatch(r"([ew])(\d{3})_([ns])(\d{2})_[ew]\d{3}_[ns]\d{2}", tile)
        lon = int(m[2]) * (1 if m[1] == "e" else -1)
        lat = int(m[4]) * (1 if m[3] == "n" else -1)
        return lon + 0.5, lat - 0.5
    m = re.fullmatch(r"WSF(?:2019|evolution)_v1_(-?\d+)_(-?\d+)", tile)
    return int(m[1]) + 1.0, int(m[2]) + 1.0


def deg(v: float, pos: str, neg: str) -> str:
    return f"{abs(v):g}°{pos if v >= 0 else neg}"


def lower_first(text: str) -> str:
    return text[:1].lower() + text[1:]


def tile_title(collection: str, tile: str) -> str:
    """A readable name for a tile: its corner (2 x 2 degree tiles) or its
    extent (WSF 3D's 1 x 1 degree tiles)."""
    lon, lat = tile_center(collection, tile)
    if collection == "wsf-3d":
        return (f"Tile {deg(lon - 0.5, 'E', 'W')} to {deg(lon + 0.5, 'E', 'W')}, "
                f"{deg(lat - 0.5, 'N', 'S')} to {deg(lat + 0.5, 'N', 'S')}")
    return (f"Tile from {deg(lon - 1, 'E', 'W')}, {deg(lat - 1, 'N', 'S')} "
            "(2 x 2 degrees)")


def band_fields(hdr: dict, layer: dict | None = None) -> dict:
    """STAC 1.1 band and raster fields of a GeoTIFF, from its header."""
    fields: dict = {"data_type": hdr["dtypes"][0]}
    if hdr["nodata"] is not None:
        fields["nodata"] = hdr["nodata"]
    bands = []
    for i, desc in enumerate(hdr["descriptions"]):
        band = {"name": desc or f"b{i + 1}"}
        if hdr["scales"][i] != 1:
            band["raster:scale"] = hdr["scales"][i]
        if hdr["offsets"][i] != 0:
            band["raster:offset"] = hdr["offsets"][i]
        if layer and layer.get("unit"):
            band["unit"] = layer["unit"]
        bands.append(band)
    if len(bands) == 1:
        fields.update({k: v for k, v in bands[0].items() if k != "name"})
    else:
        fields["bands"] = bands
    fields["raster:sampling"] = "area"
    return fields


def grid_fields(hdr: dict) -> dict:
    return {"proj:code": f"EPSG:{hdr['epsg']}", "proj:shape": hdr["shape"],
            "proj:transform": hdr["transform"]}


# ------------------------------------------------------------------ state

def check_state(collection: str, state: dict) -> None:
    """Refuse to build from a state with stale digests, copies or headers."""
    todo = upstream.pending(state)
    bad = {k: len(v) for k, v in todo.items() if v}
    if bad:
        raise SystemExit(f"{collection}: the state still needs {bad}; run tools/mirror_data.py "
                         "and tools/upstream.py first")
    if "synced" not in state:
        raise SystemExit(f"{collection}: the state has no 'synced' time; run tools/sync.py")


def load_states(from_published: bool) -> dict[str, dict]:
    if from_published:
        download_published()
    states = {}
    for c in upstream.COLLECTIONS:
        path = STATE / f"{c}.json"
        if not path.exists():
            raise SystemExit(f"missing {path}; run tools/sync.py or --from-published")
        states[c] = json.loads(path.read_text())
        check_state(c, states[c])
    return states


def download_published() -> None:
    """Replace work/state with the states in the bucket's sync/ folder.

    Every state is fetched and checked in memory first, so a failed download
    leaves the local states untouched.
    """
    fetched = {}
    for c in upstream.COLLECTIONS:
        url = f"{PUBLIC}/sync/{c}.json"
        try:
            state = json.loads(urllib.request.urlopen(url, timeout=120).read().decode())
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"{url}: HTTP {exc.code}; the local state is unchanged") from exc
        if state.get("collection") != c:
            raise SystemExit(f"{url} describes {state.get('collection')!r}")
        check_state(c, state)
        fetched[c] = state
    for c, state in fetched.items():
        upstream.write_json(STATE / f"{c}.json", state)


# ------------------------------------------------------------------ items

def data_asset(collection: str, rel: str, e: dict, title: str, description: str,
               extra: dict) -> dict:
    return {"href": f"{PUBLIC}/{data_key(collection, rel, e)}", "type": COG, "roles": ["data"],
            "title": title, "description": description, **file_fields(e),
            **grid_fields(e["header"]), **extra}


def source_asset(e: dict, what: str) -> dict:
    return {"href": e["url"], "type": COG, "roles": ["source"],
            "title": f"{what} on DLR's download server (the original)",
            "description": ("The file this mirror copied byte for byte (same checksum). DLR's "
                            "server sends no CORS headers, so browsers cannot read it."),
            **file_fields(e)}


def thumb_asset(collection: str, rel: str | None, e: dict | None) -> dict:
    if not e:
        return {}
    kind = "image/png" if e["url"].endswith(".png") else "image/jpeg"
    return {"thumbnail": {"href": f"{PUBLIC}/{data_key(collection, rel, e)}", "type": kind,
                          "roles": ["thumbnail"],
                          "title": "Tile thumbnail by DLR (mirrored)",
                          "description": ("DLR's own preview image of this tile, copied byte for "
                                          "byte (same checksum) and served with CORS."),
                          **file_fields(e)},
            "thumbnail-source": {"href": e["url"], "type": kind, "roles": ["source"],
                                 "title": "Tile thumbnail on DLR's download server (the original)",
                                 "description": ("The image this mirror copied byte for byte. "
                                                 "DLR's server sends no CORS headers."),
                                 **file_fields(e)}}


def tiles_of(collection: str, state: dict) -> dict[str, dict[str, tuple[str, dict]]]:
    """tile -> {role or layer: (rel, entry)} over the live files."""
    tiles: dict[str, dict] = {}
    for rel, e in upstream.live(state):
        if "tile" not in e:
            continue
        key = e.get("layer") or e["role"]
        tiles.setdefault(e["tile"], {})[key] = (rel, e)
    # A tile is an item only when its data is there.
    return {t: f for t, f in tiles.items()
            if ("tile" in f) or any(k in f for k in P.PRODUCTS["wsf-3d"]["layers"])}


def item_for(collection: str, tile: str, files: dict, depth: str, parent_title: str) -> dict:
    prod = P.PRODUCTS[collection]
    assets: dict = {}
    if collection == "wsf-3d":
        layers = [k for k in prod["layers"] if k in files]
        first = files[layers[0]][1]["header"]
        for layer in layers:
            rel, e = files[layer]
            meta = prod["layers"][layer]
            slug = re.sub(r"(?<!^)(?=[A-Z])", "-", layer).lower()
            assets[slug] = data_asset(
                collection, rel, e, f"{meta['title']} ({meta['unit']}), mirrored COG",
                f"WSF 3D {meta['title'].lower()} of tile {tile}. DLR: \"{meta['readme']}\"",
                band_fields(e["header"], meta))
            assets[f"{slug}-source"] = source_asset(e, f"{meta['title']} tile")
        bbox = clamp_bbox(first["bounds"])
        renders = item_renders(collection, {
            re.sub(r"(?<!^)(?=[A-Z])", "-", layer).lower(): layer for layer in layers})
    else:
        rel, e = files["tile"]
        hdr = e["header"]
        extra = band_fields(hdr)
        if collection == "wsf-2019":
            extra["classification:classes"] = prod["classes"]
            title, desc = "Settlement mask (10 m), mirrored COG", prod["values"]
        else:
            title, desc = "Year of settlement detection (30 m), mirrored COG", prod["values"]
        assets["data"] = data_asset(collection, rel, e, title, f"Tile {tile}. DLR: {desc}", extra)
        assets["source"] = source_asset(e, "This tile")
        renders = item_renders(collection, {"data": ""}) if collection == "wsf-evolution" else {}
        bbox = clamp_bbox(hdr["bounds"])
    assets.update(thumb_asset(collection, *files.get("thumb", (None, None))))
    extra_links = []
    if "idc" in files:
        ie = files["idc"][1]
        # An upstream auxiliary link, not an asset: the IDC score (about 0.6 TB
        # in all) is deliberately not mirrored, and DLR sends no CORS headers,
        # so a browser cannot read it. Python, R and GDAL can.
        extra_links.append({
            "rel": "related", "href": ie["url"], "type": COG,
            "title": ("Upstream auxiliary, not mirrored and not browser-readable (DLR sends no "
                      "CORS headers): Input Data Consistency (IDC) score of this tile, "
                      f"1985-2015, DLR COG, 31 bands, {ie['size'] / 1e6:.0f} MB"),
            "wsf:upstream_auxiliary": True})
    exts = [PORTOLAN, EXT["proj"], EXT["file"], EXT["raster"]]
    if collection == "wsf-2019":
        exts.append(EXT["classification"])
    if renders:
        exts.append(EXT["render"])
    newest = max(e["last_modified"] for _, e in files.values())
    return {
        "type": "Feature",
        "stac_version": "1.1.0",
        "stac_extensions": exts,
        "id": tile,
        "collection": collection,
        "bbox": bbox,
        "geometry": polygon(bbox),
        "properties": {
            "title": f"{prod['short']}, {lower_first(tile_title(collection, tile))} ({tile})",
            "datetime": None,
            "start_datetime": prod["start"],
            "end_datetime": prod["end"],
            "proj:code": "EPSG:4326",
            "gsd": prod["res_m"],
            "wsf:tile": tile,
            "wsf:source_updated": newest,
            **({"renders": renders} if renders else {}),
        },
        "links": [
            {"rel": "root", "href": depth + "catalog.json", "type": "application/json",
             "title": CATALOG_TITLE},
            {"rel": "parent", "href": "../catalog.json", "type": "application/json",
             "title": parent_title},
            {"rel": "collection", "href": "../../../collection.json",
             "type": "application/json", "title": prod["title"]},
            {"rel": "license", "href": P.LICENSE_URL, "type": "text/html",
             "title": P.LICENSE_TITLE},
            *extra_links,
        ],
        "assets": assets,
    }


def absolute_links(item: dict, rel_path: str) -> dict:
    """A copy of ``item`` for items.parquet: every link absolute, plus self."""
    base = f"{PUBLIC}/{rel_path}"
    row = dict(item)
    row["links"] = [{"rel": "self", "href": base, "type": "application/geo+json"}] + [
        dict(link, href=urllib.parse.urljoin(base, link["href"])) for link in item["links"]]
    return row


def group_catalog(collection: str, path: list[str], title: str, children: list[tuple],
                  items: list[str]) -> dict:
    depth = "../" * (len(path) + 1)
    rel_path = "/".join([collection, *path, "catalog.json"])
    links = [
        {"rel": "root", "href": depth + "catalog.json", "type": "application/json",
         "title": CATALOG_TITLE},
        {"rel": "parent", "href": "../" + ("catalog.json" if len(path) > 1 else
                                          "collection.json"),
         "type": "application/json"},
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown",
         "title": "README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown",
         "title": "Agent guide"},
        *nav(rel_path),
    ]
    links += [{"rel": "child", "href": f"./{c}/catalog.json", "type": "application/json",
               "title": t} for c, t in children]
    links += [{"rel": "item", "href": f"./{i}/{i}.json", "type": "application/geo+json",
               "title": tile_title(collection, i)} for i in items]
    return {"type": "Catalog", "stac_version": "1.1.0", "stac_extensions": [PORTOLAN],
            "id": f"{collection}-{'-'.join(path)}", "title": title,
            "description": (f"{title}: a grouping of {P.PRODUCTS[collection]['title']} tiles by "
                            "location, to keep each list short. It holds no data of its own; "
                            "query the collection's `items.parquet` instead of crawling it."),
            "links": links}


def group_docs(collection: str, path: list[str], title: str) -> tuple[str, str]:
    rel_path = "/".join([collection, *path, "catalog.json"])
    up = "../" * len(path)
    readme = (f"# {title}\n\n{nav_line(rel_path)}\n\nA location grouping inside the "
              f"[{P.PRODUCTS[collection]['title']}]({up}README.md) collection. It holds "
              "tiles, nothing else. See the collection README for the licence, citation and "
              "provenance.")
    agents = (f"# {title}: agent guide\n\nThis catalog only groups tiles by location. Do not "
              f"crawl it: query the collection's item index, `{PUBLIC}/{collection}/"
              f"items.parquet`, as the [collection agent guide]({up}AGENTS.md) shows.")
    return readme, agents


def build_tree(collection: str, state: dict) -> tuple[list[dict], list[float], list[str]]:
    """Write the subcatalogs and items of one collection. Returns the parquet
    rows, the union bbox and the child (block) ids."""
    cdir = CATALOG / collection
    for sub in cdir.iterdir() if cdir.exists() else []:
        if sub.is_dir() and GENERATED_DIR.match(sub.name):
            shutil.rmtree(sub)
    tiles = tiles_of(collection, state)
    if not tiles:
        raise SystemExit(f"{collection}: no tile in the state")
    cell = CELL[collection]
    groups: dict[tuple, dict[tuple, list[str]]] = {}
    for t in tiles:
        lon, lat = tile_center(collection, t)
        groups.setdefault(cell_of(lon, lat, BLOCK), {}).setdefault(
            cell_of(lon, lat, cell), []).append(t)
    rows, union = [], [180.0, 90.0, -180.0, -90.0]
    blocks = []
    order = lambda k: (-k[1], k[0])  # noqa: E731 - north to south, west to east
    for bk in sorted(groups, key=order):
        b = label(*bk)
        btitle = f"{P.PRODUCTS[collection]['short']}, {BLOCK}° block {b.upper()}"
        cells = sorted(groups[bk], key=order)
        children = []
        for ck in cells:
            c = label(*ck)
            ctitle = f"{P.PRODUCTS[collection]['short']}, {cell}° cell {c.upper()}"
            names = sorted(groups[bk][ck])
            children.append((c, f"Cell {c.upper()} ({len(names)} tiles)"))
            ddir = cdir / b / c
            dump(ddir / "catalog.json", group_catalog(collection, [b, c], ctitle, [], names))
            for name, text in zip(("README.md", "AGENTS.md"), group_docs(collection, [b, c],
                                                                           ctitle)):
                write_text(ddir / name, text)
            for t in names:
                item = item_for(collection, t, tiles[t], "../../../../", ctitle)
                dump(ddir / t / f"{t}.json", item)
                rows.append(absolute_links(item, f"{collection}/{b}/{c}/{t}/{t}.json"))
                union = [min(union[0], item["bbox"][0]), min(union[1], item["bbox"][1]),
                         max(union[2], item["bbox"][2]), max(union[3], item["bbox"][3])]
        n = sum(len(v) for v in groups[bk].values())
        dump(cdir / b / "catalog.json", group_catalog(collection, [b], btitle, children, []))
        for name, text in zip(("README.md", "AGENTS.md"), group_docs(collection, [b], btitle)):
            write_text(cdir / b / name, text)
        blocks.append((b, f"Block {b.upper()} ({n} tiles)"))
    if len(rows) != len(tiles):
        raise SystemExit(f"{collection}: wrote {len(rows)} items for {len(tiles)} tiles")
    return rows, union, blocks


# ------------------------------------------------------------- collection

def global_id(collection: str) -> str:
    return f"{collection}-global"


def global_assets(collection: str, state: dict, docs: bool = False) -> dict:
    """DLR's global mosaics (the global item's assets), or with ``docs`` DLR's
    READMEs (collection assets)."""
    out = {}
    for rel, e in upstream.live(state):
        if (e["role"] == "doc") != docs:
            continue
        if e["role"] == "global":
            layer = e.get("layer")
            meta = P.PRODUCTS[collection]["layers"].get(layer or "", {})
            slug = "global" + ("-" + re.sub(r"(?<!^)(?=[A-Z])", "-", layer).lower()
                               if layer else "")
            what = meta.get("title", "Data")
            out[slug] = data_asset(
                collection, rel, e,
                f"Global mosaic: {what.lower()}{' (' + meta['unit'] + ')' if meta.get('unit') else ''}"
                ", mirrored COG",
                (f"DLR's single global cloud-optimized GeoTIFF ({Path(rel).name}), "
                 f"{e['size'] / 1e9:.1f} GB, copied byte for byte. Read windows of it with "
                 "GDAL or rasterio rather than downloading it."),
                band_fields(e["header"], meta if meta.get("unit") else None)
                | ({"classification:classes": P.PRODUCTS[collection]["classes"]}
                   if collection == "wsf-2019" else {}))
            out[f"{slug}-source"] = source_asset(e, "The global mosaic")
        elif e["role"] == "doc":
            name = Path(rel).name
            stem = re.sub(r"^readme[_-]?|[_-]?readme$", "", name[:-4].lower()) or "product"
            out["readme-" + re.sub(r"[^a-z0-9]+", "-", stem).strip("-")] = {
                "href": f"{PUBLIC}/{data_key(collection, rel, e)}",
                "type": "text/plain", "roles": ["metadata"],
                "title": f"DLR {name} (copied)",
                "description": f"DLR's own README, copied from {e['url']}.", **file_fields(e)}
    return dict(sorted(out.items()))


def global_item(collection: str, state: dict) -> dict:
    """One item for DLR's global mosaic(s): a single world-wide scene, so
    its COGs belong on an item, not on the collection."""
    prod = P.PRODUCTS[collection]
    assets = global_assets(collection, state)
    if not assets:
        raise SystemExit(f"{collection}: no global mosaic in the state")
    globals_ = [e for _, e in upstream.live(state) if e["role"] == "global"]
    bounds = [b for e in globals_ for b in [e["header"]["bounds"]]]
    bbox = clamp_bbox([min(b[0] for b in bounds), min(b[1] for b in bounds),
                       max(b[2] for b in bounds), max(b[3] for b in bounds)])
    gid = global_id(collection)
    many = len(globals_) > 1
    renders = {}
    if collection in RENDERS:
        renders = item_renders(collection, {
            "global" + ("-" + re.sub(r"(?<!^)(?=[A-Z])", "-", e["layer"]).lower()
                        if e.get("layer") else ""): e.get("layer") or ""
            for e in globals_})
    return {
        "type": "Feature",
        "stac_version": "1.1.0",
        "stac_extensions": [PORTOLAN, EXT["proj"], EXT["file"], EXT["raster"]]
        + ([EXT["classification"]] if collection == "wsf-2019" else [])
        + ([EXT["render"]] if renders else []),
        "id": gid,
        "collection": collection,
        "bbox": bbox,
        "geometry": polygon(bbox),
        "properties": {
            "title": f"{prod['short']}, global mosaic{'s' if many else ''}",
            "description": (f"DLR's global mosaic{'s' if many else ''} of {prod['short']}: "
                            f"{'one COG per layer' if many else 'one COG'} covering the "
                            "world, on the same grid as the tiles. Read windows of it rather "
                            "than downloading it."),
            "datetime": None,
            "start_datetime": prod["start"],
            "end_datetime": prod["end"],
            "proj:code": "EPSG:4326",
            "gsd": prod["res_m"],
            "wsf:tile": "global",
            "wsf:source_updated": max(e["last_modified"] for e in globals_),
            **({"renders": renders} if renders else {}),
        },
        "links": [
            {"rel": "root", "href": "../../catalog.json", "type": "application/json",
             "title": CATALOG_TITLE},
            {"rel": "parent", "href": "../collection.json", "type": "application/json",
             "title": prod["title"]},
            {"rel": "collection", "href": "../collection.json", "type": "application/json",
             "title": prod["title"]},
            {"rel": "license", "href": P.LICENSE_URL, "type": "text/html",
             "title": P.LICENSE_TITLE},
        ],
        "assets": assets,
    }


def overview_asset(collection: str, state: dict) -> dict | None:
    ov = state.get("overview")
    if not ov:
        return None
    prod = P.PRODUCTS[collection]
    return {
        "href": "./overview.tif", "type": COG, "roles": ["overview", "visual"],
        "title": f"Global overview, {ov['res_deg']:g} degree, built by this mirror",
        "description": ov["description"],
        "file:size": ov["size"], "file:checksum": multihash(ov["sha256"]),
        "start_datetime": prod["start"], "end_datetime": prod["end"],
        "proj:code": "EPSG:4326", "proj:shape": ov["shape"], "proj:transform": ov["transform"],
        "data_type": "uint8", "raster:sampling": "area",
        "bands": [{"name": n, "description": d} for n, d in ov["bands"]],
    }


def describe(collection: str) -> str:
    prod = P.PRODUCTS[collection]
    text = (f"DLR's [{prod['short']}]({prod['page']}) is {prod['summary']}. One item per DLR "
            "tile, grouped by location; each item's GeoTIFF is a byte-for-byte, CORS-enabled "
            "copy of DLR's cloud-optimized GeoTIFF, and the original is linked as a `source` "
            "asset. ")
    if collection == "wsf-evolution":
        text += ("Each item also has an upstream auxiliary link (not an asset) to DLR's Input "
                 "Data Consistency (IDC) score of its tile, which rates the Landsat input of "
                 "each year. The IDC score is not mirrored and stays on DLR's server, which "
                 "sends no CORS headers, so a browser cannot read it. ")
    if collection == "wsf-3d":
        text += ("DLR's `tiles/` folder holds only some 1 x 1 degree tiles; the four global "
                 f"mosaics, on the item `{global_id(collection)}`, cover the world. ")
    else:
        text += f"The item `{global_id(collection)}` carries DLR's global mosaic. "
    text += ("`items.parquet` indexes every item, and `overview.tif` is a global overview for "
             "maps. Read the [agent guide](AGENTS.md) before you query.")
    return text


def collection_for(collection: str, state: dict, union: list[float], blocks: list[tuple],
                   assets: dict) -> dict:
    prod = P.PRODUCTS[collection]
    tiles = tiles_of(collection, state)
    first = next(iter(tiles.values()))
    if collection == "wsf-3d":
        item_assets = {}
        for layer, meta in prod["layers"].items():
            slug = re.sub(r"(?<!^)(?=[A-Z])", "-", layer).lower()
            hdr = next(f[layer][1]["header"] for f in tiles.values() if layer in f)
            item_assets[slug] = {"type": COG, "roles": ["data"],
                                 "title": f"{meta['title']} ({meta['unit']}), mirrored COG",
                                 **band_fields(hdr, meta)}
            item_assets[f"{slug}-source"] = {"type": COG, "roles": ["source"],
                                             "title": f"{meta['title']} tile on DLR's server"}
    else:
        fields = band_fields(first["tile"][1]["header"])
        if collection == "wsf-2019":
            fields["classification:classes"] = prod["classes"]
        item_assets = {"data": {"type": COG, "roles": ["data"],
                                "title": "Mirrored COG tile", **fields},
                       "source": {"type": COG, "roles": ["source"],
                                  "title": "Original tile on DLR's server"}}
    item_assets["thumbnail"] = {"roles": ["thumbnail"], "title": "Tile thumbnail by DLR (mirrored)"}
    item_assets["thumbnail-source"] = {"roles": ["source"],
                                       "title": "Tile thumbnail on DLR's download server"}
    # The global item's assets, so its class lists and bands are declared too.
    for key, a in global_assets(collection, state).items():
        item_assets[key] = {k: v for k, v in a.items()
                            if k not in ("href", "description")
                            and not k.startswith(("file:", "proj:"))}
    newest = max(e["last_modified"] for _, e in upstream.live(state))
    links = [
        {"rel": "root", "href": "../catalog.json", "type": "application/json",
         "title": CATALOG_TITLE},
        {"rel": "parent", "href": "../catalog.json", "type": "application/json",
         "title": CATALOG_TITLE},
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown",
         "title": "Collection README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown",
         "title": "Collection agent guide"},
        {"rel": "license", "href": P.LICENSE_URL, "type": "text/html",
         "title": P.LICENSE_TITLE},
        {"rel": "via", "href": prod["page"], "type": "text/html",
         "title": f"{prod['short']} dataset page at the DLR EOC Geoservice"},
        {"rel": "via", "href": f"{upstream.HOST}/{prod['dlr_dir']}", "type": "text/html",
         "title": "DLR's download folder (the files this mirror copies)"},
        {"rel": "describedby", "href": prod["iso"], "type": "application/xml",
         "title": "DLR's ISO 19139 metadata record"},
        {"rel": "cite-as", "href": f"https://doi.org/{prod['doi']}", "type": "text/html",
         "title": "Citation DOI"},
    ]
    if prod["dlr_stac"]:
        links.append({"rel": "canonical", "href": prod["dlr_stac"], "type": "application/json",
                      "title": "The same collection in DLR's own STAC API"})
    links += nav(f"{collection}/collection.json")
    links += [{"rel": "child", "href": f"./{b}/catalog.json", "type": "application/json",
               "title": t} for b, t in blocks]
    gid = global_id(collection)
    links.append({"rel": "item", "href": f"./{gid}/{gid}.json", "type": "application/geo+json",
                  "title": "DLR's global mosaic" + ("s" if collection == "wsf-3d" else "")})
    exts = [PORTOLAN, EXT["item_assets"], EXT["file"], EXT["proj"], EXT["raster"], EXT["sci"],
            EXT["contacts"]]
    if collection == "wsf-2019":
        exts.insert(2, EXT["classification"])
    coll = {
        "type": "Collection",
        "stac_version": "1.1.0",
        "stac_extensions": exts,
        "id": collection,
        "title": prod["title"],
        "description": describe(collection),
        "keywords": prod["keywords"],
        "license": P.LICENSE,
        "providers": [P.PRODUCER, P.HOST],
        "contacts": [
            {"name": "WSF Team, DLR", "organization": "German Aerospace Center (DLR)",
             "roles": ["producer"], "emails": [{"value": prod["contact"]}]},
            {"name": "Portolan Mirrors", "organization": "Portolan Mirrors",
             "roles": ["maintainer"], "emails": [{"value": "nissim@radiant.earth"}]},
        ],
        "extent": {"spatial": {"bbox": [[round(v, 6) for v in union]]},
                   "temporal": {"interval": [[prod["start"], prod["end"]]]}},
        "updated": state["synced"],
        "wsf:source_updated": newest,
        "wsf:released": prod["released"],
        "sci:doi": prod["doi"],
        "sci:citation": prod["citation"],
        "sci:publications": [{"citation": c, "doi": d} for c, d in prod["publications"]],
        "summaries": {"proj:code": ["EPSG:4326"], "gsd": [prod["res_m"]]},
        "item_assets": item_assets,
        "links": links,
        "assets": assets,
    }
    return coll


def style_for(collection: str) -> dict:
    prod = P.PRODUCTS[collection]
    return {
        "version": 8,
        "name": f"{prod['title']}: overview",
        "metadata": {"description": (
            "The collection's global overview COG (its RGBA pixels, see the overview asset's "
            "description) over a light grey basemap. Needs maplibre-cog-protocol for cog:// "
            "sources.")},
        "sources": {
            "basemap": {"type": "raster", "tileSize": 256,
                        "attribution": "Esri, HERE, Garmin, (c) OpenStreetMap contributors",
                        "tiles": ["https://services.arcgisonline.com/ArcGIS/rest/services/"
                                  "Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"]},
            "wsf": {"type": "raster", "tileSize": 256,
                    "url": f"cog://{PUBLIC}/{collection}/overview.tif",
                    "attribution": f"{prod['short']}: {prod['attribution']}, CC BY 4.0"},
        },
        "layers": [{"id": "basemap", "type": "raster", "source": "basemap"},
                   {"id": "wsf", "type": "raster", "source": "wsf",
                    "paint": {"raster-resampling": "nearest"}}],
    }


def idc_stats(state: dict) -> tuple[int, float]:
    """Tile count and GB of the IDC score files the state lists."""
    idc = [e for _, e in upstream.live(state) if e["role"] == "idc"]
    return len(idc), sum(e["size"] for e in idc) / 1e9


# A point inside an existing tile of each collection, for the README quickstart.
QUICKSTART = {"wsf-2019": (90.40, 23.80, "Dhaka"), "wsf-evolution": (31.24, 30.04, "Cairo"),
              "wsf-3d": (9.50, 47.60, "Lake Constance")}


def quickstart(collection: str, state: dict) -> list[str]:
    tiles = tiles_of(collection, state)
    mirrored = sum(e["size"] for _, e in upstream.live(state) if e["kind"] == "copy")
    lon, lat, place = QUICKSTART[collection]
    key = "building-height" if collection == "wsf-3d" else "data"
    return [
        f"The collection has {len(tiles):,} tile items and one global item; this mirror holds "
        f"{mirrored / 1e9:.1f} GB of its files.", "",
        "## Quickstart", "",
        f"The tile that covers {place}, from the item index (DuckDB with the spatial "
        "extension):", "",
        "```sql",
        "INSTALL spatial; LOAD spatial;",
        f"SELECT id, assets.\"{key}\".href AS href",
        f"FROM read_parquet('{PUBLIC}/{collection}/items.parquet')",
        f"WHERE ST_Contains(geometry, ST_Point({lon}, {lat})) AND id NOT LIKE '%-global';",
        "```", "",
        "Open the href with GDAL, rasterio or a COG viewer; the [agent guide](AGENTS.md) has "
        "worked recipes and the quirks to know first.", "",
    ]


def collection_readme(collection: str, coll: dict, state: dict) -> str:
    prod = P.PRODUCTS[collection]
    rows = []
    for key, a in coll["assets"].items():
        if "source" in a["roles"]:
            continue
        href = a["href"]
        url = href if "://" in href else f"{PUBLIC}/{collection}/{href[2:]}"
        rows.append(f"| [`{key}`]({url}) | {a['title']} |")
    pubs = "\n".join(f"- {c}" for c, _ in prod["publications"])
    lines = [
        f"# {prod['title']}", "", nav_line(f"{collection}/collection.json"), "",
        coll["description"], "",
        *quickstart(collection, state),
        "## Licence and citation", "",
        f"[CC BY 4.0]({P.LICENSE_URL}), as DLR's [dataset page]({prod['page']}) and its "
        f"[ISO 19139 record]({prod['iso']}) state. Attribution, as DLR gives it: "
        f"\"{prod['attribution']}\". DLR's records add: \"{P.USE_LIMITATION}\"", "",
        f"Cite: {prod['citation']}", "",
    ]
    if prod["dlr_suggested_citation"]:
        lines += [f"DLR's [DOI landing page](https://doi.org/{prod['doi']}) suggests this data "
                  f"citation: \"{prod['dlr_suggested_citation']}\". Its \"All rights reserved\" "
                  "conflicts with the CC BY 4.0 licence on the same page; this mirror follows "
                  "the licence.", ""]
    lines += ["DLR's references for the product:", "", pubs, "",
              "## What DLR says", "",
              f"> {prod['method']}", "",
              f"Tiling (DLR README): {prod['tiling'].rstrip('.')}.", ""]
    if prod["values"]:
        lines += [f"Values (DLR README): {prod['values']}", ""]
    if prod.get("temporal_note"):
        lines += [f"Time (DLR `temporalextent.txt`): {prod['temporal_note']}", ""]
    if collection == "wsf-3d":
        lines += ["Layers (DLR READMEs):", ""] + [
            f"- **{m['title']}** ({m['unit']}): {m['readme']}" for m in prod["layers"].values()
        ] + [""]
    lines += [
        "## Files", "",
        "| Asset | What it is |", "|---|---|", *rows, "",
        f"The item [`{global_id(collection)}`]({PUBLIC}/{collection}/{global_id(collection)}/"
        f"{global_id(collection)}.json) holds DLR's global mosaic"
        f"{'s, one COG per layer' if collection == 'wsf-3d' else ''} (mirrored, with DLR's "
        "original as a `source` asset).", "",
        "Every item lists its own files: the mirrored COG (`data` role), DLR's original "
        "(`source` role, same checksum), and DLR's thumbnail, mirrored (`thumbnail`) with "
        "its original (`thumbnail-source`, `source` role).", "",
        "## Provenance", "",
        f"- Source: [{prod['short']} on the DLR EOC Geoservice]({prod['page']}), files from "
        f"[{upstream.HOST}/{prod['dlr_dir']}]({upstream.HOST}/{prod['dlr_dir']}).",
        "- The GeoTIFFs and READMEs here are byte-for-byte copies of DLR's, with the sha256 "
        "of the streamed bytes; the [catalog README](../README.md#provenance) says why they "
        "are copied.",
        "- The tree, the item index and the overview are rebuilt by "
        "[tools/](https://github.com/portolan-mirrors/dlr-wsf/tree/main/tools); "
        "`updated` in collection.json is the time of the last sync that changed something, "
        "and `wsf:source_updated` the newest Last-Modified among DLR's files.",
    ]
    if collection == "wsf-evolution":
        n, gb = idc_stats(state)
        lines.append(f"- The IDC score ({n:,} tiles, {gb:.0f} GB) is an upstream auxiliary "
                     "file: it is not mirrored and lives only on DLR's server, named by a "
                     "`related` link (with `wsf:upstream_auxiliary: true`) on each item, not "
                     "by an asset. DLR's server is range-readable but sends no CORS headers, "
                     "so a browser cannot read it; read it from Python, R or GDAL. Its bands are "
                     "`IDC_Score_1985` to `IDC_Score_2015`; DLR: \"Values range from 6 to 1 "
                     "with: 6) very good; 5) good; 4) fair; 3) moderate; 2) low; 1) very low.\"")
        lines.append("- DLR keeps two copies of each Evolution tile: one at the top of the "
                     "folder (2021) and one in a per-tile folder (2022, written by GDAL's COG "
                     "driver, the copy DLR's own STAC items point at). Their pixels match; "
                     "this mirror carries the 2022 copy.")
    lines += ["", f"Questions about the data: {prod['contact']} (DLR). Questions about this "
              "mirror: nissim@radiant.earth, or open an issue in the repository."]
    return "\n".join(lines)


# ------------------------------------------------------------------- root

def root_catalog(updated: str) -> dict:
    links = [
        {"rel": "root", "href": "./catalog.json", "type": "application/json",
         "title": CATALOG_TITLE},
        {"rel": "self", "href": f"{PUBLIC}/catalog.json", "type": "application/json"},
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown",
         "title": "Catalog README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown",
         "title": "Catalog agent guide"},
        {"rel": "icon", "href": "./icon.png", "type": "image/png",
         "title": "Catalog icon: settlement pixels of WSF 2019"},
        *[{"rel": "child", "href": f"./{c}/collection.json", "type": "application/json",
           "title": P.PRODUCTS[c]["title"]} for c in upstream.COLLECTIONS],
        {"rel": "related", "href": GHSL, "type": "application/json",
         "title": "GHSL (Global Human Settlement Layer), a related Portolan catalog"},
        {"rel": "license", "href": P.LICENSE_URL, "type": "text/html",
         "title": P.LICENSE_TITLE},
        *nav("catalog.json"),
    ]
    return {
        "type": "Catalog", "stac_version": "1.1.0", "stac_extensions": [PORTOLAN],
        "id": "dlr-wsf", "title": CATALOG_TITLE,
        "description": (
            "A Portolan mirror of the German Aerospace Center's [World Settlement Footprint]"
            "(https://geoservice.dlr.de/web/datasets/wsf_2019) suite: WSF 2019 (10 m "
            "settlement extent), WSF Evolution (30 m, year of settlement 1985-2015) and WSF 3D "
            "(90 m building area, fraction, height and volume). One collection per product, "
            "one item per DLR tile, with CORS-enabled copies of DLR's cloud-optimized "
            "GeoTIFFs, an item index and a global overview per product. CC BY 4.0, (c) DLR. "
            "Read the [agent guide](AGENTS.md) before you query."),
        "updated": updated,
        "links": links,
    }


def root_readme(states: dict) -> str:
    n, gb = idc_stats(states["wsf-evolution"])
    rows = "\n".join(
        f"| [{P.PRODUCTS[c]['title']}]({BROWSER}{PUBLIC.split('://', 1)[1]}/{c}/collection.json) "
        f"| [README](./{c}/README.md) · [agent guide](./{c}/AGENTS.md) | "
        f"{P.PRODUCTS[c]['summary'][0].upper()}{P.PRODUCTS[c]['summary'][1:]}. |"
        for c in upstream.COLLECTIONS)
    return "\n".join([
        f"# {CATALOG_TITLE}", "", nav_line("catalog.json"), "",
        root_catalog("")["description"], "",
        "| Collection | Docs | What DLR says it is |", "|---|---|---|", rows, "",
        "## Licence", "",
        f"All three products are [CC BY 4.0]({P.LICENSE_URL}) according to DLR's dataset "
        "pages and ISO 19139 records; the attribution and citation DLR asks for are in each "
        "collection README.", "",
        "## Provenance", "",
        f"- Producer: {P.PRODUCER['name']}. Original files: "
        f"[download.geoservice.dlr.de]({upstream.HOST}/WSF2019/files/) (the `WSF2019`, "
        "`WSF_EVO` and `WSF3D` folders).",
        "- DLR's server serves valid cloud-optimized GeoTIFFs and answers ranged GETs, but "
        "sends no CORS headers (measured 2026-12-25), so a browser cannot read them. This "
        "mirror therefore hosts byte-for-byte copies of the GeoTIFFs and READMEs on Source "
        "Cooperative, which serves CORS, including DLR's tile thumbnails. The one exception "
        f"is the WSF Evolution IDC score ({n:,} tiles, {gb:.0f} GB), an upstream auxiliary "
        "file that is not mirrored: items name it in a `related` link, not an asset, and a "
        "browser cannot read it on DLR's server.",
        f"- Related: the [GHSL catalog]({GHSL}), the European Commission's Global Human "
        "Settlement Layer, an independent settlement product.",
        "- Maintained at https://github.com/portolan-mirrors/dlr-wsf; a weekly job checks "
        "DLR's folders and republishes what changed.",
    ])


# ------------------------------------------------------------------ build

def build(from_published: bool = False) -> None:
    import rustac

    states = load_states(from_published)
    for c, state in states.items():
        cdir = CATALOG / c
        rows, union, blocks = build_tree(c, state)
        gitem = global_item(c, state)
        gid = gitem["id"]
        if (cdir / gid).exists():
            shutil.rmtree(cdir / gid)
        dump(cdir / gid / f"{gid}.json", gitem)
        rows.append(absolute_links(gitem, f"{c}/{gid}/{gid}.json"))
        g = gitem["bbox"]
        union = [min(union[0], g[0]), min(union[1], g[1]), max(union[2], g[2]),
                 max(union[3], g[3])]
        rustac.write_sync(str(cdir / "items.parquet"), rows)
        dump(cdir / "styles" / "default.json", style_for(c))
        assets = {
            "items": {"href": "./items.parquet", "type": "application/vnd.apache.parquet",
                      "roles": ["collection-mirror"], "title": "Item index (stac-geoparquet)",
                      "description": "Every item of this collection, one row per tile. Query "
                                     "this rather than crawling the item JSON."},
            "style": {"href": "./styles/default.json",
                      "type": "application/vnd.mapbox.style+json", "roles": ["style", "default"],
                      "title": "Global overview over a grey basemap",
                      "description": "A MapLibre style that draws overview.tif over Esri "
                                     "World Light Gray, for browsers and map viewers."},
        }
        ov = overview_asset(c, state)
        if ov:
            assets["overview"] = ov
        thumb = cdir / "thumbnail.png"
        if thumb.exists():
            assets["thumbnail"] = {"href": "./thumbnail.png", "type": "image/png",
                                   "roles": ["thumbnail"], "title": "Thumbnail",
                                   "description": state.get("thumbnail_note", "")}
        for key, name in (("items", "items.parquet"), ("style", "styles/default.json"),
                          ("thumbnail", "thumbnail.png")):
            if key in assets:
                p = cdir / name
                assets[key].update({"file:size": p.stat().st_size,
                                    "file:checksum": multihash(sha256_file(p))})
        assets.update(global_assets(c, state, docs=True))
        coll = collection_for(c, state, union, blocks, assets)
        dump(cdir / "collection.json", coll)
        write_text(cdir / "README.md", collection_readme(c, coll, state))
        print(f"{c}: {len(rows)} items in {len(blocks)} blocks", flush=True)
    updated = max(s["synced"] for s in states.values())
    dump(CATALOG / "catalog.json", root_catalog(updated))
    write_text(CATALOG / "README.md", root_readme(states))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--from-published", action="store_true",
                    help="download the states from the bucket's sync/ folder first")
    args = ap.parse_args()
    build(args.from_published)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
