# GeoRisk Atlas · Sinthan Pass corridor

A local geohazard screening workspace for consulting teams. Assess a location, area of interest or road corridor, inspect the factors behind each result, adjust owner weights and generate a report.

## Open corridor mode

Choose **Sinthan Pass** in the region selector above the Atlas map, or open [the Sinthan Pass section](http://127.0.0.1:8380/?region=sinthan) when the [Atlas Docker stack](bengaluru/README.md) is running.

For a standalone offline launch on Windows, use Python 3.12 or later. From this directory, install the dependencies once and start the app.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open [the local workspace](http://127.0.0.1:8765). Use `app.py --port 8766` to select another port. The server binds to loopback. After dependencies are installed, the maps, data, analysis, API and exports run without internet access.

## Demo and assessment workflow

1. The workspace opens with the frozen 13.14 km NH-244 Sinthan Pass approach. Draw a road line or upload [the bundled KML](data/sample-corridor.kml) or [the GeoJSON equivalent](data/sample-corridor.geojson). The first coordinate is chainage zero.
2. Select a road segment on the map or in **Riskiest segments**. Expand an indicator to inspect its value, score, method, source and as-of date.
3. Move the **Owner weights** sliders. The risk map, top five and main weighted driver update. Generate a PDF, download CSV or GeoJSON, or open the API inspector to see the request and response.
4. Use **Drop pin**, **Coordinates**, **Draw area** or upload a polygon. **Buffer** controls the radius for a point and half width for a road. **Segment** controls road chainage spacing. Polygons use their uploaded or drawn footprint.
5. Toggle **Rainfall replay** to apply the archived ECMWF forecast of 102.6 mm over 24 hours beginning 26 August 2025 at 00:00 UTC. The demo flags landslide class 4 or 5 when forecast rainfall reaches 50 mm. The forecast is a regional replay.

**Batch assets** accepts up to 100 point rows. Use a CSV with `id,longitude,latitude`. Places beyond the data pack show no score.

**Import crack survey** accepts a JSON list of georeferenced measurements. Include `longitude`, `latitude`, `opening_mm`, `source`, and `date` as `YYYY-MM-DD`. The largest supplied opening within each footprint is used. Survey points may support a specific footprint, and their spatial completeness remains unknown. The regional pack contains no crack survey.

## Model and frozen sources

Five default groups use equal weights. The model uses the 90th percentile for slope and landslide class, minimum distance to a mapped waterway, median modelled groundwater depth, 10th percentile height above drainage, highest seismic zone, and largest documented crack opening. Raster percentiles use cell area within the actual footprint. Each group averages its available indicators. The overall score normalizes the active weights over available groups. The strongest weighted parameter identifies the main driver. Missing and synthetic values are excluded from scores. Thresholds are screening assumptions and can be reviewed in [the model catalogue](model.py).

| Input | Frozen evidence |
| --- | --- |
| Road and drainage | [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL. [NHIDCL identifies the alignment](https://nhidcl.com/en/tender/construction-uni-directional-singhpora-vailoo-twin-tube-tunnel-under-sinthan-pass-and-its). |
| Topography | [Copernicus DEM GLO-30](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM). Slope and relief are derived from terrain. |
| Landslide | [NASA global landslide susceptibility](https://gis.earthdata.nasa.gov/portal/home/item.html?id=d9c8e1279e3e48c2ab3dd318a6649b3a), 2017, approximately 1 km cells. |
| Flood | [ASF GLO-30 Height Above Drainage](https://glo-30-hand.s3.us-west-2.amazonaws.com/readme.html) is a terrain screening proxy. The catalogue includes 17 mapped cells from the [JRC 100-year model](https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/CEMS-GLOFAS/flood_hazard/README.txt) as supporting context. |
| Groundwater | [Published global steady-state ensemble](https://doi.org/10.5281/zenodo.7538161), CC BY 4.0, roughly 5 arcminutes. |
| Seismic | [National Centre for Seismology zoning geometry](https://riseq.seismo.gov.in/assets/map/layers/India_zone_6.js), BIS IS 1893 (Part 1):2016. The regional extent lies in Zone IV. |
| Weather | [Open-Meteo single-run archive](https://open-meteo.com/en/docs/single-runs-api), ECMWF IFS initialized 26 August 2025 at 00:00 UTC. |

Use **Assess reference pin** for the old portal point at 33.5826° N, 75.4978° E. It is roughly 814 m from the extracted NH-244 alignment and 701 m from the nearest mapped waterway in the snapshot. The bundled NASA model reports Moderate landslide susceptibility there, and the published seismic layer reports Zone IV.

GeoRisk Atlas is a regional screening demo. Verify site conditions using field investigations, boreholes and the applicable engineering standards before using results for design or permitting. Before/after imagery is outside the bundled data pack.

## API and verification

The endpoints below are relative to the workspace. Use `/corridor/api/...` through the Atlas web service and `/api/...` from the standalone launcher.

- `GET /api/meta` returns sources, versions, regional bounds and default weights.
- `POST /api/import` takes JSON with `filename` and file `contents`, and returns normalized GeoJSON.
- `POST /api/assess` takes a GeoJSON `geometry`, with optional `name`, `buffer_m`, `segment_m`, `weights`, `survey` and `rainfall_watch`. Its response includes geometry, measurements, scores, ranking, evidence, and data and model versions.
- `POST /api/export.csv`, `POST /api/export.geojson` and `POST /api/report.pdf` take the same assessment request.
- `POST /api/batch` takes CSV contents in the `contents` key and accepts assessment weights and point buffer.

Run `.\.venv\Scripts\python.exe -m unittest discover -s tests`. [Data preparation scripts](scripts) use rasterio and local copies of upstream files to rebuild the offline bundle. They are separate from the running app.
