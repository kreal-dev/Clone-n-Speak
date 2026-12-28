// Audio Tools and Separation.
import { L, S, act, active, ask, audio, badge, btn, call, card, check, clock, div, done, drop, fileURL, fill, field, h, head, icon, isLoaded, nav, on, p, pick, play, playBtn, progressLine, saveAs, seekSound, seg, select, slider, task, toast, wave } from '../core.js';
import { effectsEditor } from '../effects.js';
import { importYouTube } from './youtube.js';
import { engine, engineRow, installing, ready } from '../gate.js';

let input = null, analysis = null, result = null, tab = 'effects', chain = [{ type: 'eq', on: true, params: {} }, { type: 'compressor', on: true, params: {} }];
let sepInput = null, sepResults = [], toolRatio = 1, presetName = '', fmt = 'mp3';
const quality = { mp3: 192, m4a: 192, ogg: 5 };
const VIDEO = ['.mp4', '.mov', '.mkv', '.webm'];
const show = { f0: true, centroid: false };

/** Spectrogram with axes, a playhead and the readout under the pointer (OVAnalyzerView.m); click or arrows seek. */
function analyzer(an, src, show) {
  const c = h('canvas.analyzer', { tabindex: 0, role: 'slider', 'aria-label': L('Spectrogram of the input'), 'aria-valuemin': 0, 'aria-valuemax': Math.round(an.seconds) });
  const s = an.spectrogram, image = document.createElement('canvas'), left = 48, bottom = 22, top = 6, right = 8;
  let raw = null, mode = '', pos = 0, hover = null;
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const plot = () => ({ x: left, y: top, w: c.clientWidth - left - right, h: c.clientHeight - top - bottom });
  const paint = () => {   // the picture itself, once per theme
    const key = css('--log') + css('--cta') + document.documentElement.dataset.mode;
    if (key === mode) return;
    mode = key;
    image.width = s.cols; image.height = s.rows;
    const g = image.getContext('2d'), img = g.createImageData(s.cols, s.rows);
    const hex = n => { const x = css(n).slice(1); return [0, 2, 4].map(i => parseInt(x.slice(i, i + 2), 16)); };
    const lo = hex('--log'), mid = hex('--cta'), hi = document.documentElement.dataset.mode === 'dark' ? [255, 240, 200] : [120, 20, 60];
    for (let y = 0; y < s.rows; y++) for (let x = 0; x < s.cols; x++) {
      const v = raw[(s.rows - 1 - y) * s.cols + x] / 255, k = (y * s.cols + x) * 4, [a, b, t] = v < 0.55 ? [lo, mid, v / 0.55] : [mid, hi, (v - 0.55) / 0.45];
      for (let i = 0; i < 3; i++) img.data[k + i] = a[i] + (b[i] - a[i]) * t;
      img.data[k + 3] = 255;
    }
    g.putImageData(img, 0, 0);
  };
  const row = hz => { const i = s.row_hz.findIndex(v => v >= hz); return i < 0 ? s.rows - 1 : i; };
  const draw = () => {
    const w = c.clientWidth, hh = c.clientHeight, k = devicePixelRatio || 1;
    if (!w || !raw) return;
    paint();
    c.width = w * k; c.height = hh * k;
    const g = c.getContext('2d'), r = plot();
    g.scale(k, k);
    g.drawImage(image, r.x, r.y, r.w, r.h);
    g.font = '11px system-ui';
    const yHz = hz => r.y + r.h - (row(hz) + 0.5) / s.rows * r.h, text = (t, x, y, align) => { g.textAlign = align; g.fillStyle = css('--muted'); g.fillText(t, x, y); };
    g.textBaseline = 'middle';
    let last = 1e9;
    for (const f of [500, 1000, 2000, 4000, 8000]) {
      if (f > s.row_hz[s.rows - 1]) continue;
      const y = yHz(f);
      g.globalAlpha = 0.12; g.fillStyle = css('--text'); g.fillRect(r.x, y, r.w, 1); g.globalAlpha = 1;
      if (last - y < 14) continue;
      last = y;
      text(L('%@ kHz', f < 1000 ? '0.5' : String(f / 1000)), r.x - 5, y, 'right');
    }
    const max = Math.max(2, Math.min(8, Math.floor(r.w / 90))), step = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600].find(n => an.seconds / n <= max) || 3600;
    for (let t = 0; t <= an.seconds + 0.001; t += step) {
      const x = r.x + t / an.seconds * r.w;
      text(clock(t), x, hh - bottom / 2, t === 0 ? 'left' : x > r.x + r.w - 24 ? 'right' : 'center');
    }
    const curve = (vals, color) => { g.strokeStyle = color; g.lineWidth = 2; g.beginPath(); let pen = false; vals.forEach((v, i) => { if (v > 0) { const x = r.x + (i + 0.5) / s.cols * r.w; pen ? g.lineTo(x, yHz(v)) : g.moveTo(x, yHz(v)); pen = true; } else pen = false; }); g.stroke(); };
    if (show.centroid) curve(an.centroid.values_hz, '#fbbf24');
    if (show.f0) curve(an.f0.values, '#4ade80');
    if (src && isLoaded(src)) pos = audio.currentTime;
    c.setAttribute('aria-valuenow', Math.round(pos)); c.setAttribute('aria-valuetext', clock(pos));
    g.fillStyle = css('--text'); g.fillRect(Math.round(r.x + Math.min(1, pos / an.seconds) * r.w), r.y, 1, r.h);
    if (hover && hover.x >= r.x && hover.x <= r.x + r.w && hover.y >= r.y && hover.y <= r.y + r.h) {
      const t = (hover.x - r.x) / r.w * an.seconds, ri = Math.max(0, Math.min(s.rows - 1, Math.floor((r.y + r.h - hover.y) / r.h * s.rows))), col = Math.min(s.cols - 1, Math.floor(t / an.seconds * s.cols));
      const db = Math.round(s.db_floor + raw[ri * s.cols + col] / 255 * (s.db_ceil - s.db_floor)), label = L('%1$@ · %2$.1f kHz · %3$@ dB', clock(t), s.row_hz[ri] / 1000, String(db).replace('-', '−'));
      const bw = g.measureText(label).width + 12, bx = Math.max(r.x, Math.min(hover.x + 10, r.x + r.w - bw)), by = Math.max(r.y, Math.min(hover.y - 26, r.y + r.h - 20));
      g.globalAlpha = 0.9; g.fillStyle = css('--log'); g.fillRect(bx, by, bw, 18); g.globalAlpha = 1;
      g.textAlign = 'left'; g.fillStyle = css('--text'); g.fillText(label, bx + 6, by + 9);
    }
  };
  const seek = t => { if (!src) return; pos = Math.max(0, Math.min(an.seconds, t)); seekSound(src, pos); draw(); };
  const to = e => { const r = plot(); seek((e.offsetX - r.x) / r.w * an.seconds); };
  c.onpointerdown = e => { c.focus({ preventScroll: true }); c.setPointerCapture(e.pointerId); to(e); };
  c.onpointermove = e => { hover = { x: e.offsetX, y: e.offsetY }; if (e.buttons & 1) to(e); else draw(); };
  c.onpointerleave = () => { hover = null; draw(); };
  c.onkeydown = e => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    e.preventDefault();
    seek((src && isLoaded(src) ? audio.currentTime : pos) + (e.key === 'ArrowLeft' ? -1 : 1));
  };
  fetch(fileURL(s.path)).then(x => x.arrayBuffer()).then(b => { raw = new Uint8Array(b); draw(); });
  new ResizeObserver(draw).observe(c);
  on('play theme', c, draw);
  c.redraw = draw;
  return c;
}

