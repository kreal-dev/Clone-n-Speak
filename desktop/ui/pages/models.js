// Models, Setup.
import { installLine, installing } from '../gate.js';
import { enginesCard, voiceModelsCard } from './rvcmodels.js';
import { L, S, act, active, badge, bar, btn, call, card, confirm, div, field, fill, gb, h, head, icon, model, nav, on, p, pick, progressLine, seg, set, toast } from '../core.js';

const download = id => S.jobs.find(j => j.kind === 'download' && j.title === id && active(j));
/** Bytes, speed bar and Stop of a download that runs. */
function downloading(id) {
  const text = h('span.muted.small.num.grow'), b = bar();
  const el = div('col', div('row nowrap', text, btn(L('Pause'), 'pause', () => act('jobs.stop', { id: download(id).id }), 'sm')), b);
  const show = () => { const j = download(id); if (!j) return; b.set(j.progress); text.textContent = j.extra?.total ? L('%@ of %@', gb(j.extra.done), gb(j.extra.total)) : L('Starting…'); };
  show();
  on('job', el, show);
  return el;
}
const open = url => btn('', 'external-link', () => act('open.url', { url }), 'sm', L('Open on Hugging Face'));

function row(m) {
  const chosen = S.models.chosen[m.kind] === m.id, repo = /^[\w.-]+\/[\w.-]+$/.test(m.id), going = download(m.id);
  const use = () => act('models.use', { kind: m.kind, id: m.id });
  return h('div.card.inner', null, div('row nowrap', h('input.radio', { type: 'radio', name: 'model-' + m.kind, checked: chosen, disabled: !m.path, onchange: use, 'aria-label': m.title }),
    h('div.grow', null, div('row', h('b.ell', null, m.title), m.path && badge(L('Installed'), 'ok'), m.recommended && !m.path && badge(L('recommended'), 'accent'), m.trained && badge(L('trained here'), 'accent')), m.details && p('muted small', L(m.details)),
      p('muted small ell', [repo ? m.id : m.path, m.gb && m.gb + ' ' + L('GB')].filter(Boolean).join(' · '))),
    !m.path && !going && repo && btn(S.jobs.some(j => j.title === m.id && j.state === 'stopped') ? L('Continue') : L('Download'), 'download', () => act('models.download', { id: m.id }), 'cta sm'),
    m.path && btn('', 'folder', () => act('reveal', { path: m.path }), 'sm', L('Show in Finder')),
    m.path && (m.inCache || m.trained) && btn('', 'trash-2', async () => {
      if (await confirm(m.trained ? L('Delete “%@”?', m.title) : L('Delete “%@” from the Hugging Face cache?', m.title), m.trained ? L('The files will be moved to the Trash.') : L('The cache is shared: if another app needs this model, it will have to download it again. The files will be moved to the Trash.'), L('Move to Trash'), true)) act('models.delete', { id: m.trained ? m.path : m.id });
    }, 'sm', L('Delete')), m.custom && !m.trained && btn('', 'x', () => act('models.forget', { id: m.id }), 'sm', L('Remove from list')), repo && open('https://huggingface.co/' + m.id)), going && downloading(m.id));
}

export function page() {
  const root = div('page'), body = div('col');
  body.style.gap = '16px';
  const kind = k => S.models.items.filter(m => m.kind === k);
  const none = k => h('div.card.inner', null, div('row nowrap', h('input.radio', { type: 'radio', name: 'model-' + k, checked: !S.models.chosen[k], onchange: () => act('models.use', { kind: k, id: '' }), 'aria-label': L('No LoRA') }), h('div', null, h('b', null, L('No LoRA')), p('muted small', L('The base model as is.')))));
  let sig = '';
  const refresh = () => {
    const now = JSON.stringify([S.models, S.jobs.filter(j => j.kind === 'download').map(j => [j.title, j.state])]);
    if (now === sig) return;
    sig = now;
    fill(body, card('cpu', L('Speech synthesis model'), null, ...kind('omnivoice').map(row)), card('sparkles', 'VoxCPM2', null, ...kind('voxcpm2').map(row)), card('message-square-text', L('Speech recognition'), null, ...kind('asr').map(row)),
      card('puzzle', L('LoRA adapter'), null, p('muted', L('Applied on top of the speech synthesis model. The selected adapter is downloaded automatically.')), h('b', null, 'OmniVoice'), none('lora'), ...kind('lora').map(row), h('b', null, 'VoxCPM2'), none('voxlora'), ...kind('voxlora').map(row)), addCard());
  };
  function addCard() {
    const input = h('input', { type: 'text', placeholder: L('author/model, huggingface.co/… link, or folder'), style: 'flex: 1' });
    const go = async text => { if (!text.trim()) return; const r = await act('models.add', { text }); if (r) { input.value = ''; toast(r.job ? L('%@ was added and is downloading.', r.id) : L('Added: %@', r.id)); } };
    input.addEventListener('keydown', e => { if (e.key === 'Enter') go(input.value); });
    return card('circle-plus', L('Add your own model or LoRA'), null, div('row nowrap', input, btn(L('Add'), 'plus', () => go(input.value), 'cta'), btn(L('Folder…'), 'folder', async () => { const [d] = await pick({ directory: true }); if (d) go(d); })), p('muted small', L('OmniVoice and VoxCPM2 fine-tunes, their LoRA adapters and Whisper for faster-whisper. The app finds out by itself which one it is.')));
  }
  refresh();
  on('models job', root, refresh);
  fill(root, head(L('Models'), L('Models are stored in the Hugging Face cache — %@ — so anything another app downloaded is visible here too. Downloads can be stopped and resumed later.', S.models.cache), btn('', 'folder', () => act('reveal', { path: S.models.cache }), '', L('Open cache in Finder'))), body, voiceModelsCard(), enginesCard());
  return root;
}

