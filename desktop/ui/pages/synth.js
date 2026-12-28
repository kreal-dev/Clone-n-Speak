// Speech: the voice on top, the text, Speak; everything that shapes the take in one Settings card below.
import { AUDIO, L, Live, MOOD, S, act, active, audio, avatar, badge, btn, call, card, check, clock, copyText, detect, dialog, div, done, field, fill, h, icon, isPlaying, langName, langOptions, spokenLang, menu,
  gb, model, nav, on, askRam, fits, languagesBtn, ramTotal, p, pick, play, playBtn, progressLine, saveAs, seg, select, set, slider, stopSound, task, toast, toggle, ask, confirm, fileURL, wave, PAUSE, EMOTION, dragName } from '../core.js';
import { effectsEditor } from '../effects.js';
import { downloading } from './models.js';
import { engine as engineOf, installLine, installing, ready } from '../gate.js';

let draft = localStorage.getItem('text') || '', length = 0, job = null, last = null, edgeVoices = null, cardsBox = null;

/** Another page hands over a text to speak. */
export function openText(text) {
  draft = text;
  localStorage.setItem('text', draft);
  location.hash = 'synth';
}
export let commands = null;   // what the keyboard can ask of the page on screen
let wanted = 40, older = [], opened = null;   // history: takes asked for, those past the first 40, the take with its own player
const STRESS = '\u0301', VOWELS = /[аеєиіїоуюяыэё]/i;
const EMOTIONS = [['Anger', 'angry'], ['Joy', 'happy'], ['Sadness', 'sad'], ['Fear', 'scared'], ['Surprise', 'surprised'], ['Sarcasm', 'sarcastic'], ['Tenderness', 'tender'],
  ['Delight', 'excited'], ['Irritation', 'irritated'], ['Seriousness', 'serious'], ['Tiredness', 'tired'], ['Whisper', 'whisper'], ['As usual', 'neutral']];
const SOUNDS = [['Laughter', 'laughter'], ['Sigh', 'sigh'], ['Surprise: “Ah!”', 'surprise-ah'], ['Surprise: “Oh!”', 'surprise-oh'], ['Surprise: “Wow!”', 'surprise-wa'], ['Surprise: “Yo!”', 'surprise-yo'],
  ['Question: “Ah?”', 'question-ah'], ['Question: “Oh?”', 'question-oh'], ['Question: “Eh?”', 'question-ei'], ['Question: “Yi?”', 'question-yi'], ['Question: “Huh?” (English)', 'question-en'],
  ['Agreement: “Uh-huh” (English)', 'confirmation-en'], ['Displeasure: “Hmm…”', 'dissatisfaction-hnn']];
const HOW = ['Whispering, very quietly', 'Slowly, with long pauses', 'Fast and excited', 'Laughing', 'Tired and sleepy', 'Angry, raised voice', 'Like a news anchor', 'Like a fairy tale for children'];
const WHO = ['A young woman, soft and gentle voice', 'An elderly man, deep hoarse voice, slow', 'A cheerful girl, bright high voice', 'A confident male announcer, low velvety voice', 'A tired detective, dry ironic tone',
  'A kind grandmother telling a fairy tale'];

const NARRATED = ['en', 'de', 'es', 'fr', 'it', 'pt', 'pl', 'nl', 'cs', 'ru', 'uk'];   // VoxCPM2 speaks through a shipped narrator only

// ---------------------------------------------------------------- which model speaks the text's language
/** The models that know `lang`: downloaded first, then checked by us, enough memory, free for any use, our own order by ear, smaller. */
export function modelsFor(items, lang, ram) {
  return items.filter(m => m.family && m.languages?.includes(lang)).sort((a, b) => !!b.path - !!a.path || !!b.checked - !!a.checked
    || fits(b, ram) - fits(a, ram) || (a.commercial === false) - (b.commercial === false) || (a.rank || 0) - (b.rank || 0) || a.gb - b.gb);
}
/** The models to offer under a text, or null: when a downloaded one knows its language and so does the selected engine. */
export function modelOffer(items, lang, { engine, chosen, ram }) {
  if (!lang || engine === 'edge') return null;
  const own = new Set(items.filter(m => m.path).map(m => m.kind));   // a fine-tune added by hand serves its engine
  const list = modelsFor(items.map(m => m.family && m.family !== 'more' && !m.path && own.has(m.family) ? { ...m, path: true } : m), lang, ram);
  const used = items.find(m => m.family === engine && (engine !== 'more' || m.id === chosen));
  const knows = !!used?.languages.includes(lang);
  return !list.length || knows && list.some(m => m.path) ? null : list;
}

/** What the line under the voice says about a text in language `to`, as on the Mac (OVAccentLineFor). */
export function voiceLine(v, to, { engine, adapt, installed, direct }) {
  const from = v.language;
  if (!from || !to || (from === to && !v.accented)) return 'recorded';
  if (direct) return from === to ? 'recorded' : 'keeps';   // a mood's own recording, VoxCPM2's exact copy
  if (engine === 'omnivoice' && v.training?.[to]?.trained) return 'inVoice';
  if (!adapt) return from === to ? 'recorded' : 'off';
  return installed || (engine === 'voxcpm2' && !NARRATED.includes(to)) ? 'inVoice' : 'download';
}

const engine = () => S.settings.engine;
const voice = () => S.voices.find(v => v.id === S.settings.voiceId);
const spoken = () => S.settings.language !== 'auto' ? S.settings.language : detect(draft) || S.language;

