// Convert (re-voice a recording with an RVC model or a cloned voice through Seed-VC) and Voice Blender.
import { L, S, act, active, btn, card, clock, div, done, drop, empty, fileURL, fill, field, h, head, menu, nav, on, p, pick, playBtn, progressLine, saveAs, seg, select, set, slider, task, toggle, wave } from '../core.js';
import { engineGate, ready } from '../gate.js';
import { importYouTube } from './youtube.js';

const MAX_BATCH = 200;
const TYPES = ['.wav', '.mp3', '.m4a', '.flac', '.ogg', '.aac', '.mp4', '.mov'];
const DEFAULTS = { batch: false, clone: false, model: null, voice: null, pitch: 0, f0: 'rmvpe', index: 0.3, protect: 0.33, volume: 1, formant: false, quef: 1, timbre: 1,
  autotune: false, autotuneS: 1, clean: 'off', cleanS: 12, format: 'WAV', steps: 50, cfg: 0.7, length: 1 };
const cfg = () => ({ ...DEFAULTS, ...S.settings.convert });
const keep = (key, value) => set({ convert: { ...S.settings.convert, [key]: value } });
const base = path => path.split(/[\\/]/).pop();

// the page is rebuilt on every visit: the input, the running job and its result stay here
let source = null, reading = null, files = [], jobId = null, busy = false, result = null, note = '', advanced = false, repaint = () => {};

async function follow(start) {
  busy = true; result = null; note = '';
  const sent = start.input;
  repaint();
  const r = await start.run();
  busy = false;
  const j = S.jobs.find(x => x.id === jobId);
  if (r) result = { ...r, input: sent };
  else if (j?.state === 'failed') note = L(j.error || 'Converting failed.');
  else if (j) note = L('Stopped.');
  repaint();
}

