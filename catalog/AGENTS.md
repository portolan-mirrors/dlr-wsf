# Agent guide: DLR World Settlement Footprint (WSF)

Guidance for AI agents and automated clients working with this catalog.

**One rule survives every edit to this file.** Every claim here is either quoted
from a source or measured from the data. If you cannot point at where a fact
came from, it does not belong in this file.

## What this catalog holds

The root is `https://data.source.coop/portolan-mirrors/dlr-wsf/catalog.json`.
It holds three collections, one per DLR product:

| Collection | Item asset keys | Values (DLR's READMEs) |
|---|---|---|
| [`wsf-2019`](wsf-2019/AGENTS.md) | `data`, `source`, `thumbnail`, `thumbnail-source` | 255 settlement, 0 everything else |
| [`wsf-evolution`](wsf-evolution/AGENTS.md) | `data`, `source`, `thumbnail`, `thumbnail-source` | 1985 to 2015, the estimated year of settlement detection; 0 is no data |
| [`wsf-3d`](wsf-3d/AGENTS.md) | `building-area`, `building-fraction`, `building-height`, `building-volume`, each with a `-source`, `thumbnail` and `thumbnail-source` | m², %, m (stored x 10 as Int16), m³ |

Each collection has an item per DLR tile, one more item, `<collection>-global`,
for DLR's global mosaic (asset `global`, or `global-building-*` in `wsf-3d`),
a stac-geoparquet item index at `<collection>/items.parquet` with a row for
every item, and `overview.tif`, an RGBA picture for maps. The subcatalogs (`n30e000/n38e016/...`) only group items by
location: query `items.parquet` instead of crawling them.

## How to read it

Find the tiles of an area in the item index, then read windows of their COGs.
Every `data` href is on `data.source.coop`, which serves CORS and range
requests, so DuckDB, GDAL, rasterio and browsers all read it:

```sql
INSTALL spatial; LOAD spatial;
SELECT collection, count(*) FILTER (WHERE id NOT LIKE '%-global') AS tiles,
       count(*) FILTER (WHERE id LIKE '%-global') AS mosaic_items
FROM read_parquet([
  'https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/items.parquet',
  'https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/items.parquet',
  'https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/items.parquet'
], union_by_name = true)
GROUP BY collection
ORDER BY collection;
```

Each collection guide has a worked area query and a pixel recipe. Leave the
`-global` row out of a tile query (`id NOT LIKE '%-global'`): its geometry is
the world and its asset keys differ from a tile's.

## Join keys

- `wsf-2019` and `wsf-evolution` use the same 2 x 2 degree tiles, named by
  their lower-left corner (DLR README): `WSF2019_v1_12_18` and
  `WSFevolution_v1_12_18` cover the same ground. Join on `wsf:tile` after
  stripping the prefix, or on `geometry`.
- `wsf-3d` tiles are 1 x 1 degree, named by their upper-left and lower-right
  corners (item `e000_n15_e001_n14`, DLR files `WSF3D_V02_e000_n15_e001_n14_*`). They do not share a key with the
  other two: join on geometry.
- The root links the [GHSL catalog](https://data.source.coop/nlebovits/ghsl/catalog.json)
  (`rel: related`), the European Commission's independent settlement layers.
  Nothing in this catalog keys into it.

## Quirks that produce silently wrong answers

- **Tiles overlap.** DLR's 2 x 2 degree tiles carry "an extra buffer of 0.1
  degree to avoid any discontinuity between neighbour tiles" (DLR README). A
  sum over several tiles counts the overlap twice: clip each tile to its own
  2 x 2 degrees (its lower-left corner is in the name), or read the global
  mosaic instead.
- **Pixels are degrees, not metres.** Everything is EPSG:4326. A pixel's area
  shrinks with the cosine of the latitude; multiply by it before you add up
  areas (the `wsf-2019` guide shows how).
- **WSF 3D widens its pixels towards the poles.** DLR: "The latitude
  resolution is decreased in multiple steps when moving towards the poles". Read
  each tile's `proj:transform`; the pixel width is not the same in every tile.
- **WSF 3D height is scaled.** "The building height is provided in meter with
  a gain factor of 0.1" (DLR README): divide the stored value by 10. The asset
  carries `raster:scale` 0.1.
- **WSF 3D `tiles/` is partial.** DLR's tile folder holds only some 1 x 1
  degree tiles; the four global mosaics cover the world. Count the items with
  the query above before you assume a tile exists.
- **DLR's originals have no CORS.** The `source` and `thumbnail-source` assets
  and the IDC score links (upstream auxiliary, not mirrored)
  point at `download.geoservice.dlr.de`, which a browser cannot read. Use them
  from Python, R or GDAL, and stay slow: DLR answers HTTP 429 to a client that
  sends too much.
- **The overviews are pictures.** `overview.tif` holds colours, not data
  values. Use the tiles or the mosaics for analysis.

## Structure

Structural links are relative. The root carries an absolute `self` link.
Item rows in `items.parquet` carry absolute links, including `self`.
