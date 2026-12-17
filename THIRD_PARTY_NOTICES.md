# Third-party notices

satlapse is licensed under the Apache License 2.0 (see `LICENSE`). It uses the software, data and services below, under their own terms.

## Bundled in this repository

| Component | Version | Licence | Location |
|---|---|---|---|
| MapLibre GL JS | 6.22.0 | BSD-3-Clause | `src/satlapse/web/static/vendor/maplibre/` (licence file included) |

## Python packages (installed from PyPI, not included in this repository)

Direct dependencies: FastAPI (MIT), Uvicorn (BSD-3-Clause), pydantic (MIT), httpx (BSD-3-Clause). Development only: pytest (MIT). The exact resolved set is in `uv.lock`.

Imagery dependencies, added with satellite support: pystac-client (Apache-2.0), planetary-computer (MIT), odc-stac / odc-geo / odc-loader (Apache-2.0), rasterio (BSD-3-Clause), pyproj (MIT), numpy (BSD-3-Clause), xarray (Apache-2.0), dask (BSD-3-Clause), Pillow (MIT-CMU).

### Native libraries inside the rasterio wheel

The rasterio wheel from PyPI bundles GDAL (MIT) and the libraries it needs. Some of them are under weak-copyleft licences:

- GEOS (LGPL-2.1)
- libiconv (LGPL-2.1)
- SpatiaLite and FreeXL (tri-licensed MPL-1.1 / GPL-2.0+ / LGPL-2.1+)

They are dynamically linked and installed by the package manager on the user's machine; satlapse does not contain or redistribute them. Anyone who redistributes satlapse together with these libraries (for example as a packaged executable) must include their licence notices and keep them as separate, replaceable libraries.

## Data and services

- **Sentinel-2 imagery:** Copernicus programme, free and open. Frames say "Contains modified Copernicus Sentinel data YYYY".
- **Landsat imagery:** U.S. Geological Survey, public domain. Frames say "Landsat imagery courtesy of the U.S. Geological Survey".
- **Imagery access:** Microsoft Planetary Computer STAC API and Element84 Earth Search, both used anonymously under their terms of use.
- **Street map:** OpenFreeMap tiles, © OpenMapTiles, data © OpenStreetMap contributors (ODbL). Attribution is shown on the map.
- **Satellite map layer:** Sentinel-2 cloudless 2016 by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2016 & 2017), CC BY 4.0. Only the 2016 layer is used; later EOX layers are non-commercial.
- **Place search:** Nominatim, © OpenStreetMap contributors, used under the Nominatim usage policy (at most 1 request per second, identifying User-Agent, results cached, no autocomplete).
