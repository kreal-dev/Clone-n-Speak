// The Bridge card of the API page, and the pairing question (asked on any page while the app is open).
import { L, S, act, badge, btn, card, confirm, copyText, dialog, div, fill, gb, h, on, p } from '../core.js';
import { qr } from '../qr.js';

/** The address as a QR code: black on white in every theme, with the quiet zone a camera needs. */
function code(url) {
  const m = qr(url), n = m.length + 8, ns = 'http://www.w3.org/2000/svg';
  const el = (tag, attrs) => { const x = document.createElementNS(ns, tag); for (const k in attrs) x.setAttribute(k, attrs[k]); return x; };
  const svg = el('svg', { viewBox: `0 0 ${n} ${n}`, width: 160, height: 160, role: 'img', 'aria-label': L('QR code of the Bridge address'), 'shape-rendering': 'crispEdges', class: 'qr' });
  const path = m.map((row, r) => row.map((dark, c) => dark ? `M${c + 4} ${r + 4}h1v1h-1z` : '').join('')).join('');
  svg.append(el('rect', { width: n, height: n, fill: '#fff' }), el('path', { d: path, fill: '#000' }));
  return svg;
}

let asked = null;   // {id, box}: the pairing dialog on screen

function watchPair() {
  const pair = S.bridge?.pair;
  if (asked && asked.id !== pair?.id) { asked.box.end('gone'); asked = null; }
  if (!pair || asked) return;
  const code = String(pair.code), spaced = code.length === 6 ? code.slice(0, 3) + ' ' + code.slice(3) : code;
  const answer = dialog(L('“%@” wants to connect.', pair.name), p('muted', L('Code %@ — check it matches the code on that device.', spaced)), [[L('Deny'), 'no'], [L('Allow'), 'yes', 'cta']]);
  const mine = asked = { id: pair.id, box: document.body.lastElementChild };
  // an answered request stays in `asked` until the app drops it, so it is not asked twice
  answer.then(v => { if (v !== 'gone' && asked === mine) act('bridge.pair', { id: pair.id, ok: v === 'yes' }); });
}
on('bridge', null, watchPair);

const date = t => new Date(t * 1000).toLocaleString(S.language, { dateStyle: 'medium', timeStyle: 'short' });

export function bridgeCard() {
  const tag = h('span'), body = div('col');
  const start = async () => {
    const b = S.bridge;
    if (!b.consent) {
      const text = L('Traffic, including audio and results, passes through Cloudflare. Anyone who learns the address can ask to connect, but only devices you approve on this Mac get access. Stop Bridge when you are done.')
        + (b.helper ? '' : ' ' + L('A small helper program from Cloudflare is downloaded once (%@).', gb(b.helperBytes)));
      if (!await dialog(L('Use Bridge?'), p('muted', text), [[L('Not now'), null], [L('Allow'), true, 'cta']])) return;
    }
    await act('bridge.start', { consent: true });
  };
  const show = () => {
    const b = S.bridge, busy = b.state === 'starting' || b.state === 'running';
    const [text, tone] = { running: [L('Running'), 'ok'], starting: [L('Starting'), 'accent'], error: [L('Error'), 'err'] }[b.state] || [L('Off'), ''];
    fill(tag, badge(text, tone));
    fill(body,
      div('row nowrap', badge(L('Internet'), 'warn'), h('p.muted.small.grow', null, L('Use your voices from a phone through a temporary Cloudflare address.') + ' ' + L('While Bridge is on, this Mac can be reached from the internet through Cloudflare. Anyone who learns the address can ask to connect, but only devices you approve on this Mac get access. Stop Bridge when you are done.'))),
      div('row', busy ? btn(L('Stop Bridge'), 'square', () => act('bridge.stop')) : btn(L('Start Bridge'), 'play', start), b.status && h('span.muted.small', { role: 'status' }, L(b.status))),
      b.error && p('small err', L(b.error)),
      b.state === 'running' && b.url && div('col', div('row nowrap', h('code.grow.ell', { 'aria-label': L('Bridge address'), style: 'user-select: all' }, b.url), btn(L('Copy'), 'copy', () => copyText(b.url), 'sm')),
        div('row nowrap', code(b.url), p('muted small grow', L('This address changes every time you start Bridge.')))),
      h('b', null, L('Devices')),
      b.devices.length ? div('list', b.devices.map(d => div('item', h('div.grow', null, div('ell', d.name), p('muted small', L('Added %@', date(d.created)) + '  ·  ' + (d.seen ? L('Last seen %@', date(d.seen)) : L('Never connected')))),
        btn(L('Revoke'), null, async () => { if (await confirm(L('Revoke this device?'), L('It loses access at once and has to ask to connect again.'), L('Revoke'), true)) await act('bridge.revoke', { id: d.id }); }, 'sm', L('Revoke %@', d.name)))))
        : p('muted small', L('No devices yet. Open the address on another device and ask to connect; you approve it here.')));
  };
  const el = card('radio', L('Bridge'), tag, body);
  body.style.gap = '14px';
  show();
  on('bridge', el, show);
  watchPair();
  return el;
}
