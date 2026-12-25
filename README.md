# DLR World Settlement Footprint (WSF): Portolan mirror

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/dlr-wsf/catalog.json) · [Source repository](https://github.com/portolan-mirrors/dlr-wsf) · [Report a problem](https://github.com/portolan-mirrors/dlr-wsf/issues) · [Hosting repository](https://source.coop/portolan-mirrors/dlr-wsf)

A git-backed [Portolan](https://www.portolan-sdi.org/) catalog of the German
Aerospace Center's (DLR) World Settlement Footprint products, published at
<https://data.source.coop/portolan-mirrors/dlr-wsf/catalog.json>:

| Collection | What DLR says it is |
|---|---|
| `wsf-2019` | A 10 m binary mask of human settlements in 2019, from Sentinel-1 and Sentinel-2 |
| `wsf-evolution` | The year a 30 m pixel was first detected as settled, 1985 to 2015, from Landsat-5 and Landsat-7 |
| `wsf-3d` | Building area, fraction, height and volume at 90 m, from the WSF mask and TanDEM-X |

Each collection has one STAC item per DLR tile, grouped by location, a
stac-geoparquet item index (`items.parquet`), DLR's global mosaic, and a
global overview COG for maps. Tracking issue:
[portolan-data#120](https://github.com/portolan-sdi/portolan-data/issues/120).

## Licence

The data is [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), (c)
DLR, as DLR's dataset pages
([WSF 2019](https://geoservice.dlr.de/web/datasets/wsf_2019),
[WSF Evolution](https://geoservice.dlr.de/web/datasets/wsf_evo),
[WSF 3D](https://geoservice.dlr.de/web/datasets/wsf_3d)) and ISO 19139
records state. Each collection README gives the citation and attribution DLR
asks for. The code in this repository is under the [LICENSE](LICENSE).

## Where the bytes are

DLR's download server serves valid cloud-optimized GeoTIFFs and answers
ranged requests, but it sends no CORS headers, so a browser cannot read them.
This mirror therefore copies the GeoTIFFs, READMEs and DLR's tile thumbnails
byte for byte to Source Cooperative (about 62 GB), next to the catalog, and
records the sha256 of each. Every item also links DLR's originals as `source`
assets (`source`, `thumbnail-source`).

The one exception is the WSF Evolution Input Data Consistency (IDC) score
(5,138 tiles, about 0.6 TB). It is an **upstream auxiliary file, not mirrored**:
each item names it in a `related` link marked `wsf:upstream_auxiliary: true`,
not in an asset. It lives only on DLR's server, which sends no CORS headers,
so a browser cannot read it; Python, R and GDAL can.

## How this mirror stays current

`.github/workflows/sync.yml` runs every Wednesday. It reads DLR's directory
listings and sends a HEAD request only to the files whose listing date moved
(every file on the first run of a month, to catch a file replaced in place).
A new or replaced file is streamed from DLR to the bucket and hashed; a
collection whose global mosaic changed gets a new overview and thumbnail;
the tree is rebuilt, gated, and published (catalog first, state last); and a
second job commits the rebuilt tracked files. A week with no change publishes
nothing. Failures, published changes, and new WSF collections in DLR's own
STAC each open or update an issue. The job uses the organisation's OIDC role
and stores no secret. See [AGENTS.md](AGENTS.md) for the details.

## Layout

| Path | What it is |
|---|---|
| `catalog/` | The published tree. Item JSON, subcatalogs, `items.parquet` and `overview.tif` are generated and git-ignored |
| `tools/upstream.py` | Lists DLR's folders, HEADs files, reads GeoTIFF headers |
| `tools/mirror_data.py` | Streams DLR's files to the bucket and hashes them |
| `tools/build_catalog.py` | Builds the tree from the states and `tools/products.py` |
| `tools/make_overview.py`, `tools/make_thumbnail.py` | The overview COGs and thumbnails |
| `tools/sync.py` | One sync run: detect, copy, rebuild |
| `tools/publish.py`, `tools/publish_state.py` | Upload the catalog, then the state |
| `tests/` | The gates: links, STAC, rashid, the item indexes, the documented queries |

## Build and check

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt 'rashid>=0.5.2,<0.6.0' pyflakes
npm install --global stac-node-validator@2.0.0
export PATH="$PWD/.venv/bin:$PATH"
python tools/build_catalog.py --from-published
CI_LIGHT=1 python tests/run_all.py
```

`--from-published` rebuilds the metadata from the published state, without
the overview COGs or any data, so `CI_LIGHT=1` skips the data hrefs in the
link check (as CI does). After a local sync, which writes the overviews,
run `python tests/run_all.py` without it.

Contact: nissim@radiant.earth.
