// Models, Setup.
import { engine as engineOf, installLine, installing, ready } from '../gate.js';
import { enginesCard, voiceModelsCard } from './rvcmodels.js';
import { L, S, act, active, askRam, badge, bar, btn, call, card, check, confirm, detect, div, field, fill, fits, gb, h, head, icon, languagesBtn, menu, model, nav, on, p, pick, progressLine, ramTotal, seg, set, toast } from '../core.js';

const download = id => S.jobs.find(j => j.kind === 'download' && j.title === id && active(j));
/** Bytes, speed bar and Stop of a download that runs. */
export function downloading(id) {
  const text = h('span.muted.small.num.grow'), b = bar();
  const el = div('col', div('row nowrap', text, btn(L('Pause'), 'pause', () => act('jobs.stop', { id: download(id).id }), 'sm')), b);
  const show = () => { const j = download(id); if (!j) return; b.set(j.progress); text.textContent = j.extra?.total ? L('%@ of %@', gb(j.extra.done), gb(j.extra.total)) : L('Starting…'); };
  show();
  on('job', el, show);
  return el;
}
const open = url => btn('', 'external-link', () => act('open.url', { url }), 'sm', L('Open on Hugging Face'));

/** The language of the text on the Speech page: it goes on top of a model's languages. */
const textLang = () => S.settings.language !== 'auto' ? S.settings.language : detect(localStorage.getItem('text') || '');

/** What Sources/voice-models.json says about a model. */
function facts(m) {
  const ram = ramTotal();
  return div('col facts', div('row', m.does.includes('clone') && badge(L('Clones')), m.does.includes('emotion') && badge(L('Emotions')), m.does.includes('design') && badge(L('Voice by description')),
    badge(m.commercial === false ? L('%@ · for yourself only', L(m.license)) : L('License: %@', L(m.license)), m.commercial === false ? 'warn' : ''),
    m.ram && badge(fits(m, ram) ? L('enough memory') : L('needs %lu GB of memory', m.ram), fits(m, ram) ? '' : 'warn'),
    badge(m.checked ? L('Checked by us') : L('Not checked by us yet'), m.checked ? 'ok' : '')),
    p('small', [L(m.strong), L(m.weak)].join(' ')), m.emotion && p('muted small', L(m.emotion)), div('row', languagesBtn(m, textLang())));
}

/** “Download” and, beside it, the download into another folder. */
function downloadBtns(m) {
  const elsewhere = async () => { const [d] = await pick({ directory: true }); if (d) act('models.download', { id: m.id, folder: d }); };
  return [btn(S.jobs.some(j => j.title === m.id && j.state === 'stopped') ? L('Continue') : L('Download'), 'download', () => act('models.download', { id: m.id }), 'cta sm'),
    btn('', 'chevron-down', e => menu(e.currentTarget, [[L('Download to another folder…'), 'folder', elsewhere]]), 'sm', L('Download to another folder…'))];
}

function row(m) {
  const chosen = S.models.chosen[m.kind] === m.id, repo = /^[\w.-]+\/[\w.-]+$/.test(m.id), going = download(m.id);
  const use = () => act('models.use', { kind: m.kind, id: m.id });
  return h('div.card.inner', null, div('row nowrap', h('input.radio', { type: 'radio', name: 'model-' + m.kind, checked: chosen, disabled: !m.path, onchange: use, 'aria-label': m.title }),
    h('div.grow', null, div('row', h('b.ell', null, m.title), m.path && badge(L('Installed'), 'ok'), m.recommended && !m.path && badge(L('recommended'), 'accent'), m.trained && badge(L('trained here'), 'accent')), m.offline && p('small warn', L('The model is on %@, which is not connected.', m.offline)), m.details && p('muted small', L(m.details)), m.family && facts(m),
      p('muted small ell', [repo ? m.id : m.path, m.gb && m.gb + ' ' + L('GB')].filter(Boolean).join(' · '))),
    !m.path && !going && repo && downloadBtns(m),
    m.path && btn('', 'folder', () => act('reveal', { path: m.path }), 'sm', L('Show in Finder')),
    m.path && (m.inCache || m.trained) && btn('', 'trash-2', async () => {
      if (await confirm(m.trained ? L('Delete “%@”?', m.title) : L('Delete “%@” from the Hugging Face cache?', m.title), m.trained ? L('The files will be moved to the Trash.') : L('The cache is shared: if another app needs this model, it will have to download it again. The files will be moved to the Trash.'), L('Move to Trash'), true)) act('models.delete', { id: m.trained ? m.path : m.id });
    }, 'sm', L('Delete')), m.custom && !m.trained && btn('', 'x', () => act('models.forget', { id: m.id }), 'sm', L('Remove from list')), repo && open('https://huggingface.co/' + m.id)), going && downloading(m.id));
}

