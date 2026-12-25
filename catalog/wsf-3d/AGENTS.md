# Agent guide: World Settlement Footprint (WSF) 3D, 90 m

Read the [catalog guide](../AGENTS.md) first: it covers pixel areas in
EPSG:4326 and the other quirks the three collections share. DLR's statements
are quoted with their source.

## This collection

- One item per tile of DLR's `tiles/` folder, 1 x 1 degree, named by its
  upper-left and lower-right corners: item `e009_n48_e010_n47` holds DLR's
  `WSF3D_V02_e009_n48_e010_n47_<Layer>.tif` files. The
  folder holds only some tiles of the world; count them in `items.parquet`.
  The item `wsf-3d-global` holds the four global mosaics
  (`global-building-area`, `global-building-fraction`,
  `global-building-height`, `global-building-volume`), which cover everything.
- Layers, from DLR's READMEs: "The building area is provided in square meter";
  "The building fraction shows 1-% steps with values ranging from 0 to 100";
  "The building height is provided in meter with a gain factor of 0.1 for
  storage optimization (Int16)"; "The building volume is provided in cubic
  meter". Area and volume are `int32` (nodata -32767), fraction `uint8`
  (nodata 255), height `int16` (nodata -32767, `raster:scale` 0.1), in every
  tile and mosaic (their GeoTIFF headers).
- "The latitude resolution is decreased in multiple steps when moving towards
  the poles" (DLR README): the pixel width in degrees differs between tiles.
  Read `proj:transform` per asset.
- Time: "The WSF-IMP input data was collected between 2017 and 2019, while the
  TDX-DEM data was collected between 2011 and 2013. Hence, for settlement
  areas constructed after 2012, no height information is available in the
  TDX-DEM." (DLR `temporalextent.txt`)

## Recipes

The tiles in the item index, with their height COGs, over southern Germany:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, assets."building-height".href AS height
FROM read_parquet('https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/items.parquet')
WHERE ST_Intersects(geometry, ST_MakeEnvelope(7.5, 47.3, 13.8, 50.5))
  AND id NOT LIKE '%-global'
ORDER BY id;
```

Total building volume and the mean building height (over cells with buildings)
of tile e009_n48_e010_n47:

```python
import duckdb, numpy as np, rasterio
vol_href, hgt_href = duckdb.sql("""SELECT assets."building-volume".href,
    assets."building-height".href FROM read_parquet(
    'https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/items.parquet')
    WHERE id = 'e009_n48_e010_n47'""").fetchall()[0]
# The files are public over HTTPS: aws_unsigned keeps a stale AWS profile out of it.
with rasterio.Env(aws_unsigned=True), rasterio.open(vol_href) as v, \
        rasterio.open(hgt_href) as h:
    vol = v.read(1, masked=True)
    hgt = h.read(1, masked=True) * h.scales[0]
print(f'volume {float(vol.sum()) / 1e9:.2f} km3, mean height {float(hgt[hgt > 0].mean()):.1f} m')
```

On 2026-12-25 this printed `volume 0.75 km3, mean height 4.5 m`. The files
also carry the gain as GDAL's scale (`h.scales[0]` is 0.1).

## Provenance

The state this build used is published at
`https://data.source.coop/portolan-mirrors/dlr-wsf/sync/wsf-3d.json`.
