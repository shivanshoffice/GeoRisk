"""Freeze the Sinthan Pass road, mapped drainage, surface slopes and relief.

Preparation only: requires Python, numpy, rasterio and Pillow. The completed
application reads the bundled JSON and PNG without these packages or a network.
Use --download to refresh the two public inputs or pass existing local files.
"""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
from heapq import heappop, heappush
import json
import math
from pathlib import Path
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import from_bounds


ROOT = Path(__file__).resolve().parents[1]
BOUNDS = (75.38, 33.50, 75.63, 33.67)
REFERENCE = (75.4978, 33.5826)
START_NODE = "3963253122"
PASS_NODE = "1179112918"
OSM_URL = "https://api.openstreetmap.org/api/0.6/map?bbox=75.38,33.50,75.63,33.67"
DEM_TILE = "Copernicus_DSM_COG_10_N33_00_E075_00_DEM"
DEM_URL = f"https://copernicus-dem-30m.s3.amazonaws.com/{DEM_TILE}/{DEM_TILE}.tif"
OSM_CREDIT = "© OpenStreetMap contributors, Open Database License 1.0"
DEM_CREDIT = (
    "Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus "
    "Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European "
    "Union and ESA; all rights reserved."
)
DEM_LICENCE = (
    "https://dataspace.copernicus.eu/explore-data/data-collections/"
    "copernicus-contributing-missions/collections-description/COP-DEM"
)
ROUTE_AUTHORITY = (
    "https://nhidcl.com/en/tender/construction-uni-directional-singhpora-"
    "vailoo-twin-tube-tunnel-under-sinthan-pass-and-its"
)


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False,
                               separators=(",", ":")) + "\n", encoding="utf-8")


def feature(kind, coordinates, geometry_type, **properties):
    return {"type": "Feature", "properties": {"kind": kind, **properties},
            "geometry": {"type": geometry_type, "coordinates": coordinates}}


def collection(features):
    return {"type": "FeatureCollection", "features": features}


def metres_per_degree(latitude):
    """Lengths on the WGS84 ellipsoid; accepts scalars and latitude arrays."""
    radians = np.deg2rad(latitude)
    e2 = 6.6943799901413165e-3
    w = np.sqrt(1 - e2 * np.sin(radians) ** 2)
    factor = math.pi / 180 * 6378137.0
    return factor * np.cos(radians) / w, factor * (1 - e2) / w**3


MX, MY = metres_per_degree((BOUNDS[1] + BOUNDS[3]) / 2)


def length(a, b):
    return math.hypot((b[0] - a[0]) * MX, (b[1] - a[1]) * MY)


def point_line_distance(point, coords):
    def distance(a, b):
        x, y = (point[0] - a[0]) * MX, (point[1] - a[1]) * MY
        dx, dy = (b[0] - a[0]) * MX, (b[1] - a[1]) * MY
        t = max(0, min(1, (x * dx + y * dy) / (dx * dx + dy * dy or 1)))
        return math.hypot(x - t * dx, y - t * dy)
    return min(distance(a, b) for a, b in zip(coords, coords[1:]))


