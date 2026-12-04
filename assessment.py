"""Offline scoring, segment ranking, and tabular/spatial export."""
import csv
import hashlib
import io
import json
import math
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from shapely.geometry import Point, box, mapping, shape
import shapely
from shapely.ops import substring

from atlas_api import api_root, atlas_json
from model import (BOUNDS, DEFAULT_WEIGHTS, DERIVATIONS, GROUPS, INDICATORS, MODEL_VERSION, RAIN_THRESHOLD,
                   REFERENCE, REGION, STAT_LABEL, risk_band, score_value)
from observations import validate_observations
from spatial import EQUAL_AREA, PACK_AREA, InputError, Layer, metric_crs, read_geometry, reproject

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'


@lru_cache(maxsize=1)
def pack():
    layers, dates = {}, []
    fingerprint = hashlib.sha256()
    for key, (label, unit, *_rest) in INDICATORS.items():
        path = DATA / 'layers' / (key + '.json')
        if path.exists():
            raw = path.read_bytes()
            fingerprint.update(raw)
            meta = json.loads(raw)
            if meta.get('retrieved_at'):
                dates.append(meta['retrieved_at'])
        else:
            meta = dict(id=key, label=label, unit=unit, provenance='unavailable', source=None,
                        as_of=None, method='No regional source is bundled for this indicator.')
        if meta.get('provenance') == 'derived':
            meta['derivation'] = DERIVATIONS.get(key)
        layers[key] = Layer(meta)
    weather_path = DATA / 'weather.json'
    weather = json.loads(weather_path.read_bytes()) if weather_path.exists() else None
    if weather:
        fingerprint.update(weather_path.read_bytes())
    return layers, 'sinthan-' + fingerprint.hexdigest()[:8], max(dates, default=None), weather


def describe(meta):
    return {k: v for k, v in meta.items() if k not in ('raster', 'features')}


def metadata():
    layers, data_version, data_updated_at, weather = pack()
    return dict(region=REGION, bounds=BOUNDS, reference=REFERENCE, data_version=data_version,
                model_version=MODEL_VERSION, data_updated_at=data_updated_at, weights=DEFAULT_WEIGHTS,
                groups=GROUPS, sources=[describe(layer.meta) for layer in layers.values()], weather=weather,
                live_weather=bool(api_root()))


def number(value, low, high, name):
    if isinstance(value, bool):
        raise InputError(f'{name} must be a number.')
    try:
        value = float(value)
    except (ValueError, TypeError) as exc:
        raise InputError(f'{name} must be a number.') from exc
    if not math.isfinite(value) or not low <= value <= high:
        raise InputError(f'{name} must be between {low} and {high}.')
    return value


def config(body):
    supplied = body.get('weights', DEFAULT_WEIGHTS)
    if not isinstance(supplied, dict) or set(supplied) != set(GROUPS):
        raise InputError('Supply all five risk group weights.')
    weights = {key: number(supplied[key], 0, 100, 'Weight') for key in GROUPS}
    if not any(weights.values()):
        raise InputError('At least one weight must be above zero.')
    return weights, number(body.get('buffer_m', 250), 25, 1000, 'Buffer'), number(
        body.get('segment_m', 500), 500, 1000, 'Segment length')


def survey_data(raw):
    if not isinstance(raw, list) or len(raw) > 1000:
        raise InputError('Provide up to 1,000 field observations.')
    out = []
    for row in raw:
        if not isinstance(row, dict):
            raise InputError('Each field observation needs longitude, latitude, opening_mm, source and date.')
        source = str(row.get('source') or '').strip()[:160]
        date = str(row.get('date') or '')
        try:
            datetime.strptime(date, '%Y-%m-%d')
        except ValueError as exc:
            raise InputError('Each field observation needs a date in YYYY-MM-DD format.') from exc
        if not source:
            raise InputError('Each field observation needs a source.')
        lon = number(row.get('longitude'), -180, 180, 'Survey longitude')
        lat = number(row.get('latitude'), -89.999, 89.999, 'Survey latitude')
        out.append((Point(lon, lat), number(row.get('opening_mm'), 0, 5000, 'Crack opening'), source, date))
    return out


