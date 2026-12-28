// State, calls to the app, translations and the controls every page is built from.
import { icon } from './icons.js';
export { icon };

export const S = {};          // what the app told us: settings, voices, models, history, jobs, …
let STR = {};

// ---------------------------------------------------------------- translations
export function L(key, ...args) {
  let s = STR[key] ?? key;
  if (!args.length) return s;
  let i = 0;
  return s.replace(/%(?:(\d+)\$)?([-+]?)(?:\.(\d))?(?:l{0,2}|h)?([@dufs%])/g, (m, pos, plus, prec, kind) => {
    if (kind === '%') return '%';
    const v = args[pos ? pos - 1 : i++];
    if (kind !== 'f' || typeof v !== 'number') return String(v);
    return (plus === '+' && v >= 0 ? '+' : '') + v.toFixed(prec ?? 1);
  });
}

// ---------------------------------------------------------------- the app
export async function call(op, args = {}) {
  let r;
  try {
    r = await (await fetch('/api/call', { method: 'POST', headers: { 'X-CNS': '1' }, body: JSON.stringify({ op, ...args }) })).json();
  } catch { throw new Error(L('The app does not answer. Start it again.')); }
  if (!r.ok) { const e = new Error(L(r.error)); e.code = r.code; throw e; }
  return r.data;
}
/** Like call, but an error becomes a notice; returns undefined then. */
export async function act(op, args) {
  try { return await call(op, args); } catch (e) { toast(e.message, true); }
}
export const set = values => { Object.assign(S.settings, values); return act('settings.set', { values }); };
export const fileURL = (path, stamp) => '/file?p=' + encodeURIComponent(path) + (stamp ? '&v=' + stamp : '');

const handlers = new Map();   // kind -> Set of [element, fn]; gone with the element
export function on(kinds, el, fn) {
  for (const k of kinds.split(' ')) {
    if (!handlers.has(k)) handlers.set(k, new Set());
    handlers.get(k).add([el, fn]);
  }
}
export function fire(kind, data) {
  for (const h of [...(handlers.get(kind) || [])]) {
    if (h[0] && !h[0].isConnected) handlers.get(kind).delete(h);
    else h[1](data);
  }
}
export async function connect() {
  STR = await (await fetch('/api/strings')).json();
  Object.assign(S, await call('state'));
  document.documentElement.lang = S.language;
  const es = new EventSource('/api/events');
  let lost = false;
  es.onerror = () => { lost = true; };
  es.onopen = async () => {
    if (!lost) return;
    lost = false;
    Object.assign(S, await call('state'));
    ['voices', 'models', 'history', 'job', 'engine', 'settings'].forEach(k => fire(k));
  };
  es.onmessage = async m => {
    const { kind, data } = JSON.parse(m.data);
    if (kind === 'job') {
      const i = S.jobs.findIndex(j => j.id === data.id);
      if (i < 0) S.jobs.unshift(data); else S.jobs[i] = data;
      const w = waiting.get(data.id);
      if (w && !['queued', 'running'].includes(data.state)) { waiting.delete(data.id); w(data); }
    } else if (kind === 'jobs') S.jobs = await call('jobs.list');
    else if (kind === 'settings') {
      const old = S.settings.uiLanguage;
      Object.assign(S.settings, data);   // the pages hold on to this object
      if (old !== data.uiLanguage) return location.reload();
    } else if (!['chunk', 'rec'].includes(kind)) S[kind] = data;
    fire(kind, data);
  };
}

const waiting = new Map();
/** Resolves with the finished task (any end state). */
export function done(id) {
  return new Promise(ok => {
    const j = S.jobs.find(x => x.id === id);
    if (j && !['queued', 'running'].includes(j.state)) ok(j); else waiting.set(id, ok);
  });
}
/** Starts a task and waits for it: its result, or undefined after a notice about the error. */
export async function task(op, args, onStart) {
  const id = await act(op, args);
  if (!id) return;
  onStart?.(id);
  const j = await done(id);
  if (j.state === 'failed') toast(L(j.error), true);
  return j.state === 'done' ? j.result : undefined;
}
export const active = j => j && (j.state === 'queued' || j.state === 'running');

// ---------------------------------------------------------------- elements
export function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split('.');
  const el = document.createElement(name || 'div');
  if (cls.length) el.className = cls.join(' ');
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className += ' ' + v;
    else if (k === 'style') el.style.cssText = v;
    else if (k in el && !['list', 'type', 'role'].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(9).filter(x => x != null && x !== false));
  return el;
}
export const div = (cls, ...kids) => h('div' + (cls ? '.' + cls : ''), null, ...kids);
export const p = (cls, text) => h('p' + (cls ? '.' + cls : ''), null, text);
export const fill = (el, ...kids) => { el.replaceChildren(...kids.flat(9).filter(x => x != null && x !== false)); return el; };

