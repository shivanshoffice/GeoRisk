"""Prepare regional extracts from downloaded NCS, Zenodo, and Open-Meteo files."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import rasterio
from rasterio.windows import Window, bounds
from shapely import make_valid
from shapely.geometry import box, shape

AREA = [75.38, 33.50, 75.63, 33.67]
ROOT = Path(__file__).resolve().parents[1] / 'data'
NOW = datetime.now(timezone.utc)
FETCHED = NOW.date().isoformat()


def write(name, obj):
    (ROOT / name).write_text(json.dumps(obj, separators=(',', ':'), ensure_ascii=False, allow_nan=False),
                             encoding='utf-8')


def seismic(filename):
    text = filename.read_text(encoding='utf-8-sig')
    obj = json.loads(text[text.index('{'):text.rindex('}')+1])
    footprint = box(*AREA)
    relevant = [(int(f['properties']['Name']), make_valid(shape(f['geometry']))) for f in obj['features']
                if str(f['properties'].get('Name', '')).isdigit()]
    zones = [(zone, geom) for zone, geom in relevant if geom.intersects(footprint)]
    if len(zones) != 1 or not zones[0][1].covers(footprint):
        raise ValueError('Expected the study rectangle to be fully covered by one seismic zone.')
    write('layers/seismic.json', dict(id='seismic', label='Seismic zone', unit='zone', provenance='real',
          source='National Centre for Seismology · BIS IS 1893 (Part 1):2016',
          source_url='https://riseq.seismo.gov.in/assets/map/layers/India_zone_6.js',
          as_of='2016 edition', retrieved_at=FETCHED, bbox=AREA, value=zones[0][0],
          method='NCS zoning polygon wholly covers the study rectangle. A national zone represents regional seismic hazard.'))


def groundwater(filename):
    with rasterio.open(filename) as ds:
        if ds.crs.to_epsg() != 4326:
            raise ValueError('Groundwater source grid must be WGS84.')
        west, south, east, north = AREA
        col0, row0 = (~ds.transform) * (west, north)
        col1, row1 = (~ds.transform) * (east, south)
        import math
        c, r = math.floor(col0), math.floor(row0)
        window = Window(c, r, math.ceil(col1)-c, math.ceil(row1)-r)
        data = ds.read(1, window=window, masked=True)
        values = [round(float(x), 2) if not getattr(x, 'mask', False) and math.isfinite(x) and x >= 0 else None
                  for x in data.ravel()]
        if not any(x is not None for x in values):
            raise ValueError('Groundwater model has no coverage here.')
        bbox = list(bounds(window, ds.transform))
    write('layers/groundwater.json', dict(id='groundwater', label='Modelled groundwater depth',
          unit='m below ground', provenance='derived', source='Robert Reinecke · Global water-table model ensemble',
          source_url='https://doi.org/10.5281/zenodo.7538161', as_of='2023-11-28', retrieved_at=FETCHED,
          license='CC BY 4.0', bbox=bbox,
          method='Published mean of four global steady-state groundwater models at roughly 5 arcminutes. Site water levels require dated well measurements.',
          raster=dict(width=data.shape[1], height=data.shape[0], values=values)))


def weather(filename):
    obj = json.loads(filename.read_text(encoding='utf-8-sig'))
    hourly = obj['hourly']
    # Open-Meteo precipitation is the sum over the preceding hour.
    values, times = hourly['precipitation'][1:25], hourly['time']
    end = datetime.fromisoformat(times[24])
    if len(values) != 24 or any(value is None or value < 0 for value in values):
        raise ValueError('The forecast requires 24 complete hourly values.')
    write('weather.json', dict(source='Open-Meteo · ECMWF IFS',
          source_url='https://open-meteo.com/en/docs/single-runs-api', mode='archived forecast replay',
          forecast_run='2025-08-26T00:00Z', valid_from=times[0]+'Z', valid_to=end.isoformat(timespec='minutes')+'Z',
          retrieved_at=NOW.isoformat(timespec='seconds'), rain_next_24h_mm=round(sum(values), 1),
          coordinates=[75.4978, 33.5826]))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache-dir', type=Path, required=True)
    path = parser.parse_args().cache_dir
    seismic(path / 'zones.js')
    groundwater(path / 'groundwater.tif')
    if (path / 'weather.json').exists() and 'hourly' in json.loads((path / 'weather.json').read_bytes()):
        weather(path / 'weather.json')
