"""Measure the display range of each non-mask WSF layer into tools/renders.json.

    .venv/bin/python tools/render_ranges.py

portolan-browser draws an int16 or int32 COG only through a render (the STAC
render extension: a colormap and a rescale); without one the year and
building layers drew grey. tools/build_catalog.py gives every WSF Evolution
and WSF 3D item a render per layer from this file.

The years of WSF Evolution are its documented range, 1985 to 2015, on
viridis. Each WSF 3D layer's range is the 2nd to 98th percentile of the
stored values over pixels with a building (value above 0, not nodata), read
at full resolution in 60 windows of 0.1 degree around built pixels drawn at
random from the mirrored global mosaic's 0.05-degree level, so the few tall
towers do not stretch the ramp. The ramp is
magma for every 3D layer; the rescale's lower bound is lifted so that the
smallest building sits at a quarter of the ramp, not at its black end.
The file is committed: rerun when DLR publishes a new version, and review
the diff.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import products as P  # noqa: E402
import upstream  # noqa: E402
from mirror_data import public_url  # noqa: E402
from publish import load_config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tools" / "renders.json"
TARGET_DEG = 0.05
SAMPLES = 60
WINDOW_DEG = 0.1
# The share of the ramp below the smallest building: magma's first quarter
# is black to deep purple, which reads as a hole on a dark basemap.
LIFT = 0.25


def measure(collection: str, name: str) -> tuple[float, float, float]:
    """2nd and 98th percentile of the full-resolution values over built
    pixels. The mosaic's overviews are averages that dilute buildings with
    empty land (building height's 98th percentile over built pixels was 4.9
    m at 0.05 degrees and 15.6 m at full resolution in the 2026-12 run), so the coarse level only picks where to look: SAMPLES windows of
    WINDOW_DEG around built pixels drawn at random (seeded), read at full
    resolution."""
    import rasterio
    from rasterio.windows import Window
    state = upstream.load(upstream.STATE / f"{collection}.json")
    rel, entry = next((r, e) for r, e in upstream.live(state) if r.endswith("/" + name))
    url = public_url(load_config(), collection, rel, entry)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="5"):
        with rasterio.open(url) as base:
            res0, factors, nodata = base.res[0], base.overviews(1), base.nodata
            gain = base.scales[0]
            level = min(range(len(factors)), key=lambda i: abs(res0 * factors[i] - TARGET_DEG))
            f = factors[level]
            with rasterio.open(url, overview_level=level) as src:
                a = src.read(1)
            built = np.argwhere((a > 0) & (a != nodata) if nodata is not None else a > 0)
            rng = np.random.default_rng(0)
            side = int(WINDOW_DEG / res0)
            vals = []
            for r, c in built[rng.choice(len(built), SAMPLES, replace=False)]:
                win = Window(max(c * f - side // 2, 0), max(r * f - side // 2, 0), side, side)
                v = base.read(1, window=win, boundless=False)
                ok = v > 0
                if nodata is not None:
                    ok &= v != nodata
                vals.append(v[ok])
    p2, p98 = np.percentile(np.concatenate(vals), [2, 98])
    return float(p2), float(p98), float(gain)


def main() -> int:
    out = {"wsf-evolution": {"": {"colormap_name": "viridis", "rescale": [1985, 2015], "lowest": 1985,
                                  "nodata": 0, "basis": "DLR's documented years, 1985-2015"}}}
    layers = {}
    for layer in P.PRODUCTS["wsf-3d"]["layers"]:
        p2, p98, gain = measure("wsf-3d", f"WSF3D_V02_{layer}.tif")
        lo = p2 - LIFT / (1 - LIFT) * (p98 - p2)
        layers[layer] = {"colormap_name": "magma", "rescale": [round(lo, 1), round(p98, 1)],
                         "nodata": 0, "gain": gain, "lowest": p2,
                         "basis": f"2nd to 98th percentile over built pixels ({p2:g} to {p98:g}), "
                                  f"lower bound lifted so {p2:g} sits at {LIFT:.0%} of the ramp; stored values, "
                                  f"x {gain:g} for the unit"}
        print(f"wsf-3d {layer}: {layers[layer]['rescale']} ({layers[layer]['basis']})", flush=True)
    out["wsf-3d"] = layers
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
