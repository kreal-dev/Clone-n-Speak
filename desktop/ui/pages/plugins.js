// Plugins: the installed ones, the trust question, the run form and what a run gave back.
import { L, S, act, active, badge, btn, call, card, clock, confirm, copyText, dialog, div, field, fill, fire, h, head, icon, on, p, pick, playBtn, progressLine, saveAs, select, set, slider, task, toast, toggle, upload, wave, fileURL } from '../core.js';
import { openText } from './synth.js';

let runId = null, last = null;   // the job this page started, and the last result: {name, outputs, text}

const boxed = () => S.pluginSandbox === 'bwrap';
const base = path => path.split(/[\\/]/).pop();
const title = x => x.name || x.id;

/** The question before a plugin may run. Resolves true when it was trusted. */
async function askTrust(x) {
  let box, sure = false, network = false;
  const wants = x.permissions?.includes('network');
  const tick = (label, set) => { const i = h('input', { type: 'checkbox', onchange: () => set(i.checked) }); return h('label.check', null, i, h('span', null, label)); };
  const answer = dialog(L('Turn on %@?', title(x)), [
    p('muted', L('This is code written by someone else. Plugin: %@ by %@.', title(x), x.author || '?')),
    x.changed && p('small warn', L('Its files changed since you trusted it.')),
    boxed() ? p('muted', L('It runs in a sandbox: it sees only its own folder and the files you give it, and has no network unless you allow it. Install only plugins you trust.'))
      : p('warn', L('There is no sandbox on this computer. The plugin runs with your own rights: it can read and change your files and use the network. Install only plugins whose code you trust.')),
    tick(L('I trust this plugin'), v => { sure = v; box.querySelector('button.cta').disabled = !v; }),
    boxed() && wants && div('col', tick(L('Allow this plugin to use the network'), v => { network = v; }), p('muted small', L('The plugin asks for network access. Without it the network stays closed for this plugin. Offline mode always keeps it closed.'))),
  ], [[L('Cancel'), null], [L('Turn on'), () => sure, 'cta']]);
  box = document.body.lastElementChild;
  box.querySelector('button.cta').disabled = true;
  if (!await answer) return false;
  try { await call('plugins.trust', { id: x.id, on: true, network: boxed() ? network : !!wants }); } catch (e) { toast(e.message, true); return false; }
  return true;
}

/** The form made from an action's inputs: {el, read() -> inputs, or a string saying what is missing}.
 * `ours` (an included plugin): its texts are translated and the latest takes are chosen already. */
function form(action, ours) {
  const tr = t => ours ? L(t) : t;
  const past = () => S.history.filter(g => g.path).slice(0, 15);
  const pastList = () => past().map(g => [g.path, g.text?.length > 48 ? g.text.slice(0, 48) + '…' : g.text || base(g.path)]);
  const fields = (action.inputs || []).map(i => {
    const label = tr(i.label || i.name);
    if (i.type === 'audio' || i.type === 'files') {
      const many = i.type === 'files';
      let paths = [];
      const name = h('span.muted.small.grow.ell', null, L('No file chosen'));
      const take = v => {
        paths = [...new Set(v)].slice(0, 200);
        name.textContent = !paths.length ? L('No file chosen') : paths.length === 1 ? base(paths[0]) : L('Files: %@', paths.length);
        name.title = paths.map(base).join('\n');
      };
      const add = v => take(many ? [...paths, ...v] : v.slice(0, 1));
      const items = pastList();
      const menu = items.length > 0 && select([['', L('From history')], ...(many ? [['*', L('All recent takes')]] : []), ...items], '', v => {
        if (v) add(v === '*' ? items.map(x => x[0]) : [v]);
        if (many) menu.value = '';
      }, { 'aria-label': L('From history'), style: 'max-width: 180px' });
      if (ours && items.length) take((many ? items : items.slice(0, 1)).map(x => x[0]));
      return [i.name, field(label, div('row', btn(many ? L('Choose files…') : L('Choose file…'), null, async () => { const f = await pick({ multiple: many }); if (f.length) add(f); }, 'sm'),
        menu, many && btn(L('Clear'), null, () => take([]), 'sm'), name)),
        () => paths.length ? (many ? paths : paths[0]) : { missing: L('Choose a file for “%@” first.', label) }];
    }
    if (i.type === 'number') {
      const min = +(i.min ?? 0), max = +(i.max ?? 100) > min ? +(i.max ?? 100) : min + 1;
      let value = +(i.default ?? min);
      const el = slider(label, { min, max, step: 'any', value, tall: true }, v => { value = v; });
      return [i.name, el, () => value];
    }
    let value = String(i.default ?? (i.type === 'choice' ? i.choices?.[0] ?? '' : ''));
    const el = i.type === 'choice' ? select((i.choices || []).map(c => [c, tr(c)]), value, v => { value = v; }, { 'aria-label': label })
      : h('input', { type: 'text', value, 'aria-label': label, oninput: e => { value = e.target.value; } });
    return [i.name, field(label, el), () => value];
  });
  return {
    el: div('col', fields.length ? fields.map(f => f[1]) : p('muted small', L('This action needs no input.'))),
    read() {
      const out = {};
      for (const [name, , get] of fields) { const v = get(); if (v?.missing) return v.missing; out[name] = v; }
      return out;
    },
  };
}

