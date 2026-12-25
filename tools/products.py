"""What DLR says about each product, with where it says it.

Every sentence here is quoted or closely paraphrased from DLR's own pages,
READMEs or ISO 19139 records (URLs beside each entry), and nothing is
measured: counts and sizes come from the state at build time. The generator
(tools/build_catalog.py) turns this into collection.json and the READMEs.
"""
from __future__ import annotations

LICENSE = "CC-BY-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
LICENSE_TITLE = "Creative Commons Attribution 4.0 International"
DLR_TERMS = "https://geoservice.dlr.de/web/terms"
# The ISO 19139 records' useLimitation, verbatim (English half).
USE_LIMITATION = "DLR not liable for damage resulting from use."

GI_FORUM = ("Marconcini, M., Metz-Marconcini, A., Esch, T., Gorelick, N. (2021). "
            "Understanding Current Trends in Global Urbanisation - The World Settlement "
            "Footprint suite. GI_Forum, 1, 33-38. https://doi.org/10.1553/giscience2021_01_s33")
GI_FORUM_DOI = "10.1553/giscience2021_01_s33"
WSF2015_PAPER = ("Marconcini, M., Metz-Marconcini, A., Üreyen, S. et al. Outlining where "
                 "humans live, the World Settlement Footprint 2015. Sci Data 7, 242 (2020). "
                 "https://doi.org/10.1038/s41597-020-00580-5")
WSF3D_PAPER = ("Esch, T., Brzoska, E., Dech, S., Leutner, B., Palacios-Lopez, D., "
               "Metz-Marconcini, A., Marconcini, M., Roth, A., & Zeidler, J. (2022). World "
               "Settlement Footprint 3D - A first three-dimensional survey of the global "
               "building stock. Remote Sensing of Environment, 270, 112877. "
               "https://doi.org/10.1016/j.rse.2021.112877")
WSF3D_PAPER_DOI = "10.1016/j.rse.2021.112877"
WSF3D_2020 = ("Esch, T.; Zeidler, J.; Palacios-Lopez, D.; Marconcini, M.; Roth, A.; Mönks, M.; "
              "Leutner, B.; Brzoska, E.; Metz-Marconcini, A.; Bachofer, F.; Loekken, S.; "
              "Dech, S. Towards a Large-Scale 3D Modeling of the Built Environment-Joint "
              "Analysis of TanDEM-X, Sentinel-2 and Open Street Map Data. Remote Sens. 2020, "
              "12, 2391. https://doi.org/10.3390/rs12152391")

PRODUCER = {
    "name": "German Aerospace Center (DLR), Earth Observation Center (EOC), WSF Team",
    "roles": ["producer", "processor", "licensor"],
    "url": "https://www.dlr.de/en/eoc",
    "description": ("DLR's dataset pages name the WSF Team at DLR/EOC Land Surface Dynamics as "
                    "producer and processor; the ISO 19139 records give the copyright as DLR "
                    "and the licence as CC BY 4.0. DLR serves the original files on "
                    "download.geoservice.dlr.de, and STAC, WMS and CSW services at "
                    "https://geoservice.dlr.de/web/."),
}
HOST = {
    "name": "Portolan Mirrors",
    "roles": ["host"],
    "url": "https://source.coop/portolan-mirrors/dlr-wsf",
    "email": "nissim@radiant.earth",
    "description": ("Hosts this catalog and byte-for-byte copies of DLR's GeoTIFFs on Source "
                    "Cooperative, because DLR's server sends no CORS headers. Metadata is "
                    "maintained at https://github.com/portolan-mirrors/dlr-wsf."),
}

