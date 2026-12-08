import {ForceVisualizer} from './visualizer_force.js';
import {RadarVisualizer} from './visualizer_radar.js';
import {element, renderAbstract, exportResults} from './abstract.js';
import {jobCard} from './job_card.js';

const $ = selector => document.querySelector(selector);
const force = new ForceVisualizer($('#force-canvas'));
const radar = new RadarVisualizer($('#radar-canvas'));
const PAGE = 40;
let roles = new Map(), controller = null, running = false, finished = false, selectedFile = null, labels = {};
let visibleLimit = PAGE, renderPending = false, sourceStates = new Map(), digest = null;

fetch('/api/fields')
  .then(response => { if (!response.ok) throw Error(); return response.json(); })
  .then(fields => fields.forEach(field => {
    labels[field.id] = field.label;
    const option = element('option', field.label);
    option.value = field.id;
    $('#field').append(option);
  }))
  .catch(() => error('Could not load fields. Check the local server and reload.'));

function error(message) { $('#form-error').textContent = message; $('#form-error').hidden = !message; }

function chooseFile(file) {
  error('');
  if (file && (!/\.(pdf|docx)$/i.test(file.name) || file.size > 8 * 1024 * 1024)) {
    error('Choose a PDF or DOCX no larger than 8 MB.');
    $('#resume').value = '';
    file = null;
  }
  selectedFile = file;
  $('#file-label').textContent = file ? file.name : 'Drop your resume here';
  $('#remove-file').hidden = !file;
}
$('#resume').addEventListener('change', event => chooseFile(event.target.files[0] || null));
$('#remove-file').addEventListener('click', () => { chooseFile(null); $('#resume').value = ''; });
const drop = $('#dropzone');
['dragenter', 'dragover'].forEach(type => drop.addEventListener(type, event => { event.preventDefault(); drop.classList.add('drag'); }));
['dragleave', 'drop'].forEach(type => drop.addEventListener(type, event => { event.preventDefault(); drop.classList.remove('drag'); }));
drop.addEventListener('drop', event => { if (!running) chooseFile(event.dataTransfer.files[0]); });

function mode(name) {
  const isForce = name === 'force';
  $('#force-canvas').hidden = !isForce;
  $('#radar-canvas').hidden = isForce;
  force.active = isForce;
  radar.active = !isForce;
  $('#force-tab').setAttribute('aria-pressed', String(isForce));
  $('#radar-tab').setAttribute('aria-pressed', String(!isForce));
  (isForce ? force : radar).resize();
}
$('#force-tab').addEventListener('click', () => mode('force'));
$('#radar-tab').addEventListener('click', () => mode('radar'));

function setRunning(value) {
  running = value;
  force.running = value;
  radar.running = value;
  $('#run').disabled = value;
  $('#sample').disabled = value;
  $('#cancel').hidden = !value;
  $('#live-indicator').classList.toggle('active', value);
  $('#live-indicator span').textContent = value ? 'RECEIVING SIGNALS' : 'DISCOVERY SYSTEM';
  $('#scan-state').classList.toggle('scanning', value);
  for (const input of $('#scan-form').querySelectorAll('input,select,textarea')) input.disabled = value;
  $('#remove-file').disabled = value;
}

function addActivity(message, status = '') {
  const li = element('li', message);
  li.dataset.status = status;
  $('#activity-log').prepend(li);
  while ($('#activity-log').children.length > 80) $('#activity-log').lastChild.remove();
}

function resetResults() {
  roles = new Map(); sourceStates = new Map(); digest = null; visibleLimit = PAGE; finished = false;
  force.reset(); radar.reset();
  $('#activity-log').replaceChildren();
  $('#portal-links').replaceChildren();
  $('#portals').hidden = true;
  $('#digest').hidden = true;
  $('#canvas-caption').hidden = false;
  $('#stat-sources').textContent = '0';
  $('#stat-roles').textContent = '0';
  $('#stat-fit').textContent = '0';
  clearFilters();
  render();
}

function updateStats() {
  const queried = [...sourceStates.values()].filter(value => ['complete', 'partial', 'error'].includes(value));
  $('#stat-sources').textContent = digest?.is_sample ? '0' : queried.length;
  $('#stat-roles').textContent = roles.size;
  $('#stat-fit').textContent = [...roles.values()].filter(role => role.score >= 75).length;
}