export function btn(label, ic, onclick, cls = '', title) {
  const b = h('button.btn', { type: 'button', class: cls + (label ? '' : ' icon'), title: title || (label ? '' : null), 'aria-label': label ? null : title }, ic && icon(ic, cls.includes('sm') ? 15 : 17), label);
  b.addEventListener('click', async e => {
    if (b.dataset.busy) return;
    b.dataset.busy = 1;
    try { await onclick(e); } finally { delete b.dataset.busy; }
  });
  return b;
}
export function card(ic, title, accessory, ...body) {
  return h('section.card', null, title && h('header', null, ic && icon(ic, 19), h('h2', null, title), accessory), ...body);
}
export function head(title, sub, accessory) {
  return div('head', h('div', null, h('h1', null, title), sub && p('', sub)), accessory);
}
export function field(label, control, hint) {
  return div('col', label && h('label.f', null, label), control, hint && p('muted small', hint));
}
export function select(options, value, onchange, props) {
  const el = h('select', { onchange: () => onchange(el.value), ...props });
  const add = (to, list) => list.forEach(o => {
    if (o.group) { const g = h('optgroup', { label: o.group }); add(g, o.items); to.append(g); }
    else to.append(h('option', { value: o[0], disabled: o[2] }, o[1]));
  });
  add(el, options);
  el.value = value ?? '';
  return el;
}
/** items: [id, title, icon, tooltip] */
export function seg(items, value, onchange, cls = '') {
  const el = h('div.seg', { role: 'radiogroup', class: cls });
  const buttons = items.map(([id, title, ic, tip]) => h('button', {
    type: 'button', role: 'radio', title: tip || null, 'aria-label': title ? null : tip,
    onclick: () => { el.set(id); onchange(id); },
    onkeydown: e => {
      const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!d) return;
      const i = (items.findIndex(x => x[0] === id) + d + items.length) % items.length;
      el.set(items[i][0]); buttons[i].focus(); onchange(items[i][0]);
    },
  }, ic && icon(ic, 16), title));
  el.append(...buttons);
  el.set = v => buttons.forEach((b, i) => { const s = items[i][0] === v; b.setAttribute('aria-checked', s); b.tabIndex = s || (i === 0 && !items.some(x => x[0] === v)) ? 0 : -1; });
  el.set(value);
  return el;
}
export function toggle(value, onchange, label) {
  const el = h('button.switch', { type: 'button', role: 'switch', 'aria-checked': String(!!value), 'aria-label': label });
  el.addEventListener('click', () => { el.set(el.getAttribute('aria-checked') !== 'true'); onchange(el.getAttribute('aria-checked') === 'true'); });
  el.set = v => el.setAttribute('aria-checked', String(!!v));
  return el;
}
export function check(label, value, onchange, hint) {
  const input = h('input', { type: 'checkbox', checked: !!value, onchange: () => onchange(input.checked) });
  return h('label.check', null, input, h('span', null, label, hint && p('muted small', hint)));
}
/** A slider with an editable number. fmt: value -> text. tall: the label over the track. */
export function slider(label, { min, max, step, value, fmt = v => String(+v.toFixed(2)), tip, tall, def }, onchange) {
  const num = h('input', { type: 'text', 'aria-label': label });
  const r = h('input', { type: 'range', min, max, step, value, 'aria-label': label });
  const show = () => { num.value = fmt(+r.value); r.style.setProperty('--p', (r.value - min) / (max - min) * 100 + '%'); };
  r.addEventListener('input', show);
  r.addEventListener('change', () => onchange(+r.value));
  if (def != null) r.addEventListener('dblclick', () => { r.value = def; show(); onchange(def); });
  num.addEventListener('change', () => {
    const v = parseFloat(num.value.replace(',', '.').replace('−', '-'));
    if (!isNaN(v)) { r.value = v; onchange(+r.value); }
    show();
  });
  show();
  const el = div('slider' + (tall ? ' tall' : ''), h('label.f', { title: tip || null }, label), r, num);
  if (tall) el.append(r);
  el.set = v => { r.value = v; show(); };
  return el;
}
export const badge = (text, tone = '') => h('span.badge', { class: tone }, text);
export function bar(value = 0, tone = '') {
  const i = h('i');
  const el = h('div.bar', { class: tone, role: 'progressbar' }, i);
  el.set = (v, t) => { i.style.width = Math.max(0, Math.min(1, v || 0)) * 100 + '%'; if (t != null) el.className = 'bar ' + t; };
  el.set(value);
  return el;
}
export function empty(ic, title, text, ...buttons) {
  return div('empty', div('tile', icon(ic, 26)), h('h2', null, title), text && p('', text), div('row', ...buttons));
}
const HUES = [[150, 195], [205, 245], [5, 45], [265, 310], [325, 20], [45, 95], [175, 215]];
export function avatar(name, big) {
  let n = 0;
  for (const c of name || '?') n = (n * 31 + c.codePointAt(0)) >>> 0;
  const [a, b] = HUES[n % HUES.length];
  return h('div.ava', { class: big ? 'big' : '', style: `background: linear-gradient(150deg, hsl(${a} 58% 56%), hsl(${b} 55% 44%))`, 'aria-hidden': 'true' }, (name || '?').trim()[0]?.toUpperCase());
}

