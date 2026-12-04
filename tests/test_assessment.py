import csv
import io
import json
import unittest
from unittest.mock import patch

from app import batch
from observations import import_observations
from assessment import DATA, analyze, csv_export, geojson_export
from model import DEFAULT_WEIGHTS
from report import make_report
from spatial import InputError, import_geometry


class AssessmentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.line = json.loads((DATA / 'sample-corridor.geojson').read_bytes())['geometry']
        cls.point = {'type': 'Point', 'coordinates': [75.4978, 33.5826]}

    def test_import_and_chainage(self):
        kml = (DATA / 'sample-corridor.kml').read_text(encoding='utf-8')
        geom = import_geometry('sample.kml', kml)
        result = analyze({'geometry': geom})
        self.assertEqual(len(result['items']), 27)
        self.assertEqual(result['items'][0]['start_m'], 0)
        self.assertEqual(result['items'][-1]['end_m'], result['length_m'])
        self.assertEqual(len(analyze({'geometry': geom, 'segment_m': 1000})['items']), 14)
        for left, right in zip(result['items'], result['items'][1:]):
            self.assertEqual(left['end_m'], right['start_m'])
        with self.assertRaises(InputError):
            import_geometry('invalid.kml', '<!DOCTYPE kml><kml/>')

    def test_weights_and_exports_agree(self):
        before = analyze({'geometry': self.line})
        weights = dict.fromkeys(DEFAULT_WEIGHTS, 0) | {'terrain': 100}
        result = analyze({'geometry': self.line, 'weights': weights, 'rainfall_watch': True})
        self.assertNotEqual(result['top_ids'], before['top_ids'])
        self.assertTrue(any(item['watch'] for item in result['items']))
        csv_rows = list(csv.DictReader(io.StringIO(csv_export(result).decode('utf-8-sig'))))
        features = geojson_export(result)['features']
        for row, item, feature in zip(csv_rows, result['items'], features):
            self.assertEqual(row['id'], item['id'])
            self.assertEqual(float(row['score']), item['score'])
            self.assertEqual(feature['properties']['score'], item['score'])
            self.assertEqual(float(row['weight_terrain']), 100)
        self.assertTrue(make_report(result).startswith(b'%PDF-'))

    def test_live_rainfall_watch(self):
        request = {'geometry': self.line, 'rainfall_watch': 'live'}
        before = analyze({'geometry': self.line})
        forecast = {'source': 'Open-Meteo', 'fetched_at': '2026-12-04T00:00:00Z', 'rain_next_24h_mm': 49.9}
        with patch('assessment.atlas_json', return_value=forecast) as get:
            dry = analyze(request)
            self.assertFalse(any(item['watch'] for item in dry['items']))
            self.assertIn('region=sinthan', get.call_args.args[0])
        with patch('assessment.atlas_json', return_value=dict(forecast, rain_next_24h_mm=50)):
            wet = analyze(request)
            self.assertGreater(sum(item['watch'] for item in wet['items']), 0)
            for item in wet['items']:
                landslide = next(p for p in item['parameters'] if p['id'] == 'landslide')
                self.assertEqual(item['watch'], landslide['value'] in (4, 5))
            self.assertEqual(wet['top_ids'], before['top_ids'])
            self.assertTrue(wet['data_updated_at'])
        with patch('assessment.atlas_json', side_effect=OSError):
            self.assertIsNone(analyze(request)['weather'])

    def test_synthetic_csv_observations_are_scoped_to_the_assessment(self):
        raw = (DATA / 'observation-examples' / 'sinthan-cracks.csv').read_text(encoding='utf-8')
        observations = import_observations('sinthan', raw)
        before = analyze({'geometry': self.line})
        scenario = analyze({'geometry': self.line, 'observations': observations})
        self.assertEqual(scenario['scenario']['matched'], len(observations))
        self.assertEqual(scenario['scenario']['synthetic'], len(observations))
        self.assertNotEqual(scenario['top_ids'], before['top_ids'])
        affected = [p for item in scenario['items'] for p in item['parameters'] if p.get('session_input')]
        self.assertTrue(all(p['provenance'] == 'synthetic' and p['score'] > 0 for p in affected))
        next_report = analyze({'geometry': self.line})
        self.assertIsNone(next_report['scenario'])
        self.assertEqual(before['top_ids'], next_report['top_ids'])
        with self.assertRaises(InputError):
            import_observations('bengaluru', raw)

    def test_location_and_valid_area(self):
        raw = {'geometry': self.point}
        result = analyze(raw)['items'][0]
        indicators = {p['id']: p for p in result['parameters']}
        self.assertEqual(indicators['seismic']['display'], 'Zone IV')
        self.assertIsNone(indicators['seismic']['derivation'])
        self.assertIn('elevation gradients', indicators['slope']['derivation'])
        self.assertIn('OpenStreetMap', indicators['drainage']['derivation'])
        self.assertIsNone(indicators['cracks']['score'])
        self.assertGreater(indicators['groundwater']['value'], 0)
        survey = [{'longitude': 75.4978, 'latitude': 33.5826, 'opening_mm': 8,
                   'source': 'Test fixture field log', 'date': '2026-12-01'}]
        current = analyze(dict(raw, survey=survey))['items'][0]
        crack = next(p for p in current['parameters'] if p['id'] == 'cracks')
        self.assertEqual(crack['value'], 8)
        self.assertEqual(crack['score'], 40)
        poly = {'type': 'Polygon', 'coordinates': [[[75.491,33.58],[75.498,33.58],[75.498,33.585],
                                                   [75.491,33.585],[75.491,33.58]]]}
        self.assertGreater(analyze({'geometry': poly})['items'][0]['area_km2'], .1)

    def test_no_data_and_batch(self):
        outside = analyze({'geometry': {'type':'Point', 'coordinates':[77.5, 13]}})['items'][0]
        self.assertEqual(outside['coverage_pct'], 0)
        self.assertIsNone(outside['score'])
        r = batch('id,longitude,latitude\nOffice,77.5,13\nPass,75.511,33.582\nError,bad,12\n', {})
        self.assertEqual(r['assets'][0]['id'], 'Pass')
        self.assertIsNone(r['assets'][1]['score'])
        self.assertTrue(r['assets'][2]['error'])


if __name__ == '__main__':
    unittest.main()