export function page() {
  const root = div('page'), st = S.settings;

  // ---------------------------------------------------------------- voice
  const who = div('row nowrap'), hint = p('muted small'), offer = div('col'), accent = div(), sample = div('row');
  const top = div('row', who, h('span.grow'), sample);
  const refreshVoice = () => {
    const v = voice(), vox = engine() === 'voxcpm2', edge = engine() === 'edge';
    const none = vox ? L('New voice from a description') : L('No cloning (model’s own voice)');
    const pickVoice = edge ? edgeSelect() : select([['', none], ...S.voices.map(x => [x.id, x.ready || x.refText ? x.name : L('%@ (not ready)', x.name), !x.reference]), { group: '—', items: [['+', L('Clone new voice…')]] }],
      v ? v.id : '', async id => { if (id === '+') return nav('voices'); await set({ voiceId: id }); refreshAll(); }, { style: 'width: min(300px, 40vw)', 'aria-label': L('Voice') });
    fill(who, avatar(edge ? st.edgeVoice.split('-')[2] : v?.name ?? (vox ? '✦' : 'O'), true), h('div.col', { style: 'max-width: 440px' }, h('label.muted.small.b', null, L('Voice')), pickVoice, hint, accent, offer));
    refreshHint();
    const src = v?.reference && fileURL(v.reference, v.stamp);
    const b = src && !edge && btn(L('Voice sample'), 'audio-lines', () => play(src));
    if (b) on('play', b, () => fill(b, icon(isPlaying(src) ? 'square' : 'audio-lines', 17), isPlaying(src) ? L('Stop') : L('Voice sample')));
    const lora = model(vox ? 'voxlora' : 'lora');
    fill(sample, b, !edge && engine() !== 'more' && btn(lora ? L('LoRA · %@', lora.title) : L('LoRA'), 'sliders-horizontal', e => loraMenu(e.currentTarget)));
  };
  function refreshHint() {
    const v = voice(), vox = engine() === 'voxcpm2', edge = engine() === 'edge', to = draft.trim() || st.language !== 'auto' ? spoken() : '';
    const more = engine() === 'more', line = !edge && !more && v ? voiceLine(v, to, { engine: engine(), adapt: st.adaptAccent, installed: ready('seedvc'),
      direct: vox && st.voxMode === 'ultimate' }) : '';
    let text = edge ? L('Edge TTS (online)') : vox ? L('VoxCPM2 creates it from your words') : L('Built-in voice of the model');
    if (line) {
      const recorded = v.language ? L('Voice recorded in %@.', spokenLang(v.language)) : L('%@ recording', clock(v.seconds));
      text = line === 'recorded' ? recorded
        : line === 'inVoice' ? L('%@ This text will be spoken in %@ in your voice.', recorded, spokenLang(to))
        : line === 'off' ? L('%@ This text will be spoken in %@ in your voice, with your accent.', recorded, spokenLang(to))
        : line === 'keeps' ? L('%@ This text will be spoken in %@. The original accent stays in this mode.', recorded, spokenLang(to))
        : L('%@ This text will be spoken in %@. Until then the original accent stays.', recorded, spokenLang(to));
    }
    if (more) text = v ? (v.language ? L('Voice recorded in %@.', spokenLang(v.language)) : L('%@ recording', clock(v.seconds))) : L('Built-in voice of the model');
    hint.textContent = text;
    hint.className = line === 'download' ? 'small warn' : 'muted small';
    fill(offer, line === 'download' && downloadOffer());
    // the switch stands where it changes something: another language (or an accented sample), not learned by training
    const change = v && !edge && !more && to && ready('seedvc') && voiceLine(v, to, { engine: engine(), adapt: false, installed: true, direct: vox && st.voxMode === 'ultimate' });
    const narrated = !vox || NARRATED.includes(to);
    fill(accent, narrated && (change === 'off' || (change === 'recorded' && v.accented && v.language === to)) && Object.assign(check(L('Remove accent'), st.adaptAccent, x => set({ adaptAccent: x }).then(refreshHint)), { title:
      L('On: a native speaker reads the text and your voice is put on the reading. Off: your voice speaks the text itself, closer to you, with your accent.') }));
  }
  /** The download of Seed-VC right under the voice: the button, its progress, or why it can't be done. */
  function downloadOffer() {
    if (installing('seedvc')) return installLine('seedvc');
    if (st.offline) return p('small warn', L('Offline mode is on. Turn it off in Settings to download it.'));
    const last = S.jobs.filter(j => j.kind === 'install' && j.request === 'seedvc').sort((a, b) => b.created - a.created)[0];
    const size = engineOf('seedvc')?.bytes;
    return [last?.state === 'failed' && p('small warn', L('Couldn’t download: %@', last.error)),
      div('row', btn(L('Download (%@)', size ? gb(size) : '2.7 ' + L('GB')), 'download', () => act('engines.install', { id: 'seedvc' }), 'sm'))];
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
      ...(vox ? [[L('Train a voice…'), 'graduation-cap', () => nav('training')]] : []),
      [L('Add LoRA…'), 'plus', () => nav('models')]]);
  }

  // ---------------------------------------------------------------- text
  const count = h('span.muted.small.right.num'), lang = div(), note = p('small warn');
  const ta = h('textarea.big', { value: draft, placeholder: L('Type or paste text to speak…'), spellcheck: false, 'aria-label': L('Text'), oninput: () => { draft = ta.value; localStorage.setItem('text', draft); refreshText(); } });
  ta.addEventListener('keydown', e => {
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
  const offered = div('col');
  let offerSig = '';
  /** “The text is in Russian. What should speak it?” */
  function refreshOffer() {
    const lang = !draft.trim() ? null : st.language !== 'auto' ? st.language : detect(draft);
    const list = modelOffer(S.models.items, lang, { engine: engine(), chosen: S.models.chosen.more, ram: ramTotal() });
    const going = (list || []).filter(m => S.jobs.some(j => j.kind === 'download' && j.title === m.id && active(j)));
    const now = JSON.stringify([lang, list?.map(m => [m.id, !!m.path, m.offline]), going.map(m => m.id)]);
    if (now === offerSig) return;
    offerSig = now;
    offered.style.display = list ? '' : 'none';
    if (!list) return fill(offered);
    const name = langName(lang), low = name.toLowerCase();
    const said = S.language !== 'ru' ? L('The text is in %@. What should speak it?', name) : L('The text is in %@. What should speak it?', low.endsWith('кий') ? low.slice(0, -2) + 'ом' : `языке «${low}»`);
    const item = m => [div('col offer', h('b', null, [m.title, m.path ? L('Switch') : m.gb + ' ' + L('GB')].join(' · ')), h('span.small', null, L(m.strong)),
      m.emotion && h('span.muted.small', null, L(m.emotion)), m.offline && h('span.small.warn', null, L('The model is on %@, which is not connected.', m.offline))), null, () => useModel(m)];
    fill(offered, div('row', h('span.grow', null, said), btn(L('Choose a model ▾'), null, e => menu(e.currentTarget, list.map(item)), 'sm')), ...going.map(m => downloading(m.id)));
  }
  async function useModel(m) {
    if (!m.path) {
      if (await act('models.download', { id: m.id }) === undefined) return;
      await act('models.use', { kind: m.family, id: m.id });
    } else if (m.family === 'more') await act('models.use', { kind: 'more', id: m.id });
    await set({ engine: m.family });
    refreshAll();
  }

  let shown = '';
  const refreshText = () => {
    const said = draft.replace(PAUSE, ' ').replace(EMOTION, ' ').replace(/\s+/g, ' ').trim(), n = said.length;
    const quiet = [...draft.matchAll(PAUSE)].reduce((sum, m) => sum + Math.min(10, Math.max(0.1, m[1] ? parseFloat(m[1].replace(',', '.')) : 1)), 0), secs = n / 14.5 + quiet;
    count.textContent = n ? L('%lu chars · about %@ of speech', n, clock(Math.max(1, secs))) : '';
    const now = spoken();
    if (shown !== now + st.language) {
      shown = now + st.language;
      fill(lang, select(langOptions(draft.trim() ? L('Auto · %@', langName(now)) : L('Auto-detect')), st.language, v => set({ language: v }).then(() => { shown = ''; refreshText(); }),
        { style: 'width: 200px', title: L('Speech language. Auto-detect recognizes it from the text.'), 'aria-label': L('Language') }));
    }
    refreshHint();
    refreshOffer();
    note.textContent = engine() === 'voxcpm2' && draft.trim() && !S.voxLanguages.includes(now) ? L('VoxCPM2 was not taught %@: it will sound wrong. OmniVoice speaks it well.', langName(now)) : '';
    note.style.display = note.textContent ? '' : 'none';
  };
  const sw = toggle(st.improve, v => set({ improve: v }).then(refreshImprove), L('Auto-improve')), improveSub = p('muted small');
  const refreshImprove = () => { improveSub.textContent = engine() === 'more' ? L('not used with this model') : !model('asr') ? L('needs Whisper: download it on the Models page') : st.improve ? L('%ld takes per phrase, best kept', st.improveAttempts) : L('checks every phrase'); };
  const tail = () => !active(job) && Live.playing();   // a finished live take is still sounding: the button stops it
  const speakBtn = btn('', 'play', () => active(job) ? act('jobs.stop', { id: job.id }) : tail() ? (stopSound(), refreshBusy()) : speak(), 'cta big fill');
  const line = progressLine(() => job), result = div('col');
  const refreshBusy = () => { const stop = active(job) || tail(); fill(speakBtn, icon(stop ? 'square' : 'play', 16), stop ? L('Stop') : L('Speak')); speakBtn.title = stop ? 'Ctrl+.' : 'Ctrl+Enter'; };
  const watchTail = () => { refreshBusy(); if (tail()) setTimeout(watchTail, 300); };

  async function speak(text = draft, improve) {
    stopSound();
    length = text.length;
    const id = await act('synth.speak', { engine: engine(), text, voice: engine() === 'edge' ? null : st.voiceId && voice() ? st.voiceId : null, language: spoken(), improve });
    if (!id) return;
    const j = await done(id), r = j.result;
    if (j.state === 'failed') { fill(result, p('err sel', L(j.error))); return; }
    if (j.state !== 'done') return;
    last = S.history.find(g => g.path === r.path) || r;
    if (r.exportError) toast(r.exportError, true);
    if (r.notice) toast(L(r.notice), true);
    if (st.autoplay && !Live.end(id)) play(fileURL(r.path));
    watchTail();
    refreshResult();
  }
  function refreshResult() {
    if (last && !S.history.some(g => g.path === last.path)) last = null;
    if (!last) return fill(result);
    const g = S.history.find(x => x.path === last.path);
    fill(result, hr(), takeBar(g),
      dragOut(div('row', h('span.muted.small', { title: L('Drag to a folder or another app') }, facts(g)), h('span.right'), !g.voiceId && g.engine === 'voxcpm2' && btn(L('Save as voice…'), 'user-round', () => keepVoice(g), 'sm cta'), ...takeButtons(g, true)), g, () => g.dry && audio.getAttribute('src') === fileURL(g.dry) ? g.dry : g.exported || g.path),
      g.problems.length ? p('small warn', L('Unclear: %@', g.problems.map(x => x.text).join(' · '))) : null);
  }
  const hr = () => h('hr');
  // the Mac's player bar: play, scrub, time and, for a take with effects or a changed voice, Original | Result
  function takeBar(g) {
    const srcs = { result: fileURL(g.path), original: g.dry ? fileURL(g.dry) : null };
    let side = g.dry && audio.getAttribute('src') === srcs.original ? 'original' : 'result', shownSide;
    const src = () => srcs[side], holder = div('grow'), time = h('span.muted.num.small');
    const ab = g.dry && seg([['original', L('Original')], ['result', L('Result')]], side, s => {
      const old = src(), loaded = audio.getAttribute('src') === old, at = loaded ? audio.currentTime : 0, was = isPlaying(old);
      side = s;
      if (loaded) { play(src(), at); if (!was) audio.pause(); }   // the same second of the other file
      update();
    });
    const update = () => {
      const now = audio.getAttribute('src');
      if (g.dry && (now === srcs.original || now === srcs.result)) side = now === srcs.original ? 'original' : 'result';
      if (shownSide !== side) { shownSide = side; ab?.set(side); fill(holder, wave(src(), { cls: 'thin' })); }
      time.textContent = audio.getAttribute('src') === src() ? clock(audio.currentTime) + ' / ' + clock(audio.duration || g.seconds) : clock(g.seconds);
    };
    const el = div('row nowrap', playBtn(src), holder, time, ab);
    update();
    on('play', el, update);
    return el;
  }

  const textCard = card(null, null, null, ta, offered,
    div('row', btn(L('Stress ´'), null, stress, '', L("Mark the stress on the selected vowel (or the one before the cursor): виши́вка. Press again to remove it. Shortcut ⌘'. The mark steers Auto-improve: of the takes of that phrase, the one that stresses this syllable wins. It is not sent to the model — marks make Ukrainian sound Russian.")),
      btn(L('Sound'), 'smile', e => {
        const at = e.currentTarget, sounds = SOUNDS.map(([t, tag]) => [L(t), null, () => insert('[' + tag + '] ')]);
        // emotions hold until the next one; the word put into the text is in the language of the interface
        menu(at, [[L('Emotion of what follows'), 'drama', () => setTimeout(() => menu(at, EMOTIONS.map(([t, tag]) => [L(t), null, () => insert('[' + L(tag) + '] ')])))], null, ...sounds]);
      }, '', L('Insert a sound: laughter, sigh, surprise…')),
      btn(L('Pause'), 'pause', e => menu(e.currentTarget, [0.3, 0.5, 1, 1.5, 2, 3, 5].map(s => [L('%@ s of silence', s.toLocaleString(S.language)), null, () => insert('[pause ' + s + '] ')])), '', L('Insert a silence: [pause 1.5] is one and a half seconds, from 0.1 to 10.')), count),
    note, hr(),
    div('row', lang, div('row nowrap', sw, h('span.accent', null, icon('sparkles', 20)), div('col', h('b', null, L('Auto-improve')), improveSub)), h('span.grow'),
      btn('', 'list', batch, '', L('Speak many texts from a file or a list, with one voice and preset')), speakBtn), line, result);

  // ---------------------------------------------------------------- settings of the take
  const body = div('col'), moodName = h('span.accent.b');
  body.style.gap = '16px';
  let sliders = {};
  const refreshMood = () => {
    const m = st.styleMood, own = voice()?.moods[m];
    moodName.textContent = m === 'words' ? st.moodWords : !MOOD[m] ? L('Custom') : own ? L('%@ · own sample', L(MOOD[m][0])) : L(MOOD[m][0]);
    moodSeg?.set(m);
    for (const k in sliders) sliders[k].set(st['style' + k]);
  };
  let moodSeg;
  const style = (k, min, max, step, fmt, tip, label = k) => (sliders[k] = slider(L(label), { min, max, step, value: st['style' + k], fmt, tip: L(tip), def: k === 'Pauses' ? 1 : 0 }, v => set({ ['style' + k]: v, styleMood: k === 'Volume' ? st.styleMood : 'custom' }).then(refreshMood)));
  const signed = v => v > 0 ? '+' + +v.toFixed(2) : String(+v.toFixed(2));

  function refreshSettings() {
    const vox = engine() === 'voxcpm2', edge = engine() === 'edge', v = voice();
    sliders = {};
    const more = engine() === 'more', others = S.models.items.filter(m => m.kind === 'more' && m.path);
    const parts = [div('col', h('label.f', null, L('Engine')), seg([['omnivoice', L('OmniVoice')], ['voxcpm2', L('VoxCPM2')], ...(others.length ? [['more', L('More models')]] : []), ['edge', L('Edge TTS (online)')]], engine(), async e => { await set({ engine: e }); refreshAll(); }),
      p('muted small', more ? L('Another speech model, chosen below.') : vox ? L('Says it the way you describe, invents voices, 48 kHz. 30 languages, needs a graphics card.') : edge ? L('Microsoft’s ready-made voices. The text goes to their servers.') : L('Clones a voice and speaks 600+ languages.')))];
    if (vox && !model('voxcpm2')) parts.push(missing('voxcpm2'));
    if (engine() === 'omnivoice' && !model('omnivoice')) parts.push(missing('omnivoice'));
    cardsBox = null;
    if (more) {
      const m = others.find(x => x.id === S.models.chosen.more);
      if (!m) parts.push(div('row', icon('triangle-alert', 18), h('span.grow.warn', null, L('This model is not downloaded.')), btn(L('Open Models'), 'package', () => nav('models'), 'sm')));
      else parts.push(div('col', h('label.f', null, L('Model')), select(others.map(x => [x.id, x.title]), m.id, async id => { await act('models.use', { kind: 'more', id }); refreshAll(); }, { 'aria-label': L('Model') }), p('muted small', L(m.strong))));
      if (m?.does.includes('emotion')) parts.push(slider(L('Emotion strength'), { min: 0, max: 1, step: 0.05, value: st.moreEmotion, def: 0.5 }, x => set({ moreEmotion: x })));
      parts.push(slider(L('Speed'), { min: 0.5, max: 2, step: 0.05, value: st.speed, fmt: x => x.toFixed(2) + '×', def: 1 }, x => set({ speed: x })), div('row', presets(), formatBox(), loudnessBox()),
        hr(), effectsEditor(st.chain, c => set({ chain: c, preset: '' })));
      return void fill(body, parts);
    }
    if (vox) parts.push(v ? voxClone(v) : voxDesign());
    else if (!edge && !v && model('voxcpm2')) parts.push(voxDesign());   // OmniVoice without cloning clones the chosen card
    if (edge) parts.push(div('col', edgeSlider('edgeRate', 'Speed', '%', -50, 100, 'Faster or slower than the voice’s normal pace.'), edgeSlider('edgePitch', 'Pitch', ' Hz', -50, 50, 'Lower or higher than the voice’s normal pitch.'),
      edgeSlider('edgeVolume', 'Volume', '%', -50, 50, 'Quieter or louder than normal.')), thenBox());
    if (!edge) {
      moodSeg = seg([...Object.entries(MOOD).map(([k, [t, ic]]) => [k, '', ic, L(t)]), ['words', '', 'message-square-text', L('In your own words…')]], st.styleMood, async m => {
        if (m === 'words') {   // an emotion described in words
          const words = await ask(L('How should it sound?'), st.moodWords, L('Use'));
          if (words) { await act('settings.mood', { mood: 'neutral' }); await set({ moodWords: words, styleMood: 'words' }); }
        } else await act('settings.mood', { mood: m });
        refreshMood();
      }, 'icons');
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
    parts.push(div('row', quality, presets(), formatBox(), loudnessBox(), btn(L('Reset'), 'undo-2', async () => { await act('settings.mood', { mood: 'neutral' }); await set({ styleVolume: 0, speed: 1, chain: [], preset: '', voxCfg: 2 }); refreshSettings(); }, '', L('Reset the voice style'))));
    for (const el of parts[parts.length - 1].children) el.style.alignSelf = 'flex-end';
    if (vox) parts.push(check(L('Play while it is still speaking'), st.voxLive, x => set({ voxLive: x }), L('Playing starts as soon as there is enough sound not to stutter. The style sliders and effects are heard in the finished recording.')));
    if (engine() === 'omnivoice' && !v && !(model('voxcpm2') && st.voxDesign.trim())) parts.push(designTags());
    parts.push(hr(), effectsEditor(st.chain, c => set({ chain: c, preset: '' })));
    fill(body, parts);
    refreshMood();
  }
  const edgeSlider = (key, label, unit, min, max, tip) => slider(L(label), { min, max, step: 5, value: st[key], tip: L(tip), def: 0,
    fmt: v => Math.abs(v) < 0.5 ? '0' : (v > 0 ? '+' : '') + Math.round(v) + unit }, v => set({ [key]: Math.round(v) }));
  // “Then change the voice”: a second step over the Edge speech, inside the same task
  function thenBox() {
    const seed = st.edgeThenKind === 'seedvc', key = seed ? 'edgeThenVoice' : 'edgeThenRvc';
    const items = seed ? S.voices.filter(v => v.reference) : S.rvc, engineReady = ready(seed ? 'seedvc' : 'rvc');
    const el = div('col', h('div.row.nowrap', null, toggle(st.edgeThen, v => set({ edgeThen: v }).then(refreshSettings), L('Then change the voice')),
      div('col', h('b', null, L('Then change the voice')), p('muted small', L('Runs the Edge speech through a voice model or through your cloned voice, in the same task.')))));
    if (!st.edgeThen) return el;
    el.append(seg([['rvc', L('Voice model (RVC)')], ['seedvc', L('My cloned voice (Seed-VC)')]], seed ? 'seedvc' : 'rvc', async v => { await set({ edgeThenKind: v }); refreshSettings(); }),
      select(items.length ? items.map(x => [x.id, x.name]) : [['', seed ? L('No cloned voices') : L('No voice models')]], items.some(x => x.id === st[key]) ? st[key] : items[0]?.id ?? '',
        v => set({ [key]: v }), { disabled: !items.length, style: 'width: min(340px, 100%)', 'aria-label': L('Voice to change to') }),
      p('muted small', !items.length ? (seed ? L('No cloned voices yet — make one on the Voices page.') : L('No voice models yet — add one on the Models page.'))
        : !engineReady ? (seed ? L('Seed-VC isn’t installed yet — install it in Models.') : L('The voice-model engine isn’t installed yet — install it in Models.'))
          : seed ? L('Takes about four times as long as the speech itself. Needs the 16 GB tier.') : L('Takes a few seconds for a short text.')));
    if (!items.length || !engineReady) el.append(div('row', btn(L('Open Models'), 'package', () => nav('models'), 'sm')));
    return el;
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
  // V11: voices made from the description: listen, choose, and Speak keeps to the chosen one
  function voxDesign() {
    const hint = p('muted small', L('In English or Chinese: gender, age, timbre, mood, pace. Create voices, listen to them and choose one: it will say any text.'));
    const input = h('textarea', { rows: 2, value: st.voxDesign, maxLength: 500, placeholder: L('For example: an elderly man, deep hoarse voice, speaks slowly and ironically'), onchange: async () => { await set({ voxDesign: input.value }); showCards(); } });
    cardsBox = div('col');
    showCards();
    return div('col', h('label.f', null, L('Describe the voice')), input, chips(WHO, input), hint, cardsBox);
  }
  async function showCards() {
    const box = cardsBox;
    if (!box) return;
    const d = await call('design.list');
    const chosen = d.cards.find(c => c.id === d.chosen);
    const make = btn(d.current ? L('More voices') : L('Create voices'), 'users', async () => {
      const id = await act('design.create', { language: draft.trim() || st.language !== 'auto' ? spoken() : S.language });
      if (!id) return;
      const j = await done(id);
      if (j.state === 'failed') fill(result, p('err sel', L(j.error))); else refreshResult();
      showCards();
    });
    make.disabled = active(job);
    const tile = (c, i) => h('div', { style: 'width: 180px; min-width: 0; padding: 10px; border-radius: 10px; border: 1px solid ' + (c.id === d.chosen ? 'var(--accent)' : 'var(--border)') },
      div('row nowrap', playBtn(() => fileURL(c.audio), L('Play voice %d', i + 1)), h('span.b', null, L('Voice %d', i + 1) + (c.gender ? ' · ' + L(c.gender === 'man' ? 'Man' : 'Woman') : ''))),
      c.id === d.chosen ? p('small b', L('This voice will speak')) : btn(L('Choose'), null, async () => { await set({ designedId: c.id }); showCards(); }, 'sm'),
      c.description !== d.description ? h('div.muted.small.ell', { title: c.description }, c.description) : null);
    fill(box, div('row', make, chosen && btn(L('Save as voice…'), 'user-round', () => keepVoice({ path: chosen.audio, text: chosen.text, language: chosen.language, instruction: chosen.description }))),
      d.cards.length && !d.current && d.description ? p('small warn', L('The description has changed: create new voices')) : null,
      d.cards.length ? h('div', { style: 'display: flex; flex-wrap: wrap; gap: 8px' }, ...d.cards.map(tile)) : null);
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
    const current = () => {
      const chain = st.chain.filter(c => c.on !== false).map(({ type, params }) => ({ type, on: true, params }));
      return { style: Object.fromEntries(['Intonation', 'Energy', 'Pitch', 'Tone', 'Pauses', 'Volume'].map(k => [k.toLowerCase(), st['style' + k]])), chain,
        format: { id: st.exportFormat, quality: st.exportQuality < 0 ? null : st.exportQuality }, formant: chain.find(c => c.type === 'formant')?.params?.ratio || 1 };
    };
    const use = async name => {
      const pr = S.presets.find(x => x.name === name), v = { preset: name };
      if (pr) {
        for (const [k, x] of Object.entries(pr.style || {})) { const key = 'style' + k[0].toUpperCase() + k.slice(1); if (key in st && typeof x === 'number') v[key] = x; }
        const chain = [...pr.chain || []];
        if (pr.formant && Math.abs(pr.formant - 1) > 0.001 && !chain.some(c => c.type === 'formant')) chain.push({ type: 'formant', on: true, params: { ratio: pr.formant } });
        Object.assign(v, { styleMood: 'custom', chain });
        if (pr.format) {   // a format that needs a missing ffmpeg falls back to WAV, as on the Mac
          const ok = pr.format.id === 'wav' || S.ffmpeg;
          Object.assign(v, { exportFormat: ok ? pr.format.id : 'wav', exportQuality: ok ? pr.format.quality ?? -1 : -1 });
        }
      }
      await set(v);
      refreshSettings();
    };
    const cur = S.presets.some(x => x.name === st.preset) ? st.preset : '';
    return div('col', h('label.f', { title: L('Keeps the voice style, the file format and the effects chain.') }, L('Preset')), div('row nowrap', select([['', L('No preset')], ...S.presets.map(x => [x.name, x.name])], cur, use, { 'aria-label': L('Preset'), style: 'width: 170px' }),
      btn('', 'chevron-down', e => menu(e.currentTarget, [
        [L('Save current as preset…'), 'save', async () => { const n = await ask(L('Save the current settings as a preset'), cur); if (n) { await act('presets.save', { name: n, preset: current() }); await set({ preset: n }); refreshSettings(); } }],
        [L('Rename…'), 'pencil-line', async () => {
          const n = await ask(L('Rename the preset'), cur, L('Rename'));
          if (n && await act('presets.rename', { name: cur, to: n })) { await set({ preset: n }); refreshSettings(); }
        }, !cur],
        [L('Delete…'), 'trash-2', async () => { if (await confirm(L('Delete the preset “%@”?', cur), L('The voice style and the effects stay as they are now.'), L('Delete'), true)) { await act('presets.delete', { name: cur }); await set({ preset: '' }); refreshSettings(); } }, !cur],
        [L('Import…'), 'import', async () => { const [f] = await pick({ types: ['.json'] }); const r = f && await act('presets.import', { path: f }); if (r) use(r.name); }],
        [L('Export…'), 'external-link', async () => { const f = await act('presets.file', { name: cur }); if (f) saveAs(f); }, !cur]]), '', L('Preset actions'))));
  }
  const formatBox = () => div('col', h('label.f', { title: L('New recordings are kept as WAV, and a copy in this format is saved next to each one. Greyed formats need ffmpeg.') }, L('File format')),
    select([['wav', 'WAV'], ['mp3', 'MP3', !S.ffmpeg], ['m4a', 'M4A (AAC)', !S.ffmpeg], ['flac', 'FLAC', !S.ffmpeg], ['alac', 'ALAC', !S.ffmpeg], ['ogg', 'OGG', !S.ffmpeg]], st.exportFormat, v => set({ exportFormat: v, ...v !== 'wav' && { exportQuality: -1 } }), { 'aria-label': L('File format') }));

  const loudnessBox = () => div('col', h('label.f', { title: L('Brings every finished file to the same loudness, with peaks under −1 dB. As is leaves the sound untouched.') }, L('File loudness')),
    select([[0, L('As is')], [-16, L('Videos and podcasts (−16 LUFS)')], [-23, L('Broadcast (−23 LUFS)')]], st.fileLoudness, v => set({ fileLoudness: Number(v) }), { 'aria-label': L('File loudness') }));

  // ---------------------------------------------------------------- finished recordings
  const takes = div('list'), takesTitle = L('Recent takes'), more = div('row');
  let slots = [], fetching = 0;
  const all = () => [...S.history.slice(0, 40), ...older.slice(0, Math.max(0, wanted - 40))];
  // a take dragged out lands in another program or folder as a file in the chosen format, named by its text
  const dragOut = (el, g, pick = () => g.exported || g.path) => {
    el.draggable = true;
    el.addEventListener('dragstart', e => {
      const path = pick(), url = location.origin + fileURL(path), kind = path.split('.').pop().toLowerCase();
      e.dataTransfer.effectAllowed = 'copy';
      e.dataTransfer.setData('DownloadURL', ({ mp3: 'audio/mpeg', m4a: 'audio/mp4', flac: 'audio/flac', ogg: 'audio/ogg' }[kind] || 'audio/wav') + ':' + dragName(g.text, path) + ':' + url);
      e.dataTransfer.setData('text/uri-list', url);
    });
    return el;
  };
  const refreshTakes = () => {
    slots = [];
    fill(takes, S.history.length ? all().map(g => {
      const slot = div('takebar');
      slots.push([g, slot]);
      return [dragOut(div('item', playBtn(fileURL(g.path)), h('div.grow', null, h('div.ell.sel', { title: g.text }, g.text),
        p('muted small ell', [g.voice || (g.engine === 'voxcpm2' ? L('Described voice') : L('Model’s own voice')), clock(g.seconds), new Date(g.date).toLocaleString(S.language, { dateStyle: 'medium', timeStyle: 'short' })].join(' · ') + extra(g))), ...takeButtons(g)), g), slot];
    }) : div('empty', h('b', null, L('No recordings yet')), p('', L('Finished recordings appear here. WAV files are saved to Music → %@.', "Clone'n'Speak"))));
    fill(more, S.history.length >= 40 && older.length > wanted - 40 && btn(L('Show more'), 'chevron-down', () => { wanted += 40; return loadOlder(); }, 'sm'));
    openTake(true);
  };
  // one more than shown is asked for: it says whether there is anything left
  async function loadOlder() {
    const n = ++fetching, got = S.history.length >= 40 ? await act('history.list', { offset: 40, limit: wanted - 40 + 1 }) : [];
    if (n !== fetching || !got) return;
    older = got;
    refreshTakes();
  }
  // any take but the latest (that one has its player above) opens a player of its own when it is played
  function openTake(again) {
    const now = audio.getAttribute('src'), hit = now && slots.find(([g]) => now === fileURL(g.path) || g.dry && now === fileURL(g.dry));
    const path = hit ? (hit[0].path === last?.path ? null : hit[0].path) : opened;
    if (!again && path === opened) return;
    opened = path;
    for (const [g, slot] of slots) fill(slot, g.path === opened && g.path !== last?.path && takeBar(g));
  }
  const extra = g => (g.likeness != null ? ' · ' + L('voice %.0f%%', g.likeness * 100) : '') + (g.clarity != null ? L(' · clarity %.0f%%', g.clarity * 100) : '') + (g.engine === 'voxcpm2' ? ' · VoxCPM2' : g.engine === 'edge' ? ' · Edge' : '');
  const facts = g => L('Done: %@ of audio in %.0f s', clock(g.seconds), g.elapsed || 0) + (g.likeness != null ? L(' · voice likeness %.0f%%', g.likeness * 100) : '') + (g.clarity != null ? L(' · clarity %.0f%%', g.clarity * 100) : '') + (g.emotionHint ? ' · ' + g.emotionHint : '');
  const takeButtons = (g, shown) => [btn('', 'captions', () => subtitles(g), 'sm' + (g.srt ? ' accent' : ''), (g.srt ? L('Subtitles are ready') : L('Subtitles with the time of every word')) + (shown ? ' (Ctrl+E)' : '')),
    btn('', 'download', () => saveAs(g.exported || g.path), 'sm', L('Save as…') + (shown ? ' (Ctrl+S)' : '')),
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
    const own = S.voices.filter(v => v.ready || v.refText);
    const cfg = { out_dir: st.batchOutDir || S.outputs + (S.windows ? '\\' : '/') + 'Batch', path: null, text: '', skip: st.batchSkip,
      voice: own.some(v => v.id === st.voiceId) ? st.voiceId : '', language: st.language, fmt: st.exportFormat, preset: '' };
    const text = h('textarea', { rows: 6, placeholder: L('Text to speak'), 'aria-label': L('Text to speak'), oninput: () => { cfg.text = text.value; cfg.path = null; file.textContent = ''; } });
    const file = h('span.muted.small.ell'), status = p('muted small');
    const out = h('input.grow', { type: 'text', value: cfg.out_dir, 'aria-label': L('Output folder'), oninput: () => { cfg.out_dir = out.value; } });
    let id = null;
    const line = progressLine(() => S.jobs.find(j => j.id === id));
    line.style.display = 'none';
    const pickOne = (label, key, options, hint) => div('col', h('label.f', { title: hint || null }, L(label)), select(options, cfg[key], v => { cfg[key] = v; }, { 'aria-label': L(label) }), hint && p('muted small', hint));
    dialog(L('Batch speech'), [p('muted', L('Turn a text file or pasted text into many audio files at once: one file per line, paragraph or subtitle, all in the same voice.')),
      div('row', btn(L('Text, Markdown or SRT file (or paste text below)'), 'file-text', async () => { const [f] = await pick({ types: ['.txt', '.md', '.srt'] }); if (f) { cfg.path = f; file.textContent = f.split(/[\\/]/).pop(); if (/\.srt$/i.test(f)) { mode.value = 'srt'; } } }, 'sm'), file), text,
      field(L('Split by'), mode),
      h('div.cols', null, pickOne('Voice', 'voice', [['', L('Built-in voice')], ...own.map(v => [v.id, v.name])]), pickOne('Language', 'language', langOptions(L('Detect automatically')))),
      h('div.cols', null, pickOne('Preset', 'preset', [['', L('No preset')], ...S.presets.map(x => [x.name, x.name])]),
        pickOne('Format', 'fmt', ['wav', 'mp3', 'm4a', 'flac', 'alac', 'ogg'].map(f => [f, f === 'm4a' ? 'M4A (AAC)' : f.toUpperCase(), f !== 'wav' && !S.ffmpeg]), L('A preset brings its own format.'))),
      div('row nowrap', out, btn(L('Choose…'), 'folder', async () => { const [d] = await pick({ directory: true }); if (d) cfg.out_dir = out.value = d; }, 'sm', L('Choose the output folder'))),
      check(L('Skip files that already exist'), cfg.skip, v => { cfg.skip = v; set({ batchSkip: v }); }), line, status],
      [[L('Close'), null], [L('Start'), async () => {
        if (active(S.jobs.find(j => j.id === id))) return false;
        if (!cfg.path && !cfg.text.trim()) { status.textContent = L('Choose a text file or paste the text first.'); return false; }
        if (!cfg.out_dir.trim()) { status.textContent = L('Choose a folder for the audio files.'); return false; }
        await set({ batchOutDir: cfg.out_dir });
        id = await act('batch.start', { ...cfg, mode: mode.value, voice: cfg.voice || null, preset: cfg.preset || null,
          language: cfg.language === 'auto' ? detect(cfg.text) || (cfg.path ? null : S.language) : cfg.language });
        if (id) { line.style.display = ''; const j = await done(id), r = j.result || {}; status.textContent = j.state === 'done' ? L('Done: %ld files', r.done) + (r.failed ? L(', %ld failed (see the log)', r.failed) : '') + (r.skipped ? L(', %ld skipped', r.skipped) : '') : L(j.error || 'Stopped'); }
        return false;
      }, 'cta']], true);
  }
  const mode = select([['lines', L('Each line')], ['paragraphs', L('Each paragraph')], ['srt', L('Each subtitle (SRT)')], ['whole', L('Everything in one file')]], 'lines', () => {});

  const shownTake = () => (last && S.history.find(x => x.path === last.path)) || null;
  const stopping = () => active(job) || tail();
  commands = {
    onScreen: () => root.isConnected,
    speak: () => { if (!stopping() && draft.trim()) speak(); },
    stop: () => { if (active(job)) act('jobs.stop', { id: job.id }); else if (tail()) { stopSound(); refreshBusy(); } },
    save: () => { const g = shownTake(); if (g) saveAs(g.exported || g.path); },
    subtitles: () => { const g = shownTake(); if (g) subtitles(g); },
    // the take under Speak; not while one is being made: an older take must not cut a live one
    playShown: () => { const g = !stopping() && shownTake(); if (g) play(fileURL(g.path)); return !!g; },
  };
  const refreshAll = () => { shown = ''; refreshVoice(); refreshText(); refreshImprove(); refreshSettings(); };
  fill(root, top, textCard, card('sliders-horizontal', L('Settings'), null, body), card('history', takesTitle, btn(L('Open folder'), 'folder', () => act('reveal', { path: S.outputs }), 'sm'), takes, more));
  job = S.jobs.find(j => j.kind === 'synth' && j.origin === 'app' && active(j)) || null;
  if (last == null && S.history[0]) last = S.history[0];
  refreshAll(); refreshResult(); refreshTakes(); refreshBusy(); loadOlder();
  on('play', root, () => openTake());
  on('rvc engines', root, () => { if (engine() === 'edge') refreshSettings(); });
  on('voices models', root, refreshAll);
  on('job', root, j => { if (j?.kind === 'download') refreshOffer(); });
  askRam().then(refreshOffer);
  on('settings', root, refreshHint);
  let seen = '';
  on('engines job', root, () => {   // only when the Seed-VC download changes: a list being read must not be rebuilt
    const now = JSON.stringify([ready('seedvc'), installing('seedvc')?.state, S.jobs.filter(j => j.request === 'seedvc').map(j => j.state)]);
    if (now !== seen) { seen = now; refreshHint(); }
  });
  on('design', root, showCards);
  on('presets', root, refreshSettings);
  on('history', root, () => { refreshResult(); refreshTakes(); loadOlder(); });
  on('job', root, j => {
    if (j?.kind === 'synth' && j.origin === 'app' && (active(j) || j.id === job?.id)) { const was = active(job); job = j; if (was !== active(j)) { refreshBusy(); if (active(j)) fill(result); } }
  });
  on('chunk', root, c => { if (S.settings.autoplay) Live.push(c, length / 13); });
  return root;
}