// ---------------------------------------------------------------- notices, menus, dialogs
export function toast(text, bad) {
  const t = h('div.toast', { class: bad ? 'err' : '' }, text);
  const box = document.getElementById('toasts');
  box.append(t);
  if (box.showPopover) { if (box.matches(':popover-open')) box.hidePopover(); box.showPopover(); }   // above an open dialog
  setTimeout(() => t.remove(), bad ? 9000 : 4500);
}
let pop = null;
const closePop = () => { pop?.remove(); pop = null; };
addEventListener('pointerdown', e => { if (pop && !pop.contains(e.target) && !pop.opener.contains(e.target)) closePop(); }, true);
addEventListener('keydown', e => { if (e.key === 'Escape' && pop) { const o = pop.opener; closePop(); o.focus(); } });
/** items: [title, icon, fn, disabled] | null (line) | element */
export function menu(opener, items) {
  if (pop?.opener === opener) return closePop();
  closePop();
  pop = h('div.pop', { role: 'menu' }, items.map(i => i == null ? h('hr') : i instanceof Node ? i :
    h('button.mi', { type: 'button', role: 'menuitem', disabled: i[3], onclick: () => { closePop(); i[2](); } }, i[1] ? icon(i[1], 15) : null, h('span', null, i[0]))));
  pop.opener = opener;
  document.body.append(pop);
  const r = opener.getBoundingClientRect(), m = pop.getBoundingClientRect();
  pop.style.left = Math.max(8, Math.min(r.left, innerWidth - m.width - 8)) + 'px';
  pop.style.top = (r.bottom + 6 + m.height > innerHeight - 8 ? Math.max(8, r.top - m.height - 6) : r.bottom + 6) + 'px';
  pop.querySelector('button.mi, input, select')?.focus();
  return pop;
}
export function dialog(title, body, buttons, wide) {
  return new Promise(ok => {
    const d = h('dialog', { class: wide ? 'wide' : '' });
    const end = v => { d.close(); d.remove(); ok(v); };
    d.append(div('col', title && h('h2', null, title), ...[body].flat(), buttons && div('row', h('span.grow'), ...buttons.map(([t, v, cls]) =>
      btn(t, null, async () => { const r = typeof v === 'function' ? await v() : v; if (r !== false) end(r); }, cls || '')))));
    d.addEventListener('cancel', e => { e.preventDefault(); end(null); });
    d.end = end;
    document.body.append(d);
    d.showModal();
  });
}
export const confirm = (title, text, yes, bad) => dialog(title, text ? p('muted', text) : [], [[L('Cancel'), null], [yes, true, bad ? 'bad' : 'cta']]);
export async function ask(title, value = '', yes = L('Save')) {
  const i = h('input', { type: 'text', value, maxLength: 60 });
  setTimeout(() => i.select(), 30);
  i.addEventListener('keydown', e => { if (e.key === 'Enter' && i.value.trim()) i.closest('dialog').end(i.value.trim()); });
  return dialog(title, i, [[L('Cancel'), null], [yes, () => i.value.trim() || false, 'cta']]);
}