PRODUCTS = {
    "wsf-2019": {
        "title": "World Settlement Footprint (WSF) 2019",
        "short": "WSF 2019",
        "dlr_dir": "WSF2019/files/",
        "page": "https://geoservice.dlr.de/web/datasets/wsf_2019",
        "dlr_stac": "https://geoservice.dlr.de/eoc/ogc/stac/v1/collections/WSF_2019",
        "iso": "https://geoservice.dlr.de/catalogue/srv/api/records/"
               "cbc6cb05-1245-41f9-a866-051119441187/formatters/xml",
        "released": "2021-11-01",
        "start": "2019-01-01T00:00:00Z",
        "end": "2019-12-31T23:59:59Z",
        "doi": "10.15489/twg5xsnquw84",
        "citation": ("German Aerospace Center. (2023). World Settlement Footprint (WSF) 2019 - "
                     "Sentinel-1/2 - Global [Dataset]. German Aerospace Center (DLR). "
                     "https://doi.org/10.15489/TWG5XSNQUW84"),
        # https://geoservice.dlr.de/data-assets/twg5xsnquw84.html, "Suggested Data Citation".
        "dlr_suggested_citation": ("Data: WSF data ©DLR [year of acquisition] All rights "
                                   "reserved. https://doi.org/10.15489/twg5xsnquw84"),
        # ISO 19139 record, otherConstraints "quelle".
        "attribution": "Copyright DLR (2021)",
        "publications": [(GI_FORUM, GI_FORUM_DOI)],
        "contact": "mattia.marconcini@dlr.de",
        "summary": ("a 10 m resolution binary mask outlining the extent of human settlements "
                    "globally derived by means of 2019 multitemporal Sentinel-1 and Sentinel-2 "
                    "imagery"),
        "method": ("Based on the hypothesis that settlements generally show a more stable "
                   "behavior with respect to most land-cover classes, temporal statistics are "
                   "calculated for both S1- and S2-based indices [...] binary classification "
                   "based on Random Forest is applied and, finally, a dedicated post-processing "
                   "is performed where ancillary datasets are employed to further reduce "
                   "omission and commission errors. [...] the whole classification process has "
                   "been entirely carried out within the Google Earth Engine platform. To assess "
                   "the high accuracy and reliability of the WSF2019, two independent "
                   "crowd-sourcing-based validation exercises have been carried out with the "
                   "support of Google and Mapswipe, respectively, where overall 1M reference "
                   "labels have been collected"),
        "values": "Settlements are associated with value 255; all other pixels are associated "
                  "with value 0.",
        "tiling": ("GeoTIFF files (EPSG4326 projection) each one referring to a portion of 2x2 "
                   "degree size (~222x222km on the ground) with an extra buffer of 0.1 degree to "
                   "avoid any discontinuity between neighbour tiles. Each tile is identified by "
                   "the lower-left corner coordinates specified in the file name"),
        "keywords": ["settlement", "urbanization", "built-up", "human settlements", "WSF",
                     "World Settlement Footprint", "DLR", "Sentinel-1", "Sentinel-2",
                     "Copernicus", "10 m", "global", "2019"],
        "classes": [
            {"value": 255, "name": "settlement", "title": "Settlement",
             "color_hint": "D7301F", "description": "Settlements (DLR README: value 255)."},
            {"value": 0, "name": "non_settlement", "title": "Not settlement",
             "description": "All other pixels (DLR README: value 0)."},
        ],
        "layers": {"": {"title": "Settlement mask", "unit": None}},
        "res_m": 10,
    },
    "wsf-evolution": {
        "title": "World Settlement Footprint (WSF) Evolution 1985-2015",
        "short": "WSF Evolution",
        "dlr_dir": "WSF_EVO/files/",
        "page": "https://geoservice.dlr.de/web/datasets/wsf_evo",
        "dlr_stac": "https://geoservice.dlr.de/eoc/ogc/stac/v1/collections/WSF_Evolution",
        "iso": "https://geoservice.dlr.de/catalogue/srv/api/records/"
               "42a7aba1-bb5f-4eb6-9244-5b64ee6a5f81/formatters/xml",
        "released": "2021-11-01",
        "start": "1985-01-01T00:00:00Z",
        "end": "2015-12-31T23:59:59Z",
        "doi": GI_FORUM_DOI,
        "citation": GI_FORUM,
        "dlr_suggested_citation": None,
        # The dataset page's "Attribution" property; the ISO record says
        # "Copyright DLR (year of production)".
        "attribution": "© 2024 DLR",
        "publications": [(GI_FORUM, GI_FORUM_DOI),
                         (WSF2015_PAPER, "10.1038/s41597-020-00580-5")],
        "contact": "mattia.marconcini@dlr.de",
        "summary": ("a 30m resolution layer outlining the global settlement extent on a yearly "
                    "basis from 1985 to 2015 derived by means of multitemporal Landsat-5 and "
                    "Landsat-7 imagery"),
        "method": ("Based on the assumption that settlement growth occurred over time, all "
                   "pixels categorized as non-settlement in the WSF2015 (Marconcini et al., "
                   "2020) are excluded a priori from the analysis. Next, for each target year in "
                   "the past, all available Landsat-5/7 scenes acquired over the given area of "
                   "interest are gathered and key temporal statistics [...] are then extracted "
                   "for different spectral indices. [...] It is worth noting that past "
                   "Landsat-5/7 availability considerably varies across the world and over "
                   "time. Independently from the implemented approach, this might then result in "
                   "a lower quality of the final product where few/no scenes have been "
                   "collected. Accordingly, to provide the users with a suitable and intuitive "
                   "measure that accounts for the goodness of the Landsat imagery, we conceived "
                   "the Input Data Consistency (IDC) score, which ranges from 6 to 1 with: 6) "
                   "very good; 5) good; 4) fair; 3) moderate; 2) low; 1) very low"),
        "values": "Values range between 1985 and 2015 corresponding to the estimated year of "
                  "settlement detection, whereas 0 is no data.",
        "tiling": ("GeoTIFF files (EPSG4326 projection) each one referring to a portion of 2x2 "
                   "degree size (~222x222km on the ground) with an extra buffer of 0.1 degree to "
                   "avoid any discontinuity between neighbour tiles. Each tile is identified by "
                   "the lower-left corner coordinates specified in the file name"),
        "keywords": ["settlement", "urbanization", "settlement growth", "built-up", "WSF",
                     "World Settlement Footprint", "DLR", "Landsat-5", "Landsat-7", "30 m",
                     "global", "1985-2015", "time series"],
        "idc_classes": [
            {"value": 6, "name": "very_good", "title": "6 Very good"},
            {"value": 5, "name": "good", "title": "5 Good"},
            {"value": 4, "name": "fair", "title": "4 Fair"},
            {"value": 3, "name": "moderate", "title": "3 Moderate"},
            {"value": 2, "name": "low", "title": "2 Low"},
            {"value": 1, "name": "very_low", "title": "1 Very low"},
        ],
        "layers": {"": {"title": "Year of settlement detection", "unit": None}},
        "res_m": 30,
    },
    "wsf-3d": {
        "title": "World Settlement Footprint (WSF) 3D, 90 m",
        "short": "WSF 3D",
        "dlr_dir": "WSF3D/files/",
        "page": "https://geoservice.dlr.de/web/datasets/wsf_3d",
        "dlr_stac": None,
        "iso": "https://geoservice.dlr.de/catalogue/srv/api/records/"
               "5d125fc9-7cf6-45a7-901a-3cdba013dad0/formatters/xml",
        "released": "2023-02-15",
        # READMEs/temporalextent.txt: WSF-IMP input 2017-2019, TanDEM-X DEM
        # 2011-2013.
        "start": "2011-01-01T00:00:00Z",
        "end": "2019-12-31T23:59:59Z",
        "doi": WSF3D_PAPER_DOI,
        "citation": WSF3D_PAPER,
        "dlr_suggested_citation": None,
        "attribution": "Copyright DLR (year of production)",
        "publications": [(WSF3D_PAPER, WSF3D_PAPER_DOI), (WSF3D_2020, "10.3390/rs12152391")],
        "contact": "wsf3d@dlr.de",
        "summary": ("detailed quantification of the average height, total volume, total area "
                    "and the fraction of buildings at 90 m resolution at a global scale"),
        "method": ("It is generated using a modified version of the World Settlement Footprint "
                   "human settlements mask derived from Sentinel-1 and Sentinel-2 satellite "
                   "imagery in combination with digital elevation data and radar imagery "
                   "collected by the TanDEM-X mission. [...] In addition, global height "
                   "information on skyscrapers and high-rise buildings provided by the Emporis "
                   "database is integrated into the processing framework [...] A comprehensive "
                   "validation campaign has been performed to assess the accuracy of the dataset "
                   "quantitatively by using VHR 3D building models from 19 globally distributed "
                   "regions (~86,000 km2) as reference data."),
        "temporal_note": ("The WSF-IMP input data was collected between 2017 and 2019, while "
                          "the TDX-DEM data was collected between 2011 and 2013. Hence, for "
                          "settlement areas constructed after 2012, no height information is "
                          "available in the TDX-DEM. It is important to note that the reported "
                          "accuracies already include the loss of precision due to this "
                          "effect."),
        "values": None,
        "tiling": ("LZW-compressed GeoTIFF files, with each file covering an area of 1 * 1 ° "
                   "geographical lat/lon at a geometric resolution of 2.8 arcsec (~90 m at the "
                   "equator). The latitude resolution is decreased in multiple steps when "
                   "moving towards the poles to compensate for the reduced circumference of "
                   "the Earth."),
        "keywords": ["buildings", "building height", "building volume", "building area",
                     "built-up", "settlement", "WSF", "World Settlement Footprint", "DLR",
                     "TanDEM-X", "Sentinel-1", "Sentinel-2", "90 m", "global", "3D"],
        # From READMEs/README_<layer>.txt.
        "layers": {
            "BuildingArea": {"title": "Building area", "unit": "m^2",
                             "readme": "The building area is provided in square meter."},
            "BuildingFraction": {"title": "Building fraction", "unit": "%",
                                 "readme": "The building fraction shows 1-% steps with values "
                                           "ranging from 0 to 100."},
            "BuildingHeight": {"title": "Building height", "unit": "m",
                               "readme": "The building height is provided in meter with a "
                                         "gain factor of 0.1 for storage optimization "
                                         "(Int16)."},
            "BuildingVolume": {"title": "Building volume", "unit": "m^3",
                               "readme": "The building volume is provided in cubic meter."},
        },
        "res_m": 90,
    },
}
