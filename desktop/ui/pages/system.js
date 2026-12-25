// Jobs, API and Bridge, Data & Privacy, Settings.
import { L, S, act, active, badge, bar, btn, card, check, clock, confirm, copyText, dialog, div, empty, field, fill, fire, gb, h, head, icon, nav, on, p, pick, seg, select, set, slider, toast, toggle } from '../core.js';
import { bridgeCard } from './bridge.js';

const KIND = { synth: ['Speech', 'audio-lines'], batch: ['Batch', 'list'], clone: ['Cloning', 'speech'], tools: ['Tools', 'sliders-horizontal'], separate: ['Separation', 'activity'], train: ['Training', 'graduation-cap'], install: ['Install', 'package'], download: ['Download', 'download'], convert: ['Convert', 'refresh-cw'], plugin: ['Plugin', 'puzzle'] };
const STATE = { queued: ['Queued', ''], running: ['Running', 'accent'], done: ['Done', 'ok'], failed: ['Failed', 'err'], stopped: ['Stopped', ''], interrupted: ['Interrupted', 'warn'] };

export function jobs() {
  const root = div('page'), stats = div('row'), list = div('col'), filter = { show: 'all', kind: '' };
  const clear = btn(L('Clear finished'), 'trash-2', async () => { if (await confirm(L('Clear all finished tasks?'), L('This removes the record and its log, not the audio.'), L('Clear finished'))) act('jobs.remove', { ids: S.jobs.filter(j => !active(j)).map(j => j.id) }); });
  const row = j => {
    const [title, ic] = KIND[j.kind] || ['Task', 'cpu'], [st, tone] = STATE[j.state], b = active(j) && bar(j.progress);
    return h('div.card.inner', null, div('row nowrap', h('span.muted', null, icon(ic, 19)), h('div.grow', null, h('div.b.ell', { title: j.title }, L(j.title) || L(title)), p('muted small ell', [L(title), j.origin === 'api' ? 'API' : j.origin.startsWith('bridge:') && 'Bridge', new Date(j.created * 1000).toLocaleString(S.language, { dateStyle: 'short', timeStyle: 'short' }), j.finished && j.started && clock(j.finished - j.started), j.state === 'running' && j.status].filter(Boolean).join(' · ')),
      j.error && j.state === 'failed' && p('err small sel', L(j.error))), badge(L(st), tone), active(j) && btn(L('Stop'), 'square', () => act('jobs.stop', { id: j.id }), 'sm'), j.canRetry && ['failed', 'stopped'].includes(j.state) && btn(L('Retry'), 'rotate-cw', () => act('jobs.retry', { id: j.id }), 'sm'),
      j.state === 'done' && j.result?.path && btn('', 'folder', () => act('reveal', { path: j.result.path }), 'sm', L('Show in Finder')), btn('', 'info', () => details(j.id), 'sm', L('Details'))), b);
  };
  async function details(id) {
    const j = await act('jobs.get', { id });
    if (!j) return;
    dialog(L('Task details'), [h('b.sel', null, j.title), h('pre.log', null, j.log?.join('\n') || '—')], [[L('Copy log'), () => { copyText(j.log.join('\n')); return false; }], !active(j) && [L('Delete'), async () => { await act('jobs.remove', { ids: [id] }); }, 'bad'], [L('Close'), null, 'cta']].filter(Boolean), true);
  }
  const refresh = () => {
    const n = f => S.jobs.filter(f).length;
    clear.disabled = !n(j => !active(j));
    fill(stats, [['Active', active], ['Completed', j => j.state === 'done'], ['Failed or interrupted', j => ['failed', 'interrupted'].includes(j.state)], ['Stopped', j => j.state === 'stopped']].map(([t, f]) => h('div.card.stat', null, h('span.muted', null, L(t)), h('b', null, n(f)))));
    const shown = S.jobs.filter(j => filter.show === 'all' || (filter.show === 'active' ? active(j) : ['failed', 'interrupted'].includes(j.state)));
    fill(list, shown.length ? shown.slice(0, 100).map(row) : card(null, null, null, S.jobs.length ? empty('search', L('No matching tasks'), L('No task fits the chosen filter.')) : empty('history', L('No jobs yet'), L('Speech, conversions, training and downloads appear here with their progress and log.'), btn(L('Open Speech'), null, () => nav('synth'), 'cta'))));
  };
  list.style.gap = '10px';
  fill(root, head(L('Jobs'), L('Everything the app ran: progress, logs, results.'), clear), stats, div('row', seg([['all', L('All')], ['active', L('Active')], ['failed', L('Failed')]], 'all', v => { filter.show = v; refresh(); })), list);
  refresh();
  on('job jobs', root, refresh);
  return root;
}