// ---------------------------------------------------------------- files
// "[angry]" / "[злость]" (cns_emotion.py): any one word in brackets that is not a sound the model voices or a pause
export const EMOTION = /\[\s*(?!(?:laughter|sigh|confirmation-en|question-(?:en|ah|oh|ei|yi)|surprise-(?:ah|oh|wa|yo)|dissatisfaction-hnn|pause|пауза)\s*\])\p{L}(?:\p{L}|-){1,23}\s*\]/giu;
/** The name a dragged take gets (OVDragName on a Mac): the words of its text, else the file's name without its date. */
export function dragName(text, path) {
  let words = text.replace(PAUSE, ' ').replace(EMOTION, ' ').replace(/ +(?=[,.!?;:…])/g, '').replace(/[\/\\:?*"<>|\n\r\t]/g, ' ').replace(/ {2,}/g, ' ').replace(/^[\s.]+|[\s.]+$/g, '');
  words = [...words].slice(0, 40).join('').replace(/^[\s.]+|[\s.]+$/g, '');
  const file = path.split(/[\\/]/).pop(), dot = file.lastIndexOf('.');
  return (words || file.slice(0, dot).replace(/^\d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2} */, '')) + file.slice(dot);
}
export const AUDIO = ['.wav', '.mp3', '.m4a', '.flac', '.ogg', '.aac', '.opus', '.wma', '.mp4', '.mov', '.mkv', '.webm'];
export async function upload(file) {
  const r = await (await fetch('/api/upload?name=' + encodeURIComponent(file.name), { method: 'POST', headers: { 'X-CNS': '1' }, body: file })).json();
  if (!r.ok) throw new Error(L(r.error));
  return r.data;
}
/** Paths of the files the user picked: the system window in the app, the page's own in a browser. */
export async function pick({ types = AUDIO, multiple = false, directory = false } = {}) {
  const got = await act('dialog.open', { types, multiple, directory });
  if (got) return got;
  if (directory) { const t = await ask(L('Path of the folder'), '', 'OK'); return t ? [t] : []; }
  return new Promise(ok => {
    const i = h('input', { type: 'file', multiple, accept: types.join(',') });
    i.oncancel = () => ok([]);
    i.onchange = async () => { try { ok(await Promise.all([...i.files].map(upload))); } catch (e) { toast(e.message, true); ok([]); } };
    i.click();
  });
}
export function drop(title, hint, onfiles, { types = AUDIO, multiple = false } = {}) {
  const el = h('button.drop', { type: 'button', onclick: async () => { const f = await pick({ types, multiple }); if (f.length) onfiles(f); } },
    div('tile', icon('file-up', 20)), h('span', null, h('div.b', null, title), p('muted small', hint)));
  el.ondragover = e => { e.preventDefault(); el.classList.add('over'); };
  el.ondragleave = () => el.classList.remove('over');
  el.ondrop = async e => {
    e.preventDefault();
    el.classList.remove('over');
    const files = [...e.dataTransfer.files].filter(f => types.includes('.' + f.name.split('.').pop().toLowerCase())).slice(0, multiple ? 500 : 1);
    if (!files.length) return toast(L('This file could not be read.'), true);
    try { const out = []; for (const f of files) out.push(await upload(f)); onfiles(out); } catch (err) { toast(err.message, true); }
  };
  return el;
}
addEventListener('dragover', e => e.preventDefault());
addEventListener('drop', e => e.preventDefault());
/** Save as…: the system window, else a browser download. */
export async function saveAs(path, name) {
  const got = await act('dialog.save', { path, name });
  if (got) toast(L('Saved: %@', got));
  else if (got === null) h('a', { href: fileURL(path) + '&dl=1', download: name || '' }).click();
}
export async function copyText(text) {
  try { await navigator.clipboard.writeText(text); } catch {
    const t = h('textarea', { value: text });
    document.body.append(t); t.select(); document.execCommand('copy'); t.remove();
  }
  toast(L('Copied'));
}

// ---------------------------------------------------------------- sound
export const clock = s => { s = Math.max(0, Math.round(s || 0)); const m = Math.floor(s / 60); return (m >= 60 ? Math.floor(m / 60) + ':' + String(m % 60).padStart(2, '0') : m) + ':' + String(s % 60).padStart(2, '0'); };
export const audio = new Audio();
let playing = null, range = null;
const tick = () => { if (range && audio.currentTime >= range[1]) audio.pause(); fire('play'); if (!audio.paused) requestAnimationFrame(tick); };
// the media keys and the system's panel drive this player, and show the text and the voice (as OVPlayer does on a Mac)
const media = navigator.mediaSession;
/** The title and artist of a sound of the app: the take's text and voice, else the file's name without its date. */
export function describe(src) {
  const path = new URL(src, location.origin).searchParams.get('p') || '';
  const g = (S.history || []).find(g => [g.path, g.exported, g.dry].includes(path));
  if (!g) {
    const name = path.split(/[\\/]/).pop().replace(/\.[^.]*$/, '');
    return { title: name.replace(/^\d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2} */, '') || name, artist: '' };
  }
  const t = g.text.split(/[\r\n]+/).join(' '), chars = [...t];
  return { title: chars.length > 80 ? chars.slice(0, 79).join('') + '…' : t, artist: g.voice || '' };
}
function nowPlaying() {
  if (!media || !playing) return;
  const about = describe(playing);
  if (media.metadata?.title !== about.title || media.metadata?.artist !== about.artist) media.metadata = new MediaMetadata(about);
  media.playbackState = audio.paused ? 'paused' : 'playing';
  if (audio.duration > 0 && isFinite(audio.duration)) media.setPositionState?.({ duration: audio.duration, position: Math.min(audio.currentTime, audio.duration), playbackRate: 1 });
}
for (const [action, fn] of [['play', () => audio.play().catch(() => {})], ['pause', () => audio.pause()], ['seekto', e => { audio.currentTime = e.seekTime; fire('play'); }]]) {
  try { media?.setActionHandler(action, () => {}); media?.setActionHandler(action, fn); } catch { /* this web view has no such command */ }
}
for (const e of ['play', 'pause', 'loadedmetadata', 'seeked']) audio.addEventListener(e, nowPlaying);
audio.onplay = tick;
audio.onpause = audio.onended = () => fire('play');
audio.onerror = () => { if (playing) { playing = null; toast(L('This file could not be read.'), true); fire('play'); } };
export const isPlaying = src => playing === src && !audio.paused;
const kept = new Map();   // while a file is being trimmed only the part between its handles is played
export function play(src, from, to) {
  if (isPlaying(src) && from == null) return audio.pause();
  if (from == null && kept.has(src)) { from = kept.get(src).start; to = kept.get(src).end; }
  if (playing !== src) { playing = src; audio.src = src; }
  else if (audio.ended || range) audio.currentTime = 0;
  range = to ? [from, to] : null;
  if (from != null) audio.currentTime = from;
  audio.play().catch(() => {});
}
export const isLoaded = src => playing === src;
/** Moves the playhead of a sound without starting it. */
export function seekSound(src, t) {
  if (playing !== src) { audio.pause(); playing = src; range = null; audio.src = src; }
  audio.currentTime = t;
  fire('play');
}
export const hasSound = () => !!playing;
export const toggleSound = () => audio.paused ? audio.play().catch(() => {}) : audio.pause();
export const stopSound = () => { audio.pause(); Live.stop(); };
export function playBtn(src, title) {
  const b = h('button.play', { type: 'button', disabled: !src, 'aria-label': title || L('Listen'), title: title || L('Listen'), onclick: () => play(typeof src === 'function' ? src() : src) });
  const show = () => fill(b, icon(isPlaying(typeof src === 'function' ? src() : src) ? 'pause' : 'play', 15));
  show();
  on('play', b, show);
  return b;
}
const peakCache = new Map();
let actx;
const ctx = () => (actx ??= new AudioContext());
async function peaks(src) {
  if (!peakCache.has(src)) peakCache.set(src, (async () => {
    const buf = await ctx().decodeAudioData(await (await fetch(src)).arrayBuffer());
    const d = buf.getChannelData(0), n = 900, out = new Float32Array(n), step = d.length / n;
    for (let i = 0; i < n; i++) { let m = 0; for (let j = Math.floor(i * step); j < (i + 1) * step && j < d.length; j++) m = Math.max(m, Math.abs(d[j])); out[i] = m; }
    return { out, seconds: buf.duration };
  })());
  return peakCache.get(src);
}
/** Waveform of a file: click to seek, optional trim handles and marked regions. */
export function wave(src, { cls = '', regions = [], trim = null } = {}) {
  const c = h('canvas.wave', { class: cls, tabindex: 0, role: 'slider', 'aria-label': L('Playhead') });
  let data = null, pos = 0;   // the playhead stays here while another sound plays
  if (trim) kept.set(src, trim); else kept.delete(src);
  let soon;
  /** The edge just moved is heard as soon as the handle stops: the second after the start, the last second before the end. */
  const moved = key => {
    trim.onchange?.(); draw();
    clearTimeout(soon);
    soon = setTimeout(() => { if (c.isConnected) play(src, ...(key === 'start' ? [trim.start, Math.min(trim.end, trim.start + 1)] : [Math.max(trim.start, trim.end - 1), trim.end])); }, 120);
  };
  const now = () => playing === src ? audio.currentTime : pos;
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const draw = () => {
    const w = c.clientWidth, hh = c.clientHeight, k = devicePixelRatio || 1;
    if (!w || !data) return;
    c.width = w * k; c.height = hh * k;
    const g = c.getContext('2d');
    g.scale(k, k);
    const n = Math.floor(w / 3), top = Math.max(0.05, ...data.out), at = (pos = now()) / data.seconds;
    c.setAttribute('aria-valuemin', 0); c.setAttribute('aria-valuemax', Math.round(data.seconds)); c.setAttribute('aria-valuenow', Math.round(pos)); c.setAttribute('aria-valuetext', clock(pos));
    for (const r of regions) { g.fillStyle = css(r.kind === 'clipping' ? '--err' : '--warn') + '38'; g.fillRect(r.start / data.seconds * w, 0, Math.max(2, (r.end - r.start) / data.seconds * w), hh); }
    for (let i = 0; i < n; i++) {
      let m = 0;
      for (let j = Math.floor(i / n * 900); j < (i + 1) / n * 900; j++) m = Math.max(m, data.out[j] || 0);
      const v = Math.max(1.5, m / top * (hh - 4)), x = i / n, off = trim && (x < trim.start / data.seconds || x > trim.end / data.seconds);
      g.globalAlpha = off ? 0.25 : 1;
      g.fillStyle = x < at ? css('--accent') : css('--muted');
      g.fillRect(i * 3, (hh - v) / 2, 2, v);
    }
    g.globalAlpha = 1;
    if (pos > 0) { g.fillStyle = css('--text'); g.fillRect(Math.min(w - 1, at * w), 0, 1, hh); }
    if (trim) for (const s of [trim.start, trim.end]) { g.fillStyle = css('--accent'); g.beginPath(); g.roundRect(Math.max(0, Math.min(w - 4, s / data.seconds * w - 2)), 0, 4, hh, 2); g.fill(); }
  };
  peaks(src).then(d => { data = d; draw(); }).catch(() => {});
  new ResizeObserver(draw).observe(c);
  on('play theme', c, draw);
  const at = e => Math.max(0, Math.min(1, (e.clientX - c.getBoundingClientRect().left) / c.clientWidth)) * data.seconds;
  c.onpointerdown = e => {
    if (!data) return;
    c.focus({ preventScroll: true });
    if (!trim) { if (playing !== src) play(src, at(e)); else audio.currentTime = at(e); draw(); return; }
    const t = at(e), key = Math.abs(t - trim.start) < Math.abs(t - trim.end) ? 'start' : 'end';
    c.setPointerCapture(e.pointerId);
    const move = ev => {
      const v = at(ev);
      if (key === 'start') trim.start = Math.min(v, trim.end - 0.5); else trim.end = Math.max(v, trim.start + 0.5);
      moved(key);
    };
    move(e);
    c.onpointermove = move;
    c.onpointerup = () => { c.onpointermove = c.onpointerup = null; };
  };
  const seek = t => {
    pos = Math.max(0, Math.min(data.seconds, t));
    seekSound(src, pos);
  };
  c.onkeydown = e => {
    if (!data || e.ctrlKey || e.metaKey || e.altKey) return;
    const step = e.shiftKey ? 5 : 1, t = now();
    // by the key's place too: on a Cyrillic layout [ and ] type letters
    if (e.key === 'ArrowLeft') seek(t - step);
    else if (e.key === 'ArrowRight') seek(t + step);
    else if (trim && (e.key === '[' || e.code === 'BracketLeft')) { trim.start = Math.max(0, Math.min(t, trim.end - 0.5)); moved('start'); }
    else if (trim && (e.key === ']' || e.code === 'BracketRight')) { trim.end = Math.min(data.seconds, Math.max(t, trim.start + 0.5)); moved('end'); }
    else return;
    e.preventDefault();
  };
  c.redraw = draw;
  return c;
}
/** Plays the chunks VoxCPM2 sends while it is still speaking. The model can be slower than speech, so playing starts only
 *  when what is already here outlasts the wait for the rest (its length is guessed from the text), and pauses if it runs dry. */
