// The window: sidebar, pages, theme.
import { L, Live, S, active, act, badge, connect, dialog, div, fill, fire, h, hasSound, icon, menu, model, nav, on, p, set, toast, toggleSound } from './core.js';
import { commands, page as synth } from './pages/synth.js';
import { page as voices } from './pages/voices.js';
import { page as tools, separator } from './pages/tools.js';
import { page as models, setup } from './pages/models.js';
import { page as training } from './pages/training.js';
import { api, jobs, log, privacy, settings } from './pages/system.js';
import { blender, convert } from './pages/convert.js';
import { page as realtime } from './pages/realtime.js';
import { page as plugins } from './pages/plugins.js';

const GROUPS = [   // the same order as OVPageRegistry.m on a Mac
  ['VOICE', [['synth', 'Speech', 'audio-lines', synth], ['voices', 'Voices', 'speech', voices], ['realtime', 'Realtime', 'radio', realtime]]],
  ['RECORDINGS', [['convert', 'Convert', 'refresh-cw', convert], ['separator', 'Separation', 'activity', separator], ['tools', 'Audio Tools', 'sliders-horizontal', tools]]],
  ['MODELS & TRAINING', [['models', 'Models', 'package', models], ['training', 'Training', 'graduation-cap', training], ['blender', 'Voice Blender', 'layers', blender]]],
  ['SYSTEM', [['jobs', 'Jobs', 'history', jobs], ['settings', 'Settings', 'settings', settings], ['privacy', 'Data & Privacy', 'hand', privacy], ['api', 'API & Bridge', 'code-xml', api], ['plugins', 'Plugins', 'puzzle', plugins], ['setup', 'Setup', 'list-checks', setup]]],
];
const ORDER = GROUPS.flatMap(g => g[1]).map(x => x[0]);
const PAGES = Object.fromEntries([...GROUPS.flatMap(g => g[1]), ['log', 'Log', 'list', log]].map(x => [x[0], x]));   // the log is not in the sidebar
const keys = id => id === 'settings' ? 'Ctrl+,' : ORDER.indexOf(id) < 9 ? 'Ctrl+' + (ORDER.indexOf(id) + 1) : '';

// Ctrl+1…9 go to the first nine sidebar pages, Ctrl+, to Settings (as ⌘ does on a Mac). By the key, not the letter: any layout.
addEventListener('keydown', e => {
  if (!e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || document.querySelector('dialog[open]')) return;
  const n = /^(?:Digit|Numpad)([1-9])$/.exec(e.code), id = e.code === 'Comma' ? 'settings' : n && ORDER[n[1] - 1];
  if (!id) return;
  e.preventDefault();
  nav(id);
});

// The commands of the Mac's menu (Sources/main.m): Ctrl for ⌘, by the key, so any layout works. None under a dialog.
const PAGE_KEYS = { Enter: 'speak', NumpadEnter: 'speak', Period: 'stop', KeyS: 'save', KeyE: 'subtitles' };
addEventListener('keydown', e => {
  const dialogOpen = !!document.querySelector('dialog[open]'), page = commands?.onScreen() ? commands : null;
  if (e.code === 'Space' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey) {   // the player, outside texts and controls
    const to = e.target.closest?.('input, textarea, select, button, a, summary, [contenteditable], [role]:not(canvas.wave)');
    if (to || dialogOpen || e.repeat || e.defaultPrevented || document.querySelector('.pop') || Live.playing()) return;
    if (hasSound()) toggleSound(); else if (!page?.playShown()) return;
    return e.preventDefault();
  }
  if (!(e.ctrlKey || e.metaKey) || e.shiftKey) return;
  if (e.altKey) {   // Ctrl+Alt+L: the log. AltGr is Ctrl+Alt to the system and types a letter
    if (e.code === 'KeyL' && !dialogOpen && !e.getModifierState('AltGraph')) { e.preventDefault(); nav('log'); }
    return;
  }
  const command = PAGE_KEYS[e.code];
  if (command) {
    if (command !== 'speak') e.preventDefault();   // never the browser's own Save or search
    if (!dialogOpen && page && !e.repeat) { e.preventDefault(); page[command](); }
  } else if (e.code === 'KeyF') {
    const field = document.querySelector('#main [data-search]');
    if (!field) return;
    e.preventDefault();
    if (!dialogOpen) { field.scrollIntoView({ block: 'center' }); field.focus(); }
  }
});

// the system's notice comes only while the window is not in front
const focus = () => act('window.focus', { active: !document.hidden && document.hasFocus() });
for (const e of ['focus', 'blur']) addEventListener(e, focus);
document.addEventListener('visibilitychange', focus);
addEventListener('pagehide', () => fetch('/api/call', { method: 'POST', keepalive: true, headers: { 'X-CNS': '1' }, body: JSON.stringify({ op: 'window.focus', active: false }) }));

/** The window was closed while tasks run or the local API is on. */
let closing = false;
on('closing', null, async ({ tasks, api }) => {
  if (closing) return;
  closing = true;
  const answer = await dialog(L('Quit Clone’n’Speak?'), [tasks > 0 && p('', L('%d tasks are running. If you quit now, they are stopped.', tasks)), api && p('', L('The local API is on. Other apps can use it only while Clone’n’Speak runs.'))].filter(Boolean),
    [[L('Cancel'), null], [L('Quit'), 'quit', 'bad'], [L('Keep working minimized'), 'keep', 'cta']]);
  closing = false;
  if (answer) act(answer === 'quit' ? 'window.quit' : 'window.minimize');
});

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
  const pages = h('div.pages', null, GROUPS.map(([title, items]) => [h('h3', null, L(title)), items.map(([id, t, ic]) => (buttons[id] = h('button', { type: 'button', title: L(t) + (keys(id) && ' (' + keys(id) + ')'), onclick: () => nav(id) }, icon(ic, 17), h('span.ell', null, L(t)), id === 'realtime' && h('i.dot.live', { style: 'display: none' }), id === 'jobs' && h('i.dot', { style: 'display: none' }))))]));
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
  on('go', null, page => { location.hash = page; });   // a click on a system notice
  dark.addEventListener('change', () => { theme(); side.foot(); });
  on('retheme', null, () => { theme(); side.foot(); });
  show();
  focus();
})();