def display(value, unit, meta):
    if value is None:
        return 'No data'
    if unit == 'zone':
        return 'Zone ' + {2: 'II', 3: 'III', 4: 'IV', 5: 'V', 6: 'VI'}.get(round(value), str(round(value)))
    classes = meta.get('classes', {})
    if unit.startswith('class') and str(round(value)) in classes:
        return f'{classes[str(round(value))]} ({round(value)})'
    return f'{value:,.1f} {unit}'.rstrip() if unit else f'{value:,.1f}'


@lru_cache(maxsize=1)
def modelled_flood_cells():
    layers, _, _, _ = pack()
    evidence = layers['flood'].meta.get('supporting_evidence', {})
    features = evidence.get('features', {}).get('features', [])
    return evidence, shapely.STRtree([shape(f['geometry']) for f in features]), [
        f['properties']['value'] for f in features]


def flood_context(footprint):
    evidence, tree, values = modelled_flood_cells()
    if not evidence:
        return None
    indices = [i for i in tree.query(footprint, predicate='intersects')
               if tree.geometries[i].intersection(footprint).area > 0]
    depth = max((values[i] for i in indices), default=None)
    return dict(label=evidence['label'], source=evidence['source'], as_of=evidence['as_of'],
                source_url=evidence['source_url'], mapped_cells=len(indices),
                depth_class=evidence.get('classes', {}).get(str(depth)),
                method=evidence['method'])


def footprint_metrics(asset_m, footprint_m, crs, survey):
    asset = reproject(asset_m, crs, 4326)
    footprint = reproject(footprint_m, crs, 4326)
    eq = reproject(footprint, 4326, EQUAL_AREA)
    covered_eq = eq.intersection(PACK_AREA)
    region_coverage = covered_eq.area / eq.area
    layers, _, _, _ = pack()
    parameters = []
    for key, (label, unit, group, good, bad, stat) in INDICATORS.items():
        layer = layers[key]
        meta = layer.meta
        value, coverage = (layer.sample(asset, footprint, covered_eq, asset_m, crs, stat)
                           if region_coverage > 0 else (None, 0))
        coverage *= region_coverage
        if key == 'cracks':
            matches = [row for row in survey if footprint.covers(row[0])]
            if matches:
                _, value, source, observed = max(matches, key=lambda row: (row[1], row[3]))
                meta = dict(source=source, as_of=observed, provenance='real',
                            method='Highest user-supplied field opening within this footprint. Coverage is unknown.')
                coverage = None
        # Sources can declare a different unit and screening thresholds together.
        scoring = meta.get('scoring', {})
        good, bad = scoring.get('good', good), scoring.get('bad', bad)
        unit = meta.get('unit') or unit
        value = round(value, 3) if value is not None else None
        prov = meta.get('provenance', 'unavailable') if value is not None else 'unavailable'
        parameters.append(dict(id=key, label=label if value is None else meta.get('label', label), group=group,
                               value=value, unit=unit, display=display(value, unit, meta),
                               score=score_value(value, good, bad), scoring=dict(good=good, bad=bad),
                               aggregation=STAT_LABEL[stat], provenance=prov,
                               coverage_pct=None if coverage is None else round(100 * coverage, 1),
                               source=meta.get('source'), source_url=meta.get('source_url'),
                               as_of=meta.get('as_of'), method=meta.get('method'),
                               derivation=meta.get('derivation') if prov == 'derived' else None))
    return dict(geometry=mapping(asset), footprint=mapping(footprint), parameters=parameters,
                area_km2=round(footprint_m.area / 1e6, 4), modelled_river_flood=flood_context(footprint),
                coverage_pct=round(100 * region_coverage, 1))


