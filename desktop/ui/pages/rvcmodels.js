// The Models page cards of the pro features: installed RVC voices and engines (OVProModelsCards.m).
import { L, S, act, active, btn, call, card, confirm, dialog, div, done, drop, empty, fill, gb, h, on, p, pick, progressLine, toast } from '../core.js';
import { engine, engineGate, engineRow, installing, ready } from '../gate.js';

const TYPES = ['.pth', '.index', '.zip'];
// what an import or download is doing outlives the page it was started from
const work = { busy: false, job: null, text: '', tone: 'muted', paint: null };
const say = (text, tone = 'muted') => { work.text = text; work.tone = tone; work.paint?.(); };
const khz = sr => !sr ? '' : (sr % 1000 ? (sr / 1000).toFixed(1) : sr / 1000) + ' kHz';
const fileName = path => path.split(/[\\/]/).pop().replace(/\.[^.]*$/, '').replaceAll('_', ' ') || L('Voice model');
const stem = path => path.split(/[\\/]/).pop().replace(/\.[^.]*$/, '');
const inUse = m => S.realtime?.state !== 'idle' && S.realtime?.model === m.id
  || S.jobs.some(j => j.kind === 'convert' && active(j) && j.request?.model === m.id);

/** Runs one download or import job: its result, or an Error with the reason. */
async function run(op, args) {
  const id = await call(op, args);
  work.job = id;
  work.paint?.();
  const j = await done(id);
  work.job = null;
  if (j.state !== 'done') throw new Error(j.error ? L(j.error) : op === 'rvc.fetch' ? L('The download didn’t finish.') : L('The import failed.'));
  return j.result;
}
function canStart() {
  if (work.busy) return toast(L('Wait until the current download or import ends.'), true);
  if (!ready('rvc')) return say(L('Install the voice engine first (the card above).'), 'warn');
  return true;
}
const added = r => say(r.already ? L('“%@” is already in your voice models.', r.name) : L('“%@” was added to your voice models.', r.name), 'ok');

async function download(url, index, name) {
  if (!canStart()) return;
  work.busy = true;
  say(L('Downloading “%@”…', name));
  try { added(await run('rvc.fetch', { url, ...index && { index }, name })); } catch (e) { say(e.message, 'err'); }
  work.busy = false;
  work.paint?.();
}
async function importFiles(paths) {
  if (!canStart()) return;
  const of = ext => paths.filter(x => x.toLowerCase().endsWith(ext));
  const pths = of('.pth'), indexes = of('.index');
  const queue = [...of('.zip').map(z => ({ paths: [z], name: fileName(z) })), ...pths.map(v => {
    const index = indexes.find(i => stem(i) === stem(v)) || (pths.length === 1 && indexes.length === 1 ? indexes[0] : null);
    return { paths: index ? [v, index] : [v], name: fileName(v) };
  })];
  if (!queue.length) return say(L('Choose a .pth file (and its .index) or a .zip.'), 'warn');
  work.busy = true;
  let count = 0, error = '', one = null;
  for (const item of queue) {
    say(L('Checking and importing “%@”…', item.name));
    try { one = await run('rvc.import', item); count++; } catch (e) { error = e.message; }
  }
  work.busy = false;
  if (error) say(error, 'err');
  else if (count === 1 && one.already) added(one);
  else say(count === 1 ? L('The voice model was added.') : L('%ld voice models were added.', count), 'ok');
}

async function info(m) {
  let res = null, note = L('Install the voice engine to check the file itself.');
  if (ready('rvc')) {
    if (!work.busy) say(L('Checking the voice model…'));
    try {
      const j = await done(await call('rvc.check', { id: m.id }));
      if (j.state === 'done') { res = j.result; note = L('The file was checked: it is a valid voice model.'); }
      else note = j.error ? L(j.error) : L('The file couldn’t be checked.');
    } catch (e) { note = e.message; }
    if (!work.busy) say('');
  }
  const f = res?.data || res || {}, sr = f.sample_rate || m.sampleRate, version = f.version || m.version, epochs = f.epochs || f.epoch || m.epoch, sha = f.sha256 || m.sha256;
  const yes = v => v ? L('yes') : L('no');
  dialog(m.name, [L('Version: %@', version || L('unknown')), L('Sample rate: %@', khz(sr) || L('unknown')), L('Pitch (f0): %@', yes(f.f0 ?? m.pitch)),
    epochs && L('Epochs: %ld', epochs), L('Index: %@', yes(f.has_index ?? m.hasIndex)), L('Size: %@', gb(m.size)), sha && L('SHA-256: %@', sha.slice(0, 16)),
    m.source && L('Source: %@', m.source), note].filter(Boolean).map(t => p('small', t)), [[L('OK'), true, 'cta']]);
}
async function rename(m) {
  const i = h('input', { type: 'text', value: m.name, maxLength: 60, 'aria-label': L('Name of the voice model') });
  const name = () => i.value.trim() || false;
  i.addEventListener('keydown', e => { if (e.key === 'Enter' && name()) i.closest('dialog').end(name()); });
  setTimeout(() => i.select(), 30);
  const v = await dialog(L('Rename voice model'), [p('muted', L('Only the name in the list changes; the files stay as they are.')), i], [[L('Cancel'), null], [L('Rename'), name, 'cta']]);
  if (v) act('rvc.rename', { id: m.id, name: v });
}
async function remove(m) {
  if (await confirm(L('Delete “%@”?', m.name), L('%@ is freed. The files are moved to the Trash; you can put them back from there.', gb(m.size)), L('Move to Trash'), true))
    act('rvc.delete', { id: m.id });
}

