# World Settlement Footprint (WSF) Evolution 1985-2015

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/collection.json) · [Source repository](https://github.com/portolan-mirrors/dlr-wsf) · [Report a problem](https://github.com/portolan-mirrors/dlr-wsf/issues) · [Hosting repository](https://source.coop/portolan-mirrors/dlr-wsf)

DLR's [WSF Evolution](https://geoservice.dlr.de/web/datasets/wsf_evo) is a 30m resolution layer outlining the global settlement extent on a yearly basis from 1985 to 2015 derived by means of multitemporal Landsat-5 and Landsat-7 imagery. One item per DLR tile, grouped by location; each item's GeoTIFF is a byte-for-byte, CORS-enabled copy of DLR's cloud-optimized GeoTIFF, and the original is linked as a `source` asset. Each item also has an upstream auxiliary link (not an asset) to DLR's Input Data Consistency (IDC) score of its tile, which rates the Landsat input of each year. The IDC score is not mirrored and stays on DLR's server, which sends no CORS headers, so a browser cannot read it. The item `wsf-evolution-global` carries DLR's global mosaic. `items.parquet` indexes every item, and `overview.tif` is a global overview for maps. Read the [agent guide](AGENTS.md) before you query.

The collection has 5,138 tile items and one global item; this mirror holds 11.9 GB of its files.

## Quickstart

The tile that covers Cairo, from the item index (DuckDB with the spatial extension):

```sql
INSTALL spatial; LOAD spatial;
SELECT id, assets."data".href AS href
FROM read_parquet('https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/items.parquet')
WHERE ST_Contains(geometry, ST_Point(31.24, 30.04)) AND id NOT LIKE '%-global';
```

Open the href with GDAL, rasterio or a COG viewer; the [agent guide](AGENTS.md) has worked recipes and the quirks to know first.

## Licence and citation

[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), as DLR's [dataset page](https://geoservice.dlr.de/web/datasets/wsf_evo) and its [ISO 19139 record](https://geoservice.dlr.de/catalogue/srv/api/records/42a7aba1-bb5f-4eb6-9244-5b64ee6a5f81/formatters/xml) state. Attribution, as DLR gives it: "© 2024 DLR". DLR's records add: "DLR not liable for damage resulting from use."

Cite: Marconcini, M., Metz-Marconcini, A., Esch, T., Gorelick, N. (2021). Understanding Current Trends in Global Urbanisation - The World Settlement Footprint suite. GI_Forum, 1, 33-38. https://doi.org/10.1553/giscience2021_01_s33

DLR's references for the product:

- Marconcini, M., Metz-Marconcini, A., Esch, T., Gorelick, N. (2021). Understanding Current Trends in Global Urbanisation - The World Settlement Footprint suite. GI_Forum, 1, 33-38. https://doi.org/10.1553/giscience2021_01_s33
- Marconcini, M., Metz-Marconcini, A., Üreyen, S. et al. Outlining where humans live, the World Settlement Footprint 2015. Sci Data 7, 242 (2020). https://doi.org/10.1038/s41597-020-00580-5

## What DLR says

> Based on the assumption that settlement growth occurred over time, all pixels categorized as non-settlement in the WSF2015 (Marconcini et al., 2020) are excluded a priori from the analysis. Next, for each target year in the past, all available Landsat-5/7 scenes acquired over the given area of interest are gathered and key temporal statistics [...] are then extracted for different spectral indices. [...] It is worth noting that past Landsat-5/7 availability considerably varies across the world and over time. Independently from the implemented approach, this might then result in a lower quality of the final product where few/no scenes have been collected. Accordingly, to provide the users with a suitable and intuitive measure that accounts for the goodness of the Landsat imagery, we conceived the Input Data Consistency (IDC) score, which ranges from 6 to 1 with: 6) very good; 5) good; 4) fair; 3) moderate; 2) low; 1) very low

Tiling (DLR README): GeoTIFF files (EPSG4326 projection) each one referring to a portion of 2x2 degree size (~222x222km on the ground) with an extra buffer of 0.1 degree to avoid any discontinuity between neighbour tiles. Each tile is identified by the lower-left corner coordinates specified in the file name.

Values (DLR README): Values range between 1985 and 2015 corresponding to the estimated year of settlement detection, whereas 0 is no data.

## Files

| Asset | What it is |
|---|---|
| [`items`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/items.parquet) | Item index (stac-geoparquet) |
| [`style`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/styles/default.json) | Global overview over a grey basemap |
| [`overview`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/overview.tif) | Global overview, 0.008624 degree, built by this mirror |
| [`thumbnail`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/thumbnail.png) | Thumbnail |
| [`readme-idcscore`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/data/idcscore/IDCScore_README.txt) | DLR IDCScore_README.txt (copied) |
| [`readme-wsfevolution`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/data/WSFevolution_README.txt) | DLR WSFevolution_README.txt (copied) |

The item [`wsf-evolution-global`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/wsf-evolution-global/wsf-evolution-global.json) holds DLR's global mosaic (mirrored, with DLR's original as a `source` asset).

Every item lists its own files: the mirrored COG (`data` role), DLR's original (`source` role, same checksum), and DLR's thumbnail, mirrored (`thumbnail`) with its original (`thumbnail-source`, `source` role).

## Provenance

- Source: [WSF Evolution on the DLR EOC Geoservice](https://geoservice.dlr.de/web/datasets/wsf_evo), files from [https://download.geoservice.dlr.de/WSF_EVO/files/](https://download.geoservice.dlr.de/WSF_EVO/files/).
- The GeoTIFFs and READMEs here are byte-for-byte copies of DLR's, with the sha256 of the streamed bytes; the [catalog README](../README.md#provenance) says why they are copied.
- The tree, the item index and the overview are rebuilt by [tools/](https://github.com/portolan-mirrors/dlr-wsf/tree/main/tools); `updated` in collection.json is the time of the last sync that changed something, and `wsf:source_updated` the newest Last-Modified among DLR's files.
- The IDC score (5,138 tiles, 576 GB) is an upstream auxiliary file: it is not mirrored and lives only on DLR's server, named by a `related` link (with `wsf:upstream_auxiliary: true`) on each item, not by an asset. DLR's server is range-readable but sends no CORS headers, so a browser cannot read it; read it from Python, R or GDAL. Its bands are `IDC_Score_1985` to `IDC_Score_2015`; DLR: "Values range from 6 to 1 with: 6) very good; 5) good; 4) fair; 3) moderate; 2) low; 1) very low."
- DLR keeps two copies of each Evolution tile: one at the top of the folder (2021) and one in a per-tile folder (2022, written by GDAL's COG driver, the copy DLR's own STAC items point at). Their pixels match; this mirror carries the 2022 copy.

Questions about the data: mattia.marconcini@dlr.de (DLR). Questions about this mirror: nissim@radiant.earth, or open an issue in the repository.
