# DLR World Settlement Footprint (WSF)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/dlr-wsf/catalog.json) · [Source repository](https://github.com/portolan-mirrors/dlr-wsf) · [Report a problem](https://github.com/portolan-mirrors/dlr-wsf/issues) · [Hosting repository](https://source.coop/portolan-mirrors/dlr-wsf)

A Portolan mirror of the German Aerospace Center's [World Settlement Footprint](https://geoservice.dlr.de/web/datasets/wsf_2019) suite: WSF 2019 (10 m settlement extent), WSF Evolution (30 m, year of settlement 1985-2015) and WSF 3D (90 m building area, fraction, height and volume). One collection per product, one item per DLR tile, with CORS-enabled copies of DLR's cloud-optimized GeoTIFFs, an item index and a global overview per product. CC BY 4.0, (c) DLR. Read the [agent guide](AGENTS.md) before you query.

| Collection | Docs | What DLR says it is |
|---|---|---|
| [World Settlement Footprint (WSF) 2019](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/dlr-wsf/wsf-2019/collection.json) | [README](./wsf-2019/README.md) · [agent guide](./wsf-2019/AGENTS.md) | A 10 m resolution binary mask outlining the extent of human settlements globally derived by means of 2019 multitemporal Sentinel-1 and Sentinel-2 imagery. |
| [World Settlement Footprint (WSF) Evolution 1985-2015](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/dlr-wsf/wsf-evolution/collection.json) | [README](./wsf-evolution/README.md) · [agent guide](./wsf-evolution/AGENTS.md) | A 30m resolution layer outlining the global settlement extent on a yearly basis from 1985 to 2015 derived by means of multitemporal Landsat-5 and Landsat-7 imagery. |
| [World Settlement Footprint (WSF) 3D, 90 m](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/dlr-wsf/wsf-3d/collection.json) | [README](./wsf-3d/README.md) · [agent guide](./wsf-3d/AGENTS.md) | Detailed quantification of the average height, total volume, total area and the fraction of buildings at 90 m resolution at a global scale. |

## Licence

All three products are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) according to DLR's dataset pages and ISO 19139 records; the attribution and citation DLR asks for are in each collection README.

## Provenance

- Producer: German Aerospace Center (DLR), Earth Observation Center (EOC), WSF Team. Original files: [download.geoservice.dlr.de](https://download.geoservice.dlr.de/WSF2019/files/) (the `WSF2019`, `WSF_EVO` and `WSF3D` folders).
- DLR's server serves valid cloud-optimized GeoTIFFs and answers ranged GETs, but sends no CORS headers (measured 2026-12-25), so a browser cannot read them. This mirror therefore hosts byte-for-byte copies of the GeoTIFFs and READMEs on Source Cooperative, which serves CORS, including DLR's tile thumbnails. The one exception is the WSF Evolution IDC score (5,138 tiles, 576 GB), an upstream auxiliary file that is not mirrored: items name it in a `related` link, not an asset, and a browser cannot read it on DLR's server.
- Related: the [GHSL catalog](https://data.source.coop/nlebovits/ghsl/catalog.json), the European Commission's Global Human Settlement Layer, an independent settlement product.
- Maintained at https://github.com/portolan-mirrors/dlr-wsf; a weekly job checks DLR's folders and republishes what changed.