/** The files of a dropped folder as [path inside it, File]; null when what was dropped is not one folder. */
async function filesOf(items) {
  const root = items.length === 1 && items[0].webkitGetAsEntry?.();
  if (!root?.isDirectory) return null;
  const out = [];
  const walk = async (dir, prefix) => {
    const reader = dir.createReader();
    for (;;) {   // a folder is read in portions
      const some = await new Promise((ok, no) => reader.readEntries(ok, no));
      if (!some.length) return;
      for (const e of some) {
        if (e.isDirectory) await walk(e, prefix + e.name + '/');
        else if (e.name !== '.DS_Store') out.push([prefix + e.name, await new Promise((ok, no) => e.file(ok, no))]);
        if (out.length > 500) throw new Error(L('This folder has too many files for a plugin.'));
      }
    }
  };
  await walk(root, '');
  return out;
}

/** Drop a plugin folder here, or click to choose it. */
function dropZone(install) {
  const el = h('button.drop', { type: 'button', onclick: async () => { const [d] = await pick({ directory: true }); if (d) await install(d); } },
    div('tile', icon('file-up', 20)), h('span', null, h('div.b', null, L('Drop a plugin folder')), p('muted small', L('or click to choose its folder'))));
  el.ondragover = e => { e.preventDefault(); el.classList.add('over'); };
  el.ondragleave = () => el.classList.remove('over');
  el.ondrop = async e => {
    e.preventDefault();
    el.classList.remove('over');
    try {
      const files = await filesOf(e.dataTransfer.items);
      if (!files?.length) return toast(L('Drop the plugin’s folder, the one with plugin.json.'), true);
      const sent = [];
      for (const [path, file] of files) sent.push([path, file.size ? await upload(file) : null]);
      if (sent.some(x => !x[1])) return toast(L('A plugin with empty files cannot be dropped here: choose its folder instead.'), true);
      await install(sent);
    } catch (err) { toast(err.message, true); }
  };
  return el;
}

