# World Settlement Footprint (WSF) 2019

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/collection.json) · [Source repository](https://github.com/portolan-mirrors/dlr-wsf) · [Report a problem](https://github.com/portolan-mirrors/dlr-wsf/issues) · [Hosting repository](https://source.coop/portolan-mirrors/dlr-wsf)

DLR's [WSF 2019](https://geoservice.dlr.de/web/datasets/wsf_2019) is a 10 m resolution binary mask outlining the extent of human settlements globally derived by means of 2019 multitemporal Sentinel-1 and Sentinel-2 imagery. One item per DLR tile, grouped by location; each item's GeoTIFF is a byte-for-byte, CORS-enabled copy of DLR's cloud-optimized GeoTIFF, and the original is linked as a `source` asset. The item `wsf-2019-global` carries DLR's global mosaic. `items.parquet` indexes every item, and `overview.tif` is a global overview for maps. Read the [agent guide](AGENTS.md) before you query.

The collection has 5,138 tile items and one global item; this mirror holds 38.1 GB of its files.

## Quickstart

The tile that covers Dhaka, from the item index (DuckDB with the spatial extension):

```sql
INSTALL spatial; LOAD spatial;
SELECT id, assets."data".href AS href
FROM read_parquet('https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/items.parquet')
WHERE ST_Contains(geometry, ST_Point(90.4, 23.8)) AND id NOT LIKE '%-global';
```

Open the href with GDAL, rasterio or a COG viewer; the [agent guide](AGENTS.md) has worked recipes and the quirks to know first.

## Licence and citation

[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), as DLR's [dataset page](https://geoservice.dlr.de/web/datasets/wsf_2019) and its [ISO 19139 record](https://geoservice.dlr.de/catalogue/srv/api/records/cbc6cb05-1245-41f9-a866-051119441187/formatters/xml) state. Attribution, as DLR gives it: "Copyright DLR (2021)". DLR's records add: "DLR not liable for damage resulting from use."

Cite: German Aerospace Center. (2023). World Settlement Footprint (WSF) 2019 - Sentinel-1/2 - Global [Dataset]. German Aerospace Center (DLR). https://doi.org/10.15489/TWG5XSNQUW84

DLR's [DOI landing page](https://doi.org/10.15489/twg5xsnquw84) suggests this data citation: "Data: WSF data ©DLR [year of acquisition] All rights reserved. https://doi.org/10.15489/twg5xsnquw84". Its "All rights reserved" conflicts with the CC BY 4.0 licence on the same page; this mirror follows the licence.

DLR's references for the product:

- Marconcini, M., Metz-Marconcini, A., Esch, T., Gorelick, N. (2021). Understanding Current Trends in Global Urbanisation - The World Settlement Footprint suite. GI_Forum, 1, 33-38. https://doi.org/10.1553/giscience2021_01_s33

## What DLR says

> Based on the hypothesis that settlements generally show a more stable behavior with respect to most land-cover classes, temporal statistics are calculated for both S1- and S2-based indices [...] binary classification based on Random Forest is applied and, finally, a dedicated post-processing is performed where ancillary datasets are employed to further reduce omission and commission errors. [...] the whole classification process has been entirely carried out within the Google Earth Engine platform. To assess the high accuracy and reliability of the WSF2019, two independent crowd-sourcing-based validation exercises have been carried out with the support of Google and Mapswipe, respectively, where overall 1M reference labels have been collected

Tiling (DLR README): GeoTIFF files (EPSG4326 projection) each one referring to a portion of 2x2 degree size (~222x222km on the ground) with an extra buffer of 0.1 degree to avoid any discontinuity between neighbour tiles. Each tile is identified by the lower-left corner coordinates specified in the file name.

Values (DLR README): Settlements are associated with value 255; all other pixels are associated with value 0.

## Files

| Asset | What it is |
|---|---|
| [`items`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/items.parquet) | Item index (stac-geoparquet) |
| [`style`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/styles/default.json) | Global overview over a grey basemap |
| [`overview`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/overview.tif) | Global overview, 0.011499 degree, built by this mirror |
| [`thumbnail`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/thumbnail.png) | Thumbnail |
| [`readme-wsf2019`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/data/WSF2019_README.txt) | DLR WSF2019_README.txt (copied) |

The item [`wsf-2019-global`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/wsf-2019-global/wsf-2019-global.json) holds DLR's global mosaic (mirrored, with DLR's original as a `source` asset).

Every item lists its own files: the mirrored COG (`data` role), DLR's original (`source` role, same checksum), and DLR's thumbnail, mirrored (`thumbnail`) with its original (`thumbnail-source`, `source` role).

## Provenance

- Source: [WSF 2019 on the DLR EOC Geoservice](https://geoservice.dlr.de/web/datasets/wsf_2019), files from [https://download.geoservice.dlr.de/WSF2019/files/](https://download.geoservice.dlr.de/WSF2019/files/).
- The GeoTIFFs and READMEs here are byte-for-byte copies of DLR's, with the sha256 of the streamed bytes; the [catalog README](../README.md#provenance) says why they are copied.
- The tree, the item index and the overview are rebuilt by [tools/](https://github.com/portolan-mirrors/dlr-wsf/tree/main/tools); `updated` in collection.json is the time of the last sync that changed something, and `wsf:source_updated` the newest Last-Modified among DLR's files.

Questions about the data: mattia.marconcini@dlr.de (DLR). Questions about this mirror: nissim@radiant.earth, or open an issue in the repository.
