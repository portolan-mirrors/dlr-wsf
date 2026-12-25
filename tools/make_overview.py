"""Build one collection's global overview COG from DLR's global mosaic.

The overview is a picture for maps and the data browser: 8-bit RGBA, alpha 0
where there is nothing to show, with each band's statistics embedded
(GDAL's STATISTICS_* tags, over the pixels with alpha > 0 for red, green and
blue). It is read from one internal overview level of the mirrored global
mosaic, so it costs a few hundred MB of reads and no pass over the tiles.

- wsf-2019: DLR's overviews of the 0/255 mask are averages, so a pixel holds
  the settled share of its area times 255. Red, with alpha rising with that
  share.
- wsf-evolution: the year of settlement detection, 1985 to 2015, on a
  dark-to-bright ramp (viridis); 0 (no settlement) is transparent.
- wsf-3d: building height in metres (each pixel the mean over its area), on
  magma from a quarter up (the grid's 2nd percentile over built pixels) to
  its 98th percentile; no buildings or nodata is transparent.

    python tools/make_overview.py wsf-2019

Records size, sha256, grid and description in the collection's state
(``overview``), and the ETag of the mosaic it was built from.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import upstream  # noqa: E402
from mirror_data import public_url  # noqa: E402
from publish import load_config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

# Matplotlib's viridis and magma, 9 stops each (CC0), interpolated to 256.
VIRIDIS = ["440154", "472d7b", "3b528b", "2c728e", "21918c", "28ae80", "5ec962",
           "addc30", "fde725"]
# The share of magma below the lowest building: its first quarter is black
# to deep purple, which reads as a hole on a dark basemap.
LIFT = 0.25
MAGMA = ["000004", "1c1044", "4f127b", "812581", "b5367a", "e55964", "fb8761",
         "fec287", "fcfdbf"]

SPEC = {
    # collection: (mosaic file name, target resolution in degrees)
    "wsf-2019": ("WSF2019_cog.tif", 0.0115),
    "wsf-evolution": ("WSFevolution_cog.tif", 0.0086),
    "wsf-3d": ("WSF3D_V02_BuildingHeight.tif", 0.0124),
}


def ramp(stops: list[str], n: int) -> np.ndarray:
    rgb = np.array([[int(s[i:i + 2], 16) for i in (0, 2, 4)] for s in stops], float)
    x = np.linspace(0, 1, len(stops))
    t = np.linspace(0, 1, n)
    return np.stack([np.interp(t, x, rgb[:, k]) for k in range(3)], 1).round().astype(np.uint8)


def paint(collection: str, a: np.ndarray, nodata) -> tuple[np.ndarray, str, list]:
    """(RGBA array, description, band notes) for one collection's grid."""
    h, w = a.shape
    rgba = np.zeros((4, h, w), np.uint8)
    if collection == "wsf-2019":
        on = a > 0
        rgba[0][on], rgba[1][on], rgba[2][on] = 0xD7, 0x30, 0x1F
        rgba[3][on] = np.clip(96 + a[on].astype(np.int32) * 2, 0, 255).astype(np.uint8)
        desc = ("DLR's WSF 2019 global mosaic at one of its internal overview levels, whose "
                "pixels are the mean of the 0/255 mask: the settled share of the pixel's area "
                "times 255. Painted red; alpha is 0 where nothing is settled, else "
                "min(255, 96 + 2 x value), so it is fully opaque from about 31% settled. A "
                "picture for maps: use the tiles or the mosaic for analysis.")
        notes = [("red", "Red, constant"), ("green", "Green, constant"),
                 ("blue", "Blue, constant"),
                 ("alpha", "0 where nothing is settled, else min(255, 96 + 2 x value), "
                            "value being the settled share x 255")]
    elif collection == "wsf-evolution":
        on = (a >= 1985) & (a <= 2015)
        lut = ramp(VIRIDIS, 31)
        idx = (a[on] - 1985).astype(np.int64)
        for k in range(3):
            rgba[k][on] = lut[idx, k]
        rgba[3][on] = 255
        desc = ("DLR's WSF Evolution global mosaic at one of its internal overview levels: "
                "the year of settlement detection, 1985 (dark purple) to 2015 (yellow) on the "
                "viridis ramp; 0 (no settlement detected) is transparent. A picture for maps: "
                "its pixels are colours, not years; use the tiles or the mosaic for analysis.")
        notes = [("red", "Viridis red of the year"), ("green", "Viridis green of the year"),
                 ("blue", "Viridis blue of the year"),
                 ("alpha", "255 where a year 1985-2015 is set, 0 elsewhere")]
    else:
        # The overview level averages buildings with empty land, so its
        # heights are a fraction of the full-resolution ones: the ramp spans
        # this grid's own 2nd to 98th percentile over built pixels, with the
        # lower bound lifted so the lowest sits at LIFT of magma, not black.
        valid = (a != nodata) & (a > 0) if nodata is not None else a > 0
        metres = a.astype(np.float32) * 0.1
        p2, p98 = np.percentile(metres[valid], [2, 98])
        lo = p2 - LIFT / (1 - LIFT) * (p98 - p2)
        lut = ramp(MAGMA, 256)
        idx = np.clip((metres[valid] - lo) / (p98 - lo) * 255, 0, 255).astype(np.int64)
        for k in range(3):
            rgba[k][valid] = lut[idx, k]
        rgba[3][valid] = 255
        desc = ("DLR's WSF 3D global building height mosaic at one of its internal overview "
                "levels, in metres (stored value x 0.1): each pixel is the mean height over "
                "its area, buildings and empty land together. On the magma ramp from "
                f"{p2:.1f} m (purple, a quarter up the ramp) to {p98:.1f} m and above (pale "
                "yellow), this grid's 2nd and 98th percentile over built pixels; no building "
                "or nodata is transparent. A "
                "picture for maps: its pixels are colours, not heights; use the tiles or the "
                "mosaics for analysis.")
        notes = [("red", "Magma red of the height"), ("green", "Magma green of the height"),
                 ("blue", "Magma blue of the height"),
                 ("alpha", "255 where a building height above 0 is set, 0 elsewhere")]
    return rgba, desc, notes


