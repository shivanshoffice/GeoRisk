"""Rebuild the Sinthan susceptibility and flood extracts before a demo.

Requires numpy and rasterio. Run from any directory. An optional --cache-dir
retains the three upstream GeoTIFFs for repeatable offline reprocessing.
The application reads only the finished JSON files.
"""

import argparse
import hashlib
import json
import math
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window, bounds, from_bounds


AREA = [75.38, 33.50, 75.63, 33.67]
REFERENCE = [75.4978, 33.5826]
OUTPUT = Path(__file__).resolve().parents[1] / 'data' / 'layers'
LANDSLIDE_SERVICE = (
    'https://gis.earthdata.nasa.gov/portal/rest/services/'
    'Landslides/Global_Landslide_Susceptibility/ImageServer'
)
LANDSLIDE_ITEM = (
    'https://gis.earthdata.nasa.gov/portal/home/item.html?'
    'id=d9c8e1279e3e48c2ab3dd318a6649b3a'
)
HAND_README = 'https://glo-30-hand.s3.us-west-2.amazonaws.com/readme.html'
HAND_TILE = (
    'https://glo-30-hand.s3.us-west-2.amazonaws.com/v1/2021/'
    'Copernicus_DSM_COG_10_N33_00_E075_00_HAND.tif'
)
JRC_ROOT = 'https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/CEMS-GLOFAS/flood_hazard/'
JRC_TILE = JRC_ROOT + 'RP100/ID183_N40_E70_RP100_depth_reclass.tif'
CLASSES = {1: 'Very low', 2: 'Low', 3: 'Moderate', 4: 'High', 5: 'Very high'}


def fetch(url, target):
    if not target.exists():
        part = target.with_suffix('.part')
        request = Request(url, headers={'User-Agent': 'GeoRisk-Atlas data preparation/1.0'})
        with urlopen(request, timeout=120) as response, part.open('wb') as output:
            shutil.copyfileobj(response, output)
        part.replace(target)
    return target


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def nasa_window():
    # The source publishes this origin and native 30-arcsecond WGS84 grid.
    # Snapping the extract edges keeps categorical cells exactly where NASA placed them.
    left, top, resolution = -180.0, 72.00006000333326, 1 / 120
    west, south, east, north = AREA
    col0, col1 = math.floor((west-left)/resolution), math.ceil((east-left)/resolution)
    row0, row1 = math.floor((top-north)/resolution), math.ceil((top-south)/resolution)
    spatial_bounds = [left + col0*resolution, top - row1*resolution,
                      left + col1*resolution, top - row0*resolution]
    return spatial_bounds, col1-col0, row1-row0


