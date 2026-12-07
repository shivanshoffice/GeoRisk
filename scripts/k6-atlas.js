import { check } from 'k6';
import exec from 'k6/execution';
import http from 'k6/http';
import { Rate } from 'k6/metrics';

const base = (__ENV.BASE_URL || 'http://127.0.0.1:8380').replace(/\/$/, '');
const rate = Number(__ENV.RATE || 5);
const seed = Number(__ENV.RUN_SEED || 1);
const tileEdgeHits = new Rate('tile_edge_hits');
const pointCacheHits = new Rate('point_cache_hits');
const polygonCacheHits = new Rate('polygon_cache_hits');
const endpoints = {
  tile: 750,
  point: 2000,
  polygon: 3000,
  dashboard: 1500,
  corridor: 3000,
};

if (!Number.isSafeInteger(rate) || rate < 1 || !Number.isSafeInteger(seed) || seed < 1) {
  throw new Error('RATE and RUN_SEED must be positive integers');
}

const thresholds = {
  'http_req_failed{scenario:traffic}': ['rate<0.01'],
  'checks{scenario:traffic}': ['rate>0.99'],
  dropped_iterations: ['count==0'],
};
for (const [route, limit] of Object.entries(endpoints)) {
  thresholds[`http_req_duration{scenario:traffic,route:${route}}`] = [`p(95)<${limit}`];
}

export const options = {
  discardResponseBodies: true,
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max', 'count'],
  scenarios: {
    traffic: {
      executor: 'constant-arrival-rate',
      rate,
      timeUnit: '1s',
      duration: __ENV.DURATION || '2m',
      preAllocatedVUs: Number(__ENV.PRE_VUS || Math.max(10, rate)),
      maxVUs: Number(__ENV.MAX_VUS || Math.max(30, rate * 3)),
    },
  },
  thresholds,
};

function requestParams(route, keepBody = false) {
  return {
    headers: { 'Content-Type': 'application/json' },
    tags: { name: route, route },
    responseType: keepBody ? 'text' : 'none',
    timeout: '15s',
    redirects: 0,
  };
}

function tilePath(index, dataVersion) {
  const z = 13;
  const keys = ['risk_overall', 'flood_sus', 'subsidence'];
  const x = 5858 + (index % 6);
  const y = 3793 + (Math.floor(index / 6) % 6);
  const key = keys[Math.floor(index / 36) % keys.length];
  return `/api/v1/tiles/grid/${key}/${z}/${x}/${y}.pbf?v=${encodeURIComponent(dataVersion)}`;
}

function pointPath(lon, lat, buffer) {
  return `/api/v1/analyze/point?lon=${lon.toFixed(5)}&lat=${lat.toFixed(5)}&buffer_m=${buffer}`;
}

function polygonBody(lon, lat, width) {
  const ring = [[lon, lat], [lon + width, lat], [lon + width, lat + width], [lon, lat + width], [lon, lat]];
  return JSON.stringify({ geometry: { type: 'Polygon', coordinates: [ring] } });
}

function requireResponse(response, route, valid) {
  if (response.status !== 200 || (valid && !valid(response.json()))) {
    throw new Error(`Atlas preflight failed for ${route}: HTTP ${response.status}`);
  }
  return response;
}

export function setup() {
  const setupParams = requestParams('preflight', true);
  const health = requireResponse(http.get(base + '/api/v1/health', setupParams),
    'health (db, redis and ready must be true)', (h) => h.db && h.redis && h.ready).json();
  requireResponse(http.get(base + '/api/v1/meta', setupParams), 'metadata', (meta) => meta.wards > 0 && meta.cells > 0);
  const sample = requireResponse(http.get(base + '/corridor/data/sample-corridor.geojson', setupParams),
    'Sinthan sample geometry', (feature) => feature.geometry?.type === 'LineString').json();
  const corridorBody = JSON.stringify({
    name: 'NH-244 sample', geometry: sample.geometry, segment_m: 500, buffer_m: 250, rainfall_watch: false,
  });
  requireResponse(http.get(base + pointPath(77.625, 12.935, 250), setupParams),
    'point report', (report) => report.aoi?.coverage_pct > 0);
  requireResponse(http.post(base + '/api/v1/analyze', polygonBody(77.625, 12.935, 0.005), setupParams),
    'polygon report', (report) => report.aoi?.coverage_pct > 0);
  requireResponse(http.get(base + '/api/v1/stats/overview', setupParams), 'dashboard');
  const tile = http.get(base + tilePath(14, health.data_version), requestParams('preflight'));
  requireResponse(tile, 'non-empty map tile');
  requireResponse(http.post(base + '/corridor/api/assess', corridorBody, setupParams),
    'Sinthan assessment', (report) => report.items?.length > 0);
  return { corridorBody, dataVersion: health.data_version };
}

function sample(index, salt) {
  // A stable spread of locations without requiring a random seed per VU.
  const mixed = Math.imul(index ^ Math.imul(seed, 7919), salt) >>> 0;
  return mixed / 4294967296;
}

export default function (data) {
  const index = exec.scenario.iterationInTest;
  const slot = index % 20;
  const lon = 77.555 + 0.115 * sample(index, 2654435761);
  const lat = 12.920 + 0.105 * sample(index, 1597334677);
  let route;
  let response;
  if (slot < 9) {
    route = 'tile';
    response = http.get(base + tilePath(index, data.dataVersion), requestParams(route));
    if (response.status === 200 || response.status === 204) {
      tileEdgeHits.add(response.headers['X-Edge-Cache'] === 'HIT');
    }
  } else if (slot < 14) {
    route = 'point';
    const buffer = [150, 250, 500][index % 3];
    response = http.get(base + pointPath(lon, lat, buffer), requestParams(route));
    if (response.status === 200) pointCacheHits.add(response.headers['X-Cache'] === 'HIT');
  } else if (slot < 17) {
    route = 'polygon';
    const width = 0.003 + 0.007 * sample(index, 1013904223);
    response = http.post(base + '/api/v1/analyze', polygonBody(lon, lat, width), requestParams(route));
    if (response.status === 200) polygonCacheHits.add(response.headers['X-Cache'] === 'HIT');
  } else if (slot < 19) {
    route = 'dashboard';
    const path = slot === 17 ? '/api/v1/stats/overview' : '/api/v1/stats/ward-risk';
    response = http.get(base + path, requestParams(route));
  } else {
    route = 'corridor';
    response = http.post(base + '/corridor/api/assess', data.corridorBody, requestParams(route));
  }
  check(response, {
    [`${route} returned expected status`]: (r) => r.status === 200 || (route === 'tile' && r.status === 204),
  });
}