def statistics(rgba: np.ndarray) -> list[dict]:
    """GDAL STATISTICS_* tags: RGB over alpha > 0, alpha over every pixel."""
    mask = rgba[3] > 0
    out = []
    for b in range(4):
        v = rgba[b][mask] if b < 3 else rgba[b].ravel()
        if v.size == 0:
            raise SystemExit("the overview is empty")
        out.append({"STATISTICS_MINIMUM": f"{int(v.min())}",
                    "STATISTICS_MAXIMUM": f"{int(v.max())}",
                    "STATISTICS_MEAN": f"{float(v.mean(dtype=np.float64)):.6f}",
                    "STATISTICS_STDDEV": f"{float(v.std(dtype=np.float64)):.6f}",
                    "STATISTICS_VALID_PERCENT": f"{100 * mask.mean() if b < 3 else 100:.4f}"})
    return out


def build(collection: str, out: Path | None = None) -> dict:
    import rasterio
    from rasterio.enums import ColorInterp

    name, target = SPEC[collection]
    path = upstream.STATE / f"{collection}.json"
    state = upstream.load(path)
    rel, entry = next((r, e) for r, e in upstream.live(state) if r.endswith("/" + name))
    if entry.get("mirrored_etag") != entry["etag"]:
        raise SystemExit(f"{rel} is not mirrored at its current ETag; run tools/mirror_data.py")
    url = public_url(load_config(), collection, rel, entry)
    out = out or ROOT / "catalog" / collection / "overview.tif"
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="5"):
        with rasterio.open(url) as base:
            res0 = base.res[0]
            factors = base.overviews(1)
            nodata = base.nodata
        level = min(range(len(factors)), key=lambda i: abs(res0 * factors[i] - target))
        with rasterio.open(url, overview_level=level) as src:
            a = src.read(1)
            transform = src.transform
    rgba, desc, notes = paint(collection, a, nodata)
    del a
    profile = {"driver": "COG", "width": rgba.shape[2], "height": rgba.shape[1], "count": 4,
               "dtype": "uint8", "crs": "EPSG:4326", "transform": transform,
               "compress": "DEFLATE", "level": 9, "blocksize": 512, "photometric": "RGB",
               "overview_resampling": "nearest", "bigtiff": "IF_SAFER"}
    out.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(out, "w", **profile) as dst:
        dst.colorinterp = [ColorInterp.red, ColorInterp.green, ColorInterp.blue,
                           ColorInterp.alpha]
        dst.write(rgba)
        for band, tags in enumerate(statistics(rgba), start=1):
            dst.update_tags(band, **tags)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    state = upstream.load(path)  # re-read: another step may have written it
    state["overview"] = {
        "sha256": digest, "size": out.stat().st_size,
        "shape": [rgba.shape[1], rgba.shape[2]],
        "transform": [round(v, 15) for v in list(transform)[:6]],
        "res_deg": round(transform.a, 6), "description": desc, "bands": notes,
        "built_from": rel, "built_from_etag": entry["etag"],
    }
    upstream.write_json(path, state)
    print(f"{collection}: overview {rgba.shape[2]} x {rgba.shape[1]} at {transform.a:.5f} deg, "
          f"{out.stat().st_size / 1e6:.1f} MB, {(rgba[3] > 0).mean():.2%} painted")
    return state["overview"]


def stale(state: dict) -> bool:
    """True when the overview is missing or its mosaic changed since."""
    ov = state.get("overview")
    if not ov:
        return True
    e = state["files"].get(ov["built_from"])
    return e is None or e.get("removed") or e["etag"] != ov["built_from_etag"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("collections", nargs="+", choices=list(SPEC))
    args = ap.parse_args()
    for c in args.collections:
        build(c)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
