// The window: sidebar, pages, theme.
import { L, S, active, act, badge, connect, div, fill, fire, h, icon, menu, model, nav, on, set, toast } from './core.js';
import { page as synth } from './pages/synth.js';
import { page as voices } from './pages/voices.js';
import { page as tools, separator } from './pages/tools.js';
import { page as models, setup } from './pages/models.js';
import { page as training } from './pages/training.js';
import { api, jobs, privacy, settings } from './pages/system.js';
import { blender, convert } from './pages/convert.js';
import { page as realtime } from './pages/realtime.js';
import { page as plugins } from './pages/plugins.js';

const GROUPS = [
  ['VOICE', [['synth', 'Speech', 'audio-lines', synth], ['voices', 'Voices', 'speech', voices],
    ['convert', 'Convert', 'refresh-cw', convert], ['realtime', 'Realtime', 'radio', realtime]]],
  ['MODELS & TRAINING', [['models', 'Models', 'package', models], ['training', 'Training', 'graduation-cap', training], ['blender', 'Voice Blender', 'layers', blender]]],
  ['TOOLS', [['tools', 'Audio Tools', 'sliders-horizontal', tools], ['separator', 'Separation', 'activity', separator]]],
  ['SYSTEM', [['jobs', 'Jobs', 'history', jobs], ['api', 'API & Bridge', 'code-xml', api], ['plugins', 'Plugins', 'puzzle', plugins],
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
  const pages = h('div.pages', null, GROUPS.map(([title, items]) => [h('h3', null, L(title)), items.map(([id, t, ic]) => (buttons[id] = h('button', { type: 'button', onclick: () => nav(id) }, icon(ic, 17), h('span.ell', null, L(t)), id === 'realtime' && h('i.dot.live', { style: 'display: none' }), id === 'jobs' && h('i.dot', { style: 'display: none' }))))]));
  fill(side, h('div.brand', { title: L('voice cloning · 600+ languages') }, h('img', { src: 'icon.png', alt: '' }), "Clone'n'Speak", h('span.badge', null, 'v' + S.version)), pages,
    h('div.foot', null, h('div.line', null, lamp, state, themeBtn), detail, h('div.meter', { title: L('Video memory: the speech engine (blue), other apps (gray), free') }, own, other)));
  let hw = {};
  const foot = () => {
    const isDark = document.documentElement.dataset.mode === 'dark', e = S.engine, run = S.jobs.find(j => j.state === 'running'), ready = S.runtime.state === 'ready' && (model('omnivoice') || model('voxcpm2'));
    fill(themeBtn, icon(isDark ? 'sun' : 'moon', 18));
    themeBtn.title = isDark ? L('Switch to light theme') : L('Switch to dark theme');
    themeBtn.setAttribute('aria-label', themeBtn.title);
    lamp.className = 'lamp ' + (run ? 'busy' : ready ? '' : 'bad');
    state.textContent = run ? L('Working…') : ready ? L('Ready') : S.runtime.state === 'missing' ? L('Engine is not installed') : S.runtime.state === 'old' ? L('Update the engine') : L('No model');
    const name = { omnivoice: 'OmniVoice', voxcpm2: 'VoxCPM2' }[e.loaded?.engine || S.settings.engine], where = e.loaded?.device === 'cpu' ? L('processor') : hw.gpu?.replace(/NVIDIA |GeForce /g, '') || L('processor');
    const total = e.memory?.total ? e.memory.total / 1.0737 : hw.vram_total, free = e.memory?.total ? e.memory.free / 1.0737 : hw.vram_free, mine = (e.memory?.active || 0) / 1.0737;
    fill(detail, h('div', null, (name || 'OmniVoice') + ' · ' + where), total ? h('div', null, L('Free video memory %@', free.toFixed(1) + ' ' + L('GB'))) : hw.ram_free ? h('div', null, L('Free memory %@', hw.ram_free + ' ' + L('GB'))) : null);
    if (total) { own.style.width = mine / total * 100 + '%'; other.style.width = Math.max(0, total - free - mine) / total * 100 + '%'; }
    buttons.jobs.querySelector('.dot').style.display = S.jobs.some(active) ? '' : 'none';
    buttons.realtime.querySelector('.dot').style.display = S.realtime.state === 'idle' ? 'none' : '';
  };
  const measure = async () => { if (!document.hidden) { hw = await act('hardware') || hw; foot(); } };
  measure();
  setInterval(measure, 20000);
  on('engine job models realtime runtime', null, foot);
  return { foot, mark: id => { for (const k in buttons) k === id ? buttons[k].setAttribute('aria-current', 'page') : buttons[k].removeAttribute('aria-current'); } };
}

(async () => {
  try { await connect(); } catch (e) { document.getElementById('main').textContent = 'Clone’n’Speak: ' + e.message; return; }
  theme();
  const side = sidebar(), main = document.getElementById('main');
  const show = () => {
    let id = location.hash.slice(1);
    if (!PAGES[id]) id = S.runtime.state === 'ready' && (model('omnivoice') || model('voxcpm2')) ? 'synth' : 'setup';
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
