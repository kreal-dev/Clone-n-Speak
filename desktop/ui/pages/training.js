// Training: a VoxCPM2 LoRA from the user's recordings, in the layout of the Mac app's RVC training.
import { AUDIO, L, S, act, active, avatar, badge, btn, card, check, clock, confirm, div, drop, field, fill, h, head, langOptions, model, nav, on, p, pick, progressLine, seg, select, set, slider, task, toast } from '../core.js';
import { folderDrop, rvcTraining } from './trainrvc.js';

let files = [], report = null, name = '', cfg = { language: 'auto', steps: 600, rank: 32, lr: 1e-4 }, curve = [], kind = null;

export function page() {
  const root = div('page'), body = div('col');
  body.style.gap = '16px';
  const show = () => fill(body, kind === 'rvc' ? rvcTraining() : voxTraining());
  kind ??= model('voxcpm2') ? 'vox' : 'rvc';   // until the user picks: what can be trained with what is installed
  if (S.jobs.some(j => j.kind === 'train' && active(j) && j.title.includes(' · RVC'))) kind = 'rvc';
  fill(root, head(L('Training'), L('Teach the app a voice from your own recordings.')), div('row', seg([['vox', L('For speech: VoxCPM2'), 'audio-lines'], ['rvc', L('For Convert and Realtime: RVC'), 'refresh-cw']], kind, v => { kind = v; show(); })), body);
  show();
  return root;
}

