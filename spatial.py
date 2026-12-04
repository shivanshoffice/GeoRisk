"""Geometry intake and area-weighted sampling of the embedded regional layers."""
import json
import math
import xml.etree.ElementTree as ET
from functools import lru_cache

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, Point, Polygon, box, mapping, shape
from shapely.ops import linemerge

from model import BOUNDS


class InputError(ValueError):
    pass


@lru_cache(maxsize=80)
def transformer(source, dest):
    return Transformer.from_crs(source, dest, always_xy=True).transform


def reproject(geom, source, dest):
    project = transformer(source, dest)
    def coordinates(xy):
        if len(xy) == 1:
            return np.asarray([project(float(xy[0, 0]), float(xy[0, 1]))])
        return np.column_stack(project(xy[:, 0], xy[:, 1]))
    return shapely.transform(geom, coordinates)


def metric_crs(geom):
    lat, lon = geom.centroid.y, geom.centroid.x
    if -80 <= lat <= 84:
        return (32600 if lat >= 0 else 32700) + max(1, min(60, int((lon + 180) / 6) + 1))
    return 3413 if lat > 0 else 3031


def read_geometry(obj):
    if not isinstance(obj, dict):
        raise InputError('Supply a GeoJSON point, polygon, or continuous road line.')
    kind = obj.get('type')
    if kind == 'Feature':
        return read_geometry(obj.get('geometry'))
    if kind in ('FeatureCollection', 'GeometryCollection'):
        members = obj.get('features', obj.get('geometries', []))
        if not isinstance(members, list) or not 1 <= len(members) <= 300:
            raise InputError('Choose a file containing one asset or a continuous multi-part road.')
        parts = [read_geometry(f) for f in members]
        if len(parts) == 1:
            return parts[0]
        if all(p.geom_type == 'LineString' for p in parts):
            geom = linemerge(parts)
            if geom.geom_type == 'LineString':
                return orient_merged(geom, parts[0])
        if all(p.geom_type in ('Polygon', 'MultiPolygon') for p in parts):
            return read_geometry(mapping(shapely.union_all(parts)))
        raise InputError('The file contains separate assets. Choose a single asset or a connected road.')
    if kind not in ('Point', 'LineString', 'MultiLineString', 'Polygon', 'MultiPolygon'):
        raise InputError('Use a point, continuous line, or polygon in WGS84 longitude, latitude.')
    try:
        geom = shapely.force_2d(shape(obj))
        if geom.is_empty or not geom.is_valid or shapely.get_num_coordinates(geom) > 20000:
            raise ValueError()
        w, s, e, n = geom.bounds
        if not all(math.isfinite(x) for x in (w, s, e, n)) or w < -180 or e > 180 or s <= -90 or n >= 90:
            raise ValueError()
        if e - w > 5 or n - s > 5:
            raise InputError('Choose a local study area less than five degrees across.')
        if kind == 'MultiLineString':
            merged = linemerge(geom)
            if merged.geom_type != 'LineString':
                raise InputError('Road pieces must connect end to end.')
            return orient_merged(merged, geom.geoms[0])
        return geom
    except InputError:
        raise
    except (TypeError, ValueError, KeyError, IndexError, shapely.errors.GEOSException) as exc:
        raise InputError('The geometry is invalid. Check longitude/latitude, line length, and polygon rings.') from exc


def orient_merged(merged, first):
    if merged.project(Point(first.coords[0])) > merged.project(Point(first.coords[-1])):
        return merged.reverse()
    return merged


def import_geometry(filename, contents):
    if not isinstance(contents, str) or len(contents) > 3_000_000:
        raise InputError('Choose a KML or GeoJSON file under 3 MB.')
    try:
        if str(filename).lower().endswith('.kml') or contents.lstrip().startswith('<'):
            if '<!DOCTYPE' in contents.upper() or '<!ENTITY' in contents.upper():
                raise InputError('KML must contain plain vector features.')
            root = ET.fromstring(contents)
            shapes = []
            for elem in root.iter():
                kind = elem.tag.rsplit('}', 1)[-1]
                if kind not in ('LineString', 'Point', 'Polygon'):
                    continue
                def coords(node):
                    coord = node.find('.//{*}coordinates')
                    return [[float(p) for p in token.split(',')[:2]] for token in (coord.text or '').split()] if coord is not None else []
                if kind == 'Polygon':
                    outer = elem.find('{*}outerBoundaryIs')
                    if outer is None:
                        raise InputError('A KML polygon needs an outer boundary.')
                    values = [coords(outer), *[coords(r) for r in elem.findall('{*}innerBoundaryIs')]]
                else:
                    values = coords(elem)
                    if kind == 'Point':
                        values = values[0]
                shapes.append({'type': kind, 'coordinates': values})
            # KML road files often include start and finish marker placemarks.
            lines = [g for g in shapes if g['type'] == 'LineString']
            if lines and all(g['type'] in ('Point', 'LineString') for g in shapes):
                shapes = lines
            geom = read_geometry({'type': 'GeometryCollection', 'geometries': shapes})
        else:
            geom = read_geometry(json.loads(contents.lstrip('\ufeff')))
        return mapping(geom)
    except InputError:
        raise
    except (ET.ParseError, ValueError, TypeError, IndexError, KeyError) as exc:
        raise InputError('Could not read this geometry file. Check the KML or GeoJSON format.') from exc