export const Live = {
  job: null, muted: null, at: 0, nodes: [], queue: [], got: 0, begun: 0, expect: 0,
  push({ job, sr, pcm }, expect) {
    const a = ctx();
    if (this.job !== job) { this.stop(); Object.assign(this, { job, at: 0, queue: [], got: 0, begun: performance.now(), expect }); }
    if (this.muted === job) return;
    const raw = Uint8Array.from(atob(pcm), c => c.charCodeAt(0)), d = new Int16Array(raw.buffer);
    const buf = a.createBuffer(1, d.length, sr), ch = buf.getChannelData(0);
    for (let i = 0; i < d.length; i++) ch[i] = d[i] / 32768;
    this.queue.push(buf);
    this.got += buf.duration;
    const ahead = Math.max(0, this.at - a.currentTime), ready = ahead + this.queue.reduce((n, b) => n + b.duration, 0);
    if (ahead > 0.02 || (this.got > 0.6 && ready >= Live.reserve(this.got, (performance.now() - this.begun) / 1000, this.expect))) this.flush();
  },
  /** Seconds of sound to have before playing: what is left takes longer to make than to hear when the model is slow. */
  reserve(got, spent, expect) {
    const left = Math.max(0, expect - got), rate = got / Math.max(0.05, spent);
    return 0.4 + Math.max(0, left / rate - left) * 1.15;
  },
  flush() {
    const a = ctx();
    if (this.at < a.currentTime) this.at = a.currentTime + 0.05;
    for (const buf of this.queue) {
      const n = a.createBufferSource();
      n.buffer = buf; n.connect(a.destination);
      n.start(this.at);
      this.at += buf.duration;
      this.nodes.push(n);
    }
    this.queue = [];
  },
  /** The take is finished: true when it is being heard already, so the file need not play. */
  end(job) {
    if (this.job !== job || this.muted === job || !this.nodes.length) { if (this.job === job) this.queue = []; return this.muted === job; }
    this.flush();
    return true;
  },
  /** The sound that is already scheduled has not run out: the end of a take is heard after its task is over. */
  playing() { return this.nodes.length > 0 && ctx().state === 'running' && ctx().currentTime < this.at; },
  stop() { this.muted = this.job; this.nodes.forEach(n => { try { n.stop(); } catch { /* not started */ } }); this.nodes = []; this.queue = []; },
};

