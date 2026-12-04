# GeoRisk Atlas · Greater Bengaluru

This workspace covers the published boundary of all 369 wards across the five Greater Bengaluru city corporations. It uses the GeoRisk MapLibre, PostGIS and H3 architecture with named wards, real map layers, and a citywide area-of-interest report.

## Open the map

With Docker Desktop running, run the following from this folder.

```powershell
docker compose up -d --build
```

Open [the workspace](http://127.0.0.1:8380). The API is at [port 8381](http://127.0.0.1:8381/api/docs). The first run imports city layers into dedicated Docker volumes. The map shows import progress. Use `docker compose logs -f etl` for the loader and `docker compose run --rm etl status` for dataset provenance. Subsequent starts use the persisted grid and sources.

## Assess a road corridor

Choose **Sinthan Pass** in the region selector above the map or open [the Sinthan Pass section](http://127.0.0.1:8380/?region=sinthan). The same selector returns to **Greater Bengaluru**. The NH-244 sample opens automatically. To assess a different alignment within the frozen region, draw a road or upload a continuous WGS84 line as KML or GeoJSON. Each 500 m or 1 km section uses a 250 m buffer on each side by default. Click a map segment or choose one of the top five to inspect its evidence. Change any of the five owner weights to update the rankings. Export CSV, GeoJSON or PDF, or open the API inspector to view the request to `/corridor/api/assess` and its response.

Open **Rainfall watch** in the corridor assessment to choose live Open-Meteo or an archived replay. A 24-hour forecast of at least 50 mm flags segments with landslide susceptibility class 4 or 5. Live mode refreshes every 15 minutes while open. The corridor's terrain and hazard inputs ship with the app and require no live data access. See the [Sinthan Pass data and scoring notes](../SINTHAN_DEMO.md).

## Assess an area

1. Find a place or ward in the search field. Click the map to assess a buffered point, or use the drawing toolbar to create a polygon, rectangle, circle or freehand area. **Upload AOI** accepts WGS84 GeoJSON or KML polygons and points.
2. Review the overall score, the category breakdown and the underlying evidence. The report shows the percentage of the requested area inside the city. For areas which cross the boundary, the score uses only the covered portion.
3. Open **Evidence** in the assessment panel to inspect parameter values and source lineage. Use **Show on map** to inspect an indicator spatially. Use **Map layers** to manage the risk surface, its overlays and the basemap.
4. Choose **Print or save PDF** or **JSON** in the assessment footer. **Report tools** contains saved snapshots and copy controls. The **Data catalogue** in the workspace navigation lists publishers, provenance and load dates.

## Try temporary CSV observations

Choose **Upload data CSV** above the map. The file stays active for that browser tab until you clear it or reload. Use the columns `indicator,longitude,latitude,value,source,date,provenance`. Coordinates are WGS84, dates use YYYY-MM-DD, and provenance is `observed` or `synthetic`.

- In Greater Bengaluru, search for **Koramangala** and use the 250 m point buffer with the **Synthetic heat** or **Synthetic ground movement** examples. The indicator keys are `lst` (°C, averaged) and `subsidence` (mm/year, lowest value).
- In Sinthan Pass, load the sample corridor and upload **Synthetic road cracks**. Each segment uses the largest in-buffer `cracks` value in mm.

Atlas compares the baseline and scenario scores and counts the observation rows inside the assessment. Uploaded data contributes to the session assessment and its exports. Map risk tiles use the baseline dataset. Click **Clear session data** to return to the baseline.

## Generate a report

Select a Bengaluru location or area, or complete a Sinthan Pass assessment. Choose **Generate report** above the map, then **Print or save PDF** in the preview. The Bengaluru report lists the selected area, findings, category scores and indicator sources. The corridor report lists the ranked segments, chainage, watch status, indicator values and evidence. The preview captures the current analysis, including its data and model versions. Derived indicators show the calculation or source transformation beside their provenance in the assessment and report.

## Rank assets from a CSV

Choose a region, then open **Batch assets**. Upload a WGS84 CSV with `id,longitude,latitude` columns and up to 100 point assets. Atlas groups unscored rows below the ranked results and shows why each could not be scored. Use **Open on map** to open a scored asset's report. Reports display the data and model versions, latest source update, and report generation time.

## Data and modelling

| Dataset | Source |
| --- | --- |
| Municipal boundary and wards | [GBA final delimitation](https://data.opencity.in/dataset/gba-wards-delimitation-2025). The frozen GeoJSON is the [Civic Data Commons conversion](https://kaun.city/bengaluru-gba-369.geojson) of the December 2025 KML. |
| Terrain | The two bundled [Copernicus GLO-30](https://registry.opendata.aws/copernicus-dem/) elevation tiles are used to derive slope, height above drainage, wetness and the ground-stiffness proxy. |
| Landslide | Bundled native-resolution extract from the [NASA global susceptibility map](https://gis.earthdata.nasa.gov/portal/home/item.html?id=d9c8e1279e3e48c2ab3dd318a6649b3a), 2017, approximately 1 km. |
| Seismic | Bundled zone extract from the [NCS zoning map](https://riseq.seismo.gov.in/assets/map/layers/India_zone_6.js), using IS 1893 (Part 1):2016. |
| Groundwater | Bundled [global model ensemble](https://doi.org/10.5281/zenodo.7538161), CC BY 4.0, release November 2023. It provides modelled depth at roughly 5 arcminutes. |
| Water, land, soil, buildings and accessibility | The loader imports [JRC surface-water history](https://global-surface-water.appspot.com/), [ESA WorldCover](https://esa-worldcover.org/en), [SoilGrids](https://soilgrids.org/), [Overture building footprints](https://overturemaps.org/) and [OpenStreetMap](https://www.openstreetmap.org/copyright) roads, channels, lakes and facilities. |
| Rain and population | Population density uses the 2011 GBA ward census totals distributed uniformly within each ward. The loader attempts CHIRPS rainfall statistics and the on-screen catalogue identifies source availability. |

Cell intersections are weighted by covered area. Available published and derived indicators contribute to the five category scores. Synthetic values remain flagged and are excluded from composite scoring. The built-in flood index is a screening proxy. Calibrated flood depth, measured ground movement, surface heat, waterlogging observations and site-specific crack surveys require additional evidence.

The normal basemap uses OpenFreeMap. Local city layers, risk tiles and workflows remain available when that basemap is unavailable. Terrain attribution — produced using Copernicus WorldDEM-30 © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018 provided under COPERNICUS by the European Union and ESA.
