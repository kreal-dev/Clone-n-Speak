// Voices: the list on the left, one voice on the right — its sample, its text, its moods.
import { L, MOOD, S, act, active, avatar, badge, bar, btn, call, card, check, clock, confirm, dialog, div, done, drop, field, fileURL, fill, h, head, icon, langName, langOptions, menu, model, nav, on, p, pick, play,
  playBtn, progressLine, select, set, slider, task, toast, wave } from '../core.js';
import { ready } from '../gate.js';
import { importYouTube } from './youtube.js';

let current = null, trimming = false, enhanceMode = '', strength = 18;
const liveRounds = {};   // training job -> the rounds it has reported so far

export function page() {
  const root = div('page'), list = div('scroll'), detail = div('page');
  detail.style.padding = '0';
  const voice = () => S.voices.find(v => v.id === current);
  const add = async (path, name) => {
    const id = await act('voices.create', { name: name || L('Voice %lu', S.voices.length + 1) });
    if (!id) return;
    current = id;
    if (path) await act('voices.sample', { id, path });
    refresh();
  };
  const refreshList = () => fill(list, S.voices.map(v => h('button.vrow', { type: 'button', 'aria-current': String(v.id === current), oncontextmenu: e => { e.preventDefault(); act('reveal', { path: v.folder }); }, onclick: () => { current = v.id; trimming = false; refresh(); } }, avatar(v.name),
    h('div.grow', null, h('div.b.ell', null, v.name), p('muted small ell', v.reference ? [clock(v.seconds), v.language && langName(v.language), !cloned(v) && L('not cloned')].filter(Boolean).join(' · ') : L('No sample yet.'))))));

  function refresh() {
    if (!voice()) current = (S.voices.find(v => v.id === S.settings.voiceId) || S.voices[0])?.id || null;
    refreshList();
    const v = voice();
    if (!v) return fill(detail, empty0());
    fill(detail, head(v.name, L('Clone a voice from 3–10 seconds of speech.'), btn(L('Delete voice'), 'trash-2', async () => {
      if (await confirm(L('Delete voice “%@”?', v.name), L('The voice folder will be moved to the Trash.'), L('Delete'), true)) { await act('voices.delete', { id: v.id }); current = null; refresh(); }
    }, 'bad')), nameCard(v), sampleCard(v), v.reference && textCard(v), v.reference && v.refText && moodsCard(v), v.reference && v.refText && trainCard(v));
  }
  const empty0 = () => div('', head(L('New voice'), L('Clone a voice from 3–10 seconds of speech.')), h('div', { style: 'height: 16px' }), card('audio-lines', L('Voice sample'), null, drop(L('Drop a recording here'), L('WAV, MP3, M4A, FLAC · 3–10 s · or click to choose'), ([f]) => add(f)),
    div('row', btn(L('New voice'), 'plus', () => add()), btn(L('From a long recording…'), 'audio-waveform', async () => { await add(); if (voice()) mine(voice()); }, '', L('From a long recording: choose an interview or a podcast, the app finds where this voice speaks and picks a sample for each mood by intonation.')),
      btn(L('Bring voices from another computer…'), 'import', importVoices))));
  async function importVoices() {
    const [d] = await pick({ directory: true });
    const n = d && await act('voices.import', { path: d });
    if (n != null && n !== '') { toast(n ? L('Voices added: %ld', n) : L('Nothing new in this folder.')); refresh(); }
  }

  const nameCard = v => {
    const name = h('input', { type: 'text', value: v.name, maxLength: 60, placeholder: L('For example, My voice'), onchange: () => act('voices.edit', { id: v.id, name: name.value.trim() || L('Untitled') }) });
    const auto = v.language ? L('Auto · %@', langName(v.language)) : L('Auto-detect');
    return card(null, null, null, div('cols', field(L('Name'), name), field(L('Language of the sample'), select(langOptions(auto), v.languageAuto ? 'auto' : v.language, x => act('voices.edit', x === 'auto' ? { id: v.id, languageAuto: true } : { id: v.id, language: x, languageAuto: false })))));
  };

  // ---------------------------------------------------------------- sample
  /** "Recording cleaned: …" with only what was really done, and the recording before and after. */
  function studioRow(v) {
    const words = { noise: L('noise removed'), hum: L('hum removed'), silence: L('silence trimmed'), volume: L('volume evened out'), tone: L('studio sound') };
    return div('row', p('small ok grow', L('Recording cleaned: %@', v.studio.done.map(k => words[k]).join(', '))),
      btn(L('Before'), 'play', () => play(fileURL(v.studio.before, v.stamp)), 'sm'), btn(L('After'), 'play', () => play(fileURL(v.studio.after, v.stamp)), 'sm'));
  }

  function sampleCard(v) {
    const src = v.reference && fileURL(v.reference, v.stamp), status = p('muted small grow'), checkBox = div('col'), waveBox = div('col'), advice = div('row');
    const put = async path => { await act('voices.sample', { id: v.id, path }); toast(L('Sample saved. Check the text and click “Clone voice”.')); };
    const rec = recorder(status, async r => { await put(r.path); if (r.cut) toast(L('The recording reached the limit and was cut at the last pause (%@). Listen to it and enter (or transcribe) the text.', clock(r.seconds))); });
    const limit = select([[15, L('15 s')], [30, L('30 s')], [60, L('1 min')], [180, L('3 min')]], S.settings.recordLimit, x => set({ recordLimit: +x }), { 'aria-label': L('Recording length'), title: L('Recording length') });
    const busy = progressLine(() => S.jobs.find(j => j.kind === 'tools' && active(j)));
    status.textContent = v.reference ? (cloned(v) ? L('Sample saved') : L('New sample (not applied yet)')) + ' · ' + clock(v.seconds) : L('No sample yet.');
    const c = card('audio-lines', L('Voice sample'), cloned(v) && badge(L('OK'), 'ok'),
      drop(L('Drop a recording here'), L('WAV, MP3, M4A, FLAC · 3–10 s · or click to choose'), ([f]) => put(f)),
      v.studio && studioRow(v),
      div('row', src && playBtn(src), status, limit, rec, btn('', 'download', async () => { const r = await importYouTube(); if (r) put(r.path); }, '', L('From YouTube…')),
        btn('', 'audio-waveform', () => mine(v), '', L('From a long recording: choose an interview or a podcast, the app finds where this voice speaks and picks a sample for each mood by intonation.'))), checkBox, waveBox, advice, busy);
    if (!v.reference) return c;
    let regions = [];
    const drawWave = () => {
      if (!trimming) return fill(waveBox, wave(src, { regions }));
      const trim = { start: 0, end: v.seconds, onchange: () => { info.textContent = L('Keeps %@ of %@', clock(trim.end - trim.start), clock(v.seconds)); } }, info = h('span.muted.small.grow', null, L('Drag the handles to choose what stays. [ sets the start and ] the end at the playhead.'));
      fill(waveBox, wave(src, { regions, trim }), div('row', info, btn(L('Play selection'), 'play', () => play(src, trim.start, trim.end), 'sm'), btn(L('Cancel'), null, () => { trimming = false; drawWave(); }, 'sm'),
        btn(L('Apply'), 'check', async () => { trimming = false; await act('voices.trim', { id: v.id, start: trim.start, end: trim.end }); }, 'sm cta')));
    };
    drawWave();
    const measure = async () => {
      let r;
      try { r = await call('voices.check', { id: v.id }); } catch (e) { return fill(checkBox, p('small err', e.message)); }
      if (!checkBox.isConnected && checkBox.parentNode == null) return;
      regions = (r.regions || []).filter(x => x.kind !== 'hum');
      drawWave();
      const tone = r.score >= 70 ? 'ok' : r.score >= 45 ? 'warn' : 'err', lead = r.lead_silence_s ?? r.edge_silence?.[0] ?? 0, tail = r.tail_silence_s ?? r.edge_silence?.[1] ?? 0;
      const tips = [];
      if (r.seconds < 3) tips.push(L('Too short — the model needs 3–10 seconds of speech.'));
      if (r.seconds > 15) tips.push(L('Longer than 15 s: cloning takes its best 6–14 s by itself. Trim it only to choose the part yourself.'));
      if (r.issues.includes('noisy')) tips.push(L('Noisy: press Improve or record in a quieter place.'));
      if (r.issues.includes('clipping')) tips.push(L('The sound is clipped: record a little further from the microphone.'));
      if (r.issues.includes('quiet')) tips.push(L('Quiet recording: Improve evens out the level.'));
      const b = bar(r.score / 100, tone);
      b.style.maxWidth = '220px';
      fill(checkBox, div('row', h('span.muted', null, L('Quality')), b, h('span.small', { class: tone }, L('%d/100 · noise margin %.0f dB · %@', r.score, r.snr_db, clock(r.seconds)))), p('small ' + (tips.length ? 'warn' : 'muted'), tips.join(' ') || L('Great sample for cloning.')));
    };
    measure();
    const improve = btn(L('Improve'), 'sparkles', async e => {
      const st = await act('tools.status'), run = mode => async () => {
        const what = mode === 'dfn' ? 'dfn' : 'separate', ready = mode === 'light' || (mode === 'dfn' ? st.dfn.installed : st.separate.model_ready);
        if (!ready && !await task('tools.install', { what })) return;
        enhanceMode = mode;
        const r = await task('voices.enhance', { id: v.id, mode, strength });
        if (r) toast((r.cut?.removed_s > 0.05 ? L('Cut %.1f s of silence (start %.1f s, end %.1f s, %d pauses shortened).', r.cut.removed_s, r.cut.lead_removed_s, r.cut.tail_removed_s, r.cut.pauses_shortened) + ' ' : '') + L('Sample improved. Re-clone the voice to use it.'));
      };
      menu(improve, [[L('Light cleanup — cut silence and noise'), 'scissors', run('light')], [st.dfn.installed ? L('DeepFilterNet — strong noise removal') : L('DeepFilterNet (download, ~27 MB) — strong noise removal'), 'wand-sparkles', run('dfn')],
        [st.separate.model_ready ? L('Remove music') : L('Remove music (download, ~67 MB)'), 'activity', run('music')]]);
    }, '', L('Removes background noise and rumble, trims long pauses and evens out loudness. The original is kept.'));
    fill(advice, btn(L('Trim'), 'scissors', () => { trimming = !trimming; drawWave(); if (trimming) waveBox.querySelector('canvas')?.focus(); }, '', L('Cut anything you don’t want from the start and the end of the sample: a breath, a word, a click. The original is kept.')), improve,
      btn(L('Compare'), 'copy', () => compare(v), '', L('Choose several recordings of this voice to see which is the best: levels, noise and duplicates.')),
      v.original && btn(L('Restore original'), 'undo-2', async () => { await act('voices.restore', { id: v.id }); toast(L('Original sample restored.')); }),
      enhanceMode === 'dfn' && slider(L('Strength'), { min: 1, max: 30, step: 1, value: strength, def: 18, fmt: x => x.toFixed(0) + ' dB', tip: L('Noise reduction strength') }, x => { strength = x; }));
    return c;
  }
  async function compare(v) {
    const files = await pick({ multiple: true });
    if (!files.length) return;
    const r = await act('voices.compare', { id: v.id, paths: files });
    if (r) dialog(L('Comparison'), div('list', r.samples.map((s, i) => div('item', h('div.grow', null, h('div.b.ell', null, i ? s.path.split(/[\\/]/).pop() : L('Current sample')), p('muted small', L('%@ · level %.0f dB · noise margin %.0f dB', clock(s.seconds), s.rms_db, s.snr_db))),
      r.outliers.includes(i) && badge(L('stands out'), 'warn'), s.snr_db === Math.max(...r.samples.map(x => x.snr_db)) && badge(L('cleanest'), 'ok')))), [[L('Close'), null]]);
  }

  // ---------------------------------------------------------------- text and cloning
  function textCard(v) {
    const ta = h('textarea', { rows: 3, value: v.refText, placeholder: L('Exactly, word for word. You can leave it empty — Whisper will transcribe it.') }), asr = model('asr');
    const note = div('col'), busy = progressLine(() => S.jobs.find(j => j.kind === 'clone' && active(j)));
    const clone = async text => {
      const r = await task('voices.clone', { id: v.id, text, language: v.languageAuto ? null : v.language });
      if (!r) return;
      if (r.readings) {
        const x = await dialog(L('Is the sample in Ukrainian or in Russian?'), [p('muted', L('Speech recognition can’t reliably tell them apart here. Pick the reading that matches what is said.')), h('div.log', null, L('Ukrainian') + ': ' + r.readings.uk), h('div.log', null, L('Russian') + ': ' + r.readings.ru)], [[L('Ukrainian'), 'uk'], [L('Russian'), 'ru', 'cta']]);
        if (x) { await act('voices.edit', { id: v.id, language: x, languageAuto: false, refText: r.readings[x] }); v = voice(); if (x === 'ru') return clone(r.readings.ru); }
      } else if (r.mismatch) {
        if (await dialog(L('The text doesn’t match the recording'), [h('div.log', null, r.mismatch.heard), p('muted', L('Whisper hears this. A transcript that differs from the audio is the most common cause of a poor clone. Use the recognized text?'))], [[L('Keep my text'), null], [L('Use recognized text and re-clone'), true, 'cta']])) return clone(r.mismatch.heard);
      } else if (r.unknown_words) toast(L('Check these words in the sample text — they aren’t Ukrainian dictionary words, probably misheard: %@. The text must match the recording exactly; fix them and re-clone.', r.unknown_words.join(', ')), true);
      toast(L('Done! The voice is selected on the Speech page.'));
      if (r.preview && S.settings.autoplay) play(fileURL(r.preview, Date.now()));
    };
    if (v.accented) note.append(p('small warn', L('The sample has a noticeable accent. It is removed by itself when you speak (needs the download offered on the Speech page).')));
    const hear = btn(L('Hear the clone'), 'play', () => play(fileURL(clip.preview, v.stamp)));
    hear.hidden = true;
    let clip = {};
    const listen = btn(L('Listen'), null, e => {
      const all = Object.entries(clip.adapted || {});
      if (all.length === 1) play(fileURL(all[0][1], v.stamp));
      else menu(e.currentTarget, all.map(([code, path]) => [langName(code), 'play', () => play(fileURL(path, v.stamp))]));
    }, 'sm', L('The phrase the voice learned this language on.'));
    listen.hidden = true;
    call('voices.clips', { id: v.id }).then(r => { clip = r; hear.hidden = !(v.ready && r.preview); listen.hidden = !Object.keys(r.adapted).length; }).catch(() => {});
    if (v.adapted.length) note.append(div('row', p('muted small', L('Trained: %@', v.adapted.map(langName).join(', '))), listen, btn(L('Forget'), null, () => act('voices.forget', { id: v.id }), 'sm', L('Removes the training. Other languages still work by themselves.'))));
    if (v.design) note.append(p('muted small', L('Made by VoxCPM2 from: “%@”', v.design)));
    return card('message-square-text', L('What the sample says'), null, ta, div('row', btn(asr ? L('Transcribe automatically') : L('Transcribe (download Whisper…)'), 'message-square-text', async () => {
      if (!asr) return nav('models');
      const r = await task('voices.transcribe', { id: v.id, language: v.languageAuto ? null : v.language });
      if (r) { ta.value = r.text; toast(L('Text transcribed — check it and correct it if needed.')); }
    }), btn(cloned(v) ? L('Re-clone voice') : L('Clone voice'), 'speech', () => clone(ta.value.trim()), 'cta'),
      cloned(v) && btn(L('Speak'), 'arrow-right', async () => { await set({ voiceId: v.id }); nav('synth'); }), hear), busy, note);
  }

  // ---------------------------------------------------------------- moods
  function moodsCard(v) {
    const status = p('muted small');
    const rows = Object.entries(MOOD).map(([id, [title, ic]]) => {
      const m = v.moods[id], put = async path => { const r = await task('moods.set', { id: v.id, mood: id, path }); if (r) toast(L('The mood “%@” is ready — pick it on the Speech page.', L(title))); };
      return div('moodrow', h('span.muted', null, icon(ic, 19)), h('span.b', null, L(title)), m ? div('row nowrap', playBtn(fileURL(m.path, Math.round(m.seconds * 100)), L('Listen: %@', L(title))), h('span.num.small', { class: m.refText ? 'ok' : 'warn' }, (m.refText ? '✓ ' : '') + clock(m.seconds))) : h('span.muted.small', null, L('no sample')),
        div('row nowrap', recorder(status, r => put(r.path), 15, 'sm'), btn('', 'folder', async () => { const [f] = await pick(); if (f) put(f); }, 'sm', L('Use a recording of this mood. A long one is fine: its best 6–14 s are used.')),
          h('button.btn.sm.icon', { type: 'button', style: m ? '' : 'visibility: hidden', 'aria-label': L('Remove the %@ sample', L(title)), title: L('Move this mood’s sample to the Trash'), onclick: () => act('moods.remove', { id: v.id, mood: id }) }, icon('trash-2', 15))));
    });
    return card('drama', L('Moods'), btn(L('From a long recording…'), 'audio-waveform', () => mine(v), '', L('Choose an interview, a podcast or any long recording of this voice: the app finds where this person speaks and picks a sample for each mood by intonation, for you to check by ear.')),
      p('muted', L('A cloned voice takes its feeling from its sample. Record a sample for each mood you need: on the Speech page, that mood is spoken from it.')), div('col', rows), status);
  }
  async function mine(v) {
    const [path] = await pick();
    if (!path) return;
    const body = div('col'), chosen = {};
    let id = null, res = null, neutral = null;
    const main = h('input', { type: 'checkbox', checked: !v.reference });
    const line = progressLine(() => S.jobs.find(j => j.id === id));
    const run = async speaker => {
      fill(body, p('muted', L('Starting…')));
      res = await task('moods.mine', { id: v.id, path, speaker }, j => { id = j; fill(body, line); });
      if (!res) return body.closest('dialog')?.end(null);
      const who = res.speakers.length > 1 && field(L('Who is the voice'), div('row', select(res.speakers.map(s => [s.index, L('Person %ld · speaks %@', s.index + 1, clock(s.seconds)) + (s.likeness != null ? L(' · like the sample %.0f%%', s.likeness * 100) : '')]), res.speaker, x => run(+x)),
        playBtn(() => fileURL(res.speakers.find(s => s.index === res.speaker)?.preview || res.speakers[0].preview, id), L('Listen to this person'))));
      fill(body, p('muted small', L('Picked by intonation from this voice’s own way of speaking: pitch, melody, pace and loudness. Listen and keep the ones that sound right; uncheck the rest.')), who, ...Object.entries(res.candidates).map(([mood, items]) => {
        if (!items.length) return null;
        chosen[mood] = 0;
        const on0 = h('input', { type: 'checkbox', checked: mood !== 'neutral', onchange: () => { chosen[mood] = on0.checked ? pickN : null; } });
        if (mood === 'neutral') { chosen[mood] = null; neutral = items[0].path; }
        let pickN = 0;
        return div('row nowrap', h('label.check', { style: 'width: 150px' }, on0, L(MOOD[mood][0])), ...items.map((it, i) => div('row nowrap', h('input.radio', { type: 'radio', name: 'c-' + mood, checked: i === 0, onchange: () => { pickN = i; on0.checked = true; chosen[mood] = i; if (mood === 'neutral') neutral = it.path; } }), playBtn(fileURL(it.path, id)), h('span.small.num.muted', null, clock(it.end - it.start)))));
      }), h('label.check', null, main, L('Also make the neutral one the voice’s main sample')));
    };
    const d = dialog(L('Moods from a long recording'), body, [[L('Cancel'), () => { const j = S.jobs.find(x => x.id === id); if (active(j)) act('jobs.stop', { id }); return null; }], [L('Save moods'), () => res ? Object.entries(chosen).filter(([, i]) => i != null) : false, 'cta']], true);
    run(null);
    const keep = await d;
    if (!keep) return;
    if (main.checked && neutral) {
      await act('voices.sample', { id: v.id, path: neutral });
      toast(L('The neutral clip is the voice’s sample now: check its text and click “Clone voice”.'));
    } else toast(L('The moods are being cloned one after another.'));
    for (const [mood, i] of keep) await act('moods.set', { id: v.id, mood, path: res.candidates[mood][i].path });
  }

  // ---------------------------------------------------------------- pronunciation
  function trainCard(v) {
    if (!model('omnivoice') || !model('asr')) return null;
    let lang = v.language || 'en', from = '';
    const source = div('col'), note = p('muted small');
    const sources = () => {
      const seed = ready('seedvc'), list = [['', L('Its own takes')], ...(seed ? [['model', L('A native narrator: the model’s own voice')], ...S.voices.filter(x => x.id !== v.id && x.ready && x.language === lang).map(x => [x.id, L('A native narrator: %@', x.name)])] : [])];
      if (!list.some(x => x[0] === from)) from = '';
      const say = () => { note.textContent = from ? L('A native speaker reads the learning phrases and Seed-VC gives the reading this voice: the accent goes, the voice sounds a little less like the sample.') : L('The voice learns from its own takes: that helps in another language than its sample, but an accent in the sample’s own language stays.') + (seed ? '' : ' ' + L('A native narrator removes it and needs Seed-VC.')); };
      say();
      fill(source, field(L('Learns from'), select(list, from, x => { from = x; say(); })), note, !seed && div('row', btn(L('Open Models'), 'package', () => nav('models'), 'sm')));
    };
    const info = div('col'), busy = progressLine(() => S.jobs.find(j => j.kind === 'train' && active(j) && j.title.startsWith(v.name)));
    const rounds = div('list');
    const running = () => S.jobs.find(j => j.kind === 'train' && active(j) && j.title === v.name + ' · ' + lang);
    let asked = 0;
    const showRounds = async () => {
      const job = running(), n = ++asked;
      let r;
      try { r = await call('voices.rounds', { id: v.id, language: lang }); } catch { return; }
      if (n !== asked) return;
      const rows = job ? (liveRounds[job.id] || []).map(x => ({ ...x, sample: x.sample || (x.round === 0 ? r.original : null) })) : r.rows;
      const use = async x => {
        await act('voices.train_use', { id: v.id, language: lang, round: x });
        toast(x ? L('The voice now speaks this language from round %ld.', x) : L('The voice speaks this language from its original sample again.'));
      };
      fill(rounds, rows.map(x => {
        const tone = x.pronunciation >= 0.85 ? 'ok' : x.pronunciation >= 0.6 ? 'warn' : 'err', kept = !job && x.round === r.kept, mark = icon('check', 16);
        mark.style.visibility = kept ? '' : 'hidden';
        return div('item', h('span.ok', { title: kept ? L('The voice speaks this language from this sample') : '' }, mark), h('span.b.grow', null, x.round ? L('Round %ld', x.round) : L('Original sample')),
          badge(L('pronunciation %.0f%%', x.pronunciation * 100), tone), badge(L('likeness %.0f%%', x.likeness * 100)),
          x.sample && playBtn(fileURL(x.sample, v.stamp + '-' + x.pronunciation)), !job && !kept && (!x.round || x.sample) && btn(L('Use'), null, () => use(x.round), 'sm'));
      }), !job && r.kept > 0 && div('row', btn(L('Back to the original sample'), 'undo-2', () => use(0), 'sm')));
    };
    const show = () => {
      showRounds();
      const t = v.training[lang];
      fill(info, t?.original ? div('row', badge(L('Pronunciation · %@', langName(lang)), 'accent'), h('span.small', null, L('%.0f%% · likeness %.0f%%%@', (t.trained || t.original).pronunciation * 100, (t.trained || t.original).likeness * 100, t.trained ? L(' · trained') : ''))) : p('muted small', L('not trained yet')));
    };
    show();
    sources();
    on('engines', source, sources);
    let seen = '';
    on('jobs', rounds, () => {
      const job = running(), t = job?.train;
      if (t) { const list = liveRounds[job.id] ||= []; if (!list.some(x => x.round === t.round)) list.push(t); }
      const now = job ? job.id + ':' + (liveRounds[job.id]?.length || 0) : '';
      if (now !== seen) { seen = now; showRounds(); }
    });
    const pickLang = select(langOptions('').slice(1), lang, x => { lang = x; show(); sources(); }, { style: 'width: 210px', 'aria-label': L('Language') });
    return card('graduation-cap', L('Clean pronunciation'), null, p('muted', L('Speech already works by itself. Train only if you want to improve it.')), div('row', pickLang, btn(L('Train…'), 'graduation-cap', async () => { const r = await task('voices.train', { id: v.id, language: lang, narrator: from || null }); if (r) toast(L('Done! The voice is selected on the Speech page.')); }), info), source, busy, rounds);
  }

  fill(root, div('split', h('section.card', null, h('header', null, h('h2', null, L('My voices')), btn('', 'import', importVoices, 'sm', L('Bring voices from another computer…'))), btn(L('New voice'), 'plus', () => add()), list), detail));
  refresh();
  on('voices models', root, refresh);
  return root;
}

/** OmniVoice speaks from a profile made by cloning; VoxCPM2 alone needs only the sample and its text. */
function cloned(v) { return v.ready || !!v.refText && !model('omnivoice'); }

/** Record / Stop button with the level in `status`. */
function recorder(status, ondone, limit, cls = '') {
  let going = false, old = '';
  const b = btn(L('Record'), 'mic', async () => {
    if (going) return stop();
    old = status.textContent;
    try { await call('rec.start', { seconds: limit || S.settings.recordLimit }); } catch (e) { return toast(e.message, true); }
    going = true;
    fill(b, icon('square', 15), L('Stop'));
    status.textContent = L('Speak naturally in a quiet room. Stop when you are done (at most %@).', clock(limit || S.settings.recordLimit));
  }, cls);
  async function stop() {
    if (!going) return;
    going = false;
    fill(b, icon('mic', cls ? 15 : 17), L('Record'));
    const r = await act('rec.stop');
    status.textContent = old;
    if (r) await ondone(r);
  }
  on('rec', b, r => { if (!going) return; status.textContent = '● ' + clock(r.seconds) + '  ' + '▮'.repeat(Math.min(24, Math.round(Math.sqrt(r.level) * 40))); if (r.full) stop(); });
  return b;
}
