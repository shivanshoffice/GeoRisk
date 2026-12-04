import {TerrainMap, riskColor} from './map.js';

const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const state = {meta:null, request:null, result:null, selected:null, sequence:0, survey:[], weights:null, replay:false};
let toast, timer;

$('city-workspace').hidden = window.location.pathname !== '/corridor/';

function notify(message, duration = 4000) {
  clearTimeout(toast);
  $('status').textContent = message;
  if (duration) toast = setTimeout(() => { $('status').textContent = ''; },duration);
}

async function fetchData(url, request) {
  const reply = await fetch(`.${url}`, request === undefined ? {} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(request),
  });
  if (!reply.ok) {
    const data = await reply.json().catch(() => ({}));
    throw new Error(data.error || 'The local API did not complete this request.');
  }
  return reply;
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function sourceLink(url) {
  if (!/^https?:\/\//i.test(url || '')) return null;
  const link = element('a','Open source');
  link.href = url;
  link.target = '_blank';
  link.rel = 'noreferrer';
  return link;
}

const map = new TerrainMap($('map'), item => {
  if (typeof item === 'string') {
    state.selected = item;
    renderEvidence();
    return;
  }
  cancelDraw();
  const names = {Point:'Location assessment', LineString:'Drawn road corridor', Polygon:'Area assessment'};
  assess(item, names[item.type], true);
}, scale => { $('scale').textContent = scale >= 1000 ? `≈ ${(scale/1000).toFixed(1)} km / 75 px` : `≈ ${scale} m / 75 px`; });

function chainage(value) {
  const meters = Math.round(value);
  return `${Math.floor(meters/1000)}+${String(meters%1000).padStart(3,'0')}`;
}

function location(item) {
  return item.start_m == null ? `${item.area_km2} km² footprint` : `CH ${chainage(item.start_m)}–${chainage(item.end_m)}`;
}

function chip(node, score, text) {
  node.textContent = text;
  node.classList.toggle('high',score >= 60);
}

function renderEvidence() {
  const r = state.result;
  if (!r) return;
  const byId = new Map(r.items.map(item => [item.id,item]));
  const top = r.top_ids.map(id => byId.get(id));
  const leading = top[0];
  const selected = byId.get(state.selected) || leading || r.items[0];
  const road = r.mode === 'corridor';
  $('title').textContent = r.name;
  $('type').textContent = {corridor:'Road corridor',area:'Study area',point:'Location'}[r.mode];
  $('dimensions').textContent = road ? `${(r.length_m/1000).toFixed(2)} km · ${r.items.length} segments` : location(selected);
  $('highest-label').textContent = road ? 'Highest segment score' : 'Screening score';
  $('highest').textContent = leading ? `${leading.score.toFixed(1)}` : '—';
  chip($('band'),leading?.score,leading?.band || 'No score');
  $('driver').textContent = leading?.driver || 'Main driver unavailable';
  const covered = r.items.filter(item => item.coverage_pct > 0);
  $('coverage').textContent = road ? `${covered.length} of ${r.items.length}` : `${selected.coverage_pct}%`;
  $('coverage-note').textContent = road ? 'Segments intersect the data pack' : 'Footprint within the data pack';
  $('rank-title').textContent = road ? 'Top 5 riskiest segments' : 'Assessment result';
  $('rank-caption').textContent = road ? 'Ranked by weighted score' : 'Based on available parameters';
  $('rank').replaceChildren();
  for (const item of road ? top : [selected]) {
    const button = element('button',null,'rank-row'+(item.id===selected.id?' selected':''));
    button.type = 'button';
    button.setAttribute('aria-pressed',String(item.id===selected.id));
    const description = element('span');
    description.append(element('strong',road ? `${item.id} · ${location(item)}` : location(item)));
    description.append(element('small',(item.driver || 'Main driver unavailable') + (item.watch ? ' · Rain watch' : '')));
    const score = element('span',item.score?.toFixed(1) ?? '—','rank-score');
    score.style.color = riskColor(item.score);
    button.append(element('span',item.rank || '—','ordinal'),description,score);
    button.onclick = () => { state.selected = item.id; renderEvidence(); };
    $('rank').append(button);
  }
  if (road && !top.length) $('rank').append(element('p','No segments have scores in the bundled coverage.','empty'));
  $('selected-title').textContent = (road ? `${selected.id} · ` : '') + location(selected) + (selected.watch ? ' · Rain watch' : '');
  chip($('selected-score'),selected.score,selected.score == null ? 'No score' : `${selected.score.toFixed(1)} / 100`);
  const opened = new Set(all('#parameters details[open]').map(node => node.dataset.indicator));
  $('parameters').replaceChildren();
  for (const p of selected.parameters) {
    const row = element('details',null,'indicator');
    row.dataset.indicator = p.id;
    row.open = opened.has(p.id);
    const heading = element('summary');
    const score = element('span',p.score == null ? '—' : p.score.toFixed(0),p.provenance);
    score.style.color = riskColor(p.score);
    heading.append(element('strong',p.label),element('span',p.display),score);
    if (p.provenance === 'derived' && p.derivation) {
      const method = element('small',null,'derived-method');
      method.append(element('b','Derived'),element('span',p.derivation));
      heading.append(method);
    }
    const info = element('div',null,'detail');
    const provenance = {real:'Published or observed',derived:'Derived or modelled',synthetic:'Synthetic · excluded from composite scoring',unavailable:'No data'}[p.provenance];
    info.append(element('p',`${p.provenance === 'derived' && p.derivation ? '' : provenance + ' · '}${p.source || 'Source unavailable'} · As of ${p.as_of || 'unknown'}`),
      element('p',p.method || 'Method unavailable.'));
    if (p.score != null) info.append(element('p',`${p.aggregation} · parameter risk ${p.score.toFixed(1)}/100 · weighted contribution ${p.contribution == null ? '—' : p.contribution.toFixed(1)}`));
    const link = sourceLink(p.source_url);
    if (link) info.append(link);
    if (p.id === 'flood' && selected.modelled_river_flood) {
      const flood = selected.modelled_river_flood;
      info.append(element('p',flood.mapped_cells
        ? `JRC 100-year model · ${flood.mapped_cells} intersecting cells · highest mapped depth class ${flood.depth_class}`
        : 'JRC 100-year model · no depth class mapped for this footprint.'));
      const floodLink = sourceLink(flood.source_url);
      if (floodLink) info.append(floodLink);
    }
    row.append(heading,info);
    $('parameters').append(row);
  }
  $('watch-note').textContent = r.weather
    ? `${r.weather.rain_next_24h_mm} mm forecast in 24 h · ${r.weather.valid_from.slice(0,10)} archive · ${r.items.filter(i=>i.watch).length} flagged`
    : 'Upload dated crack observations or replay an archived forecast.';
  map.selected = selected.id;
  map.result = r;
  map.draw();
}

function busy(active) {
  for (const node of [$('pdf'),...all('[data-export]')]) node.disabled = active || !state.result;
}

async function assess(geometry, name, fit = false, preserve = false) {
  if (!geometry) return;
  const serial = ++state.sequence;
  busy(true);
  const request = {geometry,name,weights:{...state.weights},buffer_m:Number($('buffer').value),
    segment_m:Number($('segment').value),survey:state.survey,rainfall_watch:state.replay};
  try {
    const result = await (await fetchData('/api/assess',request)).json();
    if (serial !== state.sequence) return;
    state.result = result;
    state.request = request;
    if (!preserve) state.selected = result.top_ids[0] || result.items[0]?.id;
    renderEvidence();
    if (fit) map.fit(result.geometry);
  } catch (error) {
    if (serial === state.sequence) notify(error.message,7000);
  } finally {
    if (serial === state.sequence) busy(false);
  }
}

function reweight() {
  clearTimeout(timer);
  timer = setTimeout(() => assess(state.request?.geometry,state.request?.name,false,true),100);
}

async function sample() {
  try {
    const input = await (await fetchData('/data/sample-corridor.geojson')).json();
    await assess(input.geometry,'Sinthan Pass approach',true);
  } catch (error) { notify(error.message); }
}

function openDialog(title) {
  $('dialog-title').textContent = title;
  $('dialog-body').replaceChildren();
  if (!$('dialog').open) $('dialog').showModal();
  return $('dialog-body');
}

function formInput(parent, label, initial, type = 'text') {
  const item = element('label',null,'form-row');
  item.append(element('span',label));
  const input = element('input');
  input.type = type;
  input.value = initial;
  item.append(input);
  parent.append(item);
  return input;
}

function dialogButton(parent,text,handler, primary = false) {
  const button = element('button',text,'button'+(primary?' primary':''));
  button.type = 'button';
  button.onclick = handler;
  parent.append(button);
  return button;
}

function weightsDialog() {
  if (!state.meta) return;
  const content = openDialog('Owner weights');
  content.append(element('p','The model scales active weights over the groups with available evidence. Changes update the map and rankings.'));
  for (const [key,label] of Object.entries(state.meta.groups)) {
    const row = element('div',null,'form-row');
    const input = element('input');
    const title = element('label',label);
    title.htmlFor = input.id = 'weight-'+key;
    const value = element('output',state.weights[key]);
    title.append(value);
    input.type = 'range'; input.min = 0; input.max = 100; input.value = state.weights[key];
    input.oninput = () => {
      const next = Number(input.value);
      if (!next && !Object.entries(state.weights).some(([group, weight]) => group !== key && weight > 0)) {
        input.value = state.weights[key];
        return;
      }
      value.textContent = state.weights[key] = next;
      busy(true);
      reweight();
    };
    row.append(title,input);
    content.append(row);
  }
  dialogButton(content,'Reset weights',() => { state.weights = {...state.meta.weights}; weightsDialog(); busy(true); reweight(); });
}

function sourcesDialog() {
  if (!state.meta) return;
  const content = openDialog('Data catalogue');
  content.append(element('p',`${state.meta.region} · ${state.meta.data_version} · model ${state.meta.model_version}`));
  for (const source of state.meta.sources) {
    const row = element('details',null,'source');
    row.append(element('summary',`${source.label} · ${source.provenance}`));
    row.append(element('p',`${source.source || 'Source unavailable'} · ${source.as_of || 'Date unavailable'}`));
    row.append(element('p',source.method));
    if (source.attribution) row.append(element('p',source.attribution));
    const link = sourceLink(source.source_url);
    if (link) row.append(link);
    if (source.supporting_evidence) {
      const support = source.supporting_evidence;
      row.append(element('p',`${support.label} · ${support.mapped_cell_count} mapped cells in the regional extent · ${support.method}`));
      const supportLink = sourceLink(support.source_url);
      if (supportLink) row.append(supportLink);
    }
    content.append(row);
  }
}

function apiDialog() {
  if (!state.request) { notify('Run an assessment first.'); return; }
  const content = openDialog('API inspector');
  const endpoint = new URL('./api/assess', window.location.href);
  content.append(element('p',`POST ${endpoint.pathname}`),element('pre',JSON.stringify(state.request,null,2)));
  content.append(element('p','200 OK · JSON response'),element('pre',JSON.stringify(state.result,null,2)));
  dialogButton(content,'Download response JSON',() => save(new Blob([JSON.stringify(state.result,null,2)],{type:'application/json'}),'georisk-api-response.json'));
}

function batchDialog() {
  const content = openDialog('Rank a batch of locations');
  content.append(element('p','Upload a CSV with id, longitude and latitude columns. A batch can contain up to 100 assets.'));
  const field = formInput(content,'Asset file','','file');
  field.accept = '.csv';
  const out = element('div');
  dialogButton(content,'Rank assets',async () => {
    if (!field.files[0]) { notify('Choose a CSV file.'); return; }
    try {
      const reply = await fetchData('/api/batch',{contents:await field.files[0].text(),weights:state.weights,buffer_m:Number($('buffer').value)});
      const {assets} = await reply.json();
      const table = element('table',null,'batch-table');
      const header = element('tr');
      for (const value of ['Asset','Score','Main driver or status']) header.append(element('th',value,'batch-cell'));
      table.append(header);
      for (const a of assets) {
        const row = element('tr');
        for (const value of [a.id,a.score?.toFixed(1) ?? '—',a.error || a.driver || 'No covered data']) row.append(element('td',value,'batch-cell'));
        table.append(row);
      }
      out.replaceChildren(assets.length ? table : element('p','The file has no assets.'));
    } catch (error) { out.replaceChildren(element('p',error.message)); }
  },true);
  content.append(out);
}

function coordinateDialog() {
  const content = openDialog('Assess coordinates');
  const lng = formInput(content,'Longitude',state.meta?.reference[0] ?? 75.4978,'number');
  const lat = formInput(content,'Latitude',state.meta?.reference[1] ?? 33.5826,'number');
  lng.step = lat.step = 'any';
  dialogButton(content,'Assess location',() => {
    if (!lng.value || !lat.value || !lng.checkValidity() || !lat.checkValidity()) { notify('Enter both coordinates.'); return; }
    $('dialog').close();
    assess({type:'Point',coordinates:[Number(lng.value),Number(lat.value)]},'Location assessment',true);
  },true);
}

function save(blob,name) {
  const link = element('a');
  const url = URL.createObjectURL(blob);
  link.href=url;
  link.download=name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url),2000);
}