export function api() {
  const root = div('page'), body = div('col'), mask = k => k.slice(0, 4) + '•••…••••••••';
  body.style.gap = '16px';
  let shown = false;
  const refresh = () => {
    const a = S.api, url = 'http://127.0.0.1:' + a.port, [st, tone] = { running: ['Running', 'ok'], starting: ['Starting', 'accent'], error: ['Error', 'err'], off: ['Off', ''] }[a.state];
    const port = h('input', { type: 'text', value: a.port, style: 'width: 110px', inputMode: 'numeric' });
    const example = S.windows
      ? `$key = '<your key>'\n$h = @{ Authorization = "Bearer $key" }\n\n# 1. Start speaking: the answer holds a jobId\n$job = Invoke-RestMethod ${url}/v1/synthesize -Method Post -Headers $h -ContentType 'application/json' -Body '{"text": "Hello from the API", "engine": "omnivoice"}'\n\n# 2. Ask until "state" is "succeeded"\nInvoke-RestMethod ${url}/v1/jobs/$($job.jobId) -Headers $h\n\n# 3. Download the audio\nInvoke-WebRequest ${url}/v1/jobs/$($job.jobId)/output -Headers $h -OutFile speech.wav`
      : `export CNS_KEY='<your key>'\n\n# 1. Start speaking: the answer holds a jobId\ncurl -s ${url}/v1/synthesize -H "Authorization: Bearer $CNS_KEY" -H 'Content-Type: application/json' -d '{"text": "Hello from the API", "engine": "omnivoice"}'\n\n# 2. Ask until "state" is "succeeded"\ncurl -s ${url}/v1/jobs/<jobId> -H "Authorization: Bearer $CNS_KEY"\n\n# 3. Download the audio\ncurl -s ${url}/v1/jobs/<jobId>/output -H "Authorization: Bearer $CNS_KEY" -o speech.wav`;
    fill(body, card('code-xml', L('Local API'), badge(L(st), tone), div('row nowrap', toggle(S.settings.apiEnabled, v => set({ apiEnabled: v }), L('Enable local API')), h('div', null, h('b', null, L('Enable local API')), p('muted small', L('Other apps and scripts on this Mac can make it speak. It listens on this Mac only and works offline.')))),
      a.error && p('err small', L(a.error)), h('div.card.inner', null, div('row nowrap', h('span.grow.sel', { style: 'font-family: var(--mono)' }, url), btn(L('Copy'), 'copy', () => copyText(url), 'sm'))),
      field(L('Port'), div('row', port, btn(L('Apply'), null, () => { const n = +port.value; if (!(n >= 1024 && n <= 65535)) return toast(L('A port is a number from 1024 to 65535.'), true); set({ apiPort: n }); })), L('Applying a new port restarts the API.'))),
    card('key-round', L('API key'), null, h('div.card.inner', null, div('row', h('span.grow.sel.ell', { style: 'font-family: var(--mono)' }, shown ? a.key : mask(a.key)), btn(shown ? L('Hide') : L('Show'), shown ? 'eye-off' : 'eye', () => { shown = !shown; refresh(); }, 'sm'), btn(L('Copy'), 'copy', () => copyText(a.key), 'sm'),
      btn(L('Rotate'), 'refresh-cw', async () => { if (await confirm(L('Create a new API key?'), L('Apps using the old key stop working.'), L('Create new key'))) { S.api = await act('api.rotate'); refresh(); } }, 'sm'))), p('muted small', L('Anyone who has this key can make this Mac speak and clone voices. Keep it private.'))),
    card('terminal', L('Quick start'), btn(L('Copy'), 'copy', () => copyText(example), 'sm'), p('muted small', L('Speak a sentence, wait for it, then download the audio.')), h('pre.log', null, example), p('muted small', L('Also: "voice" (an id from /v1/voices), "mood", "speed", "format": wav, m4a or flac. With "engine": "voxcpm2" add "instruction": "whispering, slowly" or "mode": "ultimate".'))));
  };
  fill(root, head(L('API & Bridge'), L('Let other apps and scripts on this Mac use your voices.')), body, bridgeCard());
  refresh();
  on('api', root, refresh);
  return root;
}

