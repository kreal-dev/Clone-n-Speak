// The effects chain: used by the Speech page and by Audio Tools.
import { L, S, btn, div, fill, h, icon, menu, p, select, slider, toggle } from './core.js';

export function effectsEditor(chain, onchange) {
  let items = chain.map(c => ({ ...c, params: { ...c.params } })), open = -1;
  const list = div('col'), known = id => S.effects.find(e => e.id === id);
  const save = () => onchange(items);
  const add = btn(L('Add effect'), 'plus', e => menu(e.currentTarget, S.effects.map(x => [L(x.title), null, () => {
    items.push({ type: x.id, on: true, params: Object.fromEntries(x.order.map(k => [k, x.params[k].default])) });
    open = items.length - 1; draw(); save();
  }])), 'sm');
  function control(it, key, spec) {
    const value = it.params[key] ?? spec.default, change = v => { it.params[key] = v; save(); };
    if (spec.choices) return div('slider', h('label.f', null, L(spec.title || key)), select(spec.choices.map(c => [c, L(String(c))]), value, v => change(spec.choices.find(c => String(c) === v))), h('span'));
    const digits = spec.step >= 1 ? 0 : spec.step >= 0.1 ? 1 : 2;
    return slider(L(spec.title || key), { min: spec.min, max: spec.max, step: spec.step, value, def: spec.default, fmt: v => v.toFixed(digits) + (spec.unit ? ' ' + L(spec.unit) : '') }, change);
  }
  function draw() {
    fill(list, items.map((it, i) => {
      const e = known(it.type);
      if (!e) return null;
      const move = d => { const [x] = items.splice(i, 1); items.splice(i + d, 0, x); open = open === i ? i + d : -1; draw(); save(); };
      return h('div.card.inner', null, div('row nowrap', toggle(it.on !== false, v => { it.on = v; save(); }, L(e.title)),
        h('button.btn.grow', { type: 'button', style: 'border: 0; justify-content: flex-start; padding: 0 6px', 'aria-expanded': String(open === i), onclick: () => { open = open === i ? -1 : i; draw(); } }, L(e.title), icon(open === i ? 'chevron-down' : 'chevron-right', 15)),
        i > 0 && btn('↑', null, () => move(-1), 'sm', L('Move up')), i < items.length - 1 && btn('↓', null, () => move(1), 'sm', L('Move down')),
        btn('', 'trash-2', () => { items.splice(i, 1); open = -1; draw(); save(); }, 'sm', L('Delete'))),
      open === i && h('div.cols.wide', null, e.order.map(k => control(it, k, e.params[k]))));
    }));
  }
  draw();
  const el = div('col', div('row', h('label.f', null, L('Effects')), add), items.length ? null : p('muted small', L('Reverb, equalizer, compressor and others run on the finished recording, top to bottom. The clean take is kept.')), list);
  el.style.gap = '10px';
  el.value = () => items;
  return el;
}
