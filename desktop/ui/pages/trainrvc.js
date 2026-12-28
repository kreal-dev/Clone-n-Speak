// RVC training: the cards of the Mac app's Training page (dataset, check, parameters, progress, voices).
import { AUDIO, L, S, act, active, avatar, badge, btn, card, clock, confirm, div, drop, field, fill, gb, h, nav, on, p, pick, progressLine, seg, select, set, slider, task, toast, check, upload } from '../core.js';
import { engineGate, ready } from '../gate.js';
import { importYouTube } from './youtube.js';

let files = [], report = null, name = '', done = null;
const cfg = { rate: 40000, epochs: 200, touched: false, save: 5, f0: 'rmvpe', batch: 0, more: 50, index: 'Auto', keep: true, advanced: false };

const LATIN = { а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'e', ж: 'zh', з: 'z', и: 'i', й: 'i', к: 'k', л: 'l', м: 'm', н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'kh', ц: 'ts', ч: 'ch', ш: 'sh', щ: 'shch', ъ: '', ы: 'y', ь: '', э: 'e', ю: 'yu', я: 'ya', і: 'i', ї: 'i', є: 'e', ґ: 'g', ў: 'u' };
const slug = raw => [...raw.trim()].map(c => { const l = LATIN[c.toLowerCase()]; return l == null ? c : c === c.toLowerCase() ? l : l.slice(0, 1).toUpperCase() + l.slice(1); }).join('')
  .normalize('NFKD').replace(/[\s.]/g, '_').replace(/[^A-Za-z0-9_-]/g, '').replace(/^[_-]+/, '').slice(0, 64);
const suggested = s => s <= 0 ? 200 : s < 60 ? 100 : s < 180 ? 150 : s < 600 ? 200 : s < 1800 ? 300 : 400;
const base = path => path.split(/[\\/]/).pop();

const walk = async entry => {
  if (entry.name.startsWith('.')) return [];
  if (entry.isFile) return AUDIO.includes('.' + entry.name.split('.').pop().toLowerCase()) ? [await new Promise((ok, no) => entry.file(ok, no))] : [];
  const reader = entry.createReader(), out = [];
  for (;;) {   // a folder is listed in portions of a hundred
    const part = await new Promise((ok, no) => reader.readEntries(ok, no));
    if (!part.length) return out;
    for (const e of part) out.push(...await walk(e));
  }
};
/** A folder dropped on a drop zone: every recording inside, subfolders too, as on the Mac. Files alone go the usual way. */
export function folderDrop(el, add) {
  const plain = el.ondrop;
  el.ondrop = async e => {
    const entries = [...e.dataTransfer.items].map(i => i.webkitGetAsEntry?.()).filter(Boolean);
    if (!entries.some(x => x.isDirectory)) return plain(e);
    e.preventDefault();
    el.classList.remove('over');
    try {
      const files = [];
      for (const x of entries) files.push(...await walk(x));
      if (!files.length) return toast(L('No recordings in this folder.'), true);
      const out = [];
      for (const f of files) out.push(await upload(f));
      add(out);
    } catch (err) { toast(err.message || String(err), true); }
  };
  return el;
}

const ISSUES = {
  excessive_silence: 'Mostly silence, remove them (%ld): %@', long_pause: 'Pauses longer than 2 seconds, trim them (%ld): %@',
  long_edge: 'Over a second of silence at the start or end, trim it (%ld): %@', level_outlier: 'Much louder or quieter than the rest (6 dB or more), even them out (%ld): %@',
  clipping: 'Clipped, re-record them quieter or remove them (%ld): %@', low_sample_rate: 'Below 32 kHz, replace them with better recordings (%ld): %@',
  too_short: 'Under 1 second, remove them (%ld): %@', duplicate: 'Exact repeats of another file, remove them (%ld): %@', unreadable: 'Can’t be read, replace or remove them (%ld): %@',
};