// ---------------------------------------------------------------- languages
export const CODES = ('ab af am an as az ba be bg bn bo br bs ca cs cv cy da de dv el en eo es et eu fa ff fi fr fy ga gl gn gu gv ha he hi hr ht hu hy hz ia id ig ik is it ja jv ka kj kk km kn ko ks kw ky lb lg ln lo lt lv mi mk ml mn mr ms mt my nb ng nl nn no ny oc om os pa pl ps pt rm ro ru rw sa sc sd si sk sl sn so sq sr sv sw ta te tg th ti tk tn tr tt tw ug uk ur uz vi wo xh yi yo zh zu').split(' ');
let names;
export function langName(code) {
  if (!code) return '';
  names ??= new Intl.DisplayNames([S.language], { type: 'language' });
  let n = code;
  try { n = names.of(code); } catch { /* unknown code */ }
  return n[0].toUpperCase() + n.slice(1);
}
/** The same inside a sentence: "English", «по-английски» (as spokenLanguage: on a Mac). */
export function spokenLang(code) {
  const name = langName(code), low = name.toLowerCase();
  return S.language !== 'ru' ? name : low.endsWith('кий') ? 'по-' + low.slice(0, -1) : `на языке «${low}»`;
}
export function langOptions(auto) {
  const all = CODES.map(c => [c, langName(c)]).sort((a, b) => a[1].localeCompare(b[1], S.language));
  return [['auto', auto], ...['uk', 'en', 'ru'].map(c => [c, langName(c)]), { group: '—', items: all.filter(x => !['uk', 'en', 'ru'].includes(x[0])) }];
}
const SCRIPTS = [[/[\u3040-\u30ff]/g, 'ja'], [/[\uac00-\ud7af]/g, 'ko'], [/[\u4e00-\u9fff]/g, 'zh'], [/[\u0590-\u05ff]/g, 'he'], [/[\u0600-\u06ff]/g, 'ar'], [/[\u0900-\u097f]/g, 'hi'],
  [/[\u0e00-\u0e7f]/g, 'th'], [/[\u0370-\u03ff]/g, 'el'], [/[\u10a0-\u10ff]/g, 'ka'], [/[\u0530-\u058f]/g, 'hy']];