export function page() {
  const root = div('page'), list = div('col'), shelf = div('col'), prog = div('col'), results = div('col');
  const job = () => S.jobs.find(j => j.id === runId) || S.jobs.find(j => j.kind === 'plugin' && active(j));

  const showResult = () => {
    resultCard.style.display = last || active(job()) ? '' : 'none';
    if (!last) return fill(results);
    fill(results, h('b', null, last.name),
      last.outputs.length > 1 && div('row', btn(L('Save all…'), 'folder', saveAll, 'sm')),
      last.outputs.map(o => div('col', div('row nowrap', playBtn(fileURL(o.path)), h('span.grow.ell', null, o.name || base(o.path)), o.seconds != null && h('span.muted.small.num', null, clock(o.seconds)),
        btn(L('Save as…'), 'save', () => saveAs(o.path, o.name || base(o.path)), 'sm'), btn(L('Reveal'), 'folder', () => act('reveal', { path: o.path }), 'sm')), o.seconds != null && wave(fileURL(o.path)))),
      last.text && div('col', h('textarea', { value: last.text, readOnly: true, rows: 6, 'aria-label': L('Result') }),
        div('row', btn(L('Open in Speech'), 'audio-lines', () => openText(last.text), 'cta sm'), btn(L('Copy'), 'copy', () => copyText(last.text), 'sm'))),
      !last.outputs.length && !last.text && p('muted', L('The plugin finished and returned nothing.')));
  };

  const saveAll = async () => {
    const [folder] = await pick({ directory: true });
    if (folder && await act('plugins.save_all', { files: last.outputs.map(o => [o.path, o.name || base(o.path)]), folder }) != null) toast(L('Saved: %@', folder));
  };

  const run = async x => {
    if ((!x.trusted || x.changed) && !await askTrust(x)) return;
    const tr = t => x.included ? L(t) : t;
    let action = x.actions[0], made = form(action, x.included), inputs;
    const holder = div('col', made.el), problem = p('small err');
    const chosen = await dialog(L('Run %@', tr(title(x))), [x.description && p('muted', tr(x.description)),
      x.actions.length > 1 && field(L('Action'), select(x.actions.map(a => [a.id, tr(a.label || a.id)]), action.id, v => { action = x.actions.find(a => a.id === v); made = form(action, x.included); problem.textContent = ''; fill(holder, made.el); })),
      holder, problem].filter(Boolean),
    [[L('Cancel'), null], [L('Run'), () => { inputs = made.read(); if (typeof inputs === 'string') { problem.textContent = inputs; return false; } return true; }, 'cta']]);
    if (!chosen) return;
    const r = await task('plugins.run', { id: x.id, action: action.id, inputs }, id => { runId = id; last = null; fill(prog, progressLine(job)); showResult(); });
    if (r) last = { name: tr(title(x)), outputs: r.outputs || [], text: r.text };
    fire('pluginResult');
    if (!root.isConnected && r) toast(L('%@ is ready', tr(title(x))));
  };

  /** One press adds an included plugin, turns it on and opens its form; the network is asked about only when it wants it. */
  const add = async item => {
    let network = false;
    if (item.permissions.includes('network')) {
      network = await confirm(L('Allow this plugin to use the network'), L('It downloads the page at the link you give it. Nothing is sent but that request.'), L('Allow'));
      if (!network) return;
    }
    try { await call('plugins.add', { id: item.id, network }); } catch (e) { return toast(e.message, true); }
    await refreshShelf();
    const x = (await call('plugins.list')).find(y => y.id === item.id);
    if (x) await run(x);
  };
  const refreshShelf = async () => {
    const items = await act('plugins.included') || [];
    fill(shelf, items.map(i => h('div.card.inner', null, div('row nowrap', h('div.grow', null, h('b', null, L(i.name)), p('muted small', L(i.description)),
      i.state === 'other' || i.state === 'changed' ? p('small warn', L('Another plugin with this name is installed. Remove it first.')) : null),
    i.state === 'absent' || (i.state === 'added' && !S.plugins.some(x => x.id === i.id && x.trusted && S.settings.pluginsEnabled))
      ? btn(L('Add'), 'plus', () => add(i), 'cta sm') : i.state === 'added' && badge(L('Added'))))));
  };

  const row = x => {
    const tr = t => x.included ? L(t) : t;
    const on1 = x.trusted && !x.changed, off = !S.settings.pluginsEnabled, wants = x.permissions?.includes('network');
    const sw = toggle(on1, async v => {
      if (v) { if (!await askTrust(x)) sw.set(false); }
      else await act('plugins.trust', { id: x.id, on: false, network: false });
    }, L('Turn on %@', title(x)));
    sw.disabled = !!x.error || off;
    const go = btn(L('Run…'), 'play', () => run(x), 'sm');
    go.disabled = !!x.error || !x.actions?.length || off;
    return h('div.card.inner', null, div('row nowrap', sw, h('div.grow', null, h('b', null, tr(title(x))), p('muted small', L('Version %@ · by %@', x.version || '?', x.author || '?')),
      x.error ? p('small err', L(x.error)) : x.description && p('muted small', tr(x.description)),
      div('row', x.changed && badge(L('Files changed'), 'warn'), wants && (boxed() ? badge(x.network ? L('Network allowed') : L('Network closed'), x.network ? 'warn' : '') : badge(L('Uses the network'), 'warn')))),
    go, btn(L('Reveal'), 'folder', () => act('reveal', { path: x.folder }), 'sm'),
    btn(L('Remove'), 'trash-2', async () => { if (await confirm(L('Remove %@?', title(x)), L('The plugin and its data folder go to the Trash.'), L('Remove'), true)) await act('plugins.delete', { id: x.id }); }, 'sm')));
  };
  const showList = () => fill(list, S.plugins.length ? S.plugins.map(row) : p('muted small', L('No plugins installed yet. A plugin is a folder with plugin.json and main.py.')), zone);

  const install = async path => {
    try { await call('plugins.install', { path }); toast(L('The plugin is installed. It is off until you turn it on.')); }
    catch (e) { toast(e.message, true); }
  };
  const zone = dropZone(path => install(path));
  const enable = toggle(S.settings.pluginsEnabled, async v => { await set({ pluginsEnabled: v }); showList(); refreshShelf(); }, L('Enable plugins'));
  const resultCard = card('circle-play', L('Result'), null, prog, results);
  fill(root, head(L('Plugins'), L('Add your own tools to Clone’n’Speak.')),
    card('puzzle', L('Plugins'), null,
      div('row nowrap', enable, h('b', null, L('Enable plugins'))),
      boxed() ? p('muted', L('Plugins are code written by other people. They run in a restricted sandbox, but install only plugins you trust.'))
        : p('warn', L('Plugins are code written by other people. On this computer they run with your own rights, without a sandbox: install only plugins whose code you trust.')),
      div('row', btn(L('Open plugins folder'), 'folder', () => act('reveal', { path: S.support + (S.windows ? '\\' : '/') + 'plugins' }), 'sm'), btn(L('Install from folder…'), 'plus', async () => { const [d] = await pick({ directory: true }); if (d) await install(d); }, 'sm'))),
    card('package', L('Included'), null, shelf),
    card('layers', L('Installed'), null, list),
    resultCard);
  if (active(job())) { runId = job().id; fill(prog, progressLine(job)); }
  showList();
  refreshShelf();
  showResult();
  on('plugins', root, () => { showList(); refreshShelf(); });
  on('settings', root, () => { enable.set(S.settings.pluginsEnabled); showList(); });
  on('pluginResult', root, showResult);
  on('job', root, () => { if (!active(job())) showResult(); });
  return root;
}
