"""Local HTTP entry point for GeoRisk Atlas."""
import argparse
import csv
import io
import json
import mimetypes
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import urlsplit

from atlas_api import api_root, atlas_json

from assessment import DATA, ROOT, analyze, csv_export, geojson_export, metadata, number
from observations import import_observations
from report import make_report
from spatial import InputError, import_geometry


CORRIDOR_PREFIX = '/corridor'


def route_path(url):
    path = urlsplit(url).path
    return path.removeprefix(CORRIDOR_PREFIX) if path.startswith(CORRIDOR_PREFIX + '/') else path


def batch(contents, settings):
    if not isinstance(contents, str) or len(contents) > 500_000:
        raise InputError('Choose a CSV under 500 KB.')
    region = settings.get('region', 'sinthan')
    if region not in ('sinthan', 'bengaluru'):
        raise InputError('Choose Greater Bengaluru or Sinthan Pass.')
    if region == 'bengaluru' and not api_root():
        raise InputError('Start the full Atlas workspace to rank Bengaluru assets.')
    buffer_m = int(number(settings.get('buffer_m', 250), 25, 2000 if region == 'bengaluru' else 1000, 'Buffer'))
    try:
        reader = csv.DictReader(io.StringIO(contents.lstrip('\ufeff')), strict=True)
        if not {'id', 'longitude', 'latitude'}.issubset(reader.fieldnames or []):
            raise InputError('The CSV needs id, longitude and latitude columns.')
        rows = list(reader)
    except csv.Error as exc:
        raise InputError('Could not read the CSV. Check its columns and quoting.') from exc
    if len(rows) > 100:
        raise InputError('A batch can include up to 100 locations.')
    if not rows:
        raise InputError('The CSV needs at least one asset row.')

    def score_row(row):
        asset_id = (row['id'] or '').strip()
        try:
            if not asset_id:
                raise InputError('Asset ID is required.')
            lon = number(row['longitude'], -180, 180, 'Longitude')
            lat = number(row['latitude'], -89.999, 89.999, 'Latitude')
            geometry = {'type': 'Point', 'coordinates': [lon, lat]}
            if region == 'bengaluru':
                report = atlas_json('/analyze', dict(geometry=geometry, buffer_m=buffer_m))
                stronger = max((c for c in report['categories'] if c['score'] is not None),
                               key=lambda c: c['score'] * c['weight'], default=None)
                item = dict(score=report['overall']['score'], driver=stronger['label'] if stronger else None,
                            coverage_pct=report['aoi']['coverage_pct'])
            else:
                item = analyze(dict(settings, name=asset_id, geometry=geometry, buffer_m=buffer_m,
                                    rainfall_watch=False))['items'][0]
            return dict(id=asset_id, score=item['score'], driver=item['driver'], coverage_pct=item['coverage_pct'],
                        longitude=lon, latitude=lat, error=None)
        except InputError as exc:
            reason = str(exc)
        except HTTPError as exc:
            reason = 'Outside Greater Bengaluru coverage.' if exc.code == 422 else 'Bengaluru assessment unavailable.'
        except OSError:
            reason = 'Bengaluru assessment unavailable.'
        return dict(id=asset_id, score=None, error=reason)

    if region == 'bengaluru':
        with ThreadPoolExecutor(max_workers=4) as workers:
            results = list(workers.map(score_row, rows))
    else:
        results = [score_row(row) for row in rows]
    ranked = sorted(results, key=lambda row: (row['score'] is None, -(row['score'] or 0)))
    for index, row in enumerate(ranked, start=1):
        row['rank'] = index if row['score'] is not None else None
    return {'assets': ranked}


class Handler(BaseHTTPRequestHandler):
    def send(self, content, mime, status=200, filename=None):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        if filename:
            self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, obj, status=200, filename=None):
        self.send(json.dumps(obj, ensure_ascii=False, allow_nan=False).encode('utf-8'),
                  'application/json; charset=utf-8', status, filename)

    def do_GET(self):
        path = route_path(self.path)
        if path == CORRIDOR_PREFIX:
            self.send_response(308)
            self.send_header('Location', CORRIDOR_PREFIX + '/')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if path == '/api/meta':
            self.send_json(metadata())
            return
        files = {
            '/': ROOT / 'web/index.html', '/style.css': ROOT / 'web/style.css',
            '/app.js': ROOT / 'web/app.js', '/map.js': ROOT / 'web/map.js',
            '/data/base.json': DATA / 'base.json', '/data/terrain.png': DATA / 'terrain.png',
            '/data/sample-corridor.geojson': DATA / 'sample-corridor.geojson',
            '/data/sample-corridor.kml': DATA / 'sample-corridor.kml',
            **{f'/data/observation-examples/{name}.csv': DATA / 'observation-examples' / f'{name}.csv'
               for name in ('koramangala-heat', 'koramangala-ground', 'sinthan-cracks')},
        }
        local = files.get(path)
        if local and local.is_file():
            mime = mimetypes.guess_type(local.name)[0] or 'application/octet-stream'
            if path.endswith('.geojson'):
                mime = 'application/geo+json'
            self.send(local.read_bytes(), mime)
        else:
            self.send_json({'error': 'Page unavailable.'}, 404)

    def do_POST(self):
        path = route_path(self.path)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 1 <= size <= 4_000_000:
                raise InputError('Request size must be between 1 byte and 4 MB.')
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise InputError('Send a JSON object.')
            if path == '/api/import':
                self.send_json({'geometry': import_geometry(body.get('filename', ''), body.get('contents'))})
            elif path == '/api/observations/import':
                self.send_json({'observations': import_observations(body.get('region'), body.get('contents'))})
            elif path == '/api/batch':
                self.send_json(batch(body.get('contents'), body))
            elif path == '/api/assess':
                self.send_json(analyze(body))
            elif path in ('/api/export.csv', '/api/export.geojson', '/api/report.pdf'):
                result = analyze(body)
                if path.endswith('.csv'):
                    self.send(csv_export(result), 'text/csv; charset=utf-8', filename='georisk-segments.csv')
                elif path.endswith('.geojson'):
                    self.send_json(geojson_export(result), filename='georisk-results.geojson')
                else:
                    self.send(make_report(result), 'application/pdf', filename='georisk-assessment.pdf')
            else:
                self.send_json({'error': 'Endpoint unavailable.'}, 404)
        except (InputError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            self.send_json({'error': str(exc)}, 422)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--host', default='127.0.0.1')
    args = parser.parse_args()
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        print(f'GeoRisk Atlas — http://{args.host}:{args.port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