export function setup() {
  const root = div('page'), body = div('col'), log = h('pre.log'), hw = h('span.muted');
  body.style.gap = '16px';
  const step = (n, title, text, state, tone, ...rest) => card(null, null, null, div('row nowrap', h('div.ava', { style: `background: var(--${tone === 'ok' ? 'ok' : 'field'}); color: ${tone === 'ok' ? 'var(--surface)' : 'var(--muted)'}; border: 1px solid var(--border)` }, tone === 'ok' ? icon('check', 20) : n), h('div.grow', null, h('b', null, title), p('muted small', text)), badge(state, tone)), ...rest);
  const wants = [['omnivoice', L('Speech synthesis model'), 'k2-fsa/OmniVoice', true], ['asr', L('Speech recognition'), 'mobiuslabsgmbh/faster-whisper-large-v3-turbo', true], ['voxcpm2', L('Second engine: VoxCPM2'), 'openbmb/VoxCPM2', false]];
  let sig = '';
  const refresh = () => {
    const now = JSON.stringify([S.runtime, S.models.chosen, S.jobs.filter(j => ['download', 'install'].includes(j.kind)).map(j => [j.title, j.state])]);
    const rt = S.runtime, busy = installing('runtime'), ok = rt.state === 'ready';
    if (now === sig) return;
    sig = now;
    fill(body, step(1, L('Speech engine (Python + PyTorch)'), hw, ok ? L('Ready') : busy ? L('In progress') : rt.state === 'old' ? L('Update needed') : L('Needed'), ok ? 'ok' : busy ? 'accent' : 'warn',
      busy ? installLine('runtime') : !ok && [p('muted small', L('Python, PyTorch and the speech libraries are installed into the app’s own folder; nothing else on the computer changes. About %@ GB of disk space, 5–15 minutes.', rt.disk_gb)),
        div('row', btn(rt.state === 'old' ? L('Update the engine') : L('Install the engine'), 'download', () => act('runtime.install', {}), 'cta'), rt.gpu && btn(L('Processor only'), 'cpu', () => act('runtime.install', { cpu: true }), '', L('Smaller and works without a graphics card, but much slower.')))]), ...wants.map(([k, title, repo, need], i) => {
      const m = model(k), info = S.models.items.find(x => x.id === repo), going = download(repo);
      return step(i + 2, title, m ? m.title : L(info.details), m ? L('Ready') : going ? L('In progress') : need ? L('Needed') : L('Optional'), m ? 'ok' : going ? 'accent' : need ? 'warn' : '',
        going ? downloading(repo) : !m && div('row', Object.assign(btn(L('Download %@ (%@)', info.title, info.gb + ' ' + L('GB')), 'download', () => act('models.download', { id: repo }), need ? 'cta' : ''), { disabled: !ok, title: ok ? '' : L('Install the engine first') }), btn(L('Other models…'), 'package', () => nav('models'))));
    }), !S.ffmpeg && step('!', 'ffmpeg', L('Not found: only WAV files can be saved, and M4A and videos cannot be opened.'), L('Optional'), 'warn'),
    ok && (model('omnivoice') || model('voxcpm2')) ? div('row', h('span.right'), btn(L('Get started  →'), null, () => nav(S.voices.length ? 'synth' : 'voices'), 'cta big')) : null);
  };
  refresh();
  on('models job runtime', root, refresh);
  act('hardware').then(x => { if (x) hw.textContent = [x.gpu ? `${x.gpu} · ${x.vram_total} ${L('GB')}` : L('No NVIDIA graphics card: everything runs on the processor, slowly'), x.ram_total && L('memory %@ GB', x.ram_total)].filter(Boolean).join(' · '); });
  const load = async () => { log.textContent = (await act('log'))?.join('\n') || L('Nothing yet.'); log.scrollTop = log.scrollHeight; };
  load();
  fill(root, head(L('Getting started'), L('The app speaks over 600 languages. Models come from the Hugging Face cache, shared with other apps, so anything already downloaded isn’t downloaded again.')), body,
    card('terminal', L('Technical details & log'), btn(L('Refresh'), 'refresh-cw', load, 'sm'), log));
  return root;
}