export function page() {
  const root = div('page'), inBox = div('col'), anBox = div('col'), work = div('col'), out = div('col');
  let job = null;
  const line = progressLine(() => S.jobs.find(j => j.id === job));
  const load = async path => {
    fill(inBox, p('muted', L('Reading %@…', path.split(/[\\/]/).pop())));
    const r = await act('tools.input', { path });
    if (r) { input = r; analysis = result = null; }
    refresh();
  };
  const choose = types => async () => { const [f] = await pick({ types }); if (f) load(f); };
  function refreshInput() {
    fill(inBox, drop(L('Drop a recording or a video here'), L('or click to choose a file; up to 20 minutes'), ([f]) => load(f)),
      input && div('row nowrap', playBtn(fileURL(input.path)), h('div.grow', null, h('div.b.ell', null, input.name), p('muted small', [clock(input.seconds), input.sr / 1000 + ' kHz', input.channels === 1 ? L('mono') : L('stereo')].join(' · ')))),
      input && wave(fileURL(input.path)),
      div('row', btn(L('Choose file…'), 'folder', choose()), btn(L('Import audio from video…'), 'film', choose(VIDEO)), btn(L('From YouTube…'), 'download', async () => { const r = await importYouTube(); if (r) load(r.path); }), input && btn(L('Analyze'), 'audio-waveform', async () => { analysis = await task('tools.analyze', { path: input.path }, id => { job = id; }) || null; refreshAnalysis(); })));
  }
  function refreshAnalysis() {
    fill(anBox);
    if (!analysis) return;
    const c = analyzer(analysis, input && fileURL(input.path), show);
    fill(anBox, card('audio-waveform', L('Analyzer'), null, p('muted', L('Spectrogram with the pitch and brightness curves.')), c, div('row', check(L('Pitch'), show.f0, v => { show.f0 = v; c.redraw(); }), check(L('Centroid'), show.centroid, v => { show.centroid = v; c.redraw(); }),
      h('span.muted.small.right.num', null, [analysis.f0.median_hz && L('median pitch %.0f Hz', analysis.f0.median_hz), analysis.rms_db.toFixed(1) + ' dB'].filter(Boolean).join(' · ')))));
  }
  const run = async args => {
    if (!input) return toast(L('Choose an audio file to process.'), true);
    const r = await task('tools.run', { path: input.path, name: input.name, ...args }, id => { job = id; });
    if (r) { result = r; refreshResult(); play(fileURL(r.path)); }
  };
  // presets: the effects and the formant ratio, shared with the Speech page
  const note = p('muted small');
  const usePreset = name => {
    presetName = name;
    const pr = S.presets.find(x => x.name === name);
    if (!pr) return;
    chain = (pr.chain || []).map(e => ({ ...e, params: { ...e.params } }));
    if (pr.formant && Math.abs(pr.formant - 1) > 1e-6) toolRatio = Math.max(0.5, Math.min(2, pr.formant));
    if (pr.format?.id) { fmt = pr.format.id; if (pr.format.quality > 0) quality[fmt] = pr.format.quality; }
    refreshWork();
  };
  function presetBlock() {
    if (!S.presets.some(x => x.name === presetName)) presetName = '';
    return div('col', field(L('Preset'), select([['', L('No preset')], ...S.presets.map(x => [x.name, x.name])], presetName, usePreset)), div('row',
      btn(L('Save as preset…'), null, async () => { const n = await ask(L('Save as preset'), presetName); if (!n) return; await act('presets.save', { name: n, preset: { chain, formant: toolRatio } }); presetName = n; note.textContent = L('Preset saved.'); refreshWork(); }, 'sm'),
      btn(L('Import…'), null, async () => { const [f] = await pick({ types: ['.json'] }); const r = f && await act('presets.import', { path: f }); if (!r) return; note.textContent = r.warnings.length ? r.warnings.join(' ') : L('Preset imported.'); usePreset(r.name); }, 'sm'),
      btn(L('Export…'), null, async () => { if (!presetName) { note.textContent = L('Choose a preset to export.'); return; } const f = await act('presets.file', { name: presetName }); if (f) saveAs(f); }, 'sm')), note);
  }
  async function refreshWork() {
    const go = (label, fn) => btn(label, 'check', fn, 'cta');
    let ui;
    if (tab === 'effects') ui = [presetBlock(), effectsEditor(chain, c => { chain = c; }), div('row', go(L('Apply'), () => chain.some(c => c.on !== false) ? run({ kind: 'effects', chain }) : toast(L('Turn on at least one effect.'), true)))];
    if (tab === 'voice') {
      const v = { ratio: toolRatio, semitones: 0, keep: true };
      ui = [slider(L('Formant ratio'), { min: 0.5, max: 2, step: 0.01, value: toolRatio, def: 1, tip: L('Below 1 makes the voice deeper and larger, above 1 lighter and smaller. The pitch stays.') }, x => { v.ratio = toolRatio = x; }), p('muted small', L('Below 1 makes the voice deeper and larger, above 1 lighter and smaller. The pitch stays.')),
        slider(L('Pitch'), { min: -12, max: 12, step: 0.5, value: 0, def: 0 }, x => { v.semitones = x; }), p('muted small', L('Shifts the pitch up or down in semitones; 12 is one octave.')),
        check(L('Keep voice character'), true, x => { v.keep = x; }, L('When the pitch moves, the formants stay where they were, so the voice does not turn into a chipmunk.')), div('row', go(L('Apply'), () => run({ kind: 'voice', ...v })))];
    }
    if (tab === 'clean') {
      let strength = 18;
      const st = await act('tools.status');
      ui = [field(L('Noise reduction'), seg([[6, '6 dB'], [18, '18 dB'], [30, '30 dB']], 18, x => { strength = x; }), L('The most DeepFilterNet may cut the noise by. Higher removes more and can dull the voice.')),
        div('row', st?.dfn.installed ? go(L('Apply'), () => run({ kind: 'clean', strength })) : btn(L('Download DeepFilterNet (27 MB)'), 'download', async () => { if (await task('tools.install', { what: 'dfn' }, id => { job = id; })) refreshWork(); }, 'cta'),
          btn(L('Light cleanup instead'), null, async () => { if (!input) return toast(L('Choose an audio file to process.'), true); const r = await task('tools.light', { path: input.path, name: input.name }, id => { job = id; }); if (r) { result = r; refreshResult(); play(fileURL(r.path)); } }, '', L('A simple noise gate that needs nothing to download. It also trims long pauses and evens out the loudness.')))];
    }
    if (tab === 'convert') {
      const choices = fmt === 'ogg' ? [3, 5, 7, 9].map(q => [q, L('Quality %@', q)]) : ['mp3', 'm4a'].includes(fmt) ? [128, 192, 256, 320].map(q => [q, q + ' kbps']) : null;
      ui = [div('row', field(L('Format'), select([['wav', 'WAV'], ['mp3', 'MP3'], ['m4a', 'M4A (AAC)'], ['flac', 'FLAC'], ['alac', 'ALAC'], ['ogg', 'OGG']], fmt, x => { fmt = x; refreshWork(); })), choices && field(L('Quality'), select(choices, quality[fmt], x => { quality[fmt] = +x; }))),
        p('muted small', L('Converts the input file. To convert a result, press "Use as input" first.')), div('row', go(L('Convert'), () => run({ kind: 'convert', fmt, quality: quality[fmt] ?? null })))];
    }
    fill(work, seg([['effects', L('Effects'), 'sliders-horizontal'], ['voice', L('Formant & pitch'), 'speech'], ['clean', L('Clean up'), 'sparkles'], ['convert', L('Convert'), 'refresh-cw']], tab, t => { tab = t; refreshWork(); }), ui, line);
  }
  const refreshResult = () => fill(out, result && card('circle-play', L('Result'), null, takeRow(result.path, result.seconds, wavOk(result.path)), div('row', btn(L('Save as…'), 'download', () => saveAs(result.path), 'cta'), btn(L('Reveal in Finder'), 'folder', () => act('reveal', { path: result.path })), btn(L('Use as input'), 'undo-2', () => load(result.path)))));
  const refresh = () => { refreshInput(); refreshAnalysis(); refreshWork(); refreshResult(); panel.style.display = input ? '' : 'none'; };
  const panel = card('sliders-horizontal', L('Process'), null, work);
  work.style.gap = '14px';
  fill(root, head(L('Audio Tools'), L('Analyze, fix and convert any recording or the sound of a video.')), card('audio-lines', L('Input'), null, inBox), anBox, panel, out);
  inBox.style.gap = '12px';
  on('presets', root, () => { if (tab === 'effects') refreshWork(); });
  refresh();
  if (input === null && S.toolInput) { load(S.toolInput); S.toolInput = null; }
  return root;
}
const wavOk = path => /\.(wav|mp3|flac|ogg|m4a)$/i.test(path);
const takeRow = (path, seconds, draw = true) => div('row nowrap', playBtn(fileURL(path)), h('div.grow', null, draw && wave(fileURL(path), { cls: 'thin' })), h('span.muted.small.num', null, clock(seconds)));