export function privacy() {
  const root = div('page'), folders = div('list'), online = div('list');
  const refresh = () => {
    const st = S.settings;
    fill(online, [['Edge TTS', 'Microsoft speech servers', 'the text you want to hear', 'Only when you choose an Edge voice and generate speech.', st.edgeConsent ? ['Allowed', 'accent'] : ['Not allowed', '']], [L('Model and tool downloads'), 'Hugging Face, GitHub, PyPI, pytorch.org', 'the names of the files you download', 'Only when you press a download button.', ['Asked', '']],
      [L('YouTube import'), 'YouTube', 'the link of the video', 'Only when you import a video, after you confirm the rights.', ['Asked', '']],
      [L('Search for voice models'), 'Hugging Face', 'the words you type', 'Only when you press Search on the Models page.', ['Asked', '']], ['Bridge', 'Cloudflare', 'audio, texts and results of the devices you approved', 'Only while Bridge is on.', ['running', 'starting'].includes(S.bridge.state) ? ['On', 'warn'] : ['Off', '']]].map(([t, to, what, when, [state, tone]], i) =>
      div('item', h('div.grow', null, h('b', null, t), p('muted small', L('To: %@', L(to))), p('muted small', L('Sends: %@', L(what))), p('muted small', L(when))), div('col', badge(L(state), tone), i === 0 && st.edgeConsent && btn(L('Revoke consent'), null, () => set({ edgeConsent: false, engine: st.engine === 'edge' ? 'omnivoice' : st.engine }).then(refresh), 'sm')))));
  };
  const load = async () => {
    const rows = await act('privacy.folders') || [];
    fill(folders, rows.map(r => div('item', h('div.grow', null, h('b', null, L(r.title)), p('muted small ell sel', r.path), r.size != null && p('muted small', L('%@ size', gb(r.size)))), btn(L('Reveal'), 'folder', () => act('reveal', { path: r.path }), 'sm'),
      ['cache', 'engines'].includes(r.id) ? btn(L('Open Models'), 'package', () => nav('models'), 'sm') : !['outputs', 'runtime'].includes(r.id) && btn(L('Delete'), 'trash-2', async () => { if (await confirm(L('Delete “%@”?', L(r.title)), L('The files will be moved to the Trash.') + ' ' + r.path, L('Move to Trash'), true)) { await act('privacy.delete', { id: r.id }); load(); } }, 'sm bad'))));
  };
  const off = badge(S.settings.offline ? L('Offline mode is on') : L('Offline mode is off'), S.settings.offline ? 'ok' : '');
  fill(root, head(L('Data & Privacy'), L('What stays on this Mac, what can go online, and where your files live.')),
    card('hard-drive', L('On this Mac'), null, p('muted', L('Voices, recordings, models and history stay on this Mac. Nothing is uploaded unless you use a feature marked Online.')), div('row', off, btn(L('Open Settings'), 'settings', () => nav('settings')))),
    card('globe', L('What goes online'), null, p('muted', L('Features that talk to other servers. Everything else works without a connection.')), online), card('folder', L('Where your files live'), null, folders),
    card('hand', L('Voice rights and consent'), null, h('ul', { style: 'margin: 0; padding-left: 20px; color: var(--muted)' }, ["Clone only voices you have the rights and the speaker's consent to use.", 'Do not present generated speech as a real person speaking.', 'Laws about voices and recordings differ between countries; you are responsible for following yours.'].map(t => h('li', null, L(t))))));
  refresh(); load();
  return root;
}