function addPortal(event) {
  if (!/^https?:\/\//i.test(event.url || '')) return;
  $('#portals').hidden = false;
  const a = element('a', `${event.source} ↗`);
  a.href = event.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.title = event.message;
  $('#portal-links').append(a);
}

function onEvent(event) {
  switch (event.event) {
    case 'profile': {
      $('#canvas-caption').hidden = true;
      const profile = event.profile;
      const details = [
        `${profile.skills.length} skills identified`,
        profile.fields.length ? profile.fields.map(key => labels[key] || key).join(' + ') : '',
        profile.degree_level || '', profile.graduation_year ? `graduating ${profile.graduation_year}` : '',
        profile.location ? `in ${profile.location}` : '',
      ].filter(Boolean).join(' · ');
      addActivity(`${details}. ${event.sources.length} sources selected.`);
      if (!profile.skills.length) addActivity('Add specific skills to improve match scoring.');
      if (!profile.location) addActivity('Add your state to rank nearby and remote roles first.');
      break;
    }
    case 'source_ping': sourceStates.set(event.source, 'querying'); addActivity(`${event.source} · querying`); break;
    case 'candidate_evaluated': $('#activity-count').textContent = `Evaluating · ${event.source}`; break;
    case 'role_found':
      roles.set(event.id, event); force.add(event); radar.add(event); scheduleRender(); break;
    case 'role_updated':
      roles.set(event.id, event); force.update(event); radar.update(event); scheduleRender(); break;
    case 'role_removed':
      roles.delete(event.id); force.remove(event.id); radar.remove(event.id); scheduleRender(); break;
    case 'enrichment': addActivity(`Posting check · ${event.message}`, event.status); break;
    case 'source_fallback': addActivity(`${event.source} · ${event.message}`, 'fallback'); break;
    case 'source_status':
      sourceStates.set(event.source, event.status);
      addActivity(`${event.source} · ${event.message}`, event.status);
      if (['portal', 'unconfigured', 'error'].includes(event.status)) addPortal(event);
      updateStats();
      break;
    case 'complete':
      finished = true;
      digest = event.graphical_abstract;
      renderAbstract(digest, labels);
      $('#scan-state').textContent = digest.is_sample ? 'Sample scan complete'
        : digest.unavailable_sources ? 'Complete · some sources unavailable' : 'Discovery complete';
      $('#activity-count').textContent = digest.is_sample ? 'Sample postings only' : `${digest.successful_sources} feeds completed`;
      if (digest.unavailable_sources) $('.telemetry').open = true;
      addActivity(`Scan complete · ${event.total_found} ${digest.is_sample ? 'sample' : 'unique'} listings.`);
      updateStats();
      render();
      break;
    case 'error': throw new Error(event.message);
  }
}

// POST SSE uses fetch streaming: EventSource supports GET only.
async function consume(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const {done, value} = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, {stream: true});
      buffer = buffer.replaceAll('\r\n', '\n');
      let index;
      while ((index = buffer.indexOf('\n\n')) !== -1) {
        const frame = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        const data = frame.split('\n').filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
        if (data) onEvent(JSON.parse(data));
      }
      if (done) break;
    }
    if (!finished) throw new Error('The connection ended before the scan completed. Partial results are shown.');
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

$('#scan-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (running) return;
  error('');
  const sample = event.submitter?.id === 'sample';
  if (!sample && !selectedFile && !$('#skills').value.trim() && !$('#field').value) {
    error('Add your resume, enter skills, or choose a field to begin.');
    return;
  }
  const form = new FormData($('#scan-form'));
  form.delete('file');
  if (selectedFile) form.append('file', selectedFile);
  form.set('mode', sample ? 'sample' : 'live');
  resetResults();
  controller = new AbortController();
  setRunning(true);
  $('#scan-state').textContent = sample ? 'Loading sample postings' : 'Discovering opportunities';
  $('#result-status').textContent = sample ? 'Running a sample scan…' : 'Listening for live opportunities…';
  try {
    const response = await fetch('/api/scan', {method: 'POST', body: form, signal: controller.signal, cache: 'no-store'});
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.detail || `Scan failed (${response.status}).`);
    }
    await consume(response);
  } catch (exc) {
    if (exc.name === 'AbortError') {
      addActivity('Scan stopped. Partial results remain available.');
      $('#scan-state').textContent = 'Scan stopped';
    } else {
      error(exc.message);
      $('#scan-state').textContent = 'Scan interrupted';
      addActivity(exc.message, 'error');
    }
  } finally {
    controller = null;
    setRunning(false);
    selectedFile = null;
    $('#resume').value = '';
    $('#file-label').textContent = 'Drop your resume here';
    $('#remove-file').hidden = true;
    render();
  }
});
$('#cancel').addEventListener('click', () => controller?.abort());

const byScore = (a, b) => b.score - a.score || a.company.localeCompare(b.company) || a.title.localeCompare(b.title);

