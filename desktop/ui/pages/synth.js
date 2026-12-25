// Speech: the voice on top, the text, Speak; everything that shapes the take in one Settings card below.
import { AUDIO, L, Live, MOOD, S, act, active, avatar, badge, btn, call, card, check, clock, copyText, detect, dialog, div, done, field, fill, h, icon, isPlaying, langName, langOptions, menu,
  model, nav, on, p, pick, play, playBtn, progressLine, saveAs, seg, select, set, slider, stopSound, task, toast, toggle, ask, confirm, fileURL, wave } from '../core.js';
import { effectsEditor } from '../effects.js';

let draft = localStorage.getItem('text') || '', length = 0, job = null, last = null, edgeVoices = null;
const STRESS = '\u0301', VOWELS = /[аеєиіїоуюяыэё]/i;
const SOUNDS = [['Laughter', 'laughter'], ['Sigh', 'sigh'], ['Surprise: “Ah!”', 'surprise-ah'], ['Surprise: “Oh!”', 'surprise-oh'], ['Surprise: “Wow!”', 'surprise-wa'], ['Surprise: “Yo!”', 'surprise-yo'],
  ['Question: “Ah?”', 'question-ah'], ['Question: “Oh?”', 'question-oh'], ['Question: “Eh?”', 'question-ei'], ['Question: “Yi?”', 'question-yi'], ['Question: “Huh?” (English)', 'question-en'],
  ['Agreement: “Uh-huh” (English)', 'confirmation-en'], ['Displeasure: “Hmm…”', 'dissatisfaction-hnn']];
const HOW = ['Whispering, very quietly', 'Slowly, with long pauses', 'Fast and excited', 'Laughing', 'Tired and sleepy', 'Angry, raised voice', 'Like a news anchor', 'Like a fairy tale for children'];
const WHO = ['A young woman, soft and gentle voice', 'An elderly man, deep hoarse voice, slow', 'A cheerful girl, bright high voice', 'A confident male announcer, low velvety voice', 'A tired detective, dry ironic tone',
  'A kind grandmother telling a fairy tale'];

const engine = () => S.settings.engine;
const voice = () => S.voices.find(v => v.id === S.settings.voiceId);
const spoken = () => S.settings.language !== 'auto' ? S.settings.language : detect(draft) || S.language;

