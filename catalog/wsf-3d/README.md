# World Settlement Footprint (WSF) 3D, 90 m

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/collection.json) · [Source repository](https://github.com/portolan-mirrors/dlr-wsf) · [Report a problem](https://github.com/portolan-mirrors/dlr-wsf/issues) · [Hosting repository](https://source.coop/portolan-mirrors/dlr-wsf)

DLR's [WSF 3D](https://geoservice.dlr.de/web/datasets/wsf_3d) is detailed quantification of the average height, total volume, total area and the fraction of buildings at 90 m resolution at a global scale. One item per DLR tile, grouped by location; each item's GeoTIFF is a byte-for-byte, CORS-enabled copy of DLR's cloud-optimized GeoTIFF, and the original is linked as a `source` asset. DLR's `tiles/` folder holds only some 1 x 1 degree tiles; the four global mosaics, on the item `wsf-3d-global`, cover the world. `items.parquet` indexes every item, and `overview.tif` is a global overview for maps. Read the [agent guide](AGENTS.md) before you query.

The collection has 453 tile items and one global item; this mirror holds 11.9 GB of its files.

## Quickstart

The tile that covers Lake Constance, from the item index (DuckDB with the spatial extension):

```sql
INSTALL spatial; LOAD spatial;
SELECT id, assets."building-height".href AS href
FROM read_parquet('https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/items.parquet')
WHERE ST_Contains(geometry, ST_Point(9.5, 47.6)) AND id NOT LIKE '%-global';
```

Open the href with GDAL, rasterio or a COG viewer; the [agent guide](AGENTS.md) has worked recipes and the quirks to know first.

## Licence and citation

[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), as DLR's [dataset page](https://geoservice.dlr.de/web/datasets/wsf_3d) and its [ISO 19139 record](https://geoservice.dlr.de/catalogue/srv/api/records/5d125fc9-7cf6-45a7-901a-3cdba013dad0/formatters/xml) state. Attribution, as DLR gives it: "Copyright DLR (year of production)". DLR's records add: "DLR not liable for damage resulting from use."

Cite: Esch, T., Brzoska, E., Dech, S., Leutner, B., Palacios-Lopez, D., Metz-Marconcini, A., Marconcini, M., Roth, A., & Zeidler, J. (2022). World Settlement Footprint 3D - A first three-dimensional survey of the global building stock. Remote Sensing of Environment, 270, 112877. https://doi.org/10.1016/j.rse.2021.112877

DLR's references for the product:

- Esch, T., Brzoska, E., Dech, S., Leutner, B., Palacios-Lopez, D., Metz-Marconcini, A., Marconcini, M., Roth, A., & Zeidler, J. (2022). World Settlement Footprint 3D - A first three-dimensional survey of the global building stock. Remote Sensing of Environment, 270, 112877. https://doi.org/10.1016/j.rse.2021.112877
- Esch, T.; Zeidler, J.; Palacios-Lopez, D.; Marconcini, M.; Roth, A.; Mönks, M.; Leutner, B.; Brzoska, E.; Metz-Marconcini, A.; Bachofer, F.; Loekken, S.; Dech, S. Towards a Large-Scale 3D Modeling of the Built Environment-Joint Analysis of TanDEM-X, Sentinel-2 and Open Street Map Data. Remote Sens. 2020, 12, 2391. https://doi.org/10.3390/rs12152391

## What DLR says

> It is generated using a modified version of the World Settlement Footprint human settlements mask derived from Sentinel-1 and Sentinel-2 satellite imagery in combination with digital elevation data and radar imagery collected by the TanDEM-X mission. [...] In addition, global height information on skyscrapers and high-rise buildings provided by the Emporis database is integrated into the processing framework [...] A comprehensive validation campaign has been performed to assess the accuracy of the dataset quantitatively by using VHR 3D building models from 19 globally distributed regions (~86,000 km2) as reference data.

Tiling (DLR README): LZW-compressed GeoTIFF files, with each file covering an area of 1 * 1 ° geographical lat/lon at a geometric resolution of 2.8 arcsec (~90 m at the equator). The latitude resolution is decreased in multiple steps when moving towards the poles to compensate for the reduced circumference of the Earth.

Time (DLR `temporalextent.txt`): The WSF-IMP input data was collected between 2017 and 2019, while the TDX-DEM data was collected between 2011 and 2013. Hence, for settlement areas constructed after 2012, no height information is available in the TDX-DEM. It is important to note that the reported accuracies already include the loss of precision due to this effect.

Layers (DLR READMEs):

- **Building area** (m^2): The building area is provided in square meter.
- **Building fraction** (%): The building fraction shows 1-% steps with values ranging from 0 to 100.
- **Building height** (m): The building height is provided in meter with a gain factor of 0.1 for storage optimization (Int16).
- **Building volume** (m^3): The building volume is provided in cubic meter.

## Files

| Asset | What it is |
|---|---|
| [`items`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/items.parquet) | Item index (stac-geoparquet) |
| [`style`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/styles/default.json) | Global overview over a grey basemap |
| [`overview`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/overview.tif) | Global overview, 0.012445 degree, built by this mirror |
| [`thumbnail`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/thumbnail.png) | Thumbnail |
| [`readme-buildingarea`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/data/READMEs/README_BuildingArea.txt) | DLR README_BuildingArea.txt (copied) |
| [`readme-buildingfraction`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/data/READMEs/README_BuildingFraction.txt) | DLR README_BuildingFraction.txt (copied) |
| [`readme-buildingheight`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/data/READMEs/README_BuildingHeight.txt) | DLR README_BuildingHeight.txt (copied) |
| [`readme-buildingvolume`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/data/READMEs/README_BuildingVolume.txt) | DLR README_BuildingVolume.txt (copied) |
| [`readme-temporalextent`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/data/READMEs/temporalextent.txt) | DLR temporalextent.txt (copied) |

The item [`wsf-3d-global`](https://data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/wsf-3d-global/wsf-3d-global.json) holds DLR's global mosaics, one COG per layer (mirrored, with DLR's original as a `source` asset).

Every item lists its own files: the mirrored COG (`data` role), DLR's original (`source` role, same checksum), and DLR's thumbnail, mirrored (`thumbnail`) with its original (`thumbnail-source`, `source` role).

## Provenance

- Source: [WSF 3D on the DLR EOC Geoservice](https://geoservice.dlr.de/web/datasets/wsf_3d), files from [https://download.geoservice.dlr.de/WSF3D/files/](https://download.geoservice.dlr.de/WSF3D/files/).
- The GeoTIFFs and READMEs here are byte-for-byte copies of DLR's, with the sha256 of the streamed bytes; the [catalog README](../README.md#provenance) says why they are copied.
- The tree, the item index and the overview are rebuilt by [tools/](https://github.com/portolan-mirrors/dlr-wsf/tree/main/tools); `updated` in collection.json is the time of the last sync that changed something, and `wsf:source_updated` the newest Last-Modified among DLR's files.

Questions about the data: wsf3d@dlr.de (DLR). Questions about this mirror: nissim@radiant.earth, or open an issue in the repository.