def rate(item, weights):
    def contributes(parameter):
        return parameter['score'] is not None and (parameter['provenance'] != 'synthetic' or parameter.get('session_input'))

    groups = {}
    for key in GROUPS:
        scores = [p['score'] for p in item['parameters'] if p['group'] == key and contributes(p)]
        groups[key] = round(sum(scores)/len(scores), 4) if scores else None
    active = [key for key in GROUPS if groups[key] is not None and weights[key]]
    total = sum(weights[key] for key in active)
    score = round(sum(groups[key] * weights[key] for key in active)/total, 1) if total else None
    for p in item['parameters']:
        members = sum(q['group'] == p['group'] and contributes(q) for q in item['parameters'])
        p['contribution'] = (round(p['score'] * weights[p['group']] / (total * members), 4)
                             if p['group'] in active and contributes(p) else None)
    candidates = [p for p in item['parameters'] if p['contribution'] is not None and p['contribution'] > 0]
    driver = max(candidates, key=lambda p: p['contribution']) if candidates else None
    item.update(groups=groups, score=score, band=risk_band(score), driver=driver['label'] if driver else None)


@lru_cache(maxsize=24)
def measurements(geojson, buffer_m, segment_m, survey_json):
    geom = read_geometry(json.loads(geojson))
    survey = survey_data(json.loads(survey_json))
    crs = metric_crs(geom)
    metric = reproject(geom, 4326, crs)
    if geom.geom_type == 'LineString':
        if not 1 <= metric.length <= 100000:
            raise InputError('Road length must be between 1 metre and 100 kilometres.')
        pieces = []
        for index in range(math.ceil(metric.length / segment_m)):
            start, end = index * segment_m, min(metric.length, (index+1)*segment_m)
            if end - start <= .001:
                continue
            line = substring(metric, start, end)
            row = footprint_metrics(line, line.buffer(buffer_m, cap_style='flat'), crs, survey)
            pieces.append(dict(id=f'S{index+1:02}', start_m=round(start, 1), end_m=round(end, 1), **row))
        return json.dumps(('corridor', round(metric.length, 1), pieces), separators=(',', ':'), allow_nan=False)
    footprint = metric.buffer(buffer_m) if geom.geom_type == 'Point' else metric
    if not 1 <= footprint.area <= 100_000_000:
        raise InputError('Use a footprint between 1 square metre and 100 square kilometres.')
    item = footprint_metrics(metric, footprint, crs, survey)
    item.update(id='AOI')
    return json.dumps(('point' if geom.geom_type == 'Point' else 'area', None, [item]), separators=(',', ':'), allow_nan=False)


def rainfall_forecast(mode, geometry, archive):
    if mode == 'archive':
        return archive
    if mode != 'live' or geometry['type'] != 'LineString':
        return None
    covered = shape(geometry).intersection(box(*BOUNDS))
    if covered.is_empty:
        return None
    point = covered.representative_point()
    query = urlencode(dict(region='sinthan', lon=point.x, lat=point.y))
    try:
        weather = atlas_json('/weather?' + query)
        rain = weather['rain_next_24h_mm']
        if not (math.isfinite(rain) and rain >= 0 and weather.get('fetched_at')):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return dict(weather, mode='live forecast', coordinates=[point.x, point.y])


def apply_session_observations(items, observations, weights):
    pack_extent = box(*BOUNDS)
    points = [Point(row['longitude'], row['latitude']) for row in observations]
    usable = [(i, p) for i, p in enumerate(points) if pack_extent.covers(p)]
    baseline = max((item['score'] for item in items if item['score'] is not None), default=None)
    matched = set()
    affected = 0
    for item in items:
        footprint = shape(item['footprint'])
        indices = [i for i, point in usable if footprint.covers(point)]
        item['baseline_score'] = item['score']
        if not indices:
            continue
        matched.update(indices)
        affected += 1
        sample = max((observations[i] for i in indices), key=lambda row: (row['value'], row['date']))
        parameter = next(p for p in item['parameters'] if p['id'] == 'cracks')
        value = sample['value']
        parameter.update(value=value, display=display(value, parameter['unit'], {}),
                         score=score_value(value, **parameter['scoring']), session_input=True,
                         provenance='synthetic' if sample['provenance'] == 'synthetic' else 'real',
                         source=sample['source'], as_of=sample['date'], coverage_pct=None,
                         method='Highest uploaded crack opening inside this footprint.')
        rate(item, weights)
    return dict(uploaded=len(observations), matched=len(matched), affected=affected, baseline_score=baseline,
                synthetic=sum(observations[i]['provenance'] == 'synthetic' for i in matched))


