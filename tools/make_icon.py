"""Render the catalog icon: WSF 2019 settlement around Delhi, from the overview.

The icon is the 2019 overview's settled share (red, stretched so villages
show) on white, 3 x 3 degrees around Delhi, at 128 x 128 px: a picture of the data,
not anyone's logo.

    python tools/make_icon.py        # writes catalog/icon.png
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.windows import from_bounds

ROOT = Path(__file__).resolve().parent.parent
LON, LAT, HALF, SIZE = 77.2, 28.6, 1.5, 128


def main() -> int:
    with rasterio.open(ROOT / "catalog" / "wsf-2019" / "overview.tif") as src:
        win = from_bounds(LON - HALF, LAT - HALF, LON + HALF, LAT + HALF, src.transform)
        rgba = src.read(window=win, out_shape=(4, SIZE, SIZE),
                        resampling=Resampling.average).astype(np.float32)
    # Undo the overview's alpha (min(255, 96 + 2 x value)) to the settled
    # value, and weight by its square root so sparse villages still show.
    a = rgba[3:4]
    share = np.where(a > 0, np.clip((a - 96) / 2 / 255 * 8, 0, 1), 0)
    alpha = np.sqrt(share)
    img = 255 * (1 - alpha) + np.array([0xD7, 0x30, 0x1F]).reshape(3, 1, 1) * alpha
    Image.fromarray(img.transpose(1, 2, 0).round().astype(np.uint8)).save(
        ROOT / "catalog" / "icon.png", optimize=True)
    print("catalog/icon.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