def landslide(cache, fetched):
    native_bounds, width, height = nasa_window()
    query = urlencode({
        'bbox': ','.join(str(value) for value in native_bounds),
        'bboxSR': 4326, 'imageSR': 4326, 'size': f'{width},{height}',
        'format': 'tiff', 'pixelType': 'U8', 'interpolation': 'RSP_NearestNeighbor',
        'renderingRule': '{"rasterFunction":"None"}', 'adjustAspectRatio': 'false',
        'f': 'image',
    })
    url = LANDSLIDE_SERVICE + '/exportImage?' + query
    path = fetch(url, cache / 'sinthan-nasa-native-2017.tif')
    with rasterio.open(path) as dataset:
        if dataset.shape != (height, width) or not np.allclose(dataset.bounds, native_bounds, rtol=0, atol=1e-6):
            raise ValueError('Unexpected NASA extract grid')
        raw = dataset.read(1, masked=True).astype('float64').filled(np.nan)
        valid = np.isin(raw, list(CLASSES))
        if not valid.any() or np.any((raw > 5) & np.isfinite(raw)):
            raise ValueError('NASA image did not contain the expected ordinal classes')
        src_class = int(next(dataset.sample([REFERENCE]))[0])
        values = [int(value) if ok else None for value, ok in zip(raw.flat, valid.flat)]
    identify = LANDSLIDE_SERVICE + '/identify?' + urlencode({
        'geometry': ','.join(map(str, REFERENCE)), 'geometryType': 'esriGeometryPoint',
        'returnGeometry': 'false', 'returnCatalogItems': 'false', 'f': 'pjson',
    })
    return {
        'id': 'landslide', 'label': 'Landslide susceptibility', 'unit': 'class (1–5)',
        'provenance': 'real', 'source': 'NASA GSFC · Stanley & Kirschbaum',
        'source_url': LANDSLIDE_ITEM, 'as_of': '2017-05-01', 'retrieved_at': fetched,
        'method': 'Published susceptibility class from the NASA global map. The model combines slope, geology, faults, roads and forest loss. This regional screening layer uses roughly 1 km cells and gives an ordinal class, not a probability or a field survey.',
        'citation': 'Stanley, T. and Kirschbaum, D. (2017), A heuristic approach to global landslide susceptibility mapping, Natural Hazards. https://doi.org/10.1007/s11069-017-2757-y',
        'license': 'NASA Earthdata item terms permit public and commercial reuse with citation. Research-grade product.',
        'license_url': LANDSLIDE_ITEM, 'native_resolution': '30 arcseconds (about 1 km)',
        'classes': CLASSES, 'scoring': {'good': 1, 'bad': 5},
        'source_asset': url, 'source_sha256': checksum(path),
        'reference_check': {'coordinates': REFERENCE, 'value': src_class, 'class_name': CLASSES.get(src_class), 'identify_url': identify},
        'bbox': [round(n, 11) for n in native_bounds],
        'raster': {'width': width, 'height': height, 'values': values},
    }


def jrc_context(cache):
    # The model's NoData code (255) has no reported inundation class. Preserve the
    # distinction between that status and a measured depth of zero.
    path = fetch(JRC_TILE, cache / 'sinthan-jrc-rp100-class.tif')
    features = []
    with rasterio.open(path) as dataset:
        if dataset.crs.to_epsg() != 4326 or dataset.nodata != 255:
            raise ValueError('Unexpected JRC coordinate system or nodata code')
        window = from_bounds(*AREA, dataset.transform)
        col, row = math.floor(window.col_off), math.floor(window.row_off)
        width = math.ceil(window.col_off + window.width) - col
        height = math.ceil(window.row_off + window.height) - row
        classes = dataset.read(1, window=Window(col, row, width, height), masked=True)
        if not np.isin(classes.compressed(), [1, 2, 3, 4]).all():
            raise ValueError('Unknown JRC depth class')
        reference = next(dataset.sample([REFERENCE], masked=True))[0]
        for y, x in np.argwhere(~np.ma.getmaskarray(classes)):
            west, south, east, north = bounds(Window(col+x, row+y, 1, 1), dataset.transform)
            west, south = max(AREA[0], west), max(AREA[1], south)
            east, north = min(AREA[2], east), min(AREA[3], north)
            if west >= east or south >= north:
                continue
            ring = [[round(a, 7), round(b, 7)] for a, b in (
                (west, south), (east, south), (east, north), (west, north), (west, south)
            )]
            features.append({'type': 'Feature', 'properties': {'value': int(classes[y, x])},
                             'geometry': {'type': 'Polygon', 'coordinates': [ring]}})
    return {
        'id': 'flood_rp100', 'label': 'Modelled 100-year river flood depth class',
        'source': 'European Commission JRC · Copernicus Emergency Management Service',
        'source_url': JRC_ROOT + 'README.txt', 'asset_url': JRC_TILE,
        'citation': 'Baugh et al. (2024), Modelled flood inundation for different return period scenarios at the global scale. Modified Copernicus Emergency Management Service data, v2.1.2.',
        'license_url': JRC_ROOT + 'copyright.txt', 'source_sha256': checksum(path),
        'as_of': '2026-01-12', 'version': '2.1.2', 'unit': 'depth class',
        'method': 'Native 3-arcsecond GloFAS RP100 classification cells clipped to the study rectangle. Absence of a mapped class is missing model evidence for local flooding.',
        'classes': {'1': '<1 m', '2': '1 to <3 m', '3': '3 to <10 m', '4': '10 m and above'},
        'bbox': AREA, 'mapped_cell_count': len(features),
        'reference_check': {'coordinates': REFERENCE, 'value': None if np.ma.is_masked(reference) else int(reference)},
        'features': {'type': 'FeatureCollection', 'features': features},
    }