def analyze(body):
    if not isinstance(body, dict):
        raise InputError('Send a JSON assessment object.')
    weights, buffer_m, segment_m = config(body)
    geom = body.get('geometry')
    survey = body.get('survey', [])
    observations = validate_observations('sinthan', body['observations']) if 'observations' in body else []
    geometry = mapping(read_geometry(geom))
    kind, length, items = json.loads(measurements(json.dumps(geometry, separators=(',', ':')), buffer_m, segment_m,
                                                 json.dumps(survey, sort_keys=True, separators=(',', ':'))))
    _, version, updated, archived = pack()
    watch = body.get('rainfall_watch')
    mode = 'archive' if watch is True else watch if watch in ('live', 'archive') else 'off'
    weather = rainfall_forecast(mode, geometry, archived) if kind == 'corridor' else None
    crosses_threshold = weather is not None and weather['rain_next_24h_mm'] >= RAIN_THRESHOLD
    for item in items:
        rate(item, weights)
        landslide = next(p for p in item['parameters'] if p['id'] == 'landslide')
        item['watch'] = bool(crosses_threshold and landslide['provenance'] in ('real', 'derived') and
                             landslide['value'] is not None and landslide['value'] >= 4)
    scenario = apply_session_observations(items, observations, weights) if observations else None
    ranked = sorted((i for i in items if i['score'] is not None),
                    key=lambda i: (-i['score'], i.get('start_m', 0)))
    for index, item in enumerate(ranked, 1):
        item['rank'] = index
    name = str(body.get('name') or {'corridor': 'Road corridor', 'point': 'Location assessment',
                                    'area': 'Area assessment'}[kind]).strip()[:110]
    return dict(name=name, mode=kind, region=REGION, geometry=geometry, length_m=length, items=items,
                top_ids=[i['id'] for i in ranked[:5]], weights=weights, buffer_m=buffer_m, segment_m=segment_m,
                generated_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                data_version=version, data_updated_at=updated, model_version=MODEL_VERSION,
                weather=weather, rainfall_mode=mode, rain_threshold_mm=RAIN_THRESHOLD, scenario=scenario)


def csv_source(value):
    if value and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


def csv_export(result):
    output = io.StringIO()
    writer = csv.writer(output)
    fields = ['id', 'rank', 'start_m', 'end_m', 'area_km2', 'score', 'band', 'driver', 'coverage_pct', 'watch']
    if result.get('scenario'):
        fields.extend(['baseline_score'])
    evidence_fields = ('value', 'score', 'provenance', 'derivation', 'source', 'as_of')
    writer.writerow(fields + ['data_version', 'model_version', 'data_updated_at', 'buffer_m', 'segment_m'] + [f'weight_{k}' for k in GROUPS] +
                    [f'{key}_{field}' for key in INDICATORS for field in evidence_fields])
    for item in result['items']:
        writer.writerow([item.get(key) for key in fields] +
                        [result[k] for k in ('data_version', 'model_version', 'data_updated_at', 'buffer_m', 'segment_m')] +
                        [result['weights'][k] for k in GROUPS] +
                        [csv_source(p[field]) if field == 'source' else p[field]
                         for p in item['parameters'] for field in evidence_fields])
    return output.getvalue().encode('utf-8-sig')


def geojson_export(result):
    features = []
    for item in result['items']:
        props = {key: val for key, val in item.items() if key not in ('geometry', 'footprint')}
        props.update(weights=result['weights'], data_version=result['data_version'], model_version=result['model_version'],
                     data_updated_at=result['data_updated_at'])
        features.append(dict(type='Feature', geometry=item['geometry'], properties=props))
    return dict(type='FeatureCollection', name=result['name'], features=features)