function voxTraining() {
  const root = div('col'), data = div('col'), review = div('col'), prog = div('col'), voices = div('list');
  const job = () => S.jobs.find(j => j.kind === 'train' && active(j) && j.extra && !j.title.includes(' · '));
  const line = progressLine(job), chart = h('canvas.wave', { style: 'height: 130px' }), facts = p('muted small'), note = p('small warn');
  const add = f => { files.push(...f.filter(x => !files.includes(x))); report = null; refreshAll(); };
  const refreshData = () => fill(data, folderDrop(drop(L('Drop recordings here, or click to choose files'), L('The more clean speech of one person, the better the voice. Files are copied, the originals stay where they are.'), add, { multiple: true }), add),
    div('row', btn(L('Folder'), 'folder', async () => { const [d] = await pick({ directory: true }); if (d) { files.push(d); report = null; refreshAll(); } }), files.length > 0 && btn(L('Clear list'), 'x', () => { files = []; report = null; refreshAll(); })),
    field(L('Voice name'), h('input', { type: 'text', value: name, placeholder: 'my-voice', maxLength: 40, oninput: e => { name = e.target.value; } }), L('Letters, numbers, - and _ only. Spaces become _.')),
    files.length ? div('list', files.slice(0, 8).map(f => div('item', h('span.grow.ell', null, f.split(/[\\/]/).pop()), btn('', 'x', () => { files = files.filter(x => x !== f); report = null; refreshAll(); }, 'sm', L('Remove %@', f.split(/[\\/]/).pop())))), files.length > 8 && p('muted small', L('and %ld more files', files.length - 8))) : p('muted', L('No recordings yet.')));
  const flag = { clipping: 'clipped', noisy: 'noisy', quiet: 'quiet' };
  const refreshReview = () => {
    if (!report) return fill(review, p('muted', L('Looks for noise, clipping, low level and too little speech.')));
    const bad = report.files.filter(f => f.issues.length), good = report.speech >= 600 ? 'ok' : report.speech >= 120 ? 'warn' : 'err';
    fill(review, div('row', badge(good === 'ok' ? L('Good dataset') : good === 'warn' ? L('Usable, with notes') : L('Weak dataset'), good), h('span.muted.small', null, L('%ld files · %@ of speech', report.files.length, clock(report.speech)))),
      report.speech < 600 && p('small warn', L('10–30 minutes of clean speech give the best voice; a minute is the least.')), bad.length ? div('list', bad.slice(0, 12).map(f => div('item', h('span.grow.ell', null, f.name), f.issues.map(i => badge(L(flag[i]), 'warn'))))) : p('ok small', L('Nothing to fix. The recordings are ready for training.')));
  };
  const steps = slider(L('Steps'), { min: 100, max: 3000, step: 50, value: cfg.steps, def: 600, tall: true }, v => { cfg.steps = v; });
  const start = btn(L('Start training'), 'play', async () => {
    if (!model('voxcpm2') || !model('asr')) { toast(L('Training needs VoxCPM2 and Whisper: download them on the Models page.'), true); return nav('models'); }
    if (!name.trim()) return toast(L('Name the voice first.'), true);
    if (!files.length) return toast(L('Add recordings first.'), true);
    curve = [];
    const r = await task('train.start', { name, paths: files, language: cfg.language === 'auto' ? null : cfg.language, steps: cfg.steps, rank: cfg.rank, lr: cfg.lr });
    if (r) { files = []; report = null; toast(L('%@ is ready', name) + '. ' + L('It is switched on for VoxCPM2 on the Speech page.')); refreshAll(); }
  }, 'cta');
  const draw = () => {
    const w = chart.clientWidth, hh = chart.clientHeight, k = devicePixelRatio, css = getComputedStyle(document.documentElement);
    if (!w) return;
    chart.width = w * k; chart.height = hh * k;
    const g = chart.getContext('2d');
    g.scale(k, k);
    if (curve.length < 2) { g.fillStyle = css.getPropertyValue('--muted'); g.font = '13px ' + css.getPropertyValue('--font'); g.fillText(L('The graph appears after the first steps.'), 12, hh / 2); return; }
    const lo = Math.min(...curve.map(c => c[1])), hi = Math.max(...curve.map(c => c[1])), x0 = curve[0][0], x1 = curve.at(-1)[0];
    g.strokeStyle = css.getPropertyValue('--accent'); g.lineWidth = 2; g.lineJoin = 'round'; g.beginPath();
    curve.forEach(([s, l], i) => { const x = 6 + (s - x0) / Math.max(1, x1 - x0) * (w - 12), y = 10 + (hi - l) / Math.max(1e-6, hi - lo) * (hh - 20); i ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.stroke();
  };
  const progress = card('activity', L('Training progress'), null, line, note, chart, facts, p('muted small', L('Stop saves the voice as it is now; it can be continued later.')));
  const refreshProgress = () => {
    const j = job(), t = j?.extra?.train;
    progress.style.display = j ? '' : 'none';
    start.disabled = !!j;
    if (!j) return;
    if (t && t.step !== curve.at(-1)?.[0]) curve.push([t.step, t.loss]);
    note.textContent = j.extra.resumed != null ? L('The last saved step is gone: continuing from step %ld.', j.extra.resumed) : '';
    note.style.display = note.textContent ? '' : 'none';
    const d = j.extra.dataset;
    facts.textContent = [d && L('%ld phrases · %@', d.phrases, clock(d.seconds)), t && L('step %ld of %ld · loss %.3f · %@ left · video memory %@ GB', t.step, t.total, t.loss, clock(t.seconds_left), t.peak_gb)].filter(Boolean).join('   ');
    draw();
  };
  const refreshVoices = async () => {
    const list = await act('train.list') || [];
    fill(voices, list.length ? list.map(t => {
      const id = S.models.items.find(m => m.kind === 'voxlora' && m.path?.startsWith(t.path))?.id, on1 = id && S.settings.voxLora === id;
      return div('item', avatar(t.title), h('div.grow', null, div('row', h('b', null, t.title), on1 && badge(L('in use'), 'ok'), !t.steps.length && badge(L('Unfinished'), 'warn')), p('muted small', [t.steps.length && L('%ld steps', t.steps.at(-1)), t.phrases && L('%ld phrases · %@', t.phrases, clock(t.seconds))].filter(Boolean).join(' · '))),
        id && btn(on1 ? L('Switch off') : L('Use'), null, async () => { await act('models.use', { kind: 'voxlora', id: on1 ? '' : id }); refreshVoices(); }, 'sm'), id && btn(L('Speak'), 'arrow-right', async () => { await set({ voxLora: id, engine: 'voxcpm2' }); nav('synth'); }, 'sm'),
        !job() && t.resumable && btn(L('Continue training'), 'circle-plus', () => { curve = []; task('train.start', { name: t.name, steps: cfg.steps, lr: cfg.lr, rank: cfg.rank, resume: true }).then(refreshVoices); }, 'sm'), btn('', 'folder', () => act('reveal', { path: t.path }), 'sm', L('Show in Finder')),
        !job() && btn('', 'trash-2', async () => { if (await confirm(L('Delete “%@”?', t.title), L('The files will be moved to the Trash.'), L('Delete'), true)) { await act('train.delete', { name: t.name }); refreshVoices(); } }, 'sm', L('Delete')));
    }) : p('muted', L('Trained voices and unfinished runs appear here.')));
  };
  const refreshAll = () => { refreshData(); refreshReview(); refreshProgress(); refreshVoices(); };
  data.style.gap = review.style.gap = '14px';
  root.style.gap = '16px';
  fill(root, p('muted', L('Teach VoxCPM2 a voice from your own recordings: a LoRA that keeps its timbre and manner in any text.')),
    !model('voxcpm2') && card('info', L('Training needs its engine · %@ download', '5 GB'), btn(L('Open Models'), 'package', () => nav('models'), 'cta')),
    card('audio-lines', L('Dataset'), null, data),
    card('list-checks', L('Dataset check'), btn(L('Check dataset'), 'list-checks', async () => { if (!files.length) return toast(L('Add recordings first.'), true); fill(review, p('muted', L('Checking the recordings…'))); report = await act('train.check', { paths: files }); if (report) { cfg.steps = report.suggested; steps.set(cfg.steps); toast(L('Suggested for %@ of audio: %ld steps.', clock(report.speech), report.suggested)); } refreshReview(); }), review),
    card('sliders-horizontal', L('Training'), null, steps, p('muted small', L('About 600 steps for 10 minutes of speech. More steps copy the voice closer but can spoil its freedom.')),
      div('cols', field(L('Language'), select(langOptions(L('Auto-detect')), cfg.language, v => { cfg.language = v; })), field(L('Detail (rank)'), seg([[16, '16'], [32, '32'], [64, '64']], cfg.rank, v => { cfg.rank = v; }), L('32 suits most voices. More needs more recordings.')),
        field(L('Learning rate'), select([[5e-5, L('Careful') + ' · 0.00005'], [1e-4, L('Standard') + ' · 0.0001'], [2e-4, L('Fast') + ' · 0.0002']], cfg.lr, v => { cfg.lr = +v; }))),
      p('muted small', L('Needs an NVIDIA card with 12 GB, free of other programs. The app’s speech waits until the training ends.')), div('row', start)),
    progress, card('circle-play', L('Result'), null, voices));
  refreshAll();
  let busy = !!job();   // Continue and Delete are for a quiet moment only
  on('job', root, () => { refreshProgress(); if (!!job() !== busy) { busy = !busy; refreshVoices(); } });
  on('models', root, refreshVoices);
  new ResizeObserver(draw).observe(chart);
  return root;
}