export function convert() {
  const root = div('page'), inBox = div('col'), target = div('col'), settings = div('col'), out = div('col');
  const running = S.jobs.find(j => j.kind === 'convert' && active(j));
  if (running && !busy) { jobId = running.id; follow({ run: async () => { const j = await done(running.id); return j.state === 'done' ? j.result : undefined; } }); }
  const line = progressLine(() => S.jobs.find(j => j.id === jobId));
  const models = () => S.rvc, voices = () => S.voices.filter(v => v.reference);
  const model = () => models().find(m => m.id === cfg().model) || models()[0];
  const voice = () => voices().find(v => v.id === cfg().voice) || voices()[0];
  const clone = () => cfg().clone, batch = () => cfg().batch;
  const enabled = () => ready(clone() ? 'seedvc' : 'rvc');

  const run = btn(L('Convert'), 'refresh-cw', () => start(), 'cta');
  const haveInput = () => batch() ? files.length > 0 : !!source && !reading;
  const canRun = () => enabled() && !busy && haveInput() && !!(clone() ? voice() : model()) && !(batch() && clone());

  function params() {
    const c = cfg();
    if (c.clone) return { steps: c.steps, cfg_rate: c.cfg, length_adjust: c.length };
    return { pitch: c.pitch, f0_method: c.f0, index_rate: c.index, protect: c.protect, volume_envelope: c.volume, formant: { on: c.formant, qfrency: c.quef, timbre: c.timbre },
      autotune: { on: c.autotune, strength: c.autotuneS }, cleanup: { mode: c.clean, strength: c.cleanS }, export_format: c.format };
  }
  function start() {
    if (!canRun()) return;
    const args = { engine: clone() ? 'seedvc' : 'rvc', paths: batch() ? [...files] : [source.path], params: params(), ...(clone() ? { voice: voice().id } : { model: model().id }) };
    jobId = null;
    follow({ input: batch() ? null : source, run: () => task('convert.start', args, id => { jobId = id; repaint(); }) });
  }

  async function add(paths) {
    if (!paths.length) return;
    if (batch()) { files = [...new Set([...files, ...paths])].slice(0, MAX_BATCH); return refreshInput(); }
    const path = paths[0];
    reading = path; source = null; note = '';
    refreshInput();
    const r = await act('tools.input', { path });
    if (reading !== path) return;
    reading = null;
    source = r ? { path, copy: r.path, name: base(path), seconds: r.seconds } : null;
    repaint();
  }
  function fromHistory(e) {
    const items = S.history.slice(0, 20).map(x => { const t = x.text || base(x.path); return [(t.length > 48 ? t.slice(0, 47) + '…' : t) + ' · ' + clock(x.seconds), 'history', () => add([x.path])]; });
    menu(e.currentTarget, items.length ? items : [[L('Nothing in the history yet.'), null, () => {}, true]]);
  }
  function refreshInput() {
    const rows = files.map((f, i) => div('item', h('div.grow.ell', { title: f }, base(f)), btn('', 'x', () => { files.splice(i, 1); refreshInput(); }, 'sm', L('Remove %@', base(f)))));
    fill(inBox,
      seg([[false, L('Single'), 'audio-waveform'], [true, L('Batch'), 'layers']], batch(), v => { keep('batch', v); repaint(); }),
      drop(L('Drop a recording here'), L('or click to choose; WAV, MP3, M4A, FLAC, OGG, AAC, MP4, MOV'), add, { types: TYPES, multiple: batch() }),
      batch() ? [p('muted small', files.length ? L('%lu files (up to %lu)', files.length, MAX_BATCH) : L('No files yet. Drop several recordings above.')), rows.length ? div('list', rows) : null,
        clone() && p('warn small', L('Batch works with an RVC model. Convert files one by one with your cloned voice.'))]
        : [reading && p('muted small', L('Reading %@…', base(reading))), source && [p('muted small', source.name + ' · ' + clock(source.seconds)), takeRow(source.copy, source.seconds)]],
      div('row', btn(L('Take from history'), 'history', fromHistory), btn(L('From YouTube…'), 'download', async () => { const r = await importYouTube(); if (r) add([r.path]); }), batch() && btn(L('Clear list'), 'trash-2', () => { files = []; refreshInput(); })));
    update();
  }

  function refreshTarget() {
    const m = model(), v = voice();
    let body;
    if (clone()) body = [field(L('Voice'), select(v ? voices().map(x => [x.id, x.name]) : [['', L('No cloned voices yet')]], v?.id ?? '', id => { keep('voice', id); repaint(); }, { disabled: !v, 'aria-label': L('Cloned voice') })),
      p('muted small', v ? L("Seed-VC copies the sound of this voice's sample. It is slower than an RVC model.") : L('Clone a voice on the Voices page first.'))];
    else if (!m) body = empty('package', L('No voice models yet'), L('Import a voice model on the Models page, or train one.'), btn(L('Models…'), 'package', () => nav('models'), 'cta'));
    else body = [field(L('Voice model'), select(models().map(x => [x.id, x.name]), m.id, id => { keep('model', id); repaint(); }, { 'aria-label': L('RVC voice model') })),
      p('muted small', [m.version, m.sampleRate > 0 && m.sampleRate / 1000 + ' kHz', m.hasIndex ? L('has an index file') : L('no index file')].filter(Boolean).join(' · ')),
      div('row', btn(L('Models…'), 'package', () => nav('models')))];
    fill(target, seg([[false, L('RVC model'), 'users'], [true, L('My cloned voice'), 'mic']], clone(), x => { keep('clone', x); repaint(); }), body);
  }

  const row = (title, key, min, max, step, fmt, hint) => {
    const el = slider(title, { min, max, step, value: cfg()[key], def: DEFAULTS[key], fmt }, v => keep(key, v));
    return { el, box: div('col', el, hint && p('muted small', hint)) };
  };
  const whole = v => String(Math.round(v)), two = v => v.toFixed(2), one = v => v.toFixed(1);
  const switched = (title, hint, key, ...rows) => {
    const box = div('col', rows);
    const show = v => { box.style.display = v ? '' : 'none'; };
    show(cfg()[key]);
    return div('col', div('row nowrap', h('b.grow', null, title), toggle(cfg()[key], v => { keep(key, v); show(v); }, title)), p('muted small', hint), box);
  };
  let indexRow = null;
  function refreshSettings() {
    const c = cfg();
    if (c.clone) {
      indexRow = null;
      return fill(settings,
        row(L('Diffusion steps'), 'steps', 10, 100, 1, whole, L('More steps sound cleaner and take longer. About 3.5 s of work per second of audio at 50 steps.')).box,
        row(L('Guidance'), 'cfg', 0, 1.5, 0.05, two, L('How strongly the result follows the voice sample. 0.7 is a good start.')).box,
        row(L('Length'), 'length', 0.5, 2, 0.05, two, L('Below 1 makes the speech faster, above 1 slower.')).box);
    }
    indexRow = row(L('Index rate'), 'index', 0, 1, 0.05, two, L("How much of the model's own timbre to keep. Needs an index file."));
    const clean = row(L('Strength'), 'cleanS', 0, 60, 1, whole);
    const showClean = v => { clean.box.style.display = v === 'off' ? 'none' : ''; };
    showClean(c.clean);
    fill(settings,
      row(L('Pitch'), 'pitch', -24, 24, 1, v => (v > 0 ? '+' : '') + Math.round(v), L('In semitones. -12 is an octave lower, +12 an octave higher.')).box,
      field(L('Pitch extraction'), seg([['rmvpe', 'rmvpe'], ['crepe', 'crepe'], ['fcpe', 'fcpe']], c.f0, v => keep('f0', v)), L('rmvpe is the best all-round choice. crepe is slower, fcpe is fast.')),
      indexRow.box,
      row(L('Protect'), 'protect', 0, 0.5, 0.01, two, L('Protects consonants and breath. 0.5 turns it off.')).box,
      row(L('Volume envelope'), 'volume', 0, 1, 0.05, two, L("0 keeps the original loudness, 1 uses the model's.")).box,
      h('details', { open: advanced, ontoggle: e => { advanced = e.target.open; } }, h('summary', null, h('b', null, L('Advanced')), h('span.muted.small', null, ' ' + L('Formants, autotune, cleaning, file format'))),
        h('div.col', { style: 'gap: 16px; margin-top: 12px' },
          switched(L('Formant shifting'), L("Changes the voice's character. Adds 64 ms."), 'formant', row(L('Quefrency'), 'quef', 0.1, 16, 0.1, one).box, row(L('Timbre'), 'timbre', 0.1, 16, 0.1, one).box),
          switched(L('Autotune'), L('Snaps the pitch to the nearest note. Good for singing.'), 'autotune', row(L('Strength'), 'autotuneS', 0, 1, 0.05, two).box),
          div('col', field(L('Clean audio'), select([['off', L('Off')], ['light', L('Light')], ['speech', L('Speech')]], c.clean, v => { keep('clean', v); showClean(v); }, { 'aria-label': L('Clean audio') }), L('Removes background noise from the result.')), clean.box),
          field(L('Export format'), select(['WAV', 'FLAC', 'M4A', 'MP3', 'OGG'].map(x => [x, x]), c.format, v => keep('format', v), { 'aria-label': L('Export format') })))));
  }

  function refreshResult() {
    fill(out, note && p('muted small', note));
    if (!result) return;
    const list = result.outputs, single = !result.input ? null : list[0];
    out.append(div('col',
      single ? [takeRow(single.path, single.seconds), result.input.copy && div('col', h('label.f', null, L('Original')), takeRow(result.input.copy, result.input.seconds))]
        : div('list', list.map(o => div('item', playBtn(fileURL(o.path), L('Play %@', o.name)), h('div.grow.ell', null, o.name), btn(L('Save as…'), 'download', () => saveAs(o.path, o.name), 'sm')))),
      (result.failed || []).map(f => p('err small', base(f.input || '') + ' — ' + L(f.error || 'failed'))),
      div('row', single && btn(L('Save as…'), 'download', () => saveAs(single.path, single.name), 'cta'), list.length ? btn(L('Reveal in Finder'), 'folder', () => act('reveal', { path: list[0].path })) : null,
        btn(L('Convert again'), 'rotate-cw', () => start()))));
  }

  const gates = [['rvc', engineGate(['rvc'], () => update())], ['seedvc', engineGate(['seedvc'], () => update())]].map(([id, el]) => [id, div('col', el)]);
  const sourceCard = card('audio-lines', L('Source'), null, inBox), settingsCard = card('sliders-horizontal', L('Settings'), null, settings);
  function update() {
    for (const [id, el] of gates) el.style.display = id === (clone() ? 'seedvc' : 'rvc') && !ready(id) ? '' : 'none';
    const off = !enabled();
    for (const el of [sourceCard, settingsCard]) { el.inert = off; el.style.opacity = off ? 0.5 : ''; }
    indexRow?.el.querySelectorAll('input').forEach(i => { i.disabled = !model()?.hasIndex; });
    run.disabled = !canRun();
    run.style.display = busy ? 'none' : '';
  }
  const refresh = () => { refreshInput(); refreshTarget(); refreshSettings(); refreshResult(); update(); };
  repaint = () => { if (root.isConnected) refresh(); };
  for (const el of [inBox, target, settings, out]) el.style.gap = '12px';
  fill(root, head(L('Convert'), L('Re-voice a recording with an RVC model or your cloned voice.')), gates.map(g => g[1]), sourceCard,
    card('users', L('Target voice'), null, target), settingsCard, card('circle-play', L('Result'), null, div('row', run), line, out));
  on('rvc voices', root, () => { refreshTarget(); update(); });
  on('engines', root, update);
  refresh();
  return root;
}

