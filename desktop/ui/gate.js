// "This page needs an engine": the card the RVC and Seed-VC pages show until it is installed.
import { L, S, act, active, badge, card, bar, btn, div, fill, gb, h, on, p } from './core.js';

export const engine = id => S.engines.find(e => e.id === id);
export const ready = id => engine(id)?.state === 'ready';
export const installing = id => S.jobs.find(j => j.kind === 'install' && j.request === id && active(j));

/** Progress of an installation that runs, with Stop. */
export function installLine(id) {
  const text = h('span.muted.small.num.grow'), b = bar();
  const el = div('col', div('row nowrap', text, btn(L('Pause'), 'pause', () => act('jobs.stop', { id: installing(id).id }), 'sm')), b);
  const show = () => { const j = installing(id); if (!j) return; b.set(j.progress); text.textContent = j.status ? L(j.status) : L('Starting…'); };
  show();
  on('job', el, show);
  return el;
}
/** One engine as a row: name, size, state and Install / Remove. */
export function engineRow(e) {
  const going = installing(e.id);
  return h('div.card.inner', null, div('row nowrap', h('div.grow', null, div('row', h('b', null, L(e.title)), e.state === 'ready' ? badge(L('Installed'), 'ok') : e.state === 'partial' && !going ? badge(L('Unfinished'), 'warn') : null),
    p('muted small', L(e.details)), p('muted small', gb(e.bytes) + ' · ' + L('License: %@', e.license))),
  e.state !== 'ready' && !going && btn(e.state === 'partial' ? L('Continue') : L('Install'), 'download', () => act('engines.install', { id: e.id }), 'cta sm')), going && installLine(e.id));
}
/** A card that asks to install the engines `ids`; it disappears when they are ready. onready runs then. */
export function engineGate(ids, onready) {
  const box = div('col'), el = card('package', L('This page needs one more engine'), null, p('muted', L('It is downloaded once and then works offline.')), box);
  let was = null;
  const show = () => {
    const sig = ids.map(i => engine(i)?.state + !!installing(i)).join();
    if (sig === was) return;
    was = sig;
    const ok = ids.every(ready);
    el.style.display = ok ? 'none' : '';
    fill(box, ids.filter(i => !ready(i)).map(i => engineRow(engine(i))));
    onready?.(ok);
  };
  on('engines job', el, show);
  queueMicrotask(show);
  return el;
}
