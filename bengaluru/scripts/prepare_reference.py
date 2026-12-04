"""Extract the published reference datasets to the Greater Bengaluru study extent."""
import argparse
import json
import math
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import rasterio
from rasterio.windows import Window
from shapely import make_valid
from shapely.geometry import box, shape

ROOT = Path(__file__).resolve().parents[1]
RASTERS = ROOT / 'data' / 'rasters'
BBOX = (77.45, 12.82, 77.80, 13.155)


def seismic(path):
    text = path.read_text(encoding='utf-8-sig')
    records = json.loads(text[text.index('{'):text.rindex('}')+1])['features']
    footprint = box(*BBOX)
    matches = []
    for record in records:
        geom = make_valid(shape(record['geometry']))
        if geom.intersects(footprint):
            matches.append((int(record['properties']['Name']), geom))
    if len(matches) != 1 or not matches[0][1].covers(footprint):
        raise ValueError('The study rectangle must be inside one published seismic zone.')
    out = {'zone': matches[0][0], 'bbox': BBOX, 'as_of': '2016 edition',
           'source': 'https://riseq.seismo.gov.in/assets/map/layers/India_zone_6.js'}
    (ROOT / 'data' / 'seismic.json').write_text(json.dumps(out) + '\n', encoding='utf-8')


def groundwater(path):
    with rasterio.open(path) as src:
        if src.crs.to_epsg() != 4326:
            raise ValueError('Expected a WGS84 groundwater grid.')
        west, south, east, north = BBOX
        c0, r0 = (~src.transform) * (west, north)
        c1, r1 = (~src.transform) * (east, south)
        c, r = math.floor(c0), math.floor(r0)
        window = Window(c, r, math.ceil(c1)-c, math.ceil(r1)-r)
        profile = src.profile | dict(width=int(window.width), height=int(window.height),
                                    transform=src.window_transform(window), tiled=False)
        for key in ('blockxsize', 'blockysize'):
            profile.pop(key, None)
        with rasterio.open(RASTERS / 'groundwater.tif', 'w', **profile) as target:
            target.write(src.read(1, window=window), 1)


def landslide():
    left, top, step = -180.0, 72.00006000333326, 1 / 120
    w, s, e, n = BBOX
    c0, c1 = math.floor((w-left)/step), math.ceil((e-left)/step)
    r0, r1 = math.floor((top-n)/step), math.ceil((top-s)/step)
    bounds = (left+c0*step, top-r1*step, left+c1*step, top-r0*step)
    query = urlencode({'bbox': ','.join(map(str, bounds)), 'bboxSR': 4326, 'imageSR': 4326,
                       'size': f'{c1-c0},{r1-r0}', 'format': 'tiff', 'pixelType': 'U8',
                       'interpolation': 'RSP_NearestNeighbor', 'renderingRule': '{"rasterFunction":"None"}',
                       'adjustAspectRatio': 'false', 'f': 'image'})
    url = ('https://gis.earthdata.nasa.gov/portal/rest/services/Landslides/Global_Landslide_Susceptibility/'
           'ImageServer/exportImage?' + query)
    with urlopen(Request(url, headers={'User-Agent': 'GeoRisk Atlas/1.0'}), timeout=60) as response:
        data = response.read()
    with rasterio.MemoryFile(data) as memory, memory.open() as src:
        classes = src.read(1, masked=True).compressed()
        if not np.isin(classes, [1, 2, 3, 4, 5]).any() or not np.allclose(src.bounds, bounds, rtol=0, atol=1e-6):
            raise ValueError('The NASA source did not return the requested native grid.')
    (RASTERS / 'landslide.tif').write_bytes(data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zones', type=Path, required=True)
    parser.add_argument('--groundwater', type=Path, required=True)
    parser.add_argument('--skip-landslide', action='store_true')
    args = parser.parse_args()
    RASTERS.mkdir(exist_ok=True)
    seismic(args.zones)
    groundwater(args.groundwater)
    if not args.skip_landslide:
        landslide()
