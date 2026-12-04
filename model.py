"""Published inputs and explicit, editable consulting screening assumptions."""
from collections import OrderedDict

MODEL_VERSION = '1.0'
REGION = 'Sinthan Pass · NH-244, Jammu & Kashmir'
BOUNDS = [75.38, 33.50, 75.63, 33.67]
REFERENCE = [75.4978, 33.5826]
GROUPS = OrderedDict([
    ('terrain', 'Terrain slope'), ('stability', 'Ground stability'),
    ('water', 'Groundwater & drainage'), ('flood', 'Flood exposure'),
    ('seismic', 'Earthquake'),
])
DEFAULT_WEIGHTS = dict.fromkeys(GROUPS, 20)
# Good/bad endpoints are screening assumptions, not probabilities or design standards.
INDICATORS = {
    'slope': ('Terrain slope', '°', 'terrain', 5, 45, 'p90'),
    'landslide': ('Landslide susceptibility', 'class', 'stability', 1, 5, 'p90'),
    'cracks': ('Urban crackfield opening', 'mm', 'stability', 0, 20, 'max'),
    'drainage': ('Distance to a mapped stream', 'm', 'water', 500, 0, 'nearest'),
    'groundwater': ('Groundwater depth', 'm below ground', 'water', 20, 1, 'median'),
    'flood': ('Height above drainage', 'm', 'flood', 20, 1, 'p10'),
    'seismic': ('Seismic zone', 'zone', 'seismic', 2, 5, 'max'),
}
DERIVATIONS = {
    'slope': 'Calculated slope from Copernicus elevation gradients and took the area-weighted 90th percentile.',
    'drainage': 'Measured the shortest horizontal distance from the assessed geometry to a mapped OpenStreetMap waterway.',
    'groundwater': 'Took the area-weighted median depth from the published four-model groundwater ensemble.',
    'flood': 'Took the area-weighted 10th percentile of height above downstream drainage from the ASF terrain raster.',
}
STAT_LABEL = {'p90': '90th percentile', 'median': 'median', 'p10': '10th percentile',
              'max': 'maximum', 'nearest': 'nearest distance'}
RAIN_THRESHOLD = 50


def risk_band(score):
    if score is None:
        return 'No score'
    for limit, label in [(20, 'Very low'), (40, 'Low'), (60, 'Moderate'), (80, 'High')]:
        if score < limit:
            return label
    return 'Very high'


def score_value(value, good, bad):
    if value is None:
        return None
    return round(100 * min(1, max(0, (value - good) / (bad - good))), 2)
