"""Downloadable assessment report, generated from the scored API result."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as Raster
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from shapely.geometry import shape

from model import BOUNDS, GROUPS

TEAL = colors.HexColor('#17675e')
INK = colors.HexColor('#183634')
MUTED = colors.HexColor('#4f6462')
PALE = colors.HexColor('#eaf3ef')


class AssessmentMap(Flowable):
    def __init__(self, result):
        super().__init__()
        self.result = result
        self.width, self.height = 174*mm, 83*mm

    def draw(self):
        from math import cos, radians
        canvas = self.canv
        xmin, ymin, xmax, ymax = shape(self.result['geometry']).bounds
        dx, dy = max(.014, xmax-xmin), max(.009, ymax-ymin)
        ratio = self.width/self.height/cos(radians((ymin+ymax)/2))
        dy = max(1.25*dy, 1.25*dx/ratio)
        dx = dy*ratio
        west, south = (xmin+xmax-dx)/2, (ymin+ymax-dy)/2

        def xy(coords):
            return ((coords[0]-west)/dx*self.width, (coords[1]-south)/dy*self.height)

        canvas.saveState()
        clip = canvas.beginPath()
        clip.rect(0, 0, self.width, self.height)
        canvas.clipPath(clip, stroke=0)
        canvas.setFillColor(PALE)
        canvas.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        a, b = xy(BOUNDS[:2]), xy(BOUNDS[2:])
        tile = Path(__file__).resolve().parent/'data'/'terrain.png'
        if tile.exists() and a[0] < self.width and a[1] < self.height and b[0] > 0 and b[1] > 0:
            with Raster.open(tile) as image:
                canvas.drawImage(ImageReader(image), *a, width=b[0]-a[0], height=b[1]-a[1])
        canvas.setLineCap(1)
        canvas.setLineJoin(1)
        for item in self.result['items']:
            geom = shape(item['geometry'])
            score = item['score']
            color = '#697e7a' if score is None else (
                '#087e67' if score < 20 else '#528727' if score < 40 else '#9a620b' if score < 60 else
                '#c74f26' if score < 80 else '#ad2e36')
            canvas.setFillColor(colors.HexColor(color))
            if geom.geom_type == 'Point':
                canvas.setStrokeColor(colors.white)
                canvas.circle(*xy(geom.coords[0]), 4, stroke=1, fill=1)
                continue
            if geom.geom_type == 'LineString':
                rings = [geom.coords]
            else:
                polys = [geom] if geom.geom_type == 'Polygon' else geom.geoms
                rings = [ring.coords for poly in polys for ring in (poly.exterior, *poly.interiors)]
            path = canvas.beginPath()
            for coords in rings:
                path.moveTo(*xy(coords[0]))
                for coord in coords[1:]:
                    path.lineTo(*xy(coord))
            canvas.setStrokeColor(colors.white)
            canvas.setLineWidth(5)
            canvas.drawPath(path)
            canvas.setStrokeColor(colors.HexColor(color))
            canvas.setLineWidth(2.9)
            canvas.drawPath(path)
            if item['watch']:
                canvas.setStrokeColor(colors.HexColor('#74d3eb'))
                canvas.setLineWidth(2)
                canvas.setDash(3, 3)
                canvas.drawPath(path)
                canvas.setDash()
        canvas.setFillColor(INK)
        canvas.setFont('Helvetica-Bold', 9)
        canvas.drawRightString(self.width-10, self.height-13, 'N')
        canvas.restoreState()


def make_report(result):
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=17*mm, rightMargin=17*mm,
                            topMargin=25*mm, bottomMargin=20*mm, title=f"GeoRisk Atlas | {result['name']}",
                            author='GeoRisk Atlas')
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle('Copy', fontName='Helvetica', fontSize=9, leading=13, textColor=INK))
    styles.add(ParagraphStyle('Cell', parent=styles['Copy'], fontSize=8, leading=10))
    styles.add(ParagraphStyle('CellRight', parent=styles['Cell'], alignment=TA_RIGHT))
    styles.add(ParagraphStyle('HeaderCell', parent=styles['Cell'], textColor=colors.white, fontName='Helvetica-Bold'))
    styles.add(ParagraphStyle('Section', fontName='Helvetica-Bold', fontSize=13, leading=16,
                              textColor=TEAL, spaceBefore=12, spaceAfter=5, keepWithNext=True))
    styles['Title'].textColor = INK
    styles['Title'].fontSize = 23
    styles['Title'].leading = 27
    styles['Title'].alignment = 0

    def para(value, style='Copy'):
        return Paragraph(escape(str(value if value is not None else 'No data')), styles[style])

    def table(head, rows, widths):
        data = [[para(value, 'HeaderCell') for value in head]]
        data.extend([[para(value, 'Cell') for value in row] for row in rows])
        t = Table(data, colWidths=[x*mm for x in widths], repeatRows=1, hAlign='LEFT')
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), TEAL), ('ROWBACKGROUNDS', (0, 1), (-1, -1), [PALE, colors.white]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        return t

    def stamp(canvas, page):
        width, height = A4
        canvas.setStrokeColor(PALE)
        canvas.line(17*mm, height-17*mm, width-17*mm, height-17*mm)
        canvas.setFillColor(TEAL)
        canvas.setFont('Helvetica-Bold', 9)
        canvas.drawString(17*mm, height-13*mm, 'GEORISK ATLAS')
        canvas.setFillColor(MUTED)
        canvas.setFont('Helvetica', 8)
        canvas.drawString(17*mm, 12*mm, 'Consulting screening assessment')
        canvas.drawRightString(width-17*mm, 12*mm, f'Page {page.page}')

    ranked = sorted(result['items'], key=lambda i: i.get('rank', 9999))
    lead = ranked[0]
    corridor = result['mode'] == 'corridor'
    size = (f"{result['length_m']/1000:.2f} km | {len(ranked)} segments | {result['buffer_m']:g} m each side"
            if corridor else f"{lead['area_km2']:g} km² footprint")
    story = [
        para('GEOHAZARD SCREENING'), Spacer(1, 4*mm), para(result['name'], 'Title'),
        para(f"{result['region']}  |  {size}"), Spacer(1, 3*mm),
        para(f"Generated {result['generated_at']}  |  Data {result['data_version']}  |  Model {result['model_version']}"),
        para(f"Data last updated {result['data_updated_at'] or 'unavailable'}"),
        para('Executive summary', 'Section'),
        para((f"Highest screening score {lead['score']}/100 ({lead['band']}). Main driver {lead['driver'] or 'none'}."
              if lead['score'] is not None else 'The supplied geometry has no scored indicators in the regional data pack.')),
        para('Scores are relative screening indices. Site investigation and applicable engineering codes govern design decisions.'),
        Spacer(1, 3*mm), AssessmentMap(result),
        para('Terrain © Copernicus DEM GLO-30 | Low to high risk runs green to red.'),
        para('Owner weights', 'Section'),
        para('  |  '.join(f"{label} {result['weights'][key]:g}" for key, label in GROUPS.items())),
        para('The model normalizes the active weights over available groups. Uploaded synthetic values can contribute to this session scenario.'
             if result.get('scenario') else 'The model normalizes the active weights over available groups. Scores use published, derived or observed values.'),
    ]
    if (scenario := result.get('scenario')):
        baseline = scenario['baseline_score']
        story += [para('Session CSV scenario', 'Section'),
                  para(f"{scenario['matched']} of {scenario['uploaded']} observations intersect the assessment. "
                       f"{scenario['synthetic']} matching observations are synthetic. "
                       f"Highest score before upload {baseline if baseline is not None else 'unavailable'}. "
                       f"Scenario score {lead['score'] if lead['score'] is not None else 'unavailable'}.")]
    if result.get('weather'):
        weather = result['weather']
        timing = (f"Forecast window {weather['valid_from']} to {weather['valid_to']}." if weather.get('valid_from')
                  else f"Fetched {weather['fetched_at']}.")
        watched = sum(i['watch'] for i in ranked)
        story += [para('Rainfall watch', 'Section'),
                  para(f"{weather['rain_next_24h_mm']:g} mm forecast 24-hour rainfall from {weather['source']} "
                       f"({weather['mode']}). {timing} {watched} segments flagged. "
                       f"Watch threshold {result['rain_threshold_mm']} mm and landslide class 4 or 5.")]
    elif corridor and result.get('rainfall_mode') != 'off':
        story += [para('Rainfall watch', 'Section'), para('Forecast unavailable. No watch status could be assigned.')]
    if corridor:
        story += [PageBreak(), para('Segment ranking', 'Section'), table(
            ['Rank', 'Segment', 'Chainage (km)', 'Score', 'Main driver', 'Coverage', 'Watch'],
            [[i.get('rank', '-'), i['id'], f"{i['start_m']/1000:.3f} - {i['end_m']/1000:.3f}",
              i['score'], i['driver'], f"{i['coverage_pct']:g}%", 'Yes' if i['watch'] else '']
             for i in ranked], [12, 18, 35, 14, 56, 22, 17])]
    def evidence_text(parameter):
        parts = [parameter['provenance'].capitalize()]
        if parameter.get('derivation'):
            parts.append(parameter['derivation'])
        parts.extend([parameter['source'] or 'No source', parameter['as_of'] or 'Date unavailable'])
        return ' | '.join(parts)

    story += [para(f"Indicator evidence | {lead['id']}" if corridor else 'Indicator evidence', 'Section'), table(
        ['Indicator', 'Value', 'Score', 'Evidence and source date'],
        [[p['label'], p['display'], p['score'],
          evidence_text(p)]
         for p in lead['parameters']], [50, 35, 18, 71]),
        para('Source methods', 'Section')]
    for p in lead['parameters']:
        story.append(para(f"{p['label']} | {p['aggregation']} | {p['method'] or 'Method unavailable'}", 'Cell'))
        url = p.get('source_url') or ''
        if url.startswith(('https://', 'http://')):
            from xml.sax.saxutils import quoteattr
            story.append(Paragraph(f'<link href={quoteattr(url)} color="#17675e">Open source record</link>', styles['Cell']))
        story.append(Spacer(1, 2*mm))
    doc.build(story, onFirstPage=stamp, onLaterPages=stamp)
    return output.getvalue()
