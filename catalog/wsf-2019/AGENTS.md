# Agent guide: World Settlement Footprint (WSF) 2019

Read the [catalog guide](../AGENTS.md) first: it covers the overlap between
tiles, pixel areas in EPSG:4326, and the other quirks the three collections
share. DLR's statements are quoted with their source.

## This collection

- One item per DLR tile: 2 x 2 degrees plus a 0.1 degree buffer, named by its
  lower-left corner (`WSF2019_v1_<lon>_<lat>`, DLR README). The `data` asset
  is the mirrored COG, one `uint8` band at 1/11132 degree (about 10 m),
  LZW-compressed with internal overviews.
- Values: "Settlements are associated with value 255; all other pixels are
  associated with value 0" (DLR README). The asset declares them in
  `classification:classes`. The tiles declare no nodata.
- The item `wsf-2019-global` holds DLR's single global mosaic of the same
  grid (`WSF2019_cog.tif`, asset `global`). The collection asset
  `readme-wsf2019` is DLR's README.
- DLR's internal overviews of the mosaic average the mask, so a coarse
  overview pixel holds the settled share times 255, not 0 or 255.

## Recipes

The tiles that cover central Nairobi, with their mirrored COGs:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, assets.data.href AS href
FROM read_parquet('https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/items.parquet')
WHERE ST_Intersects(geometry, ST_MakeEnvelope(36.65, -1.45, 37.10, -1.15))
  AND id NOT LIKE '%-global'
ORDER BY id;
```

The settled area inside that box: a zonal sum of the 255 pixels of tile
WSF2019_v1_36_-2, each weighted by its area at its latitude (a spherical
approximation, 111.32 km per degree of longitude at the equator and 110.574 km
per degree of latitude):

```python
import duckdb, numpy as np, rasterio
from rasterio.windows import from_bounds
href = duckdb.sql("""SELECT assets.data.href FROM read_parquet(
    'https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/items.parquet')
    WHERE id = 'WSF2019_v1_36_-2'""").fetchall()[0][0]
# The files are public over HTTPS: aws_unsigned keeps a stale AWS profile out of it.
with rasterio.Env(aws_unsigned=True), rasterio.open(href) as src:
    win = from_bounds(36.65, -1.45, 37.10, -1.15, src.transform).round_offsets().round_lengths()
    a = src.read(1, window=win)
    t = src.window_transform(win)
lat = t.f + (np.arange(a.shape[0]) + 0.5) * t.e
km2 = abs(t.a) * 111.32 * np.cos(np.radians(lat)) * abs(t.e) * 110.574
settled = float(((a == 255).sum(axis=1) * km2).sum())
print(f'{settled:.1f} km2 settled of {float(km2.sum()) * a.shape[1]:.1f} km2')
```

On 2026-12-25 this printed `339.5 km2 settled of 1661.4 km2`: about a fifth
of the box is settled.

## Provenance

The state this build used (every DLR file, its sha256 and its GeoTIFF header)
is published at
`https://data.source.coop/portolan-mirrors/dlr-wsf/sync/wsf-2019.json`.