let tab = 'general';
export function settings() {
  const root = div('page'), body = div('col'), st = S.settings;
  body.style.gap = '16px';
  const num = (key, label, min, max, step, hint) => div('col', slider(L(label), { min, max, step, value: st[key], def: S.defaults[key], tall: true }, v => set({ [key]: v })), hint && p('muted small', L(hint)));
  const flag = (key, label, hint) => check(L(label), st[key], v => set({ [key]: v }), hint && L(hint));
  const draw = {
    general: () => [card('globe', L('Interface'), null, field(L('Interface language'), select([['system', L('System')], ['en', 'English'], ['ru', 'Русский']], st.uiLanguage, v => set({ uiLanguage: v }).then(() => location.reload()), { style: 'width: 220px' }), L('Language of the menus, buttons and hints. “System” follows your Mac.'))),
      card('circle-play', L('Playback'), null, flag('autoplay', 'Play the result as soon as it’s ready')),
      card('sparkles', L('Auto-improve'), null, p('muted', L('Switch it on next to the Speak button. Each phrase is spoken several times and the best take is kept — slower, but the stress, the accent and the likeness come out best.')),
        num('improveAttempts', 'Takes per phrase', 1, 6, 1, 'How many takes of each phrase are compared. The best one is kept: fewest recognition errors, most native pronunciation, most like the sample, dictionary stress.'), num('improveThreshold', 'Allowed mismatch', 0.01, 0.3, 0.01, 'Share of characters that may differ between the text and what Whisper hears. Lower is stricter.'), flag('prepareText', 'Prepare Ukrainian text: abbreviations, years, units, apostrophes')),
      card('globe', L('Offline mode'), null, flag('offline', 'Offline mode', 'Nothing goes online: Edge TTS and downloads are refused, everything local keeps working.')),
      card('sliders-horizontal', L('Advanced generation') + ' · OmniVoice', btn(L('Restore defaults'), 'undo-2', async () => { await set(Object.fromEntries(['numStep', 'guidance', 'tShift', 'classTemp', 'posTemp', 'layerPenalty', 'normalizeText', 'adaptAccent', 'seed', 'voxCfg', 'voxSteps', 'voxRetry'].map(k => [k, S.defaults[k]]))); refresh(); }, 'sm'),
        num('numStep', 'Decoding steps', 8, 64, 1, 'Higher is cleaner and more stable, but slower. 32 is standard.'), num('guidance', 'Text guidance strength', 0, 5, 0.1, 'Higher gives crisper diction, lower gives more natural intonation.'), num('tShift', 'Schedule shift (t_shift)', 0.05, 1, 0.05, 'Fine-tunes the noise schedule. Default is 0.1.'),
        num('classTemp', 'Token temperature', 0, 1.5, 0.05, '0 is deterministic. 0.3–0.7 adds more variety.'), num('posTemp', 'Position temperature', 0, 10, 0.5, 'Order in which tokens are revealed. Default is 5.'), num('layerPenalty', 'Codebook layer penalty', 0, 10, 0.5, 'Default is 5.'),
        flag('normalizeText', 'Read numbers as words (2025 → дві тисячі двадцять п’ять)'), flag('adaptAccent', 'Remove the sample’s accent when the text is in another language (learned once per voice, about a minute)'), seedField()),
      card('sliders-horizontal', L('Advanced generation') + ' · VoxCPM2', null, num('voxSteps', 'Decoding steps', 4, 30, 1, 'More steps can sound cleaner but take longer. 10 is standard.'), num('voxCfg', 'Closeness', 1, 4, 0.1, 'Higher keeps closer to the description and the sample, lower gives freer, more varied speech. 2 is standard.'), flag('voxRetry', 'Speak a phrase again when it came out broken', 'The model notices takes that are far too long for their text. Works when the sound is not played live.'))],
    look: () => [card('sun', L('Mode'), null, seg([['light', L('Light'), 'sun'], ['dark', L('Dark'), 'moon'], ['system', L('System'), 'cpu']], st.theme, async v => { await set({ theme: v }); fire('retheme'); })),
      card('palette', L('Color palette'), null, p('muted', L('Applies to the whole app at once.')), div('row', S.themes.map(t => { const c = t[document.documentElement.dataset.mode]; return h('button', { type: 'button', 'aria-pressed': String(st.palette === t.id), title: t.title, onclick: async () => { await set({ palette: t.id }); fire('retheme'); refresh(); },
        style: `width: 118px; padding: 10px; border-radius: 12px; text-align: left; background: ${c.surface}; color: ${c.text}; border: 2px solid ${st.palette === t.id ? 'var(--accent)' : c.border}` }, h('span', { style: 'display: flex; gap: 5px; margin-bottom: 8px' }, [c.cta, c.accent, c.background, c.ok].map(x => h('i', { style: `width: 18px; height: 18px; border-radius: 50%; background: ${x}; border: 1px solid ${c.border}` }))), h('span.small.b', null, t.title)); })))],
    audio: () => [card('download', L('Export'), null, p('muted', L('New recordings are kept as WAV, and a copy in this format is saved next to each one. Greyed formats need ffmpeg.')), div('cols', field(L('Export format'), select([['wav', 'WAV'], ...['mp3', 'm4a', 'flac', 'alac', 'ogg'].map(f => [f, f.toUpperCase(), !S.ffmpeg])], st.exportFormat, v => set({ exportFormat: v }).then(refresh))),
      ['mp3', 'm4a'].includes(st.exportFormat) ? field(L('Quality'), select([[-1, L('Default (192 kbps)')], ...[96, 128, 256, 320].map(k => [k, k + ' kbps'])], st.exportQuality, v => set({ exportQuality: +v }))) : st.exportFormat === 'ogg' ? field(L('Quality'), select([[-1, L('Default (5)')], [3, L('3 · smaller')], [7, L('7 · better')], [10, L('10 · best')]], st.exportQuality, v => set({ exportQuality: +v }))) : p('muted small', L('Lossless: no setting')))),
      card('folder', L('Recordings'), null, h('span.muted.sel', null, S.outputs), div('row', btn(L('Choose…'), 'folder', async () => { const [d] = await pick({ directory: true }); if (d) { await set({ outputsDir: d }); S.outputs = d; refresh(); } }), btn(L('Show in Finder'), 'external-link', () => act('reveal', { path: S.outputs }))))],
    storage: () => {
      const info = p('muted');
      act('hardware').then(x => { if (x) info.textContent = [x.gpu ? L('%@: %@ GB, %@ GB free now.', x.gpu, x.vram_total, x.vram_free) : L('No NVIDIA graphics card found.'), x.ram_total && L('Memory: %@ GB, %@ GB free.', x.ram_total, x.ram_free)].filter(Boolean).join(' '); });
      return [card('cpu', L('Memory & speed'), null, info, div('cols', field(L('The engine runs on'), select([['auto', L('Automatic: graphics card when there is one')], ['cuda', L('Graphics card')], ['cpu', L('Processor (slow, needs no video memory)')]], st.device, v => set({ device: v }))),
        field(L('One model at a time'), select([['auto', L('Automatic: on cards under 10 GB')], ['1', L('Always')], ['0', L('Never: faster, needs more memory')]], st.lowMemory == null ? 'auto' : st.lowMemory ? '1' : '0', v => set({ lowMemory: v === 'auto' ? null : v === '1' }))),
        field(L('Free memory when idle'), select([[1, L('after 1 minute')], [3, L('after 3 minutes')], [10, L('after 10 minutes')], [30, L('after 30 minutes')], [0, L('never')]], st.idleUnloadMinutes, v => set({ idleUnloadMinutes: +v }))))),
      card('hard-drive', L('Model folder'), null, p('muted', L('Where the speech and recognition models are stored (the Hugging Face cache). Models already downloaded there are found; new ones are saved there. Change it to keep them on an external disk.')), h('span.sel', null, S.models.cache),
        div('row', btn(L('Choose…'), 'folder', async () => { const [d] = await pick({ directory: true }); if (d) { await set({ hfCacheDir: d }); } }), st.hfCacheDir && btn(L('Default folder'), 'undo-2', () => set({ hfCacheDir: '' })), btn(L('Show in Finder'), 'external-link', () => act('reveal', { path: S.models.cache }))),
        field(L('Mirror'), h('input', { type: 'text', value: st.hfEndpoint, placeholder: 'https://huggingface.co', onchange: e => set({ hfEndpoint: e.target.value.trim() }) }))),
      card('folder', L('App folder'), null, h('span.muted.sel', null, S.support), div('row', btn(L('Show in Finder'), 'external-link', () => act('reveal', { path: S.support })), btn(L('Data & Privacy'), 'hand', () => nav('privacy'))))];
    },
  };
  const seedField = () => field(L('Seed'), h('input', { type: 'text', value: st.seed, style: 'width: 140px', onchange: e => set({ seed: Math.max(-1, parseInt(e.target.value) || (e.target.value === '0' ? 0 : -1)) }) }), L('-1 gives a different result each time. A number gives a repeatable result.'));
  const refresh = () => fill(body, draw[tab]());
  fill(root, head(L('Settings'), L('Language, appearance, generation, memory and the engine.')), div('row', seg([['general', L('General'), 'sliders-horizontal'], ['look', L('Appearance'), 'palette'], ['audio', L('Audio'), 'audio-lines'], ['storage', L('Storage'), 'hard-drive']], tab, t => { tab = t; refresh(); })), body);
  refresh();
  on('models', root, () => tab === 'storage' && refresh());
  return root;
}