def clip_line(coords):
    """Clip to the pack bounds while preserving separate runs at the edges."""
    west, south, east, north = BOUNDS
    runs = []
    for a, b in zip(coords, coords[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        low, high = 0.0, 1.0
        for p, q in ((-dx, a[0] - west), (dx, east - a[0]),
                     (-dy, a[1] - south), (dy, north - a[1])):
            if p == 0:
                if q < 0:
                    low, high = 1, 0
                    break
                continue
            t = q / p
            if p < 0:
                low = max(low, t)
            else:
                high = min(high, t)
        if low >= high:
            continue
        start = (round(a[0] + low * dx, 7), round(a[1] + low * dy, 7))
        end = (round(a[0] + high * dx, 7), round(a[1] + high * dy, 7))
        if not runs or runs[-1][-1] != start:
            runs.append([start])
        if end != start:
            runs[-1].append(end)
    return [run for run in runs if len(run) > 1]


def read_osm(path):
    root = ET.parse(path).getroot()
    nodes, places, ways = {}, [], []
    for node in root.iterfind("node"):
        node_id = node.get("id")
        xy = (float(node.get("lon")), float(node.get("lat")))
        nodes[node_id] = xy
        tags = {tag.get("k"): tag.get("v") for tag in node.iterfind("tag")}
        label = tags.get("name:en") or tags.get("name")
        category = tags.get("place") or tags.get("natural")
        if tags.get("mountain_pass") == "yes":
            category = "pass"
        inside = BOUNDS[0] <= xy[0] <= BOUNDS[2] and BOUNDS[1] <= xy[1] <= BOUNDS[3]
        if label and category and inside:
            places.append(feature("place", xy, "Point", name=label, category=category,
                                  osm_id=node_id, elevation_m=tags.get("ele")))
    for way in root.iterfind("way"):
        tags = {tag.get("k"): tag.get("v") for tag in way.iterfind("tag")}
        refs = [nd.get("ref") for nd in way.iterfind("nd")]
        if len(refs) > 1 and all(i in nodes for i in refs):
            ways.append((way.attrib, tags, refs))
    return nodes, ways, places


def sample_route(nodes, ways):
    # Use mapped road connectivity. The pass coordinate is a node on the road.
    graph = defaultdict(list)
    for info, tags, refs in ways:
        if tags.get("ref", "").replace(" ", "").replace("-", "").upper() != "NH244":
            continue
        for a, b in zip(refs, refs[1:]):
            cost = length(nodes[a], nodes[b])
            graph[a].append((b, cost, info["id"]))
            graph[b].append((a, cost, info["id"]))
    distances = {START_NODE: 0.0}
    parent = {}
    queue = [(0.0, START_NODE)]
    while queue:
        total, node_id = heappop(queue)
        if node_id == PASS_NODE:
            break
        if total > distances[node_id]:
            continue
        for neighbor, cost, way_id in graph[node_id]:
            proposed = total + cost
            if proposed < distances.get(neighbor, float("inf")):
                distances[neighbor] = proposed
                parent[neighbor] = (node_id, way_id)
                heappush(queue, (proposed, neighbor))
    if PASS_NODE not in parent:
        raise ValueError("Frozen endpoints are no longer connected by mapped NH-244 ways.")
    route, road_ids = [PASS_NODE], []
    while route[-1] != START_NODE:
        previous, way_id = parent[route[-1]]
        road_ids.append(way_id)
        route.append(previous)
    coords = [nodes[n] for n in reversed(route)]
    return coords, list(dict.fromkeys(reversed(road_ids)))


def geom_assets(path, osm_meta, data):
    nodes, ways, places = read_osm(path)
    lines, streams = [], []
    route, road_ids = sample_route(nodes, ways)
    for info, tags, refs in ways:
        road, water = tags.get("highway"), tags.get("waterway")
        if not road and water not in {"river", "stream", "canal", "drain", "ditch"}:
            continue
        kind = "road" if road else "stream"
        category = road or water
        name = tags.get("name:en") or tags.get("name") or tags.get("ref") or ""
        properties = {"name": name, "category": category, "ref": tags.get("ref", ""),
                      "osm_id": info["id"], "edit_date": info.get("timestamp")}
        for line in clip_line([nodes[ref] for ref in refs]):
            entry = feature(kind, line, "LineString", **properties)
            lines.append(entry)
            if kind == "stream":
                streams.append(entry)
    near_stream = min((point_line_distance(REFERENCE, s["geometry"]["coordinates"]), s)
                      for s in streams)
    pin = feature("reference", REFERENCE, "Point", name="Portal reference",
                  nearest_nh244_m=round(point_line_distance(REFERENCE, route)),
                  nearest_mapped_stream_m=round(near_stream[0]),
                  nearest_mapped_stream=near_stream[1]["properties"]["name"])
    base = collection(lines + places + [pin])
    base.update({"bbox": BOUNDS, "attribution": OSM_CREDIT, "metadata": osm_meta})
    dump(data / "base.json", base)
    total = sum(length(a, b) for a, b in zip(route, route[1:]))
    road = feature("road", route, "LineString", name="NH-244 · Sinthan Pass approach",
                   ref="NH244", direction="Anantnag-side approach to Sinthan Pass",
                   start_node=START_NODE, end_node=PASS_NODE, osm_way_ids=road_ids,
                   length_m=round(total), attribution=OSM_CREDIT,
                   designation_source=ROUTE_AUTHORITY, as_of=osm_meta["as_of"],
                   source_url="https://www.openstreetmap.org/way/" + road_ids[0])
    dump(data / "sample-corridor.geojson", road)
    kml = ET.Element("kml", xmlns="http://www.opengis.net/kml/2.2")
    placemark = ET.SubElement(kml, "Placemark")
    ET.SubElement(placemark, "name").text = road["properties"]["name"]
    ET.SubElement(placemark, "description").text = f"{OSM_CREDIT}. {osm_meta['as_of']}."
    line = ET.SubElement(placemark, "LineString")
    ET.SubElement(line, "coordinates").text = " ".join(f"{x},{y}" for x, y in route)
    ET.ElementTree(kml).write(data / "sample-corridor.kml", encoding="utf-8",
                              xml_declaration=True)
    return streams, total, pin


def drainage_layer(streams, meta, shape):
    width, height = shape
    west, south, east, north = BOUNDS
    x = ((np.arange(width) + .5) / width * (east - west)) * MX
    y = ((height - np.arange(height) - .5) / height * (north - south)) * MY
    xx, yy = x[None, :], y[:, None]
    distance2 = np.full((height, width), np.inf)
    for stream in streams:
        coords = stream["geometry"]["coordinates"]
        for a, b in zip(coords, coords[1:]):
            px, py = (a[0] - west) * MX, (a[1] - south) * MY
            dx, dy = (b[0] - a[0]) * MX, (b[1] - a[1]) * MY
            length2 = dx * dx + dy * dy
            if not length2:
                continue
            t = np.clip(((xx - px) * dx + (yy - py) * dy) / length2, 0, 1)
            current2 = (xx - px - t * dx) ** 2 + (yy - py - t * dy) ** 2
            np.minimum(distance2, current2, out=distance2)
    dist = np.sqrt(distance2)
    # If a stream beyond the extraction boundary could be closer, leave unknown.
    edge = np.minimum(np.minimum(xx, (east - west) * MX - xx),
                      np.minimum(yy, (north - south) * MY - yy))
    distances = [int(round(v)) if v <= e else None for v, e in zip(dist.flat, edge.flat)]
    return {
        **meta, "id": "drainage", "label": "Mapped stream distance", "unit": "m",
        "provenance": "derived", "bbox": BOUNDS,
        "method": "Horizontal distance from the cell centre to the nearest mapped waterway "
                  "line segment, using local WGS84 metre scales. Edge cells with an incomplete "
                  "search radius have no value. Small channels can be absent from OpenStreetMap.",
        "raster": {"width": width, "height": height, "values": distances},
        "features": collection(streams),
    }


def download(url, path):
    if not path.exists():
        import shutil
        part = path.with_suffix(".part")
        with urlopen(Request(url, headers={"User-Agent": "GeoRisk Atlas/1.0"}), timeout=100) as source, part.open("wb") as output:
            shutil.copyfileobj(source, output)
        part.replace(path)
    return path


def build(cache, osm, dem):
    from scipy.ndimage import gaussian_filter

    data = ROOT / "data"
    cache.mkdir(parents=True, exist_ok=True)
    osm = osm or download(OSM_URL, cache / "sinthan.osm")
    dem = dem or download(DEM_URL, cache / "sinthan-dem.tif")
    fetched = datetime.now(timezone.utc).date().isoformat()
    timestamp = next((el.get("osm_base") for _, el in ET.iterparse(osm, events=["start"]) if el.tag == "meta"), None)
    common = dict(as_of=timestamp or fetched, retrieved_at=fetched, source="OpenStreetMap",
                  source_url="https://www.openstreetmap.org/copyright", attribution=OSM_CREDIT)
    streams, total, pin = geom_assets(osm, common, data)
    width, height = 720, 560
    west, south, east, north = BOUNDS
    with rasterio.open(dem) as ds:
        elev = ds.read(1, window=from_bounds(*BOUNDS, ds.transform), out_shape=(height, width),
                       resampling=Resampling.bilinear).astype(float)
        transform = ds.transform
    dy, dx = np.gradient(elev, (north - south)*MY/height, (east-west)*MX/width)
    slope = np.degrees(np.arctan(np.hypot(dx, dy)))
    layer = dict(id="slope", label="Terrain slope", unit="°", provenance="derived",
                 bbox=BOUNDS, source="Copernicus DEM GLO-30", source_url=DEM_LICENCE,
                 as_of="2021", retrieved_at=fetched, attribution=DEM_CREDIT,
                 method=f"Slope from the elevation gradient in metres on a fixed local grid. Source spacing {transform.a:.8f} degrees.",
                 raster=dict(width=width, height=height, values=np.round(slope, 1).ravel().tolist()))
    dump(data / "layers" / "slope.json", layer)
    drainage = drainage_layer(streams, common, (360, 280))
    del drainage["raster"]
    drainage["method"] = "Shortest horizontal distance from the assessed geometry to a mapped OSM waterway. Small channels can be absent from OpenStreetMap."
    dump(data / "layers" / "drainage.json", drainage)
    dy, dx = np.gradient(gaussian_filter(elev, .65), (north - south)*MY/height, (east-west)*MX/width)
    shade = (0.7 - 0.44*dx + 0.55*dy) / np.sqrt(1 + dx*dx + dy*dy)
    hi = np.clip((elev-1900)/2600, 0, 1)
    channels = [209+21*hi, 221+8*hi, 203+23*hi]
    contour = 1.1*np.exp(-np.minimum(elev % 100, 100 - elev % 100)**2/8)
    colors = np.stack([np.clip(c + 44*(shade-.6)-contour, 0, 255) for c in channels], axis=-1)
    Image.fromarray(colors.astype("uint8")).save(data / "terrain.png", optimize=True)
    print(f"Route {total/1000:.2f} km | portal reference {pin['properties']} ")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache-dir", type=Path, default=ROOT / ".qa")
    ap.add_argument("--osm", type=Path)
    ap.add_argument("--dem", type=Path)
    options = ap.parse_args()
    build(options.cache_dir, options.osm, options.dem)