const WORDS = {
  en: 'the and is of to in you that it for on with this are was have i we', de: 'der die und das ist nicht ich ein eine mit auf für wir sie zu den', fr: 'le la les et est des une un pour dans que vous nous je pas du',
  es: 'el la los las que y es en un una por para con no de se', it: 'il la che di e un una per non sono con è gli del', pt: 'o a os que e é um uma para com não de em você do da',
  pl: 'i w na się nie jest to że z do jak ale', nl: 'de het een en van ik is dat niet met voor je', cs: 'a je se na v že to s z jsem ale není', tr: 've bir bu için ile da de çok ama ne', sv: 'och att det är en som på för med inte jag',
  id: 'dan yang di ini itu untuk dengan tidak saya', ro: 'și este nu în la cu pe un o să', vi: 'là và của có không cho một những được', fi: 'ja on ei että se hän mutta kun', da: 'og det er en at på jeg ikke med', hu: 'és a az hogy nem egy van',
};
/** The language of a text: by script, by letters only one language has, then by its commonest words. */
export const PAUSE = /\[\s*(?:pause|пауза)(?:\s+(\d+(?:[.,]\d*)?|[.,]\d+))?\s*\]/gi;
export function detect(text) {
  const t = text.replace(PAUSE, ' ').replace(EMOTION, ' ').toLowerCase();
  if (t.replace(/[^\p{L}]/gu, '').length < 3) return null;
  const cyr = (t.match(/[\u0400-\u04ff]/g) || []).length, lat = (t.match(/[a-z\u00c0-\u024f]/g) || []).length;
  for (const [re, code] of SCRIPTS) if ((t.match(re) || []).length > Math.max(cyr, lat) * 0.6) return code;
  if (cyr > lat) {
    const n = re => (t.match(re) || []).length;
    if (n(/ў/g)) return 'be';
    if (n(/[әғқңөұһ]/g)) return 'kk';
    if (n(/[іїєґ]/g) > n(/[ыэёъ]/g)) return 'uk';
    if (n(/[ыэёъ]/g)) return 'ru';
    const uk = n(/(^|\s)(та|що|як|це|не|до|ми|ви|він|або|але|для|привіт|дуже)(?=\s|[,.!?]|$)/g), ru = n(/(^|\s)(и|что|как|это|мы|вы|он|или|но|для|привет|очень|в|с)(?=\s|[,.!?]|$)/g);
    return uk > ru ? 'uk' : 'ru';
  }
  const ws = t.split(/[^\p{L}]+/u);
  let best = null, top = 0;
  for (const [code, list] of Object.entries(WORDS)) { const set = new Set(list.split(' ')), n = ws.filter(w => set.has(w)).length; if (n > top) { top = n; best = code; } }
  return best || 'en';
}