const takeRow = (path, seconds) => div('row nowrap', playBtn(fileURL(path)), h('div.grow', null, wave(fileURL(path), { cls: 'thin' })), h('span.muted.small.num', null, clock(seconds)));

// ---------------------------------------------------------------- Voice Blender
const mix = { a: null, b: null, ratio: 0.5, name: '', edited: false, jobId: null, busy: false, result: null, note: '',
  test: null, heard: null, previewId: null, previewing: false, saved: false };
let repaintMix = () => {};

async function blendPreview() {
  const id = mix.result.id;
  Object.assign(mix, { previewing: true, heard: null, note: '', previewId: null });
  repaintMix();
  const r = await task('rvc.preview', { id, path: mix.test }, j => { mix.previewId = j; repaintMix(); });
  mix.previewing = false;
  const j = S.jobs.find(x => x.id === mix.previewId);
  if (r && mix.result?.id === id) mix.heard = r;
  else if (!r && j) mix.note = j.state === 'failed' ? L(j.error || 'The preview couldn’t be made.') : L('Stopped.');
  repaintMix();
}

async function blendRun(args) {
  Object.assign(mix, { busy: true, result: null, note: '', jobId: null, heard: null, saved: false });
  repaintMix();
  const r = await task('rvc.blend', args, id => { mix.jobId = id; repaintMix(); });
  mix.busy = false;
  const j = S.jobs.find(x => x.id === mix.jobId);
  if (r) mix.result = r;
  else if (j) mix.note = j.state === 'failed' ? L(j.error || 'The voices couldn’t be blended.') : L('Stopped.');
  repaintMix();
}

