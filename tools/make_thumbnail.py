"""Render a framed 3:2 PNG thumbnail of one collection's overview.

The frame is a region at 1024 x 683 px in Web Mercator, over the Esri World
Light Gray canvas, with the RGBA overview composited on top (nearest
neighbour). Each collection has its own region (FRAMES), so sibling cards
differ. The render fails, keeping the previous thumbnail, when less than
MIN_COVER of the frame is painted.

    python tools/make_thumbnail.py wsf-2019 wsf-evolution wsf-3d
"""
from __future__ import annotations

import hashlib
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import upstream  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
W, H = 1024, 683
R = 6378137.0
BASEMAP = """<GDAL_WMS><Service name="TMS"><ServerUrl>https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/${z}/${y}/${x}</ServerUrl></Service>
<DataWindow><UpperLeftX>-20037508.34</UpperLeftX><UpperLeftY>20037508.34</UpperLeftY><LowerRightX>20037508.34</LowerRightX><LowerRightY>-20037508.34</LowerRightY><TileLevel>15</TileLevel><TileCountX>1</TileCountX><TileCountY>1</TileCountY><YOrigin>top</YOrigin></DataWindow>
<Projection>EPSG:3857</Projection><BlockSizeX>256</BlockSizeX><BlockSizeY>256</BlockSizeY><BandsCount>3</BandsCount></GDAL_WMS>"""
# collection: (centre lon, centre lat, frame width in degrees, place)
FRAMES = {
    "wsf-2019": (79.0, 26.5, 14.0, "the Ganges plain, northern India"),
    "wsf-evolution": (113.4, 22.9, 3.0, "the Pearl River Delta, China"),
    "wsf-3d": (6.0, 51.4, 5.0, "the Netherlands, Belgium and the Ruhr"),
}
MIN_COVER = 0.05


def merc(lon: float, lat: float) -> tuple[float, float]:
    return R * math.radians(lon), R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def bounds(lon: float, lat: float, width: float) -> list[float]:
    cx, cy = merc(lon, lat)
    half_w = R * math.radians(width) / 2
    half_h = half_w * H / W
    return [cx - half_w, cy - half_h, cx + half_w, cy + half_h]


def warp(path: str, b: list[float], alg: str, tmp: Path) -> np.ndarray:
    """Warp ``path`` into the frame with gdalwarp: (bands, H, W) in EPSG:3857."""
    out = tmp / f"{Path(path).stem}-frame.tif"
    subprocess.run(["gdalwarp", "-q", "-overwrite", "--config", "GDAL_ENABLE_WMS_CACHE", "NO",
                    "-t_srs", "EPSG:3857",
                    "-te", *map(str, b), "-ts", str(W), str(H), "-r", alg,
                    path, str(out)], check=True)
    with rasterio.open(out) as ds:
        return ds.read()


def render(collection: str) -> float:
    cdir = ROOT / "catalog" / collection
    lon, lat, width, place = FRAMES[collection]
    b = bounds(lon, lat, width)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        wms = tmp / "basemap.xml"
        wms.write_text(BASEMAP)
        base = warp(str(wms), b, "bilinear", tmp).transpose(1, 2, 0).astype(np.float32)
        rgba = warp(str(cdir / "overview.tif"), b, "near", tmp).transpose(1, 2, 0)
    rgba = rgba.astype(np.float32)
    alpha = rgba[..., 3:4] / 255
    img = base[..., :3] * (1 - alpha) + rgba[..., :3] * alpha
    cover = float((alpha[..., 0] > 0).mean())
    if cover < MIN_COVER:
        raise SystemExit(f"{collection}: only {cover:.1%} of the frame is painted; "
                         "keeping the previous thumbnail")
    Image.fromarray(img.round().astype(np.uint8)).save(cdir / "thumbnail.png", optimize=True)
    path = upstream.STATE / f"{collection}.json"
    state = upstream.load(path)
    state["thumbnail_note"] = (f"{place}: the collection's global overview over Esri World "
                               "Light Gray. Rendered by tools/make_thumbnail.py.")
    # The overview this thumbnail shows: sync.py re-renders when it moves.
    state["thumbnail_of"] = state["overview"]["sha256"]
    state["thumbnail_sha256"] = hashlib.sha256((cdir / "thumbnail.png").read_bytes()).hexdigest()
    upstream.write_json(path, state)
    print(f"{collection}: {place}, {cover:.0%} painted")
    return cover


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        render(arg)
