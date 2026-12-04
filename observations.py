"""Parse bounded, session-only observations from the Atlas upload."""
import csv
import io
import math
from datetime import date

from spatial import InputError

LIMITS = {'bengaluru': {'lst': (-90, 90), 'subsidence': (-1000, 1000)}, 'sinthan': {'cracks': (0, 5000)}}
COLUMNS = ('indicator', 'longitude', 'latitude', 'value', 'source', 'date', 'provenance')
MAX_ROWS = 200


def number(value, limits, name):
    try:
        result = float(value) if not isinstance(value, bool) else math.nan
    except (TypeError, ValueError, OverflowError):
        result = math.nan
    if not math.isfinite(result) or not limits[0] <= result <= limits[1]:
        raise InputError(f'{name} must be between {limits[0]} and {limits[1]}.')
    return result


def validate_observations(region, rows):
    if not isinstance(region, str) or region not in LIMITS:
        raise InputError('Choose Greater Bengaluru or Sinthan Pass.')
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise InputError(f'Provide 1 to {MAX_ROWS} observation rows.')
    clean = []
    for line, row in enumerate(rows, 2):
        try:
            if not isinstance(row, dict) or set(row) != set(COLUMNS):
                raise InputError('Each row must have the seven observation columns.')
            values = {k: v.strip() if isinstance(v, str) else v for k, v in row.items()}
            indicator = values['indicator']
            if not isinstance(indicator, str) or indicator not in LIMITS[region]:
                raise InputError('Use one of these indicators: ' + ', '.join(LIMITS[region]) + '.')
            source = values['source']
            if not isinstance(source, str) or not source or len(source) > 120:
                raise InputError('Enter a source of 1 to 120 characters.')
            try:
                stamp = date.fromisoformat(values['date']).isoformat()
                if values['date'] != stamp:
                    raise ValueError()
            except (TypeError, ValueError):
                raise InputError('Use a valid date in YYYY-MM-DD format.') from None
            provenance = values['provenance']
            if provenance not in ('observed', 'synthetic'):
                raise InputError('Provenance must be observed or synthetic.')
            clean.append(dict(indicator=indicator, longitude=number(values['longitude'], (-180, 180), 'Longitude'),
                              latitude=number(values['latitude'], (-90, 90), 'Latitude'),
                              value=number(values['value'], LIMITS[region][indicator], indicator),
                              source=source, date=stamp, provenance=provenance))
        except InputError as exc:
            raise InputError(f'Row {line}: {exc}') from exc
    return clean


def import_observations(region, contents):
    if not isinstance(contents, str) or len(contents.encode('utf-8')) > 100_000:
        raise InputError('Choose a CSV under 100 KB.')
    try:
        reader = csv.DictReader(io.StringIO(contents.lstrip('\ufeff')), strict=True)
        header = reader.fieldnames or []
        if len(header) != len(COLUMNS) or set(header) != set(COLUMNS):
            raise InputError('Required columns: ' + ', '.join(COLUMNS) + '.')
        rows = []
        for row in reader:
            if len(rows) == MAX_ROWS:
                raise InputError(f'Provide up to {MAX_ROWS} observation rows.')
            rows.append(row)
    except csv.Error as exc:
        raise InputError('Could not read the CSV. Check its quoting and columns.') from exc
    return validate_observations(region, rows)