async function download(format) {
  if (!state.request) return;
  try {
    const reply = await fetchData(format === 'pdf' ? '/api/report.pdf' : '/api/export.'+format,state.request);
    save(await reply.blob(),`georisk-assessment.${format}`);
    notify(format === 'pdf' ? 'Report generated.' : 'Export downloaded.');
  } catch (error) { notify(error.message); }
}

function cancelDraw() {
  map.start(null);
  $('draw-instructions').hidden = true;
  all('.draw').forEach(node => node.classList.remove('active'));
}

function drawMode(node) {
  const mode = node.dataset.mode;
  if (map.mode === mode) { cancelDraw(); return; }
  cancelDraw();
  map.start(mode);
  node.classList.add('active');
  const box = $('draw-instructions');
  box.hidden = false;
  box.querySelector('span').textContent = {point:'Click to place a pin',line:'Click to add road vertices',polygon:'Click to outline the study area'}[mode];
  $('finish').hidden = mode === 'point';
}

all('[data-dialog]').forEach(btn => { btn.onclick = () => {
  const actions = {weights:weightsDialog,sources:sourcesDialog,api:apiDialog,batch:batchDialog,workspace:() => window.scrollTo({top:0,behavior:'smooth'})};
  actions[btn.dataset.dialog]();
}; });
all('[data-export]').forEach(btn => { btn.onclick = () => download(btn.dataset.export); });
all('.draw').forEach(btn => { btn.onclick = () => drawMode(btn); });
$('close').onclick = () => $('dialog').close();
$('coordinates').onclick = coordinateDialog;
$('reference').onclick = () => {
  if (!state.meta) return;
  cancelDraw();
  assess({type:'Point',coordinates:state.meta.reference},'Legacy portal reference pin',true);
};
$('pdf').onclick = () => download('pdf');
$('plus').onclick = () => map.zoom(1.3);
$('minus').onclick = () => map.zoom(.77);
$('fit').onclick = () => map.fit(state.result?.geometry);
$('sample').onclick = () => { cancelDraw(); sample(); };
$('upload').onclick = () => $('geometry-file').click();
$('survey-upload').onclick = () => $('survey-file').click();
$('finish').onclick = () => {
  const count = map.mode === 'polygon' ? 3 : 2;
  if (map.draft.length < count) notify(`Add at least ${count} vertices.`);
  else map.finish();
};
$('cancel').onclick = cancelDraw;
$('buffer').onchange = $('segment').onchange = () => assess(state.request?.geometry,state.request?.name,false,true);
$('geometry-file').onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 3_000_000) throw new Error('Choose a file under 3 MB.');
    const data = await (await fetchData('/api/import',{filename:file.name,contents:await file.text()})).json();
    await assess(data.geometry,file.name.replace(/\.[^.]+$/,''),true);
  } catch (error) { notify(error.message,7000); }
  event.target.value = '';
};
$('survey-file').onchange = async event => {
  const file = event.target.files[0];
  if (!file || !state.request) return;
  try {
    if (file.size > 500_000) throw new Error('Choose a JSON survey under 500 KB.');
    const survey = JSON.parse((await file.text()).replace(/^\uFEFF/,''));
    const request = {...state.request,survey};
    await fetchData('/api/assess',request);
    state.survey = survey;
    await assess(request.geometry,request.name,false,true);
    notify(`Loaded ${survey.length} dated crack observations.`);
  } catch (error) { notify(error.message,7000); }
  event.target.value = '';
};
$('watch').onclick = () => {
  if (!state.meta?.weather) { notify('The archived forecast is unavailable.'); return; }
  state.replay = !state.replay;
  $('watch').setAttribute('aria-pressed',String(state.replay));
  assess(state.request?.geometry,state.request?.name,false,true);
};
$('change-name').onclick = () => {
  if (!state.request) return;
  const content = openDialog('Rename assessment');
  const input = formInput(content,'Assessment name',state.result.name);
  input.maxLength = 110;
  dialogButton(content,'Save name',() => {
    if (!input.value.trim()) return;
    $('dialog').close();
    assess(state.request.geometry,input.value.trim(),false,true);
  },true);
};

busy(true);
try {
  state.meta = await (await fetchData('/api/meta')).json();
  state.weights = {...state.meta.weights};
  map.bounds = state.meta.bounds;
  $('data-version').textContent = state.meta.data_version;
  $('rail-version').textContent = 'Model '+state.meta.model_version+' · Sinthan Pass';
  $('date').textContent = 'Retrieved '+(state.meta.data_updated_at || 'date unavailable');
  const baseTask = fetchData('/data/base.json').then(res=>res.json()).then(base=>{map.base=base;map.draw();})
    .catch(error=>notify(error.message));
  await sample();
  await baseTask;
} catch (error) { notify(error.message,0); }
