const RAD = Math.PI / 180;
const zoomScale = 111320;
export function riskColor(value) {
  if (value == null) return '#697e7a';
  if (value < 20) return '#087e67';
  if (value < 40) return '#528727';
  if (value < 60) return '#9a620b';
  if (value < 80) return '#c74f26';
  return '#ad2e36';
}

export class TerrainMap {
  constructor(canvas, onPick, onStatus) {
    this.canvas = canvas;
    this.context = canvas.getContext('2d');
    this.onPick = onPick;
    this.onStatus = onStatus;
    this.center = [75.505, 33.585];
    this.cos = Math.cos(this.center[1] * RAD);
    this.scale = .035;
    this.draft = [];
    this.image = new Image();
    this.image.onload = () => this.draw();
    this.image.src = new URL('./data/terrain.png', import.meta.url).href;
    this.resize = new ResizeObserver(() => {
      const ratio = window.devicePixelRatio || 1;
      this.w = canvas.clientWidth;
      this.h = canvas.clientHeight;
      canvas.width = Math.max(1, Math.round(this.w * ratio));
      canvas.height = Math.max(1, Math.round(this.h * ratio));
      this.context.setTransform(ratio, 0, 0, ratio, 0, 0);
      this.draw();
    });
    this.resize.observe(canvas);
    canvas.addEventListener('wheel', event => {
      event.preventDefault();
      this.zoom(event.deltaY < 0 ? 1.22 : .82, [event.offsetX, event.offsetY]);
    }, {passive: false});
    canvas.addEventListener('pointerdown', event => {
      if (event.button !== 0) return;
      this.press = {id: event.pointerId, start: [event.offsetX, event.offsetY], center: [...this.center]};
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener('pointermove', event => {
      if (!this.press || this.mode) return;
      const [dx, dy] = [event.offsetX - this.press.start[0], event.offsetY - this.press.start[1]];
      if (Math.hypot(dx, dy) > 3 || this.press.moved) {
        this.press.moved = true;
        this.center = [this.press.center[0] - dx / (zoomScale * this.cos * this.scale),
          this.press.center[1] + dy / (zoomScale * this.scale)];
        this.draw();
      }
    });
    canvas.addEventListener('pointercancel', () => { this.press = null; });
    canvas.addEventListener('pointerup', event => {
      if (this.press && !this.press.moved) this.pick([event.offsetX, event.offsetY]);
      this.press = null;
    });
    canvas.addEventListener('dblclick', () => { if (this.mode && this.mode !== 'point') this.finish(); });
  }

  pixel([lon, lat]) {
    return [this.w / 2 + (lon - this.center[0]) * zoomScale * this.scale * this.cos,
      this.h / 2 - (lat - this.center[1]) * zoomScale * this.scale];
  }

  coordinate([x, y]) {
    return [this.center[0] + (x - this.w / 2) / (zoomScale * this.scale * this.cos),
      this.center[1] - (y - this.h / 2) / (zoomScale * this.scale)];
  }

  zoom(factor, pixel = [this.w / 2, this.h / 2]) {
    const anchor = this.coordinate(pixel);
    this.scale = Math.max(.008, Math.min(4, this.scale * factor));
    const after = this.coordinate(pixel);
    this.center = this.center.map((value, index) => value + anchor[index] - after[index]);
    this.draw();
  }

  fit(geometry) {
    if (!geometry || !this.w) { this.draw(); return; }
    const bounds = [Infinity, Infinity, -Infinity, -Infinity];
    function visit(coords) {
      if (typeof coords[0] === 'number') {
        bounds[0] = Math.min(bounds[0], coords[0]);
        bounds[1] = Math.min(bounds[1], coords[1]);
        bounds[2] = Math.max(bounds[2], coords[0]);
        bounds[3] = Math.max(bounds[3], coords[1]);
      } else coords.forEach(visit);
    }
    visit(geometry.coordinates);
    const [w,s,e,n] = bounds;
    this.center = [(w+e)/2,(s+n)/2];
    this.scale = Math.max(.008, Math.min(.35, (this.w - 95) / Math.max(1600,(e-w)*zoomScale*this.cos),
      (this.h - 105) / Math.max(1600,(n-s)*zoomScale)));
    this.draw();
  }

  path(geom) {
    const ctx = this.context;
    const trace = (vertices, close) => {
      vertices.forEach((v,i) => i ? ctx.lineTo(...this.pixel(v)) : ctx.moveTo(...this.pixel(v)));
      if (close) ctx.closePath();
    };
    ctx.beginPath();
    if (geom.type === 'LineString') trace(geom.coordinates, false);
    if (geom.type === 'MultiLineString') geom.coordinates.forEach(line => trace(line, false));
    if (geom.type === 'Polygon') geom.coordinates.forEach(ring => trace(ring, true));
    if (geom.type === 'MultiPolygon') geom.coordinates.forEach(poly => poly.forEach(ring => trace(ring, true)));
    if (geom.type === 'Point') ctx.arc(...this.pixel(geom.coordinates), 5.5, 0, 2*Math.PI);
  }

  line(geometry, color, width, dash = []) {
    const ctx = this.context;
    this.path(geometry);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.setLineDash(dash);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  draw() {
    if (!this.w) return;
    const ctx = this.context;
    ctx.fillStyle = '#e2eade';
    ctx.fillRect(0,0,this.w,this.h);
    const bounds = this.bounds;
    if (bounds && this.image.complete && this.image.naturalWidth) {
      const a = this.pixel([bounds[0],bounds[3]]);
      const b = this.pixel([bounds[2],bounds[1]]);
      ctx.drawImage(this.image, ...a, b[0]-a[0], b[1]-a[1]);
    }
    ctx.lineJoin = ctx.lineCap = 'round';
    const base = this.base?.features || [];
    for (const feature of base) {
      const {kind} = feature.properties;
      if (kind === 'stream') this.line(feature.geometry, '#5096a982', 1.35);
      if (kind === 'road') {
        this.line(feature.geometry, '#f7f5e6bb', 3);
        this.line(feature.geometry, '#7f8d7299', 1.35);
      }
    }
    for (const feature of base) {
      const {kind, name} = feature.properties;
      if (feature.geometry.type !== 'Point' || !name || !['place','reference'].includes(kind)) continue;
      const [x,y] = this.pixel(feature.geometry.coordinates);
      if (x < 5 || y < 10 || x > this.w-10 || y > this.h-20) continue;
      const reference = kind === 'reference';
      if (!reference && this.scale < .04 && !/sinthan/i.test(name)) continue;
      ctx.fillStyle = reference ? '#6c4a8a' : '#425c4d';
      ctx.beginPath();
      ctx.arc(x,y,reference ? 4 : 2.5,0,2*Math.PI);
      ctx.fill();
      ctx.font = '600 11px Segoe UI, sans-serif';
      ctx.lineWidth = 3;
      ctx.strokeStyle = '#f3f8ec';
      const left = Math.min(x+7,this.w-ctx.measureText(name).width-5);
      ctx.strokeText(name,left,y-6);
      ctx.fillText(name,left,y-6);
    }
    const items = this.result?.items || [];
    const selected = items.find(item => item.id === this.selected);
    if (selected) {
      this.path(selected.footprint);
      ctx.fillStyle = '#fff4b552';
      ctx.fill('evenodd');
      this.line(selected.footprint,'#52542b99',1.5,[4,4]);
    }
    for (const item of items) {
      if (item.geometry.type === 'LineString') this.line(item.geometry, '#fffdf2', item === selected ? 13 : 8.5);
    }
    for (const item of [...items.filter(i => i !== selected), ...items.filter(i => i === selected)]) {
      const color = riskColor(item.score);
      if (item.geometry.type === 'LineString') {
        this.line(item.geometry, color, item === selected ? 8.5 : 5.5, item.score == null ? [2,4] : []);
        if (item.watch) this.line(item.geometry, '#f1deb9', 2, [2,7]);
      } else {
        this.path(item.geometry);
        ctx.fillStyle = item.geometry.type === 'Point' ? color : color+'42';
        ctx.fill('evenodd');
        this.line(item.geometry,color,2,item.score == null ? [2,4] : []);
      }
    }
    if (this.draft.length > 1) this.line({type:'LineString',coordinates:this.draft},'#145f55',3,[5,3]);
    for (const vertex of this.draft) {
      this.path({type:'Point',coordinates:vertex});
      ctx.fillStyle = '#145f55';
      ctx.fill();
    }
    this.onStatus(Math.round(75/this.scale));
  }

  start(mode) {
    this.mode = mode;
    this.draft = [];
    this.canvas.classList.toggle('drawing', Boolean(mode));
    this.draw();
  }

  finish() {
    if (this.mode === 'line' && this.draft.length >= 2) {
      this.onPick({type:'LineString',coordinates:this.draft});
    }
    if (this.mode === 'polygon' && this.draft.length >= 3) {
      this.onPick({type:'Polygon',coordinates:[[...this.draft,this.draft[0]]]});
    }
  }

  pick(pixel) {
    if (this.mode === 'point') {
      this.onPick({type:'Point',coordinates:this.coordinate(pixel)});
      return;
    }
    if (this.mode) {
      const geo = this.coordinate(pixel);
      if (this.draft.length && Math.hypot(...this.pixel(this.draft.at(-1)).map((v,i) => v-pixel[i])) < 4) return;
      this.draft.push(geo);
      this.draw();
      return;
    }
    let nearest, distance = 14;
    for (const item of this.result?.items || []) {
      if (item.geometry.type !== 'LineString') continue;
      const points = item.geometry.coordinates.map(v => this.pixel(v));
      for (let i=1;i<points.length;i++) {
        const [x,y] = points[i-1], [xx,yy] = points[i];
        const dx = xx-x, dy = yy-y;
        const t = Math.max(0,Math.min(1,((pixel[0]-x)*dx+(pixel[1]-y)*dy)/(dx*dx+dy*dy || 1)));
        const d = Math.hypot(pixel[0]-x-t*dx,pixel[1]-y-t*dy);
        if (d < distance) { distance = d; nearest = item.id; }
      }
    }
    if (nearest) this.onPick(nearest);
  }
}
