// The window: sidebar, pages, theme.
import { L, S, active, act, badge, connect, div, fill, fire, h, icon, menu, model, nav, on, set, toast } from './core.js';
import { page as synth } from './pages/synth.js';
import { page as voices } from './pages/voices.js';
import { page as tools, separator } from './pages/tools.js';
import { page as models, setup } from './pages/models.js';
import { page as training } from './pages/training.js';
import { api, jobs, later, privacy, settings } from './pages/system.js';

const rvc = 'This page converts voices with RVC. Its engine is still tied to macOS; the port to Windows and Linux is the next step.';
const GROUPS = [
  ['VOICE', [['synth', 'Speech', 'audio-lines', synth], ['voices', 'Voices', 'speech', voices],
    ['convert', 'Convert', 'refresh-cw', later('Convert', 'Re-voice a recording with an RVC model or your cloned voice.', 'refresh-cw', rvc), 1], ['realtime', 'Realtime', 'radio', later('Realtime', 'Change your voice live through the microphone.', 'radio', rvc), 1]]],
  ['MODELS & TRAINING', [['models', 'Models', 'package', models], ['training', 'Training', 'graduation-cap', training], ['blender', 'Voice Blender', 'layers', later('Voice Blender', 'Mix two RVC voices in a ratio you choose.', 'layers', rvc), 1]]],
  ['TOOLS', [['tools', 'Audio Tools', 'sliders-horizontal', tools], ['separator', 'Separation', 'activity', separator]]],
  ['SYSTEM', [['jobs', 'Jobs', 'history', jobs], ['api', 'API & Bridge', 'code-xml', api], ['plugins', 'Plugins', 'puzzle', later('Plugins', 'Add your own tools to the app.', 'puzzle', 'On a Mac plugins run in the system sandbox. Windows and Linux need a sandbox of their own before other people’s code can run here safely.'), 1],
    ['privacy', 'Data & Privacy', 'hand', privacy], ['settings', 'Settings', 'settings', settings], ['setup', 'Setup', 'list-checks', setup]]],
];
const PAGES = Object.fromEntries(GROUPS.flatMap(g => g[1]).map(x => [x[0], x]));

const dark = matchMedia('(prefers-color-scheme: dark)');
function theme() {
  const mode = S.settings.theme === 'system' ? (dark.matches ? 'dark' : 'light') : S.settings.theme;
  const colors = (S.themes.find(t => t.id === S.settings.palette) || S.themes[0])[mode], root = document.documentElement;
  root.dataset.mode = mode;
  root.style.colorScheme = mode;
  for (const [k, v] of Object.entries(colors)) root.style.setProperty('--' + k, v);
  fire('theme');
}

function sidebar() {
  const side = document.getElementById('side'), lamp = h('span.lamp'), state = h('span'), detail = div(), own = h('i.own'), other = h('i');
  const themeBtn = h('button.theme', { type: 'button', onclick: async () => { await set({ theme: document.documentElement.dataset.mode === 'dark' ? 'light' : 'dark' }); theme(); foot(); } });
  const buttons = {};
  const pages = h('div.pages', null, GROUPS.map(([title, items]) => [h('h3', null, L(title)), items.map(([id, t, ic, , mac]) => (buttons[id] = h('button', { type: 'button', onclick: () => nav(id) }, icon(ic, 17), h('span.ell', null, L(t)), mac && h('span.badge.right', null, 'Mac'), id === 'jobs' && h('i.dot', { style: 'display: none' }))))]));
  fill(side, h('div.brand', { title: L('voice cloning · 600+ languages') }, h('img', { src: 'icon.png', alt: '' }), "Clone'n'Speak", h('span.badge', null, 'v' + S.version)), pages,
    h('div.foot', null, h('div.line', null, lamp, state, themeBtn), detail, h('div.meter', { title: L('Video memory: the speech engine (blue), other apps (gray), free') }, own, other)));
  let hw = {};
  const foot = () => {
    const isDark = document.documentElement.dataset.mode === 'dark', e = S.engine, run = S.jobs.find(j => j.state === 'running'), ready = model('omnivoice') || model('voxcpm2');
    fill(themeBtn, icon(isDark ? 'sun' : 'moon', 18));
    themeBtn.title = isDark ? L('Switch to light theme') : L('Switch to dark theme');
    themeBtn.setAttribute('aria-label', themeBtn.title);
    lamp.className = 'lamp ' + (run ? 'busy' : ready ? '' : 'bad');
    state.textContent = run ? L('Working…') : ready ? L('Ready') : L('No model');
    const name = { omnivoice: 'OmniVoice', voxcpm2: 'VoxCPM2' }[e.loaded?.engine], where = e.loaded?.device === 'cpu' ? L('processor') : hw.gpu?.replace(/NVIDIA |GeForce /g, '') || L('processor');
    const total = e.memory?.total ? e.memory.total / 1.0737 : hw.vram_total, free = e.memory?.total ? e.memory.free / 1.0737 : hw.vram_free, mine = (e.memory?.active || 0) / 1.0737;
    fill(detail, h('div', null, (name || 'OmniVoice') + ' · ' + where), total ? h('div', null, L('Free video memory %@', free.toFixed(1) + ' ' + L('GB'))) : hw.ram_free ? h('div', null, L('Free memory %@', hw.ram_free + ' ' + L('GB'))) : null);
    if (total) { own.style.width = mine / total * 100 + '%'; other.style.width = Math.max(0, total - free - mine) / total * 100 + '%'; }
    side.querySelector('.dot').style.display = S.jobs.some(active) ? '' : 'none';
  };
  const measure = async () => { if (!document.hidden) { hw = await act('hardware') || hw; foot(); } };
  measure();
  setInterval(measure, 20000);
  on('engine job models', null, foot);
  return { foot, mark: id => { for (const k in buttons) k === id ? buttons[k].setAttribute('aria-current', 'page') : buttons[k].removeAttribute('aria-current'); } };
}

(async () => {
  try { await connect(); } catch (e) { document.getElementById('main').textContent = 'Clone’n’Speak: ' + e.message; return; }
  theme();
  const side = sidebar(), main = document.getElementById('main');
  const show = () => {
    let id = location.hash.slice(1);
    if (!PAGES[id]) id = model('omnivoice') || model('voxcpm2') ? 'synth' : 'setup';
    side.mark(id);
    fill(main, PAGES[id][3]());
    main.scrollTo(0, 0);
    document.title = L(PAGES[id][1]) + " — Clone'n'Speak";
  };
  addEventListener('hashchange', show);
  dark.addEventListener('change', () => { theme(); side.foot(); });
  on('retheme', null, () => { theme(); side.foot(); });
  show();
})();