// Best match: score order, but each additional listing from the same company
// sorts slightly lower so one employer's many postings do not crowd the top.
function diversified(list) {
  const seen = new Map();
  return list.sort(byScore).map(role => {
    const count = seen.get(role.company) || 0;
    seen.set(role.company, count + 1);
    return [role.score - Math.min(count, 5) * 2.5, role];
  }).sort((a, b) => b[0] - a[0] || byScore(a[1], b[1])).map(([, role]) => role);
}

function filteredRoles() {
  const minimum = Number($('#score-filter').value), source = $('#source-filter').value, mode = $('#mode-filter').value;
  const location = $('#location-filter').value.trim().toLowerCase(), usOnly = $('#us-only').checked;
  const list = [...roles.values()].filter(role => role.score >= minimum
    && (!source || (source === 'verified' ? role.verified_open : role.category === source))
    && (!mode || role.work_mode === mode)
    && (!usOnly || !role.is_international)
    && (!location || [role.location, ...(role.locations || [])].join(' ').toLowerCase().includes(location)));
  const order = $('#sort-order').value;
  if (order === 'newest') return list.sort((a, b) => (b.posted_at || '').localeCompare(a.posted_at || '') || byScore(a, b));
  if (order === 'deadline') return list.sort((a, b) => (a.deadline || '9999').localeCompare(b.deadline || '9999') || byScore(a, b));
  return diversified(list);
}

function scheduleRender() {
  if (renderPending) return;
  renderPending = true;
  setTimeout(() => { renderPending = false; updateStats(); render(); }, 160);
}

function render() {
  const filtered = filteredRoles();
  const feed = $('#job-feed');
  const openScores = new Set([...feed.querySelectorAll('.job-card:has(.score-details[open])')].map(card => card.dataset.roleId));
  const cards = filtered.slice(0, visibleLimit).map(role => {
    const card = jobCard(role);
    card.dataset.roleId = role.id;
    card.querySelector('.score-details').open = openScores.has(role.id);
    return card;
  });
  feed.replaceChildren(...cards);
  $('#result-count').textContent = String(filtered.length);
  $('#show-more').hidden = filtered.length <= visibleLimit;
  $('#empty-state').hidden = filtered.length > 0;
  $('#score-label').textContent = $('#score-filter').value + '%';
  const title = $('#empty-state h3');
  const text = $('#empty-state p');
  if (running && !roles.size) {
    title.textContent = 'Scan in progress';
    text.textContent = 'Listings will appear as they arrive.';
  } else if (roles.size && !filtered.length) {
    title.textContent = 'No listings match these filters';
    text.textContent = 'Lower the match threshold, include international roles, or reset your filters.';
  } else if (finished && !roles.size) {
    title.textContent = digest.successful_sources ? 'No open internships found' : 'No live feeds could be reached';
    text.textContent = 'Check Discovery activity for source details, or try a sample scan.';
  } else if (!roles.size) {
    title.textContent = 'Ready to search';
    text.textContent = 'Start a live scan or try the built-in sample.';
  }
  const count = `${filtered.length} of ${roles.size}`;
  if (digest?.is_sample) $('#result-status').textContent = `${count} sample listings`;
  else if (roles.size) $('#result-status').textContent = `${count} listings${running ? ' · discovering…' : finished ? ' · sorted for you' : ' · partial results'}`;
  else $('#result-status').textContent = running ? 'Discovery in progress…' : finished ? 'Check source activity for coverage.' : 'Ready to discover';
}

function clearFilters() {
  $('#score-filter').value = '0';
  $('#source-filter').value = '';
  $('#mode-filter').value = '';
  $('#location-filter').value = '';
  $('#sort-order').value = 'match';
  $('#us-only').checked = true;
  visibleLimit = PAGE;
  render();
}
['#score-filter', '#source-filter', '#mode-filter', '#location-filter', '#sort-order', '#us-only'].forEach(selector =>
  $(selector).addEventListener('input', () => { visibleLimit = PAGE; render(); }));
$('#us-only').addEventListener('change', () => { visibleLimit = PAGE; render(); });
$('#clear-filters').addEventListener('click', clearFilters);
$('#show-more').addEventListener('click', () => { visibleLimit += PAGE; render(); });
for (const format of ['xlsx', 'csv', 'json']) {
  $(`#export-${format}`).addEventListener('click', () => exportResults(filteredRoles(), format, digest?.is_sample)
    .catch(exc => addActivity(exc.message, 'error')));
}
$('#clear-session').addEventListener('click', () => { controller?.abort(); location.reload(); });
window.addEventListener('pagehide', () => controller?.abort());

// Enable submission only after the handler and interface are initialized.
$('#run').disabled = false;
$('#sample').disabled = false;
$('#scan-startup').hidden = true;
