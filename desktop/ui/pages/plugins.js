// Plugins: the installed ones, the trust question, the run form and what a run gave back.
import { L, S, act, active, badge, btn, call, card, clock, confirm, copyText, dialog, div, field, fill, fire, h, head, on, p, pick, playBtn, progressLine, saveAs, select, slider, task, toast, toggle, wave, fileURL } from '../core.js';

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

/** The form made from an action's inputs: {el, read() -> inputs, or a string saying what is missing}. */
function form(action) {
  const fields = (action.inputs || []).map(i => {
    const label = i.label || i.name;
    if (i.type === 'audio') {
      let path = '';
      const name = h('span.muted.small.grow.ell', null, L('No file chosen'));
      const take = v => { path = v; name.textContent = v ? base(v) : L('No file chosen'); name.title = v; };
      const past = S.history.filter(g => g.path).slice(0, 15).map(g => [g.path, g.text?.length > 48 ? g.text.slice(0, 48) + '…' : g.text || base(g.path)]);
      return [i.name, field(label, div('row', btn(L('Choose file…'), null, async () => { const [f] = await pick(); if (f) take(f); }, 'sm'),
        past.length > 0 && select([['', L('From history')], ...past], '', v => v && take(v), { 'aria-label': L('From history'), style: 'max-width: 180px' }), name)),
        () => path || { missing: L('Choose a file for “%@” first.', label) }];
    }
    if (i.type === 'number') {
      const min = +(i.min ?? 0), max = +(i.max ?? 100) > min ? +(i.max ?? 100) : min + 1;
      let value = +(i.default ?? min);
      const el = slider(label, { min, max, step: 'any', value, tall: true }, v => { value = v; });
      return [i.name, el, () => value];
    }
    let value = String(i.default ?? (i.type === 'choice' ? i.choices?.[0] ?? '' : ''));
    const el = i.type === 'choice' ? select((i.choices || []).map(c => [c, c]), value, v => { value = v; }, { 'aria-label': label })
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

export function page() {
  const root = div('page'), list = div('col'), prog = div('col'), results = div('col');
  const job = () => S.jobs.find(j => j.id === runId) || S.jobs.find(j => j.kind === 'plugin' && active(j));

  const showResult = () => {
    resultCard.style.display = last || active(job()) ? '' : 'none';
    if (!last) return fill(results);
    fill(results, h('b', null, last.name),
      last.outputs.map(o => div('col', div('row nowrap', playBtn(fileURL(o.path)), h('span.grow.ell', null, o.name || base(o.path)), o.seconds != null && h('span.muted.small.num', null, clock(o.seconds)),
        btn(L('Save as…'), 'save', () => saveAs(o.path, o.name || base(o.path)), 'sm'), btn(L('Reveal'), 'folder', () => act('reveal', { path: o.path }), 'sm')), o.seconds != null && wave(fileURL(o.path)))),
      last.text && div('col', h('textarea', { value: last.text, readOnly: true, rows: 6, 'aria-label': L('Result') }), div('row', btn(L('Copy'), 'copy', () => copyText(last.text), 'sm'))),
      !last.outputs.length && !last.text && p('muted', L('The plugin finished and returned nothing.')));
  };

  const run = async x => {
    if ((!x.trusted || x.changed) && !await askTrust(x)) return;
    let action = x.actions[0], made = form(action), inputs;
    const holder = div('col', made.el), problem = p('small err');
    const chosen = await dialog(L('Run %@', title(x)), [x.description && p('muted', x.description),
      x.actions.length > 1 && field(L('Action'), select(x.actions.map(a => [a.id, a.label || a.id]), action.id, v => { action = x.actions.find(a => a.id === v); made = form(action); problem.textContent = ''; fill(holder, made.el); })),
      holder, problem].filter(Boolean),
    [[L('Cancel'), null], [L('Run'), () => { inputs = made.read(); if (typeof inputs === 'string') { problem.textContent = inputs; return false; } return true; }, 'cta']]);
    if (!chosen) return;
    const r = await task('plugins.run', { id: x.id, action: action.id, inputs }, id => { runId = id; last = null; fill(prog, progressLine(job)); showResult(); });
    if (r) last = { name: title(x), outputs: r.outputs || [], text: r.text };
    fire('pluginResult');
    if (!root.isConnected && r) toast(L('%@ is ready', title(x)));
  };

  const row = x => {
    const on1 = x.trusted && !x.changed, wants = x.permissions?.includes('network');
    const sw = toggle(on1, async v => {
      if (v) { if (!await askTrust(x)) sw.set(false); }
      else await act('plugins.trust', { id: x.id, on: false, network: false });
    }, L('Turn on %@', title(x)));
    sw.disabled = !!x.error;
    const go = btn(L('Run…'), 'play', () => run(x), 'sm');
    go.disabled = !!x.error || !x.actions?.length;
    return h('div.card.inner', null, div('row nowrap', sw, h('div.grow', null, h('b', null, title(x)), p('muted small', L('Version %@ · by %@', x.version || '?', x.author || '?')),
      x.error ? p('small err', L(x.error)) : x.description && p('muted small', x.description),
      div('row', x.changed && badge(L('Files changed'), 'warn'), wants && (boxed() ? badge(x.network ? L('Network allowed') : L('Network closed'), x.network ? 'warn' : '') : badge(L('Uses the network'), 'warn')))),
    go, btn(L('Reveal'), 'folder', () => act('reveal', { path: x.folder }), 'sm'),
    btn(L('Remove'), 'trash-2', async () => { if (await confirm(L('Remove %@?', title(x)), L('The plugin and its data folder go to the Trash.'), L('Remove'), true)) await act('plugins.delete', { id: x.id }); }, 'sm')));
  };
  const showList = () => fill(list, S.plugins.length ? S.plugins.map(row) : p('muted small', L('No plugins installed yet. A plugin is a folder with plugin.json and main.py.')));

  const install = async path => {
    try { await call('plugins.install', { path }); toast(L('The plugin is installed. It is off until you turn it on.')); }
    catch (e) { toast(e.message, true); }
  };
  const resultCard = card('circle-play', L('Result'), null, prog, results);
  fill(root, head(L('Plugins'), L('Add your own tools to Clone’n’Speak.')),
    card('puzzle', L('Plugins'), null,
      boxed() ? p('muted', L('Plugins are code written by other people. They run in a restricted sandbox, but install only plugins you trust.'))
        : p('warn', L('Plugins are code written by other people. On this computer they run with your own rights, without a sandbox: install only plugins whose code you trust.')),
      div('row', btn(L('Install from folder…'), 'plus', async () => { const [d] = await pick({ directory: true }); if (d) await install(d); }, 'cta sm'),
        btn(L('Install the example'), 'download', async () => { const path = await act('plugins.example'); if (path) await install(path); }, 'sm'))),
    card('layers', L('Installed'), null, list),
    resultCard);
  if (active(job())) { runId = job().id; fill(prog, progressLine(job)); }
  showList();
  showResult();
  on('plugins', root, showList);
  on('pluginResult', root, showResult);
  on('job', root, () => { if (!active(job())) showResult(); });
  return root;
}