export function rvcTraining() {
  const root = div('col'), gate = div('col'), data = div('col'), review = div('col'), params = div('col'), voices = div('list');
  root.style.gap = '16px';
  data.style.gap = review.style.gap = params.style.gap = '14px';
  const job = () => S.jobs.find(j => j.kind === 'train' && active(j) && j.title.includes(' · RVC'));
  const note = p('small warn'), chart = h('canvas.wave', { style: 'height: 170px', role: 'img', 'aria-label': L('Mel loss per epoch') }), facts = div('row'), line = div('col');
  let checking = false, was = null;

  const engines = () => ['rvc', 'rvc-train-' + cfg.rate / 1000 + 'k'];
  const blocker = () => {
    const s = slug(name);
    if (!s) return L('Name the voice first.');
    if (!files.length) return L('Add recordings first.');
    if (S.rvc.some(m => m.id === s || m.name === s)) return L('A voice named %@ already exists in Models. Pick another name, or continue it from the list below.', s);
    if (runs.some(r => r.name === s && (r.resumable || r.epochs > 0))) return L('%@ already has training progress. Continue it from the list below, or pick another name.', s);
    return null;
  };
  let runs = [];
  const update = () => {
    const ok = engines().every(ready), why = blocker();
    note.textContent = !ok ? L('Install the training base for this sample rate first.') : why && (files.length || name) ? why : '';
    start.disabled = !!job() || !ok || !!why || checking;
  };
  const refreshGate = () => { fill(gate, engineGate(engines(), update)); update(); };

  const changed = () => { report = null; refreshData(); refreshReview(); refreshParams(); };
  const add = list => { files.push(...list.filter(x => !files.includes(x))); changed(); };
  const saved = p('muted small');
  const showSaved = () => { const s = slug(name); saved.textContent = !name.trim() || s === name ? '' : s ? L('It will be saved as %@.', s) : L('Use letters or numbers in the name.'); };
  const refreshData = () => {
    showSaved();
    fill(data, folderDrop(drop(L('Drop recordings here, or click to choose files'), L('The more clean speech of one person, the better the voice. Files are copied, the originals stay where they are.'), add, { multiple: true }), add),
      div('row', btn(L('Folder'), 'folder', async () => { const [d] = await pick({ directory: true }); if (d) add([d]); }, 'sm'),
        btn(L('Import from YouTube…'), 'download', async () => { const r = await importYouTube(); if (r) add([r.path]); }, 'sm'),
        files.length > 0 && btn(L('Clear list'), 'x', () => { files = []; changed(); }, 'sm')),
      field(L('Voice name'), h('input', { type: 'text', value: name, placeholder: L('my-voice'), maxLength: 64, 'aria-label': L('Voice name'), oninput: e => { name = e.target.value; showSaved(); update(); } }), L('Letters, numbers, - and _ only. Spaces become _.')), saved,
      files.length ? div('list', files.slice(0, 8).map(f => div('item', h('span.grow.ell', { title: f }, base(f)), btn('', 'x', () => { files = files.filter(x => x !== f); changed(); }, 'sm', L('Remove %@', base(f))))), files.length > 8 && p('muted small', L('and %ld more files', files.length - 8))) : p('muted', L('No recordings yet.')));
  };

  const refreshReview = () => {
    if (!report) return fill(review, p('muted', L('Looks for silence, long pauses, clipping, loudness jumps, duplicates and too little speech.')));
    const [label, tone] = report.verdict === 'ok' ? [L('Good dataset'), 'ok'] : report.verdict === 'poor' ? [L('Weak dataset'), 'err'] : [L('Usable, with notes'), 'warn'];
    const total = report.total_s, issues = [];
    if (report.dataset_flags?.includes('short_dataset')) issues.push(L('Total %@ — add recordings, 10+ minutes give a much better voice.', clock(total)));
    else if (total > 0 && total < 600) issues.push(L('A longer recording (10 minutes or more) gives a better voice.'));
    for (const [code, text] of Object.entries(ISSUES)) {
      const names = report.files.filter(f => f.flags?.includes(code)).map(f => f.file);
      if (names.length) issues.push(L(text, names.length, names.slice(0, 3).join(', ') + (names.length > 3 ? L(' and %ld more', names.length - 3) : '')));
    }
    const off = report.files.filter(f => f.flags?.includes('level_outlier')).length, med = report.median_rms_db;
    fill(review, div('row', badge(label, tone), h('span.muted.small', null, L('%ld files · %@', report.files.length, clock(total)))),
      issues.length ? div('list', issues.map(t => div('item', h('span.grow', null, t)))) : p('ok small', L('Nothing to fix. The recordings are ready for training.')),
      med != null && p('muted small', L('Levels: median %.0f dB', med) + (off ? L('; off by 6 dB or more: %ld', off) : L('; all files are even'))),
      flagged().length > 0 && div('row', btn(L('Remove flagged files (%ld)', flagged().length), 'trash-2', removeFlagged, 'sm')));
  };
  const flagged = () => report.files.filter(f => f.path && f.flags?.some(x => x in ISSUES));
  // only the list changes: the originals are never touched
  const removeFlagged = () => {
    const bad = new Set(flagged().map(f => f.path)), n = bad.size;
    files = report.files.map(f => f.path).filter(x => x && !bad.has(x));
    changed();
    fill(review, p('muted', L('%ld files left out of the dataset. Check the dataset again.', n)));
  };
  const checkLine = div('col');
  const checkBtn = btn(L('Check dataset'), 'list-checks', async () => {
    if (!files.length) return toast(L('Add recordings first.'), true);
    checking = true; update();
    const asked = files.join('\n');
    fill(review, p('muted', L('Checking the recordings…')));
    const r = await task('rvctrain.check', { paths: files }, id => fill(checkLine, progressLine(() => S.jobs.find(j => j.id === id))));
    checking = false; fill(checkLine);
    if (r?.report && asked === files.join('\n')) { report = r.report; if (!cfg.touched) cfg.epochs = suggested(report.total_s); }
    refreshReview(); refreshParams();
  }, 'sm');

  const refreshParams = () => {
    fill(params,
      field(L('Sample rate'), seg([[32000, '32 kHz'], [40000, '40 kHz'], [48000, '48 kHz']], cfg.rate, v => { cfg.rate = v; refreshGate(); }), L('Match the rate of the voice you will convert to. 40 kHz suits most cases.')),
      slider(L('Epochs'), { min: 1, max: 500, step: 1, value: cfg.epochs, tall: true }, v => { cfg.epochs = v; cfg.touched = true; }),
      p('muted small', report ? L('Suggested for %@ of audio: %ld. More epochs take longer and can overtrain a small dataset.', clock(report.total_s), suggested(report.total_s)) : L('Add recordings and a length is suggested.')),
      slider(L('Save every'), { min: 1, max: 50, step: 1, value: cfg.save, def: 5, tall: true, fmt: v => L('%.0f epochs', v) }, v => { cfg.save = v; }),
      p('muted small', L('A copy of the voice is kept every N epochs; training can be continued from the latest one.')),
      div('cols', field(L('Pitch extraction'), seg([['rmvpe', 'rmvpe'], ['crepe', 'crepe'], ['fcpe', 'fcpe']], cfg.f0, v => { cfg.f0 = v; }), L('rmvpe is the most accurate and the default.')),
        field(L('Batch size'), seg([[0, L('Automatic')], [2, '2'], [4, '4'], [8, '8'], [16, '16']], cfg.batch, v => { cfg.batch = v; }), L('A bigger batch is faster and needs more video memory.'))),
      h('details', { open: cfg.advanced, ontoggle: e => { cfg.advanced = e.target.open; } }, h('summary.b', { style: 'cursor: pointer' }, L('Advanced')), h('div.col', { style: 'gap: 10px; margin-top: 10px' },
        field(L('Index algorithm'), select([['Auto', 'Auto'], ['Faiss', 'Faiss'], ['KMeans', 'KMeans']], cfg.index, v => { cfg.index = v; }), L('Auto picks the right one for the size of the dataset.')),
        check(L('Keep checkpoints for continuing (1.3 GB)'), cfg.keep, v => { cfg.keep = v; }))),
      note, div('row', start));
    update();
  };

  const train = async args => {
    done = null; showProgress();
    const r = await task('rvctrain.start', { save_every: cfg.save, f0_method: cfg.f0, batch: cfg.batch || null, use_epoch: null, index_algorithm: cfg.index, keep: cfg.keep, ...args });
    if (r) { done = r; if (!args.resume) { files = []; report = null; name = ''; } toast(L('%@ is ready', r.name)); refreshData(); refreshReview(); refreshParams(); }
    refreshRuns();
  };
  const start = btn(L('Start training'), 'play', async () => {
    const why = blocker();
    if (why) return toast(why, true);
    await train({ name: slug(name), paths: files, sample_rate: cfg.rate, epochs: cfg.epochs, resume: false });
  }, 'cta');

  const draw = () => {
    const w = chart.clientWidth, hh = chart.clientHeight, k = devicePixelRatio || 1, t = job()?.extra?.train;
    if (!w) return;
    chart.width = w * k; chart.height = hh * k;
    const g = chart.getContext('2d'), css = getComputedStyle(document.documentElement), color = v => css.getPropertyValue(v).trim();
    g.scale(k, k);
    g.font = '12px ' + color('--font'); g.fillStyle = color('--muted');
    const c = t?.losses || [];
    if (!c.length) return g.fillText(L('The graph appears after the first epoch.'), 12, hh / 2);
    const lo = Math.min(...c.map(x => x[1])), hi = Math.max(...c.map(x => x[1])), x0 = c[0][0], x1 = c.at(-1)[0];
    const x = e => 6 + (e - x0) / Math.max(1, x1 - x0) * (w - 12), y = l => 16 + (hi - l) / Math.max(1e-6, hi - lo) * (hh - 36);
    g.fillText(hi.toFixed(2), 6, 11); g.fillText(lo.toFixed(2), 6, hh - 6);
    g.textAlign = 'right'; g.fillText(L('epoch %lu', x1), w - 6, hh - 6);
    g.strokeStyle = color('--accent'); g.lineWidth = 2; g.lineJoin = 'round'; g.beginPath();
    c.forEach(([e, l], i) => i ? g.lineTo(x(e), y(l)) : g.moveTo(x(e), y(l)));
    g.stroke();
    const best = c.find(v => v[0] === t.best_epoch);
    if (best) { g.fillStyle = color('--ok'); g.beginPath(); g.arc(x(best[0]), y(best[1]), 4, 0, 7); g.fill(); }
  };
  let asked = null;   // the job that was told to stop at its best epoch
  const useBest = btn(L('Stop and use best epoch (%ld)', 0), 'check', async () => {
    const j = job(), best = j?.extra?.train?.best_epoch;
    if (!best) return;
    asked = j.id; useBest.disabled = true;
    await act('rvctrain.best', { id: j.id, epoch: best });
  }, 'sm');
  const progress = card('activity', L('Progress'), null, line, facts, div('row', useBest), chart, p('muted small', L('Stop keeps what was trained; the voice can be continued later.')));
  const showProgress = () => {
    const j = job(), t = j?.extra?.train;
    progress.style.display = j ? '' : 'none';
    update();
    const offer = !!t && t.state !== 'improving' && t.best_epoch > 0;
    useBest.style.display = offer ? '' : 'none';
    if (offer) { useBest.replaceChildren(L('Stop and use best epoch (%ld)', t.best_epoch)); useBest.disabled = asked === j.id; }
    if (!j) { was = null; fill(line); return; }
    if (was !== j.id) { was = j.id; fill(line, h('b', null, j.title), progressLine(job)); }
    fill(facts, t && [h('span.muted.small.num', null, L('Epoch %ld of %ld', t.epoch, t.total)), h('span.small', null, L('Overfitting check')),
      t.state === 'overtrained' ? badge(L('Overtraining'), 'err') : t.state === 'plateau' ? badge(L('Plateau'), 'warn') : badge(L('Improving'), 'ok'),
      t.best_epoch > 0 && h('span.muted.small', null, L('Best epoch: %ld', t.best_epoch))]);
    draw();
  };

  const refreshRuns = async () => {
    runs = await act('rvctrain.list') || [];
    update();
    const moreNeeded = runs.some(r => r.exported && r.resumable);
    const rows = runs.map(r => {
      const voice = S.rvc.find(m => m.name === r.name || m.id === r.name);
      return div('item', avatar(r.name), h('div.grow', null, div('row', h('b', null, r.name), !r.exported && badge(L('Unfinished'), 'warn')),
        p('muted small', [L('%ld epochs', r.epochs), r.sampleRate / 1000 + ' kHz', gb(r.size)].join(' · '))),
        voice && btn(L('Open in Convert'), 'arrow-right', async () => { await set({ convert: { ...S.settings.convert, clone: false, model: voice.id } }); nav('convert'); }, 'sm'),
        r.resumable && btn(L('Continue training'), 'circle-plus', async () => {
          if (job()) return toast(L('Training is already running.'), true);
          await train({ name: r.name, paths: [], sample_rate: r.sampleRate, epochs: r.exported ? r.epochs + cfg.more : Math.max(cfg.epochs, r.epochs + 1), resume: true });
        }, 'sm'),
        btn('', 'folder', () => act('reveal', { path: r.path }), 'sm', L('Show in Finder')),
        r.exported && r.resumable && btn(L('Delete checkpoints'), null, async () => { if (await confirm(L('Delete the checkpoints of “%@”?', r.name), L('The voice stays; its training can’t be continued after this.'), L('Delete'), true)) { await act('rvctrain.clean', { name: r.name }); refreshRuns(); } }, 'sm'),
        btn('', 'trash-2', async () => { if (await confirm(L('Delete “%@”?', r.name), L('The files will be moved to the Trash.'), L('Delete'), true)) { await act('rvctrain.delete', { name: r.name }); if (done?.name === r.name) done = null; refreshRuns(); } }, 'sm', L('Delete')));
    });
    fill(voices, done && p('', L('%@ is in Models. %@', done.name, L('Trained for %@ epochs.', done.epoch))),
      moreNeeded && field(null, slider(L('Continue with'), { min: 10, max: 300, step: 10, value: cfg.more, fmt: v => L('+%.0f epochs', v) }, v => { cfg.more = v; }), L('How many more epochs “Continue training” adds to a finished voice.')),
      rows.length ? rows : p('muted', L('Trained voices and unfinished runs appear here.')));
  };

  fill(root, gate,
    card('audio-lines', L('Dataset'), null, data),
    card('list-checks', L('Dataset check'), checkBtn, checkLine, review),
    card('sliders-horizontal', L('Training'), null, params),
    progress, card('circle-play', L('Result'), null, voices));
  refreshData(); refreshReview(); refreshParams(); refreshGate(); showProgress(); refreshRuns();
  let running = !!job();
  on('job', root, () => { showProgress(); if (running !== !!job()) { running = !!job(); refreshRuns(); } });
  on('engines', root, update);
  on('rvc', root, refreshRuns);
  new ResizeObserver(draw).observe(chart);
  return root;
}