export function separator() {
  const root = div('page'), inBox = div('col'), work = div('col'), out = div('col'), keep = { vocals: true, music: false };
  let job = null;
  const line = progressLine(() => S.jobs.find(j => j.id === job));
  const load = async path => { fill(inBox, p('muted', L('Reading %@…', path.split(/[\\/]/).pop()))); const r = await act('tools.input', { path }); if (r) { sepInput = r; sepResults = []; } refresh(); };
  async function refresh() {
    fill(inBox, drop(L('Drop a recording or a video here'), L('or click to choose a file; up to 20 minutes'), ([f]) => load(f)), sepInput && [h('div.b.ell', null, sepInput.name), takeRow(sepInput.path, sepInput.seconds)]);
    fill(out, sepResults.length ? sepResults.map(r => div('col', h('b', null, r.stem === 'vocals' ? L('Voice only') : L('Music only')), takeRow(r.path, r.seconds), div('row', btn(L('Save as…'), 'download', () => saveAs(r.path), 'sm'), btn(L('Use in Audio Tools'), 'sliders-horizontal', () => { S.toolInput = r.path; input = null; nav('tools'); }, 'sm')))) : p('muted', L('The result appears here.')));
    const st = (await act('tools.status'))?.separate;
    if (!st) return;
    const go = btn(L('Remove music'), 'activity', async () => {
      if (!sepInput) return toast(L('Choose an audio file to process.'), true);
      sepResults = [];
      for (const stem of ['vocals', 'music'].filter(k => keep[k])) { const r = await task('tools.run', { kind: 'separate', path: sepInput.path, name: sepInput.name, stem }, id => { job = id; }); if (!r) break; sepResults.push(r); }
      refresh();
    }, 'cta');
    fill(work, p('muted', L('Keeps the voice and takes the music out, or the other way round. Runs on this Mac.')), st.model_ready ? null : [p('muted small', L('Voice extractor model (about 67 MB): not installed')), p('muted small', L('Model license: %@', st.model.license || '')),
      div('row', btn(L('Download model'), 'download', async () => { if (await task('tools.install', { what: 'separate' }, id => { job = id; })) refresh(); }, 'cta'))],
    field(L('What to keep'), div('row', check(L('Voice only'), keep.vocals, v => { keep.vocals = v; }), check(L('Music only'), keep.music, v => { keep.music = v; })), L('Each result takes one pass of the model.')), st.model_ready && div('row', go), line);
  }
  fill(root, head(L('Separation'), L('Take the music out of a recording and keep the voice.')), card('audio-lines', L('Input'), null, inBox), card('activity', L('Remove music'), null, work), card('circle-play', L('Result'), null, out), stemsCard());
  refresh();
  return root;
}