let catKind = 'lora', loading = false, asked = false;

async function loadCatalog(redraw) {
  if (loading) return;
  loading = true; redraw();
  await act('models.catalog');
  loading = false; redraw();
}

/** One adapter or fine-tune found on Hugging Face: “Use” for a LoRA, “Download” for a full model, as on the Mac. */
function found(m) {
  const going = download(m.id);
  const details = [m.languages.length ? L('Languages: %@', m.languages.join(', ')) : L('Language not specified'), m.gated && L('Gated on Hugging Face, token required')].filter(Boolean).join(' · ');
  return h('div.card.inner', null, div('row nowrap', div('grow', div('row', h('b.ell', null, m.title), m.path && badge(L('Installed'), 'ok'), m.languages.includes('uk') && badge('UA', 'warn'), m.downloads > 0 && h('span.muted.small.num', null, '↓ ' + m.downloads)), p('muted small', details)),
    !going && m.kind === 'lora' && btn(L('Use'), null, () => act('models.adopt', { id: m.id, use: true }), 'sm'),
    !going && m.kind !== 'lora' && !m.path && btn(L('Download'), 'download', () => act('models.adopt', { id: m.id }), 'cta sm'),
    open('https://huggingface.co/' + m.id)), going && downloading(m.id));
}

function catalogCard(redraw) {
  const all = S.models.catalog || [], list = all.filter(m => m.kind === catKind), ua = list.some(m => m.languages.includes('uk') && !m.languages.includes('multi'));
  const status = loading ? L('Loading catalog…') : S.models.catalogError ? L('Can’t reach Hugging Face: %@', S.models.catalogError) : S.settings.offline ? L('Offline mode is on.')
    : !all.length ? '' : !list.length ? L('Nothing found') : L(ua ? 'Found %lu · Ukrainian ones first' : 'Found %lu · no Ukrainian ones yet, they’ll appear here automatically', list.length);
  const refresh = btn('', 'refresh-cw', () => loadCatalog(redraw), '', L('Refresh catalog'));
  refresh.disabled = loading;
  return card('package', L('Catalog'), null, div('row', seg([['lora', L('LoRA adapters')], ['omnivoice', L('Fine-tuned models')]], catKind, v => { catKind = v; redraw(); }), refresh),
    status && p('muted small', status), ...list.map(found), !all.length && !loading && div('col', h('b', null, L('The catalog is empty')), p('muted small', L('Press Refresh to load it from Hugging Face.'))));
}

/** The token is written only: the app never gives it back, the page only learns whether there is one. */
function tokenCard() {
  const box = div('col');
  const save = async v => { if (await act('settings.set', { values: { hfToken: v } })) { show(); toast(L('Saved')); } };
  const show = () => {
    const has = S.settings.hfTokenSet;
    const input = h('input', { type: 'password', autocomplete: 'off', spellcheck: false, placeholder: has ? L('A token is saved. Type a new one to replace it.') : L('hf_… (only needed for gated models)'), 'aria-label': L('Token'), style: 'flex: 1',
      onchange: () => { if (input.value.trim()) { S.settings.hfTokenSet = true; save(input.value.trim()); } } });
    fill(box, field(L('Token'), div('row nowrap', input, has && btn(L('Remove'), 'x', () => { S.settings.hfTokenSet = false; save(''); })), L('Press Return to save the token.')));
  };
  show();
  on('settings', box, show);
  return card('key-round', 'Hugging Face', null, box);
}

