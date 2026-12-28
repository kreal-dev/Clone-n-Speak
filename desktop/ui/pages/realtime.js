// Realtime: live voice conversion through the microphone (OVRealtimePage.m). The audio runs in the app, not in the page.
import { L, S, act, badge, bar, btn, card, confirm, div, field, fill, h, head, on, p, seg, select, set, slider, toggle } from '../core.js';
import { engineGate } from '../gate.js';

const PRESETS = [{ block_s: 0.15, extra_s: 0.10, crossfade_s: 0.03 }, { block_s: 0.20, extra_s: 0.15, crossfade_s: 0.05 }, { block_s: 0.30, extra_s: 0.25, crossfade_s: 0.05 }];
const DEFAULTS = { preset: 0, ...PRESETS[0], f0_method: 'rmvpe', silent_threshold: -60, vad_on: true, vad_sensitivity: 2, pitch: 0, index_rate: 0.3, protect: 0.33, model: '', input: '', output: '' };
let last = null;   // the numbers of the session that ran last stay on screen

export function page() {
  const root = div('page'), cfg = { ...DEFAULTS, ...S.settings.realtime };
  const state = () => S.realtime?.state || 'idle';
  let devices = { inputs: [], outputs: [] }, ready = false, monitor = false, problem = '';
  const save = patch => { Object.assign(cfg, patch); set({ realtime: { ...cfg } }); };
  const live = values => { if (state() === 'running') act('realtime.set', { values }); };
  const keep = key => v => { save({ [key]: v }); live({ [key]: v }); };
  const lock = (...kids) => h('fieldset.col', { style: 'border: 0; margin: 0; padding: 0; gap: 14px' }, ...kids);

  // devices
  const inBox = div(), outBox = div(), notes = div('col'), virtualBox = div('col'), monitorNote = p('warn small', ''), meter = bar(), levelNote = p('muted small', L('The level shows while Realtime runs.'));
  const monitorSwitch = toggle(false, v => { monitor = v; live({ monitor: v }); }, L('Monitor my own voice'));
  const chosen = (list, id) => list.find(d => String(d.id) === String(id)) || list.find(d => d.default) || list[0];
  const input = () => chosen(devices.inputs, cfg.input), output = () => chosen(devices.outputs, cfg.output);
  const deviceSelect = (key, list, pick, none) => {
    const el = select(list.length ? list.map(d => [String(d.id), d.name]) : [['', none]], String(pick()?.id ?? ''),
      v => { save({ [key]: list.find(d => String(d.id) === v)?.id ?? '' }); deviceNotes(); }, { 'aria-label': key === 'input' ? L('Input') : L('Output') });
    el.style.width = '100%';
    return el;
  };
  function deviceNotes() {
    const i = input(), o = output(), same = i && o && String(i.id) === String(o.id);
    fill(notes, p('muted small', L('Use headphones — speakers will feed back into the microphone')),
      [i, o].some(d => /bluetooth|hands-free/i.test(d?.name || '')) && p('warn small', L('Bluetooth adds 100–200 ms. A wired headset keeps the delay low.')));
    const why = o?.speakers === 'builtin' ? L('Monitoring is off while the output is the built-in speakers: it would feed back into the microphone.')
      : same ? L('Monitoring is off while the input and the output are the same device: it would feed back.') : '';
    if (why) { if (monitor) live({ monitor: false }); monitor = false; monitorSwitch.set(false); }
    monitorSwitch.disabled = !ready || !!why;
    monitorNote.textContent = why;
    monitorNote.style.display = why ? '' : 'none';
  }
  for (const box of [inBox, outBox]) fill(box, select([['', L('Loading…')]], '', () => {}, { disabled: true, style: 'width: 100%' }));
  async function loadDevices() {
    devices = await act('realtime.devices') || devices;
    fill(inBox, deviceSelect('input', devices.inputs, input, L('No microphone found')));
    fill(outBox, deviceSelect('output', devices.outputs, output, L('No output device found')));
    fill(virtualBox, devices.outputs.some(d => d.virtual) ? p('muted small', L('Virtual device found'))
      : [h('b', null, L('Zoom or Discord?')), p('muted small', S.windows
        ? L("To use this in Zoom or Discord, install the VB-CABLE virtual audio device yourself, then choose it as the Output here. Clone'n'Speak installs no drivers.")
        : L("To use this in Zoom or Discord, create a PipeWire or PulseAudio null sink yourself, then choose it as the Output here. Clone'n'Speak installs no drivers."))]);
    deviceNotes();
  }
  const refreshBtn = btn(L('Refresh'), 'refresh-cw', async () => { await loadDevices(); update(); }, 'sm right');

  // voice
  const modelBox = div();
  function voices() {
    const id = S.rvc.some(m => m.id === cfg.model) ? cfg.model : S.rvc[0]?.id;
    if (!S.rvc.length) return fill(modelBox, p('warn small', L('No voice models yet. Add one on the Models page, then come back.')));
    const el = select(S.rvc.map(m => [m.id, m.name]), state() === 'idle' ? id : S.realtime.model || id, v => save({ model: v }), { 'aria-label': L('Voice') });
    el.style.width = '100%';
    fill(modelBox, field(L('Voice model'), el));
  }
  const signed = v => (v > 0 ? '+' : '') + v.toFixed(0);
  const row = (title, hint, key, o, onchange) => {
    const el = slider(L(title), { value: cfg[key], def: DEFAULTS[key], ...o }, onchange);
    return { el, box: div('col', el, p('muted small', L(hint))) };
  };
  const pitch = row('Pitch', 'Semitones: +12 is an octave up. Changes at once.', 'pitch', { min: -24, max: 24, step: 1, fmt: signed }, keep('pitch'));
  const index = row('Index rate', "How much of the model's own timbre to use. Changes at once.", 'index_rate', { min: 0, max: 1, step: 0.01, fmt: v => v.toFixed(2) }, keep('index_rate'));
  const protect = row('Protect', 'Keeps consonants and breaths clear. Changes at once.', 'protect', { min: 0, max: 0.5, step: 0.01, fmt: v => v.toFixed(2) }, keep('protect'));
  const modelLock = lock(modelBox);

  // quality and latency
  const presets = seg([[0, L('Low latency')], [1, L('Balanced')], [2, L('Quality')]], cfg.preset, i => {
    save({ preset: i, ...PRESETS[i] });
    block.el.set(cfg.block_s); extra.el.set(cfg.extra_s); cross.el.set(cfg.crossfade_s);
  });
  const custom = key => v => { save({ [key]: v, preset: -1 }); presets.set(-1); };
  const secs = v => v.toFixed(2) + ' s';
  const block = row('Block', 'Audio is processed in blocks of this length: shorter means less delay, more load.', 'block_s', { min: 0.05, max: 0.5, step: 0.01, fmt: secs }, custom('block_s'));
  const extra = row('Extra context', 'Earlier audio the model also sees. More is smoother and slower.', 'extra_s', { min: 0, max: 1, step: 0.01, fmt: secs }, custom('extra_s'));
  const cross = row('Crossfade', 'Blend between blocks to hide the seams.', 'crossfade_s', { min: 0, max: 0.2, step: 0.01, fmt: secs }, custom('crossfade_s'));
  const threshold = row('Silence threshold', 'Quieter than this counts as silence (dB). Changes at once.', 'silent_threshold', { min: -90, max: 0, step: 1, fmt: v => v.toFixed(0) + ' dB' }, keep('silent_threshold'));
  const sensitivity = lock(field(L('Sensitivity'), seg([0, 1, 2, 3].map(n => [n, String(n)]), cfg.vad_sensitivity, v => save({ vad_sensitivity: v })), L('0 is lenient, 3 is strict.')));
  const vad = toggle(cfg.vad_on, v => { save({ vad_on: v }); update(); }, L('Skip silence (voice detection)'));
  const presetLock = lock(presets);
  const sizes = lock(block.box, extra.box, cross.box, field(L('Pitch extraction'), seg([['rmvpe', 'rmvpe'], ['fcpe', 'fcpe']], cfg.f0_method, v => save({ f0_method: v })), L('fcpe is faster.')));
  const vadLock = lock(div('col', div('row nowrap', h('b.grow', null, L('Skip silence (voice detection)')), vad), p('muted small', L('Does not run the model on pauses. Saves power.'))));
  const advanced = h('details', null, h('summary.b', { style: 'cursor: pointer' }, L('Advanced')),
    div('col', sizes, threshold.box, vadLock, sensitivity));
  advanced.lastChild.style.cssText = 'gap: 14px; margin-top: 12px';

  // live
  const start = btn(L('Start'), 'play', async () => {
    if (state() !== 'idle') return act('realtime.stop');
    const i = input(), o = output(), m = S.rvc.find(x => x.id === cfg.model) || S.rvc[0];
    problem = !i || !o ? L('Choose an input and an output device first.') : !m ? L('Choose a voice model first.') : '';
    if (problem) return update();
    if (o.speakers && !cfg.speakerOK) {   // asked once
      if (!await confirm(L('Use headphones'), L('The output is the built-in speakers. Your converted voice will play into the microphone and can howl. Headphones are strongly recommended.'), L('Start anyway'))) return;
      save({ speakerOK: true });
    }
    last = null;
    update();
    const { speakerOK, preset, model, input: _i, output: _o, vad_on, vad_sensitivity, ...values } = cfg;
    await act('realtime.start', { ...values, model: m.id, input: i.id, output: o.id, monitor, vad: { on: vad_on, sensitivity: vad_sensitivity } });
  }, 'cta big');
  const badgeBox = h('span'), status = p('muted small', ''), error = p('err small', ''), big = div('num', '—'), detail = p('muted small', ''), counters = p('muted small', '');
  const advice = p('warn small', L('Too slow for comfortable talking. Try a shorter block, the fcpe pitch method, closing heavy apps, and wired headphones instead of Bluetooth (Bluetooth adds 100–200 ms).'));
  big.style.cssText = 'font-size: 34px; font-weight: 700';
  big.setAttribute('aria-label', L('Measured delay'));

  function metrics() {
    const has = last?.count > 0, ok = has && last.delay_ms <= 300;
    big.textContent = has ? '≈ ' + Math.round(last.delay_ms) + ' ms' : '—';
    big.className = 'num ' + (!has ? 'muted' : ok ? 'ok' : 'warn');
    detail.textContent = has ? L('p50 %.0f ms · p95 %.0f ms measured, plus %.0f ms in the audio hardware', last.p50, last.p95, last.device_ms)
      : state() === 'running' ? L('Measuring… speak for a moment.') : L('The delay is measured while Realtime runs.');
    advice.style.display = has && !ok ? '' : 'none';
    counters.textContent = has ? L('Dropped blocks: %llu · Underruns: %llu', last.dropped, last.underruns) : '';
  }
  function update() {
    const s = state(), idle = s === 'idle';
    for (const el of [inBox, outBox]) if (el.firstChild) el.firstChild.disabled = !idle || !ready;
    for (const el of [modelLock, presetLock, sizes, vadLock]) el.disabled = !idle || !ready;
    sensitivity.disabled = !idle || !ready || !cfg.vad_on;
    refreshBtn.disabled = !idle;
    for (const r of [pitch, index, protect, threshold]) r.el.querySelectorAll('input').forEach(x => { x.disabled = !ready; });
    deviceNotes();
    start.disabled = !ready || s === 'stopping';
    start.lastChild.textContent = idle ? L('Start') : L('Stop');
    const [text, tone, note] = {
      idle: [L('Stopped'), '', ''],
      loading: [L('Loading the voice…'), 'accent', L('Loading the voice. This takes 3–15 seconds.')],
      running: [L('Realtime is running'), 'ok', L('Talk into the microphone. Realtime keeps running if you leave this page; press Stop here to end it.')],
      stopping: [L('Stopping…'), '', L('Stopping.')],
    }[s];
    fill(badgeBox, badge(text, tone));
    status.textContent = s === 'loading' && S.realtime.status ? L(S.realtime.status) : note;
    status.style.display = status.textContent ? '' : 'none';
    error.textContent = S.realtime?.error ? L(S.realtime.error) : problem;
    error.style.display = error.textContent ? '' : 'none';
    if (s !== 'running') { meter.set(0); levelNote.style.display = ''; }
    metrics();
  }

  const gate = engineGate(['rvc'], ok => { ready = ok; update(); });
  fill(root, head(L('Realtime'), L('Change your voice live, through your microphone.')), gate,
    card('volume-2', L('Devices'), refreshBtn,
      div('cols', field(L('Input'), inBox), field(L('Output'), outBox)), notes,
      div('col', div('row nowrap', h('b.grow', null, L('Monitor my own voice')), monitorSwitch), p('muted small', L('Plays your unprocessed voice into the output too. Off by default.'))),
      monitorNote, field(L('Input level'), meter), levelNote, virtualBox),
    card('speech', L('Voice'), null, modelLock, pitch.box, index.box, protect.box),
    card('gauge', L('Quality and latency'), null, presetLock, advanced),
    card('radio', L('Live'), null, div('row', start, badgeBox), status, error, big, detail, advice, counters, p('muted small', L('Measured on this Mac with your devices.'))));

  on('realtime', root, () => { problem = ''; voices(); update(); });
  on('rvc', root, voices);
  on('rt', root, d => {
    last = d;
    // -48..0 dB over the meter
    meter.set((20 * Math.log10(Math.max(d.level, 1e-5)) + 48) / 48);
    levelNote.style.display = 'none';
    metrics();
  });
  voices();
  update();
  loadDevices().then(update);
  return root;
}
