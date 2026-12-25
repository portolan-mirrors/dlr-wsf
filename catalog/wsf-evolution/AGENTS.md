# Agent guide: World Settlement Footprint (WSF) Evolution 1985-2015

Read the [catalog guide](../AGENTS.md) first: it covers the overlap between
tiles, pixel areas in EPSG:4326, and the other quirks the three collections
share. DLR's statements are quoted with their source.

## This collection

- One item per DLR tile, on the same 2 x 2 degree grid as `wsf-2019`
  (`WSFevolution_v1_<lon>_<lat>`, lower-left corner). The `data` asset is the
  mirrored COG, one `int32` band at about 30 m.
- Values: "Values range between 1985 and 2015 corresponding to the estimated
  year of settlement detection, whereas 0 is no data" (DLR README). A pixel
  settled by year Y is one whose value is between 1985 and Y.
- DLR serves two copies of each tile. This mirror carries the one in the
  per-tile folder (`WSFevolution_v1_<lon>_<lat>/`, written in 2022 by GDAL's
  COG driver), which DLR's own STAC items point at. The copy at the top of
  DLR's folder (2021) has the same pixels in 256 px blocks.
- Each item has a `related` link (with `wsf:upstream_auxiliary: true`) to its
  tile of DLR's Input Data Consistency (IDC) score. It is an upstream auxiliary
  file, not an asset: this mirror does not copy it, and DLR's server sends no
  CORS headers, so a browser cannot read it; Python, R and GDAL can. 31 bands, `IDC_Score_1985` to
  `IDC_Score_2015`. DLR: "Values range from 6 to 1 with: 6) very good; 5)
  good; 4) fair; 3) moderate; 2) low; 1) very low." Use it to judge a year's
  growth before you trust it.
- The item `wsf-evolution-global` holds DLR's global mosaic
  (`WSFevolution_cog.tif`, asset `global`). The collection assets are DLR's
  READMEs for the product and the IDC score.

## Recipes

The tile that holds central Lagos, and its IDC score file:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, assets.data.href AS href,
       list_filter(links, lambda l: l.rel = 'related')[1].href AS idc_href
FROM read_parquet('https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/items.parquet')
WHERE ST_Contains(geometry, ST_Point(3.38, 6.52))
  AND id NOT LIKE '%-global'
ORDER BY id;
```

Pixels first detected in each five-year step over a 0.2 degree box around
central Lagos (pixel counts, not areas):

```python
import duckdb, numpy as np, rasterio
from rasterio.windows import from_bounds
href = duckdb.sql("""SELECT assets.data.href FROM read_parquet(
    'https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/items.parquet')
    WHERE id = 'WSFevolution_v1_2_6'""").fetchall()[0][0]
# The files are public over HTTPS: aws_unsigned keeps a stale AWS profile out of it.
with rasterio.Env(aws_unsigned=True), rasterio.open(href) as src:
    a = src.read(1, window=from_bounds(3.28, 6.42, 3.48, 6.62, src.transform))
years = a[a > 0]
edges = [1985, 1990, 1995, 2000, 2005, 2010, 2016]
counts, _ = np.histogram(years, bins=edges)
print({f'{lo}-{hi - 1}': int(n) for lo, hi, n in zip(edges, edges[1:], counts)})
```

On 2026-12-25 this printed `{'1985-1989': 306314, '1990-1994': 802,
'1995-1999': 1097, '2000-2004': 7627, '2005-2009': 6549, '2010-2015': 7025}`.
The first bin is large because 1985, the first year, holds everything already
settled by then, not only what was built that year.

## Provenance

The state this build used is published at
`https://data.source.coop/portolan-mirrors/dlr-wsf/sync/wsf-evolution.json`.