export function page() {
  const root = div('page'), st = S.settings;

  // ---------------------------------------------------------------- voice
  const who = div('row nowrap'), hint = p('muted small'), sample = div('row');
  const top = div('row', who, h('span.grow'), sample);
  const refreshVoice = () => {
    const v = voice(), vox = engine() === 'voxcpm2', edge = engine() === 'edge';
    const none = vox ? L('New voice from a description') : L('No cloning (model’s own voice)');
    const pickVoice = edge ? edgeSelect() : select([['', none], ...S.voices.map(x => [x.id, x.ready || x.refText ? x.name : L('%@ (not ready)', x.name), !x.reference]), { group: '—', items: [['+', L('Clone new voice…')]] }],
      v ? v.id : '', async id => { if (id === '+') return nav('voices'); await set({ voiceId: id }); refreshAll(); }, { style: 'width: min(300px, 40vw)', 'aria-label': L('Voice') });
    fill(who, avatar(edge ? st.edgeVoice.split('-')[2] : v?.name ?? (vox ? '✦' : 'O'), true), div('col', h('label.muted.small.b', null, L('Voice')), pickVoice, hint));
    hint.textContent = edge ? L('Edge TTS (online)') : v ? voiceHint(v) : vox ? L('VoxCPM2 creates it from your words') : L('Built-in voice of the model');
    const src = v?.reference && fileURL(v.reference, v.stamp);
    const b = src && !edge && btn(L('Voice sample'), 'audio-lines', () => play(src));
    if (b) on('play', b, () => fill(b, icon(isPlaying(src) ? 'square' : 'audio-lines', 17), isPlaying(src) ? L('Stop') : L('Voice sample')));
    const lora = model(vox ? 'voxlora' : 'lora');
    fill(sample, b, !edge && btn(lora ? L('LoRA · %@', lora.title) : L('LoRA'), 'sliders-horizontal', e => loraMenu(e.currentTarget)));
  };
  function voiceHint(v) {
    const lang = v.language ? langName(v.language) : '', to = spoken(), base = lang ? L('%@ sample · %@', clock(v.seconds), lang) : L('%@ sample', clock(v.seconds));
    if (engine() === 'voxcpm2' || !v.language) return base;
    if (to !== v.language && st.adaptAccent) return v.adapted.includes(to) ? L('%@ sample → %@ without its accent', lang, langName(to)) : L('%@ sample → %@: the accent is removed on the first run (about a minute)', lang, langName(to));
    return base;
  }
  function edgeSelect() {
    if (!st.edgeConsent) return btn(L('Allow Edge TTS…'), 'globe', allowEdge);
    const el = select([['', L('Loading…')]], '', v => set({ edgeVoice: v }).then(refreshVoice), { style: 'width: min(340px, 44vw)', 'aria-label': L('Voice') });
    (edgeVoices ? Promise.resolve(edgeVoices) : call('edge.voices')).then(list => {
      edgeVoices = list;
      const want = spoken(), groups = {};
      for (const v of list) (groups[v.Locale.split('-')[0]] ??= []).push([v.ShortName, v.ShortName.split('-').slice(2).join('-').replace('Neural', '') + ' · ' + v.Locale]);
      const order = Object.keys(groups).sort((a, b) => (b === want) - (a === want) || langName(a).localeCompare(langName(b)));
      fill(el, order.map(g => h('optgroup', { label: langName(g) }, groups[g].map(o => h('option', { value: o[0] }, o[1])))));
      if (!list.some(v => v.ShortName === st.edgeVoice)) set({ edgeVoice: groups[order[0]][0][0] });
      el.value = st.edgeVoice;
    }).catch(e => { fill(el, h('option', { value: '' }, L('Not available'))); toast(e.message, true); });
    return el;
  }
  async function allowEdge() {
    if (await confirm(L('Allow Edge TTS?'), L('The text you want to hear is sent to Microsoft speech servers. Nothing else leaves this computer. You can take it back on the Data & Privacy page.'), L('Allow'))) {
      await set({ edgeConsent: true });
      refreshAll();
    }
  }
  function loraMenu(b) {
    const vox = engine() === 'voxcpm2', kind = vox ? 'voxlora' : 'lora', cur = S.models.chosen[kind];
    menu(b, [div('pad', p('muted small', vox ? L('A LoRA teaches VoxCPM2 one voice or manner. Train your own on the Training page.') : L('Applied on top of the speech synthesis model. The selected adapter is downloaded automatically.'))),
      [L('No LoRA'), cur ? null : 'check', () => act('models.use', { kind, id: '' })],
      ...S.models.items.filter(m => m.kind === kind && m.path).map(m => [m.title, cur === m.id ? 'check' : null, () => act('models.use', { kind, id: m.id })]), null,
      ...(vox ? [[L('Train a voice…'), 'graduation-cap', () => nav('training')]] : [div('pad', check(L('Remove the sample’s accent in other languages'), st.adaptAccent, v => set({ adaptAccent: v }).then(refreshVoice)))]),
      [L('Add LoRA…'), 'plus', () => nav('models')]]);
  }

  // ---------------------------------------------------------------- text
  const count = h('span.muted.small.right.num'), lang = div(), note = p('small warn');
  const ta = h('textarea.big', { value: draft, placeholder: L('Type or paste text to speak…'), spellcheck: false, 'aria-label': L('Text'), oninput: () => { draft = ta.value; localStorage.setItem('text', draft); refreshText(); } });
  ta.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); speak(); }
    if ((e.ctrlKey || e.metaKey) && e.code === 'Quote') { e.preventDefault(); stress(); }
  });
  const insert = (text, from = ta.selectionStart, to = ta.selectionEnd) => { ta.setRangeText(text, from, to, 'end'); ta.dispatchEvent(new Event('input')); ta.focus(); };
  function stress() {
    let i = ta.selectionStart;
    const t = ta.value;
    if (ta.selectionEnd === i || !VOWELS.test(t[i] || '')) i = t[i - 1] === STRESS ? i - 2 : i - 1;
    if (!VOWELS.test(t[i] || '')) return toast(L('Select a vowel (or put the cursor right after it) to mark the stress'));
    if (t[i + 1] === STRESS) insert('', i + 1, i + 2);
    else { insert(STRESS, i + 1, i + 1); if (!st.improve) toast(L('Stress marked. It counts only with Auto-improve on, which picks the take that stresses it — the model itself ignores marks')); }
  }
  let shown = '';
  const refreshText = () => {
    const n = draft.trim().length, secs = draft.replace(/\s+/g, ' ').length / 14.5;
    count.textContent = n ? L('%lu chars · about %@ of speech', n, clock(Math.max(1, secs))) : '';
    const now = spoken();
    if (shown !== now + st.language) {
      shown = now + st.language;
      fill(lang, select(langOptions(draft.trim() ? L('Auto · %@', langName(now)) : L('Auto-detect')), st.language, v => set({ language: v }).then(() => { shown = ''; refreshText(); }),
        { style: 'width: 200px', title: L('Speech language. Auto-detect recognizes it from the text.'), 'aria-label': L('Language') }));
      if (voice()) hint.textContent = engine() === 'edge' ? hint.textContent : voiceHint(voice());
    }
    note.textContent = engine() === 'voxcpm2' && draft.trim() && !S.voxLanguages.includes(now) ? L('VoxCPM2 was not taught %@: it will sound wrong. OmniVoice speaks it well.', langName(now)) : '';
    note.style.display = note.textContent ? '' : 'none';
  };
  const sw = toggle(st.improve, v => set({ improve: v }).then(refreshImprove), L('Auto-improve')), improveSub = p('muted small');
  const refreshImprove = () => { improveSub.textContent = !model('asr') ? L('needs Whisper: download it on the Models page') : st.improve ? L('%ld takes per phrase, best kept', st.improveAttempts) : L('checks every phrase'); };
  const speakBtn = btn('', 'play', () => active(job) ? act('jobs.stop', { id: job.id }) : speak(), 'cta big fill');
  const line = progressLine(() => job), result = div('col');
  const refreshBusy = () => fill(speakBtn, icon(active(job) ? 'square' : 'play', 16), active(job) ? L('Stop') : L('Speak'));

  async function speak(text = draft, improve) {
    stopSound();
    length = text.length;
    const id = await act('synth.speak', { text, voice: engine() === 'edge' ? null : st.voiceId && voice() ? st.voiceId : null, language: spoken(), improve });
    if (!id) return;
    const j = await done(id), r = j.result;
    if (j.state === 'failed') { fill(result, p('err sel', L(j.error))); return; }
    if (j.state !== 'done') return;
    last = S.history.find(g => g.path === r.path) || r;
    if (r.exportError) toast(r.exportError, true);
    if (st.autoplay && !Live.end(id)) play(fileURL(r.path));
    refreshResult();
  }
  function refreshResult() {
    if (last && !S.history.some(g => g.path === last.path)) last = null;
    if (!last) return fill(result);
    const g = S.history.find(x => x.path === last.path);
    fill(result, hr(), div('row nowrap', playBtn(fileURL(g.path)), h('div.grow', null, wave(fileURL(g.path), { cls: 'thin' })), h('span.muted.num.small', null, clock(g.seconds))),
      div('row', h('span.muted.small', null, facts(g)), h('span.right'), !g.voiceId && g.engine === 'voxcpm2' && btn(L('Save as voice…'), 'user-round', () => keepVoice(g), 'sm cta'), ...takeButtons(g)),
      g.problems.length ? p('small warn', L('Unclear: %@', g.problems.map(x => x.text).join(' · '))) : null);
  }
  const hr = () => h('hr');

  const textCard = card(null, null, null, ta,
    div('row', btn(L('Stress ´'), null, stress, '', L("Mark the stress on the selected vowel (or the one before the cursor): виши́вка. Press again to remove it. Shortcut ⌘'. The mark steers Auto-improve: of the takes of that phrase, the one that stresses this syllable wins. It is not sent to the model — marks make Ukrainian sound Russian.")),
      btn(L('Sound'), 'smile', e => menu(e.currentTarget, SOUNDS.map(([t, tag]) => [L(t), null, () => insert('[' + tag + '] ')])), '', L('Insert a sound: laughter, sigh, surprise…')), count),
    note, hr(),
    div('row', lang, div('row nowrap', sw, h('span.accent', null, icon('sparkles', 20)), div('col', h('b', null, L('Auto-improve')), improveSub)), h('span.grow'),
      btn('', 'list', batch, '', L('Speak many texts from a file or a list, with one voice and preset')), speakBtn), line, result);

  // ---------------------------------------------------------------- settings of the take
  const body = div('col'), moodName = h('span.accent.b');
  body.style.gap = '16px';
  let sliders = {};
  const refreshMood = () => {
    const m = st.styleMood, own = voice()?.moods[m];
    moodName.textContent = !MOOD[m] ? L('Custom') : own ? L('%@ · own sample', L(MOOD[m][0])) : L(MOOD[m][0]);
    moodSeg?.set(m);
    for (const k in sliders) sliders[k].set(st['style' + k]);
  };
  let moodSeg;
  const style = (k, min, max, step, fmt, tip, label = k) => (sliders[k] = slider(L(label), { min, max, step, value: st['style' + k], fmt, tip: L(tip), def: k === 'Pauses' ? 1 : 0 }, v => set({ ['style' + k]: v, styleMood: k === 'Volume' ? st.styleMood : 'custom' }).then(refreshMood)));
  const signed = v => v > 0 ? '+' + +v.toFixed(2) : String(+v.toFixed(2));

  function refreshSettings() {
    const vox = engine() === 'voxcpm2', edge = engine() === 'edge', v = voice();
    sliders = {};
    const parts = [div('col', h('label.f', null, L('Engine')), seg([['omnivoice', L('OmniVoice')], ['voxcpm2', L('VoxCPM2')], ['edge', L('Edge TTS (online)')]], engine(), async e => { await set({ engine: e }); refreshAll(); }),
      p('muted small', vox ? L('Says it the way you describe, invents voices, 48 kHz. 30 languages, needs a graphics card.') : edge ? L('Microsoft’s ready-made voices. The text goes to their servers.') : L('Clones a voice and speaks 600+ languages.')))];
    if (vox && !model('voxcpm2')) parts.push(missing('voxcpm2'));
    if (engine() === 'omnivoice' && !model('omnivoice')) parts.push(missing('omnivoice'));
    if (vox) parts.push(v ? voxClone(v) : voxDesign());
    if (!edge) {
      moodSeg = seg(Object.entries(MOOD).map(([k, [t, ic]]) => [k, '', ic, L(t)]), st.styleMood, async m => { await act('settings.mood', { mood: m }); refreshMood(); }, 'icons');
      if (!(vox && v && st.voxMode === 'ultimate' && !Object.keys(v.moods).length)) parts.push(div('col', h('label.f', null, L('Mood')), div('row', moodSeg, moodName)));
      const grid = h('div.cols.wide', null, style('Intonation', -1, 1, 0.05, signed, 'Flat ↔ lively: narrows or widens the pitch melody of the voice.'), style('Tone', -1, 1, 0.05, signed, 'Warm ↔ bright: more body or more clarity in the timbre.'),
        style('Energy', -1, 1, 0.05, signed, 'Relaxed ↔ energetic: pace, pauses, melody, presence and dynamics together.'), style('Pauses', 0.3, 3, 0.05, x => x.toFixed(2) + '×', 'Pauses between sentences and paragraphs.'),
        style('Pitch', -6, 6, 0.5, x => signed(x) + (S.language === 'ru' ? ' пт' : ' st'), 'Deeper ↔ higher voice, in semitones. The timbre moves with it: lower is bigger and darker, higher is lighter.'), style('Volume', -12, 12, 1, x => signed(x) + ' ' + L('dB'), 'Loudness of the finished recording.'),
        slider(L('Speed'), { min: 0.5, max: 2, step: 0.05, value: st.speed, fmt: x => x.toFixed(2) + '×', tip: L('1.0 is the natural pace as judged by the model.'), def: 1 }, x => set({ speed: x })),
        vox && slider(L('Closeness'), { min: 1, max: 4, step: 0.1, value: st.voxCfg, tip: L('Higher keeps closer to the description and the sample, lower gives freer, more varied speech. 2 is standard.'), def: 2 }, x => set({ voxCfg: x })));
      parts.push(grid);
    }
    const quality = !edge && div('col', h('label.f', null, L('Quality')), vox
      ? seg([[6, L('Fast')], [10, L('Standard')], [20, L('Maximum')]], st.voxSteps, x => set({ voxSteps: x }))
      : seg([[16, L('Fast'), null, L('Decoding steps: 16 / 32 / 64')], [32, L('Standard')], [64, L('Maximum')]], st.numStep, x => set({ numStep: x })));
    parts.push(div('row', quality, presets(), formatBox(), btn(L('Reset'), 'undo-2', async () => { await act('settings.mood', { mood: 'neutral' }); await set({ styleVolume: 0, speed: 1, chain: [], preset: '', voxCfg: 2 }); refreshSettings(); }, '', L('Reset the voice style'))));
    for (const el of parts[parts.length - 1].children) el.style.alignSelf = 'flex-end';
    if (vox) parts.push(check(L('Play while it is still speaking'), st.voxLive, x => set({ voxLive: x }), L('Playing starts as soon as there is enough sound not to stutter. The style sliders and effects are heard in the finished recording.')));
    if (engine() === 'omnivoice' && !v) parts.push(designTags());
    parts.push(hr(), effectsEditor(st.chain, c => set({ chain: c, preset: '' })));
    fill(body, parts);
    refreshMood();
  }
  const missing = kind => div('row', icon('triangle-alert', 18), h('span.grow.warn', null, kind === 'voxcpm2' ? L('VoxCPM2 is not downloaded yet (5 GB).') : L('The OmniVoice model isn’t downloaded.')), btn(L('Open Models'), 'package', () => nav('models'), 'sm'));
  const chips = (list, input) => div('row', ...list.map(t => h('button.chip', { type: 'button', onclick: () => { input.value = t; input.dispatchEvent(new Event('change')); } }, L(t))));
  function voxClone() {
    const input = h('input', { type: 'text', value: st.voxInstruction, maxLength: 300, placeholder: L('For example: whispering, slowly, a little sad'), onchange: () => set({ voxInstruction: input.value }) });
    const how = div('col', input, chips(HOW, input), p('muted small', L('In English or Chinese, in your own words: the mood, the pace, the manner. The timbre stays yours.')));
    const show = () => { how.style.display = st.voxMode === 'ultimate' ? 'none' : ''; exact.style.display = st.voxMode === 'ultimate' ? '' : 'none'; };
    const exact = p('muted small', L('The model goes on from your sample as if the same person kept talking: the closest copy of the voice, its breath and manner. The mood is that of the sample.'));
    const el = div('col', h('label.f', null, L('How to say it')), seg([['clone', L('In my words'), 'message-square-text'], ['ultimate', L('Exact copy'), 'copy-plus']], st.voxMode, async m => { await set({ voxMode: m }); refreshSettings(); }), how, exact);
    show();
    return el;
  }
  function voxDesign() {
    const input = h('textarea', { rows: 2, value: st.voxDesign, maxLength: 500, placeholder: L('For example: an elderly man, deep hoarse voice, speaks slowly and ironically'), onchange: () => set({ voxDesign: input.value }) });
    return div('col', h('label.f', null, L('Describe the voice')), input, chips(WHO, input), p('muted small', L('In English or Chinese: gender, age, timbre, mood, pace. Every new take is another person; when you like one, save it as a voice.')));
  }
  function designTags() {
    const one = (key, label, list) => select([['', L(label)], ...list.map(([v, t]) => [v, L(t)])], st[key], v => set({ [key]: v }), { 'aria-label': L(label) });
    return div('col', h('label.f', { title: L('What the model’s own voice sounds like (voice design). Cloned voices follow their sample instead.') }, L('Model’s voice')), div('row',
      one('designGender', 'Any gender', [['male', 'Male'], ['female', 'Female']]),
      one('designAge', 'Any age', [['child', 'Child'], ['teenager', 'Teenager'], ['young adult', 'Young adult'], ['middle-aged', 'Middle-aged'], ['elderly', 'Elderly']]),
      one('designPitch', 'Any pitch', [['very low pitch', 'Very low'], ['low pitch', 'Low'], ['moderate pitch', 'Medium'], ['high pitch', 'High'], ['very high pitch', 'Very high']]),
      one('designAccent', 'No accent', ['American', 'British', 'Australian', 'Canadian', 'Indian', 'Chinese', 'Korean', 'Japanese', 'Portuguese', 'Russian'].map(a => [a.toLowerCase() + ' accent', a])),
      check(L('Whisper'), st.designWhisper, v => set({ designWhisper: v }))));
  }
  function presets() {
    const current = () => ({ style: Object.fromEntries(['Intonation', 'Energy', 'Pitch', 'Tone', 'Pauses', 'Volume'].map(k => [k.toLowerCase(), st['style' + k]])), chain: st.chain.filter(c => c.on !== false).map(({ type, params }) => ({ type, params })) });
    const use = async name => {
      const pr = S.presets.find(x => x.name === name), v = { preset: name };
      if (pr) {
        for (const [k, x] of Object.entries(pr.style || {})) { const key = 'style' + k[0].toUpperCase() + k.slice(1); if (key in st && typeof x === 'number') v[key] = x; }
        Object.assign(v, { styleMood: 'custom', chain: pr.chain || [] });
      }
      await set(v);
      refreshSettings();
    };
    const cur = S.presets.some(x => x.name === st.preset) ? st.preset : '';
    return div('col', h('label.f', { title: L('Keeps the voice style, the file format and the effects chain.') }, L('Preset')), div('row nowrap', select([['', L('No preset')], ...S.presets.map(x => [x.name, x.name])], cur, use, { 'aria-label': L('Preset'), style: 'width: 170px' }),
      btn('', 'chevron-down', e => menu(e.currentTarget, [
        [L('Save current as preset…'), 'save', async () => { const n = await ask(L('Save the current settings as a preset'), cur); if (n) { await act('presets.save', { name: n, preset: current() }); await set({ preset: n }); refreshSettings(); } }],
        [L('Delete…'), 'trash-2', async () => { if (await confirm(L('Delete the preset “%@”?', cur), L('The voice style and the effects stay as they are now.'), L('Delete'), true)) { await act('presets.delete', { name: cur }); await set({ preset: '' }); refreshSettings(); } }, !cur],
        [L('Import…'), 'import', async () => { const [f] = await pick({ types: ['.json'] }); const r = f && await act('presets.import', { path: f }); if (r) use(r.name); }],
        [L('Export…'), 'external-link', async () => { const f = await act('presets.file', { name: cur }); if (f) saveAs(f); }, !cur]]), '', L('Preset actions'))));
  }
  const formatBox = () => div('col', h('label.f', { title: L('New recordings are kept as WAV, and a copy in this format is saved next to each one. Greyed formats need ffmpeg.') }, L('File format')),
    select([['wav', 'WAV'], ['mp3', 'MP3', !S.ffmpeg], ['m4a', 'M4A (AAC)', !S.ffmpeg], ['flac', 'FLAC', !S.ffmpeg], ['alac', 'ALAC', !S.ffmpeg], ['ogg', 'OGG', !S.ffmpeg]], st.exportFormat, v => set({ exportFormat: v }), { 'aria-label': L('File format') }));

  // ---------------------------------------------------------------- finished recordings
  const takes = div('list'), takesTitle = L('Recent takes');
  const refreshTakes = () => fill(takes, S.history.length ? S.history.slice(0, 40).map(g => div('item', playBtn(fileURL(g.path)), h('div.grow', null, h('div.ell.sel', { title: g.text }, g.text),
    p('muted small ell', [g.voice || (g.engine === 'voxcpm2' ? L('Described voice') : L('Model’s own voice')), clock(g.seconds), new Date(g.date).toLocaleString(S.language, { dateStyle: 'medium', timeStyle: 'short' })].join(' · ') + extra(g))), ...takeButtons(g)))
    : div('empty', h('b', null, L('No recordings yet')), p('', L('Finished recordings appear here. WAV files are saved to Music → %@.', "Clone'n'Speak"))));
  const extra = g => (g.likeness != null ? ' · ' + L('voice %.0f%%', g.likeness * 100) : '') + (g.clarity != null ? L(' · clarity %.0f%%', g.clarity * 100) : '') + (g.engine === 'voxcpm2' ? ' · VoxCPM2' : g.engine === 'edge' ? ' · Edge' : '');
  const facts = g => L('Done: %@ of audio in %.0f s', clock(g.seconds), g.elapsed || 0) + (g.likeness != null ? L(' · voice likeness %.0f%%', g.likeness * 100) : '') + (g.clarity != null ? L(' · clarity %.0f%%', g.clarity * 100) : '');
  const takeButtons = g => [btn('', 'captions', () => subtitles(g), 'sm' + (g.srt ? ' accent' : ''), g.srt ? L('Subtitles are ready') : L('Subtitles with the time of every word')),
    btn('', 'download', () => saveAs(g.exported || g.path), 'sm', L('Save as…')),
    btn('', 'folder', () => act('reveal', { path: g.exported || g.path }), 'sm', L('Show in Finder')),
    btn('', 'chevron-down', e => menu(e.currentTarget, [
      [L('Put the text back'), 'pencil-line', () => { draft = ta.value = g.text; refreshText(); ta.focus(); root.parentElement.scrollTo(0, 0); }],
      [L('Re-speak with auto-improve'), 'sparkles', () => { if (g.voiceId) set({ voiceId: g.voiceId }); speak(g.text, true); }, !model('asr')],
      [L('Save as voice…'), 'user-round', () => keepVoice(g)],
      [L('Delete'), 'trash-2', () => act('history.remove', { path: g.path })]]), 'sm', L('More'))];
  async function keepVoice(g) {
    const n = await ask(L('Name of the new voice'), '');
    if (!n) return;
    const id = await act('voices.from_take', { path: g.path, name: n, text: g.text, language: g.language || null, design: g.instruction || null });
    if (id) { await set({ voiceId: id, voxMode: 'clone' }); toast(L('The voice “%@” is saved: it now speaks any text.', n)); refreshAll(); }
  }
  async function subtitles(g) {
    if (!g.srt) {
      toast(L('Listening for the subtitles…'));
      const r = await task('history.subtitles', { path: g.path });
      if (!r) return;
      g = { ...g, srt: r.srt };
    }
    const text = await (await fetch(fileURL(g.srt, Date.now()))).text(), base = g.srt.slice(0, -4);
    dialog(L('Subtitles'), [h('pre.log', null, text), p('muted small', L('SRT and VTT are for video editors and players; JSON holds the time of every word.'))],
      [[L('Copy'), () => { copyText(text); return false; }], ['VTT…', () => { saveAs(base + '.vtt'); return false; }], ['JSON…', () => { saveAs(base + '.words.json'); return false; }], ['SRT…', () => { saveAs(g.srt); return false; }, 'cta'], [L('Close'), null]], true);
  }

  function batch() {
    const cfg = { out_dir: '', path: null, text: '', skip: true };
    const text = h('textarea', { rows: 6, placeholder: L('Text to speak'), oninput: () => { cfg.text = text.value; cfg.path = null; file.textContent = ''; } });
    const file = h('span.muted.small.ell'), out = h('span.muted.small.ell'), status = p('muted small');
    let id = null;
    const line = progressLine(() => S.jobs.find(j => j.id === id));
    line.style.display = 'none';
    dialog(L('Batch speech'), [p('muted', L('Turn a text file or pasted text into many audio files at once: one file per line, paragraph or subtitle, all in the same voice.')),
      div('row', btn(L('Text, Markdown or SRT file (or paste text below)'), 'file-text', async () => { const [f] = await pick({ types: ['.txt', '.md', '.srt'] }); if (f) { cfg.path = f; file.textContent = f.split(/[\\/]/).pop(); if (/\.srt$/i.test(f)) { mode.value = 'srt'; } } }, 'sm'), file), text,
      field(L('Split by'), mode),
      div('row', btn(L('Output folder'), 'folder', async () => { const [d] = await pick({ directory: true }); if (d) { cfg.out_dir = d; out.textContent = d; } }, 'sm'), out),
      check(L('Skip files that already exist'), true, v => { cfg.skip = v; }), p('muted small', L('Voice') + ': ' + (voice()?.name || L('Model’s own voice')) + ' · ' + L('File format') + ': ' + st.exportFormat.toUpperCase()), line, status],
      [[L('Close'), null], [L('Start'), async () => {
        id = await act('batch.start', { ...cfg, mode: mode.value, voice: voice()?.id || null, language: st.language === 'auto' ? detect(cfg.text) || (cfg.path ? null : S.language) : st.language, fmt: st.exportFormat });
        if (id) { line.style.display = ''; const j = await done(id), r = j.result || {}; status.textContent = j.state === 'done' ? L('Done: %ld files', r.done) + (r.failed ? L(', %ld failed (see the log)', r.failed) : '') + (r.skipped ? L(', %ld skipped', r.skipped) : '') : L(j.error || 'Stopped'); }
        return false;
      }, 'cta']], true);
  }
  const mode = select([['lines', L('Each line')], ['paragraphs', L('Each paragraph')], ['srt', L('Each subtitle (SRT)')], ['whole', L('Everything in one file')]], 'lines', () => {});

  const refreshAll = () => { shown = ''; refreshVoice(); refreshText(); refreshImprove(); refreshSettings(); };
  fill(root, top, textCard, card('sliders-horizontal', L('Settings'), null, body), card('history', takesTitle, btn(L('Open folder'), 'folder', () => act('reveal', { path: S.outputs }), 'sm'), takes));
  job = S.jobs.find(j => j.kind === 'synth' && j.origin === 'app' && active(j)) || null;
  if (last == null && S.history[0]) last = S.history[0];
  refreshAll(); refreshTakes(); refreshResult(); refreshBusy();
  on('voices models', root, refreshAll);
  on('presets', root, refreshSettings);
  on('history', root, () => { refreshTakes(); refreshResult(); });
  on('job', root, j => {
    if (j?.kind === 'synth' && j.origin === 'app' && (active(j) || j.id === job?.id)) { const was = active(job); job = j; if (was !== active(j)) { refreshBusy(); if (active(j)) fill(result); } }
  });
  on('chunk', root, c => { if (S.settings.autoplay) Live.push(c, length / 13); });
  return root;
}