// Full separation: stems, a cleaner vocal model and reverb removal, each a download of its own.
const STEMS = [['kim-vocal-2', 'Fast (MDX)', ['vocals', 'instrumental']], ['bs-roformer', 'Quality (Roformer)', ['vocals', 'instrumental']], ['htdemucs', 'Stems (Demucs)', ['vocals', 'instrumental']], ['dereverb-anvuew', 'Remove reverb', []]];
const STEM = { vocals: 'Vocals', instrumental: 'Instrumental', drums: 'Drums', bass: 'Bass', other: 'Other', dry: 'Without reverb', reverb: 'Reverb only' };
const full = { model: 'bs-roformer', stems: 'all', fmt: 'wav', job: null, made: null };

function stemsCard() {
  const body = div('col'), out = div('col'), line = progressLine(() => S.jobs.find(j => j.id === full.job));
  body.style.gap = out.style.gap = '12px';
  const results = () => fill(out, full.made?.map(r => div('col', div('row nowrap', h('b.grow', null, L(STEM[r.stem] || r.name)), btn(L('Save as…'), 'download', () => saveAs(r.path, r.name), 'sm'), btn('', 'folder', () => act('reveal', { path: r.path }), 'sm', L('Show in Finder'))), takeRow(r.path, r.seconds, wavOk(r.path)))));
  let sig = '';
  const show = () => {
    const id = 'stems-' + full.model, now = [full.model, engine(id).state, !!installing(id), active(S.jobs.find(j => j.id === full.job))].join();
    if (now === sig) return;
    sig = now;
    const parts = STEMS.find(m => m[0] === full.model)[2];
    if (full.stems !== 'all' && !parts.includes(full.stems)) full.stems = 'all';
    const go = btn(L('Separate'), 'layers', async () => {
      if (!sepInput) return toast(L('Choose an audio file to process.'), true);
      full.made = null; results();
      const r = await task('stems.start', { path: sepInput.path, model: full.model, stems: full.stems, fmt: full.fmt }, id => { full.job = id; sig = ''; show(); });
      if (r) full.made = r.outputs;
      sig = ''; if (body.isConnected) { show(); results(); }
    }, 'cta');
    fill(body, p('muted', L('Splits a song into its parts or takes the echo out of a voice. Uses the file chosen above.')), field(L('Model'), seg(STEMS.map(([m, t]) => [m, L(t)]), full.model, v => { full.model = v; show(); })),
      ready(id) ? [p('muted small', L(engine(id).details)), div('cols', parts.length > 0 && field(L('Output'), select([['all', L('All stems')], ...parts.map(s => [s, L(STEM[s])])], full.stems, v => { full.stems = v; }), L('Instrumental is everything except the voice.')),
        field(L('File format'), select([['wav', 'WAV'], ['flac', 'FLAC']], full.fmt, v => { full.fmt = v; }))), div('row', go)] : engineRow(engine(id)), line);
  };
  const el = card('layers', L('Full separation'), null, body, out);
  on('engines job', el, show);
  show(); results();
  return el;
}