export function page() {
  const root = div('page'), body = div('col');
  body.style.gap = '16px';
  const kind = k => S.models.items.filter(m => m.kind === k);
  const none = k => h('div.card.inner', null, div('row nowrap', h('input.radio', { type: 'radio', name: 'model-' + k, checked: !S.models.chosen[k], onchange: () => act('models.use', { kind: k, id: '' }), 'aria-label': L('No LoRA') }), h('div', null, h('b', null, L('No LoRA')), p('muted small', L('The base model as is.')))));
  let sig = '';
  const refresh = () => {
    const now = JSON.stringify([ramTotal(), S.models, S.jobs.filter(j => j.kind === 'download').map(j => [j.title, j.state])]);
    if (now === sig) return;
    sig = now;
    fill(body, card('cpu', L('Speech synthesis model'), null, ...kind('omnivoice').map(row)), card('sparkles', 'VoxCPM2', null, ...kind('voxcpm2').map(row)), kind('more').length ? card('package', L('More models'), null, ...kind('more').map(row)) : null, card('message-square-text', L('Speech recognition'), null, ...kind('asr').map(row)),
      card('puzzle', L('LoRA adapter'), null, p('muted', L('Applied on top of the speech synthesis model. The selected adapter is downloaded automatically.')), h('b', null, 'OmniVoice'), none('lora'), ...kind('lora').map(row), h('b', null, 'VoxCPM2'), none('voxlora'), ...kind('voxlora').map(row)), catalogCard(redraw), addCard());
  };
  const redraw = () => { sig = ''; refresh(); };
  function addCard() {
    const input = h('input', { type: 'text', placeholder: L('author/model, huggingface.co/… link, or folder'), style: 'flex: 1' });
    const go = async text => { if (!text.trim()) return; const r = await act('models.add', { text }); if (r) { input.value = ''; toast(r.job ? L('%@ was added and is downloading.', r.id) : L('Added: %@', r.id)); } };
    input.addEventListener('keydown', e => { if (e.key === 'Enter') go(input.value); });
    return card('circle-plus', L('Add your own model or LoRA'), null, div('row nowrap', input, btn(L('Add'), 'plus', () => go(input.value), 'cta'), btn(L('Folder…'), 'folder', async () => { const [d] = await pick({ directory: true }); if (d) go(d); })), p('muted small', L('OmniVoice and VoxCPM2 fine-tunes, their LoRA adapters and Whisper for faster-whisper. The app finds out by itself which one it is.')));
  }
  refresh();
  askRam().then(refresh);
  on('models job', root, refresh);
  // once per start, like the Mac's page when the catalog is still empty
  if (!asked && !S.settings.offline && !S.models.catalog?.length) { asked = true; loadCatalog(redraw); }
  const rescan = btn(L('Rescan cache'), 'refresh-cw', () => act('models.rescan'), '', L('Finds models that other programs have downloaded.'));
  fill(root, head(L('Models'), L('Models are stored in the Hugging Face cache — %@ — so anything another app downloaded is visible here too. Downloads can be stopped and resumed later.', S.models.cache), div('row nowrap', rescan, btn('', 'folder', () => act('reveal', { path: S.models.cache }), '', L('Open cache in Finder')))), body, tokenCard(), voiceModelsCard(), enginesCard());
  return root;
}