def flood(cache, fetched):
    path = fetch(HAND_TILE, cache / 'sinthan-asf-hand-v1.tif')
    west, south, east, north = AREA
    # Two arcseconds retains local channel relief while keeping the offline extract small.
    width, height = round((east-west)*1800), round((north-south)*1800)
    with rasterio.open(path) as dataset:
        if dataset.crs.to_epsg() != 4326 or not np.isclose(dataset.res[0], 1/3600):
            raise ValueError('Unexpected HAND source grid')
        raw = dataset.read(1, masked=True, window=from_bounds(*AREA, dataset.transform),
                           out_shape=(height, width), resampling=Resampling.average)
        raw = raw.astype('float64').filled(np.nan)
        valid = np.isfinite(raw) & (raw >= 0)
        if not valid.any():
            raise ValueError('HAND has no coverage in the requested area')
        native_value = next(dataset.sample([REFERENCE], masked=True))[0]
        values = [round(float(value), 1) if ok else None for value, ok in zip(raw.flat, valid.flat)]
    col = int((REFERENCE[0]-west) / (east-west) * width)
    row = int((north-REFERENCE[1]) / (north-south) * height)
    return {
        'id': 'flood', 'label': 'Height above drainage', 'unit': 'm',
        'provenance': 'derived', 'source': 'Alaska Satellite Facility · GLO-30 HAND v1',
        'source_url': HAND_README, 'as_of': '2023-12-04', 'retrieved_at': fetched,
        'source_vintage': 'HAND v1 from Copernicus GLO-30 2021 release. Date is the source tile publication timestamp.',
        'method': 'Vertical height above the downstream drainage channel, derived from Copernicus terrain. Lower ground is more exposed to channel flooding. Values are averaged from 1 to 2 arcseconds. A hydraulic study is needed for flood probability or water depth.',
        'license': 'CC0 1.0 Universal', 'license_url': 'https://creativecommons.org/publicdomain/zero/1.0/',
        'attribution': 'Global 30 m HAND © 2022 Alaska Satellite Facility. Based on Copernicus WorldDEM-30 © DLR e.V. 2010–2014 and Airbus Defence and Space GmbH 2014–2018, provided by the European Union and ESA.',
        'native_resolution': '1 arcsecond (about 30 m)', 'pack_resolution': '2 arcseconds (about 50–60 m)',
        'scoring': {'good': 20, 'bad': 1},
        'scoring_note': 'The demo assigns scores from 0 at 20 m to 100 at 1 m, with linear scaling and clamped ends. These screening thresholds are analyst assumptions.',
        'source_asset': HAND_TILE, 'source_sha256': checksum(path),
        'reference_check': {'coordinates': REFERENCE, 'value': values[row*width+col],
                            'native_m': None if np.ma.is_masked(native_value) else round(float(native_value), 1)},
        'supporting_evidence': jrc_context(cache), 'bbox': AREA,
        'raster': {'width': width, 'height': height, 'values': values},
    }


def build(cache):
    cache.mkdir(parents=True, exist_ok=True)
    fetched = datetime.now(timezone.utc).date().isoformat()
    layers = [landslide(cache, fetched), flood(cache, fetched)]
    for layer in layers:
        target = OUTPUT / (layer['id'] + '.json')
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps(layer, separators=(',', ':'), ensure_ascii=False,
                                        allow_nan=False) + '\n', encoding='utf-8')
        temporary.replace(target)
        print(f"{layer['id']}: {target.stat().st_size:,} bytes, reference value {layer['reference_check']['value']}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache-dir', type=Path, help='Optional raw upstream GeoTIFF cache directory')
    args = parser.parse_args()
    if args.cache_dir:
        build(args.cache_dir)
    else:
        with tempfile.TemporaryDirectory(prefix='georisk-hazards-') as directory:
            build(Path(directory))