export function voiceModelsCard() {
  const list = div('list'), status = p('small', ''), results = div('list'), searchStatus = p('muted small', '');
  const searchField = h('input.grow', { type: 'text', 'data-search': true, placeholder: L('Search voice models, for example “rvc”'), 'aria-label': L('Search voice models') });
  const linkField = h('input.grow', { type: 'text', placeholder: L('https://huggingface.co/…/model.pth'), 'aria-label': L('Link to a voice model') });
  const choose = async () => { const f = await pick({ types: TYPES, multiple: true }); if (f.length) importFiles(f); };

  const row = m => {
    const busy = inUse(m), why = L('This voice is in use by a running task.');
    const icon = (ic, title, fn, off) => { const b = btn('', ic, fn, 'sm', off ? why : `${title}: ${m.name}`); b.disabled = !!off; return b; };
    return div('item', h('div.grow', null, div('b ell', m.name), p('muted small ell', [m.version, khz(m.sampleRate), m.epoch && L('Epochs: %ld', m.epoch), m.pitch ? L('pitch') : L('no pitch'), gb(m.size), m.hasIndex ? L('with index') : L('no index')].filter(Boolean).join(' · '))),
      icon('info', L('Info'), () => info(m)), icon('folder-open', L('Show in folder'), () => act('reveal', { path: m.path })),
      icon('pencil-line', L('Rename'), () => rename(m), busy), icon('trash-2', L('Move to Trash'), () => remove(m), busy));
  };
  const reload = () => fill(list, S.rvc.length ? S.rvc.map(row) : empty('audio-waveform', L('No RVC models yet'), L('Download a voice model below or import one you already have.'),
    btn(L('Download'), 'download', () => searchField.focus()), btn(L('Import…'), 'import', choose)));

  const search = async () => {
    const query = searchField.value.trim();
    if (!query) return searchField.focus();
    searchStatus.className = 'muted small';
    searchStatus.textContent = L('Searching Hugging Face…');
    let found;
    try { found = await call('rvc.search', { query }); } catch (e) { searchStatus.className = 'err small'; searchStatus.textContent = e.message; fill(results); return; }
    searchStatus.textContent = found.length ? L('Found %lu', found.length) : L('No voice models found. Try another word.');
    fill(results, found.map(r => div('item', h('div.grow', null, div('b ell', r.repo), p('small ell ' + (r.license ? 'muted' : 'warn'), [r.license ? L('License: %@', r.license) : L('License not stated'),
      r.downloads && '↓ ' + r.downloads, r.files > 1 && L('%lu voice files', r.files), r.index && L('with index')].filter(Boolean).join(' · '))),
      btn(L('Download'), 'download', () => download(r.url, r.index, r.name || r.repo.split('/').pop()), 'sm', L('Download %@', r.repo)))));
  };
  const link = () => {
    const url = linkField.value.trim();
    if (!url) return say(L('Paste a link to a voice model (.pth or .zip).'), 'err');
    download(url, null, fileName(url.split(/[?#]/)[0]));
  };
  searchField.addEventListener('keydown', e => { if (e.key === 'Enter') search(); });
  linkField.addEventListener('keydown', e => { if (e.key === 'Enter') link(); });

  const line = progressLine(() => S.jobs.find(j => j.id === work.job));
  const paint = work.paint = () => { status.className = 'small ' + work.tone; status.textContent = work.text; status.style.display = work.text ? '' : 'none'; line.style.display = active(S.jobs.find(j => j.id === work.job)) ? '' : 'none'; };
  const block = (title, hint, ...kids) => div('col', h('label.f', null, title), ...kids, hint && p('muted small', hint));
  const el = card('audio-waveform', L('Voice models (RVC)'), null, p('muted small', L('Use voices only with the speaker’s consent.')), engineGate(['rvc']), list, status, line,
    block(L('Search'), L('Looks on Hugging Face. Only the words you type are sent.'), div('row nowrap', searchField, btn(L('Search'), 'search', search, 'cta')), searchStatus, results),
    block(L('Link'), L('A direct https link to a .pth or .zip file. Google Drive pages aren’t supported: download the file and import it.'), div('row nowrap', linkField, btn(L('Download'), 'download', link))),
    block(L('Import'), null, drop(L('Drop a voice model here or click to choose'), L('A .pth file, its .index file, or a .zip with both'), importFiles, { types: TYPES, multiple: true })));
  let used = '';
  const usage = () => S.rvc.filter(inUse).map(m => m.id).join();
  on('rvc', el, reload);
  on('realtime job', el, () => { const u = usage(); if (u !== used) { used = u; reload(); } });
  used = usage();
  reload();
  paint();
  return el;
}

export function enginesCard() {
  const rows = div('col');
  let was = null;
  const removeEngine = async e => {
    if (!await confirm(L('Remove “%@”?', L(e.title)), L('Frees %@. You can install it again any time.', gb(e.bytes)), L('Remove'), true)) return;
    try { await call('engines.remove', { id: e.id }); toast(L('“%@” was removed.', L(e.title))); } catch (err) { toast(err.message, true); }
  };
  const reload = () => {
    const sig = S.engines.map(e => e.id + e.state + !!installing(e.id)).join();
    if (sig === was) return;
    was = sig;
    fill(rows, S.engines.map(({ id }) => {
      const e = engine(id), row = engineRow(e);
      if (e.state === 'ready') row.firstChild.append(btn(L('Remove'), 'trash-2', () => removeEngine(e), 'sm', L('Remove') + ': ' + L(e.title)));
      return row;
    }));
  };
  const el = card('cpu', L('Pro engines'), null, rows);
  on('engines job', el, reload);
  reload();
  return el;
}