export function setup() {
  const root = div('page'), body = div('col'), log = h('pre.log'), hw = h('span.muted');
  body.style.gap = '16px';
  const step = (n, title, text, state, tone, ...rest) => card(null, null, null, div('row nowrap', h('div.ava', { style: `background: var(--${tone === 'ok' ? 'ok' : 'field'}); color: ${tone === 'ok' ? 'var(--surface)' : 'var(--muted)'}; border: 1px solid var(--border)` }, tone === 'ok' ? icon('check', 20) : n), h('div.grow', null, h('b', null, title), p('muted small', text)), badge(state, tone)), ...rest);
  const choosePython = async () => {
    const [d] = await pick({ directory: true });
    if (!d) return;
    toast(L('Checking the engine…'));
    await act('runtime.use', { path: d });
  };
  const own = rt => rt.custom ? [p('muted small ell', L('Chosen manually') + ': ' + rt.custom), div('row', btn(L('Choose Python…'), 'folder', choosePython, 'sm'), btn(L('Search again'), 'search', searchAgain, 'sm'), btn(L('Back to the app’s own engine'), 'x', () => act('runtime.reset'), 'sm'))]
    : div('row', btn(L('Choose Python…'), 'folder', choosePython, 'sm', L('Use an environment where OmniVoice is already installed.')), btn(L('Search again'), 'search', searchAgain, 'sm'));
  const searchAgain = async () => { const v = await act('runtime.view'); if (v) { S.runtime = v; sig = ''; refresh(); } };
  const wants = [['omnivoice', L('Speech synthesis model'), 'k2-fsa/OmniVoice', true], ['asr', L('Speech recognition'), 'mobiuslabsgmbh/faster-whisper-large-v3-turbo', true], ['voxcpm2', L('Second engine: VoxCPM2'), 'openbmb/VoxCPM2', false]];
  // Seed-VC: part of a new user's setup unless unticked (the engine's installation brings it, op_runtime_install)
  const accentStep = ok => {
    const done = ready('seedvc'), going = installing('seedvc'), fresh = !model('omnivoice') && !model('voxcpm2');
    const last = S.jobs.filter(j => j.kind === 'install' && j.request === 'seedvc').sort((a, b) => b.created - a.created)[0];
    const size = engineOf('seedvc')?.bytes, offline = S.settings.offline;
    return step(3, L('Speak other languages without an accent'), L('Your voice speaks other languages the way native speakers do. %@, downloaded once.', size ? gb(size) : '2.7 ' + L('GB')),
      done ? L('Ready') : going ? L('In progress') : L('Optional'), done ? 'ok' : going ? 'accent' : '',
      going ? installLine('seedvc') : !done && [offline && p('small warn', L('Offline mode is on. Turn it off in Settings to download it.')),
        last?.state === 'failed' && p('small warn', L('Couldn’t download: %@', last.error)),
        div('row', fresh && check(L('Include in the setup'), S.settings.setupAccent, v => set({ setupAccent: v })),
          ok && !offline && btn(L('Download (%@)', size ? gb(size) : '2.7 ' + L('GB')), 'download', () => act('engines.install', { id: 'seedvc' }), 'sm'))]);
  };
  let sig = '';
  const refresh = () => {
    const now = JSON.stringify([S.runtime, S.models.chosen, S.jobs.filter(j => ['download', 'install'].includes(j.kind)).map(j => [j.title, j.state]), S.engines.find(e => e.id === 'seedvc')?.state, S.settings.setupAccent, S.settings.offline]);
    const rt = S.runtime, busy = installing('runtime'), ok = rt.state === 'ready';
    if (now === sig) return;
    sig = now;
    fill(body, step(1, L('Speech engine (Python + PyTorch)'), hw, ok ? L('Ready') : busy ? L('In progress') : rt.state === 'old' ? L('Update needed') : L('Needed'), ok ? 'ok' : busy ? 'accent' : 'warn',
      busy ? installLine('runtime') : !ok && [p('muted small', L('Python, PyTorch and the speech libraries are installed into the app’s own folder; nothing else on the computer changes. About %@ GB of disk space, 5–15 minutes.', rt.disk_gb)),
        div('row', btn(rt.state === 'old' ? L('Update the engine') : L('Install the engine'), 'download', () => act('runtime.install', {}), 'cta'), rt.gpu && btn(L('Processor only'), 'cpu', () => act('runtime.install', { cpu: true }), '', L('Smaller and works without a graphics card, but much slower.')))], !busy && own(rt)), ...wants.map(([k, title, repo, need], i) => {
      const m = model(k), info = S.models.items.find(x => x.id === repo), going = download(repo);
      const card = step(i ? i + 3 : 2, title, m ? m.title : L(info.details), m ? L('Ready') : going ? L('In progress') : need ? L('Needed') : L('Optional'), m ? 'ok' : going ? 'accent' : need ? 'warn' : '',
        going ? downloading(repo) : !m && div('row', Object.assign(btn(L('Download %@ (%@)', info.title, info.gb + ' ' + L('GB')), 'download', () => act('models.download', { id: repo }), need ? 'cta' : ''), { disabled: !ok, title: ok ? '' : L('Install the engine first') }), btn(L('Other models…'), 'package', () => nav('models'))));
      return i ? card : [card, accentStep(ok)];
    }), !S.ffmpeg && step('!', 'ffmpeg', L('Not found: only WAV files can be saved, and M4A and videos cannot be opened.'), L('Optional'), 'warn'),
    ok && (model('omnivoice') || model('voxcpm2')) ? div('row', h('span.right'), btn(L('Get started  →'), null, () => nav(S.voices.length ? 'synth' : 'voices'), 'cta big')) : null);
  };
  refresh();
  on('models job runtime engines settings', root, refresh);
  act('hardware').then(x => { if (x) hw.textContent = [x.gpu ? `${x.gpu} · ${x.vram_total} ${L('GB')}` : L('No NVIDIA graphics card: everything runs on the processor, slowly'), x.ram_total && L('memory %@ GB', x.ram_total)].filter(Boolean).join(' · '); });
  const load = async () => { log.textContent = (await act('log'))?.join('\n') || L('Nothing yet.'); log.scrollTop = log.scrollHeight; };
  load();
  fill(root, head(L('Getting started'), L('The app speaks over 600 languages. Models come from the Hugging Face cache, shared with other apps, so anything already downloaded isn’t downloaded again.')), body,
    card('terminal', L('Technical details & log'), btn(L('Refresh'), 'refresh-cw', load, 'sm'), log));
  return root;
}