export function blender() {
  const root = div('page'), body = div('col'), gate = engineGate(['rvc'], () => update());
  const line = progressLine(() => S.jobs.find(j => j.id === (mix.previewing ? mix.previewId : mix.jobId)));
  const models = () => [...S.rvc].sort((x, y) => x.name.localeCompare(y.name, S.language, { numeric: true }));
  const pair = () => [S.rvc.find(m => m.id === mix.a), S.rvc.find(m => m.id === mix.b)];
  const name = h('input', { type: 'text', maxLength: 60, placeholder: L('my-blend'), 'aria-label': L('Name of the new voice'), oninput: () => { mix.name = name.value; mix.edited = true; update(); } });
  const warning = p('warn small', ''), problemText = p('warn small', ''), shares = p('muted small num', ''), noteText = p('muted small', ''), out = div('col');
  const go = btn(L('Blend voices'), 'layers', () => { const [a, b] = pair(); if (can()) return void blendRun({ a: a.id, b: b.id, ratio: mix.ratio, name: mix.name.trim() }); }, 'cta');

  const problem = () => {
    const [a, b] = pair();
    if (!a || !b || a.id === b.id) return L('Choose two different models');
    if ((a.version && b.version && a.version !== b.version) || (a.sampleRate && b.sampleRate && a.sampleRate !== b.sampleRate) || (a.pitch != null && b.pitch != null && a.pitch !== b.pitch))
      return L('These voices can’t be blended — different sample rates, versions or pitch type');
    return null;
  };
  const taken = n => S.rvc.some(m => m.name.toLowerCase() === n.toLowerCase());
  const can = () => ready('rvc') && !mix.busy && !problem() && !!mix.name.trim() && !taken(mix.name.trim());

  function update() {
    const [a, b] = pair(), pa = Math.round(mix.ratio * 100);
    if (!mix.edited && a && b && !mix.busy && !mix.result) mix.name = `${a.name}+${b.name} ${pa}-${100 - pa}`;
    if (name.value !== mix.name) name.value = mix.name;
    shares.textContent = L('A %d %% · B %d %%', pa, 100 - pa);
    const n = mix.name.trim();
    let free = null;
    if (n && taken(n) && !mix.busy && n !== mix.result?.name) for (let i = 2; i < 100 && !free; i++) if (!taken(`${n} ${i}`)) free = `${n} ${i}`;
    warning.textContent = free ? L('A voice named ‘%@’ already exists. Try ‘%@’.', n, free) : '';
    const bad = S.rvc.length ? problem() : null;
    problemText.textContent = bad || '';
    for (const el of [warning, problemText]) el.style.display = el.textContent ? '' : 'none';
    go.disabled = !can();
    go.title = can() ? '' : bad || (ready('rvc') ? L('Name the new voice first') : L('Install the engine first'));
    name.disabled = mix.busy;
    body.querySelectorAll('select, input[type=range], .slider input').forEach(el => { el.disabled = mix.busy; });
    go.style.display = mix.busy ? 'none' : '';
    noteText.textContent = mix.note;
    noteText.style.display = mix.note ? '' : 'none';
  }

  function voiceCard(key, title, hint) {
    const list = models(), m = S.rvc.find(x => x.id === mix[key]);
    return card('audio-waveform', title, null, p('muted small', hint),
      select(list.map(x => [x.id, x.name]), mix[key], id => { mix[key] = id; refresh(); }, { 'aria-label': key === 'a' ? L('First voice') : L('Second voice') }),
      p('muted small', m ? [m.version, m.sampleRate > 0 && m.sampleRate / 1000 + ' kHz', m.epoch > 0 && L('%ld epochs', m.epoch), m.hasIndex ? L('with index') : L('no index')].filter(Boolean).join(' · ') : ''));
  }

  // heard first, then kept or thrown away (OVBlenderPage.m); one that already existed is never deleted
  function resultCard() {
    const r = mix.result, convertNow = btn(L('Convert with this voice'), 'refresh-cw', async () => { await set({ convert: { ...S.settings.convert, model: r.id, clone: false } }); nav('convert'); }, 'cta');
    if (r.already || mix.saved) return card('check', L('Result'), null, p('', L(r.already ? '‘%@’ already existed: these two voices with this ratio were blended before. Nothing was changed.' : 'Saved ‘%@’. It is on the Models page and in Convert.', r.name)), div('row', convertNow));
    const hearIt = btn(L('Hear the blend'), 'play', blendPreview);
    hearIt.disabled = !mix.test || mix.previewing || !ready('rvc');
    return card('check', L('Result'), null, p('', L('‘%@’ is ready.', r.name)), p('muted small', L('The new voice is already on the Models page. Keep it, or discard it.')),
      field(L('Test recording'), div('col', p('muted small', mix.test ? base(mix.test) : ''), div('row',
        btn(L('Choose a test recording…'), 'file-up', async () => { const [f] = await pick({ types: TYPES }); if (f) { mix.test = f; mix.heard = null; refresh(); } }), hearIt)), L('Preview converts its first 5 seconds through the new voice.')),
      mix.heard && div('row', playBtn(fileURL(mix.heard.source)), h('span.muted.small', null, L('Original')), playBtn(fileURL(mix.heard.path)), h('span.muted.small', null, L('Result'))),
      div('row', btn(L('Save'), 'check', () => { mix.saved = true; mix.heard = null; refresh(); }, 'cta'), btn(L('Discard'), 'trash-2', async () => {
        await act('rvc.delete', { id: r.id });
        if (S.rvc.some(m => m.id === r.id)) return;
        Object.assign(mix, { result: null, heard: null, note: L('Discarded. The new voice was deleted.') });
        refresh();
      })));
  }

  function refresh() {
    const list = models();
    if (!list.length) return fill(body, empty('layers', L('No voice models yet'), L('Blending needs two voice models. Import or train them first; they appear here.'), btn(L('Models…'), 'package', () => nav('models'), 'cta')));
    if (!list.some(m => m.id === mix.a)) mix.a = list[0].id;
    if (!list.some(m => m.id === mix.b)) mix.b = (list.find(m => m.id !== mix.a) || list[0]).id;
    const ratio = slider(L('Blend ratio'), { min: 0, max: 1, step: 0.05, value: mix.ratio, def: 0.5, fmt: v => v.toFixed(2) }, v => { mix.ratio = v; update(); });
    ratio.addEventListener('input', e => { if (e.target.type === 'range') { mix.ratio = +e.target.value; update(); } });
    fill(out, mix.result && S.rvc.some(m => m.id === mix.result.id) && resultCard());
    fill(body,
      div('cols wide', voiceCard('a', L('Voice A'), L('Choose an installed voice model. Add models on the Models page.')), voiceCard('b', L('Voice B'), L('Both voices must share the same version and sample rate.'))),
      card('sliders-horizontal', L('Blend'), null, field(L('Name'), name, L('The new voice is saved under this name.')), warning, div('col', ratio, shares, p('muted small', L('How much of voice A to keep. The rest comes from voice B.'))),
        p('muted small', L('Indexes aren’t mixed: the new voice has no index, so it sounds a little less like its sources at high Index rate.')), problemText),
      card('layers', L('Create the voice'), null, div('row', go), line, noteText),
      out);
    update();
  }
  body.style.gap = '16px';
  fill(root, head(L('Voice Blender'), L('Mix two voice models into a new one with a ratio you choose.')), gate, body);
  repaintMix = () => { if (root.isConnected) refresh(); };
  on('rvc', root, refresh);
  on('engines', root, update);
  refresh();
  return root;
}