export const MOOD = {
  neutral: ['Neutral', 'circle-dashed'], calm: ['Calm', 'leaf'], cheerful: ['Cheerful', 'sun'], energetic: ['Energetic', 'zap'],
  serious: ['Serious', 'glasses'], warm: ['Warm', 'heart'], sad: ['Sad', 'cloud-rain'], angry: ['Anger', 'flame'], scared: ['Fear', 'triangle-alert'], sarcastic: ['Sarcasm', 'drama'], storyteller: ['Storyteller', 'book-open'],
};
export const gb = b => b >= 1e9 ? (b / 1e9).toFixed(2) + ' ' + L('GB') : Math.max(1, Math.round(b / 1e6)) + ' ' + L('MB');
export const model = kind => S.models.items.find(m => m.id === S.models.chosen[kind] && m.kind === kind);
export const nav = page => { location.hash = page; };

// ---------------------------------------------------------------- the model catalog
let memory = 0, asking = null;
/** The computer's memory in GB, asked once; 0 until known. */
export const ramTotal = () => memory;
export const askRam = () => asking ??= act('hardware').then(x => memory = x?.ram_total || 0);
/** A computer sold as 16 GB reports a little less. */
export const fits = (m, ram) => !ram || !m.ram || m.ram <= ram + 0.5;
/** “Languages: 43 ▾”: their names in the interface's language, by the alphabet, the text's language on top. */
export function languagesBtn(m, lang) {
  const all = [...m.languages].sort((a, b) => (b === lang) - (a === lang) || langName(a).localeCompare(langName(b), S.language));
  return btn(L('Languages: %lu ▾', all.length + (m.moreLanguages || 0)), null, e => menu(e.currentTarget, [div('pad langs', ...all.map(c => h(c === lang ? 'b' : 'span', null, langName(c))),
    m.moreLanguages ? p('muted small', L('and %lu more', m.moreLanguages)) : null)]), 'sm');
}
/** A line that follows one task: status, bar and Stop. */
export function progressLine(getJob) {
  const text = p('muted small'), b = bar(), stop = btn(L('Stop'), 'square', () => act('jobs.stop', { id: getJob().id }), 'sm');
  const el = div('col', div('row nowrap', h('div.grow', null, text), stop), b);
  const show = () => {
    const j = getJob();
    el.style.display = active(j) ? '' : 'none';
    if (!active(j)) return;
    const s = j.started ? Date.now() / 1000 - j.started : 0;
    text.textContent = (j.state === 'queued' ? L('Queued') : j.status || L('Starting…')) + (s > 1 ? '  ' + clock(s) : '');
    b.set(j.progress);
  };
  show();
  on('job', el, show);
  const t = setInterval(() => el.isConnected ? show() : clearInterval(t), 1000);
  return el;
}