EQUAL_AREA = 6933
PACK_AREA = reproject(box(*BOUNDS), 4326, EQUAL_AREA)


def weighted_stat(values, weights, statistic):
    if not len(values):
        return None
    if statistic == 'max':
        return float(np.max(values))
    if statistic == 'nearest':
        return float(np.min(values))
    quantile = {'p10': 0.1, 'p90': 0.9, 'median': 0.5}[statistic]
    order = np.argsort(values)
    ordered = np.asarray(values)[order]
    cumulative = np.cumsum(np.asarray(weights)[order])
    return float(ordered[np.searchsorted(cumulative, cumulative[-1] * quantile)])


class Layer:
    """One source snapshot. Raster footprint intersections are measured in equal-area metres."""
    def __init__(self, meta):
        self.meta = meta
        self.bounds = meta.get('bbox') or BOUNDS
        self.cover = reproject(box(*self.bounds), 4326, EQUAL_AREA)
        self.array = None
        self.tree = None
        raster = meta.get('raster')
        if raster:
            width, height = raster['width'], raster['height']
            self.array = np.array(raster['values'], dtype=float).reshape(height, width)
            nodata = raster.get('nodata', meta.get('nodata'))
            if isinstance(nodata, (int, float)):
                self.array[self.array == nodata] = np.nan
            w, s, e, n = self.bounds
            self.lons = np.linspace(w, e, width + 1)
            self.lats = np.linspace(n, s, height + 1)
            project = transformer(4326, EQUAL_AREA)
            self.x = np.asarray(project(self.lons, np.zeros(width + 1))[0])
            self.y = np.asarray(project(np.zeros(height + 1), self.lats)[1])
        features = meta.get('features') or {}
        features = features.get('features', []) if isinstance(features, dict) else features
        if features:
            self.shapes = [shape(f['geometry']) for f in features if f.get('geometry')]
            self.values = [f.get('properties', {}).get('value') for f in features if f.get('geometry')]
            self.tree = shapely.STRtree(self.shapes)
            self.metric_shapes = {}

    def sample(self, asset, footprint, equal_area, asset_m, crs, statistic):
        if self.meta.get('provenance') == 'unavailable' or not self.cover.intersects(equal_area):
            return None, 0
        coverage = min(1, equal_area.intersection(self.cover).area / equal_area.area)
        if self.array is not None:
            return self.raster_value(footprint, equal_area, statistic)
        if self.tree is not None and self.meta['id'] == 'drainage':
            if crs not in self.metric_shapes:
                self.metric_shapes[crs] = shapely.STRtree([reproject(g, 4326, crs) for g in self.shapes])
            tree = self.metric_shapes[crs]
            near = tree.nearest(asset_m)
            return asset_m.distance(tree.geometries[near]), coverage
        if self.tree is not None:
            indices = self.tree.query(footprint, predicate='intersects')
            values, weights, covered = [], [], []
            for index in indices:
                val = self.values[index]
                if val is None:
                    continue
                intersect = reproject(self.shapes[index].intersection(footprint), 4326, EQUAL_AREA)
                if intersect.area > 0:
                    covered.append(intersect)
                    values.append(val)
                    weights.append(intersect.area)
            if values:
                return weighted_stat(values, weights, statistic), min(1, shapely.union_all(covered).area / equal_area.area)
            return None, 0
        val = self.meta.get('value')
        return (val, coverage) if isinstance(val, (float, int)) else (None, 0)

    def raster_value(self, footprint, equal_area, statistic):
        w, s, e, n = footprint.bounds
        h, width = self.array.shape
        c0 = max(0, int(np.searchsorted(self.lons, w, side='right') - 1))
        c1 = min(width, int(np.searchsorted(self.lons, e, side='left') + 1))
        r0 = max(0, int(np.searchsorted(-self.lats, -n, side='right') - 1))
        r1 = min(h, int(np.searchsorted(-self.lats, -s, side='left') + 1))
        if c0 >= c1 or r0 >= r1:
            return None, 0
        r, c = np.where(np.isfinite(self.array[r0:r1, c0:c1]))
        r, c = r + r0, c + c0
        if not len(r):
            return None, 0
        # In EPSG:6933, meridians and parallels form rectangles. Clip only boundary pixels.
        cells = shapely.box(self.x[c], self.y[r+1], self.x[c+1], self.y[r])
        inside = shapely.covers(equal_area, cells)
        weights = np.where(inside, (self.x[c+1]-self.x[c]) * (self.y[r]-self.y[r+1]), 0.0)
        border = (~inside) & shapely.intersects(equal_area, cells)
        weights[border] = shapely.area(shapely.intersection(cells[border], equal_area))
        valid = weights > 0.001
        return weighted_stat(self.array[r[valid], c[valid]], weights[valid], statistic), min(1, weights.sum() / equal_area.area)
