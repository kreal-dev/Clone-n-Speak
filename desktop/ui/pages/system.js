// Jobs, API and Bridge, Data & Privacy, Settings, Log.
import { L, S, act, active, badge, bar, btn, call, card, check, clock, confirm, copyText, dialog, div, empty, field, fill, fire, gb, h, head, icon, nav, on, p, pick, seg, select, set, slider, toast, toggle } from '../core.js';
import { bridgeCard } from './bridge.js';

const KIND = { synth: ['Speech', 'audio-lines'], batch: ['Batch', 'list'], clone: ['Cloning', 'speech'], tools: ['Tools', 'sliders-horizontal'], separate: ['Separation', 'activity'], train: ['Training', 'graduation-cap'], install: ['Install', 'package'], download: ['Download', 'download'], convert: ['Convert', 'refresh-cw'], plugin: ['Plugin', 'puzzle'] };
const STATE = { queued: ['Queued', ''], running: ['Running', 'accent'], done: ['Done', 'ok'], failed: ['Failed', 'err'], stopped: ['Stopped', ''], interrupted: ['Interrupted', 'warn'] };

const PARAM = { text: 'Text', voice: 'Voice', language: 'Language', engine: 'Engine', model: 'Model', path: 'File', paths: 'Files', name: 'Name', mood: 'Mood', speed: 'Speed', format: 'Format' };
function paramText(v) {
  if (v?.chars) return L('(text of %lu characters)', v.chars);
  if (typeof v === 'boolean') return v ? L('Yes') : L('No');
  if (Array.isArray(v)) return v.map(paramText).join(', ');
  if (v && typeof v === 'object') return Object.entries(v).map(([k, x]) => k + ': ' + paramText(x)).join(', ');
  return S.voices.find(x => x.id === v)?.name || String(v);
}
/** What the task was started with, one row each. */
function params(values) {
  const rows = Object.entries(values || {});
  if (!rows.length) return p('muted small', L('No parameters.'));
  return h('dl.kv', null, rows.map(([k, v]) => [h('dt', null, PARAM[k] ? L(PARAM[k]) : k), h('dd.sel', null, paramText(v))]));
}

export function jobs() {
  const root = div('page'), stats = div('row'), list = div('col'), kinds = div(), filter = { show: 'all', kind: '' };
  let kindsShown = '';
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
    dialog(L('Task details'), [h('b.sel', null, j.title), h('div.col', null, h('label.f', null, L('Parameters')), params(j.params)), h('pre.log', null, j.log?.join('\n') || '—')], [[L('Copy log'), () => { copyText(j.log.join('\n')); return false; }], !active(j) && [L('Delete'), async () => { await act('jobs.remove', { ids: [id] }); }, 'bad'], [L('Close'), null, 'cta']].filter(Boolean), true);
  }
  const refresh = () => {
    const n = f => S.jobs.filter(f).length;
    clear.disabled = !n(j => !active(j));
    fill(stats, [['Active', active], ['Completed', j => j.state === 'done'], ['Failed or interrupted', j => ['failed', 'interrupted'].includes(j.state)], ['Stopped', j => j.state === 'stopped']].map(([t, f]) => h('div.card.stat', null, h('span.muted', null, L(t)), h('b', null, n(f)))));
    const present = [...new Set(S.jobs.map(j => j.kind))].sort();
    if (present.join() !== kindsShown) {   // rebuilt only when it changes: an open list must not close under the pointer
      kindsShown = present.join();
      if (!present.includes(filter.kind)) filter.kind = '';
      fill(kinds, present.length > 1 && select([['', L('All kinds')], ...present.map(k => [k, L(KIND[k]?.[0] || 'Task')])], filter.kind, v => { filter.kind = v; refresh(); }, { 'aria-label': L('Kind of task'), style: 'width: 200px' }));
    }
    const shown = S.jobs.filter(j => (!filter.kind || j.kind === filter.kind) && (filter.show === 'all' || (filter.show === 'active' ? active(j) : ['failed', 'interrupted'].includes(j.state))));
    fill(list, shown.length ? shown.slice(0, 100).map(row) : card(null, null, null, S.jobs.length ? empty('search', L('No matching tasks'), L('No task fits the chosen filter.')) : empty('history', L('No jobs yet'), L('Speech, conversions, training and downloads appear here with their progress and log.'), btn(L('Open Speech'), null, () => nav('synth'), 'cta'))));
  };
  list.style.gap = '10px';
  fill(root, head(L('Jobs'), L('Everything the app ran: progress, logs, results.'), clear), stats, div('row', seg([['all', L('All')], ['active', L('Active')], ['failed', L('Failed')]], 'all', v => { filter.show = v; refresh(); }), h('span.grow'), kinds), list);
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
    // the key is never written into these: they read it from CNS_KEY, so it stays out of shell history
    const curl = S.windows
      ? `# $env:CNS_KEY holds your API key\nInvoke-WebRequest ${url}/v1/audio/speech -Method Post -Headers @{ Authorization = "Bearer $env:CNS_KEY" } -ContentType 'application/json' -Body '{"model": "tts-1", "voice": "<voice name>", "input": "Hello from the API"}' -OutFile speech.wav`
      : `# CNS_KEY holds your API key\ncurl -s ${url}/v1/audio/speech -o speech.wav \\\n  -H "Authorization: Bearer $CNS_KEY" -H "Content-Type: application/json" \\\n  -d '{"model": "tts-1", "voice": "<voice name>", "input": "Hello from the API"}'`;
    const python = `# pip install openai\nimport os\nfrom openai import OpenAI\n\nclient = OpenAI(base_url="${url}/v1", api_key=os.environ["CNS_KEY"])\nclient.audio.speech.create(\n    model="tts-1", voice="<voice name>", input="Hello from the API",\n    response_format="wav",\n).write_to_file("speech.wav")`;
    const shownExample = (name, text, spoken) => {
      const copy = btn(L('Copy'), 'copy', () => copyText(text), 'sm');
      copy.setAttribute('aria-label', spoken);
      return div('col', div('row', h('b.grow', null, name), copy), h('pre.log', null, text));
    };
    fill(body, card('code-xml', L('Local API'), badge(L(st), tone), div('row nowrap', toggle(S.settings.apiEnabled, v => set({ apiEnabled: v }), L('Enable local API')), h('div', null, h('b', null, L('Enable local API')), p('muted small', L('Other apps and scripts on this Mac can make it speak. It listens on this Mac only and works offline.')))),
      a.error && p('err small', L(a.error)), h('div.card.inner', null, div('row nowrap', h('span.grow.sel', { style: 'font-family: var(--mono)' }, url), btn(L('Copy'), 'copy', () => copyText(url), 'sm'))),
      field(L('Port'), div('row', port, btn(L('Apply'), null, () => { const n = +port.value; if (!(n >= 1024 && n <= 65535)) return toast(L('A port is a number from 1024 to 65535.'), true); set({ apiPort: n }); })), L('Applying a new port restarts the API.'))),
    card('key-round', L('API key'), null, h('div.card.inner', null, div('row', h('span.grow.sel.ell', { style: 'font-family: var(--mono)' }, shown ? a.key : mask(a.key)), btn(shown ? L('Hide') : L('Show'), shown ? 'eye-off' : 'eye', () => { shown = !shown; refresh(); }, 'sm'), btn(L('Copy'), 'copy', () => copyText(a.key), 'sm'),
      btn(L('Rotate'), 'refresh-cw', async () => { if (await confirm(L('Create a new API key?'), L('Apps using the old key stop working.'), L('Create new key'))) { S.api = await act('api.rotate'); refresh(); } }, 'sm'))), p('muted small', L('Anyone who has this key can make this Mac speak and clone voices. Keep it private.'))),
    card('terminal', L('Quick start'), btn(L('Copy'), 'copy', () => copyText(example), 'sm'), p('muted small', L('Speak a sentence, wait for it, then download the audio.')), h('pre.log', null, example), p('muted small', L('Also: "voice" (an id from /v1/voices), "mood", "speed", "format": wav, m4a or flac. With "engine": "voxcpm2" add "instruction": "whispering, slowly" or "mode": "ultimate".'))),
    card('arrow-right', L('OpenAI clients'), null, p('muted small', L('Programs made for OpenAI speech work here too: change their base address and use your API key. The answer is the audio itself.')),
      shownExample(S.windows ? 'PowerShell' : 'curl', curl, L('Copy the curl example')), shownExample('Python', python, L('Copy the Python example')),
      p('muted small', L('"voice" is the name of one of your voices. "response_format": wav, flac or m4a. Also "speed" and, with VoxCPM2, "instructions".'))));
  };
  const recent = div('list');
  const showRecent = () => {
    const rows = S.jobs.filter(j => j.origin !== 'app').slice(0, 5);
    fill(recent, rows.length ? rows.map(j => {
      const [st, tone] = STATE[j.state];
      return div('item', h('div.grow.ell', { title: j.title }, j.title || j.kind), badge(L(st), tone), btn(L('Open in Jobs'), null, () => nav('jobs'), 'sm'));
    }) : p('muted small', L('No API jobs yet. Calls from other apps show up here.')));
  };
  const cli = div('col');
  const showCLI = v => {
    if (!v) return;
    const line = S.windows ? '' : 'export PATH="$HOME/.local/bin:$PATH"';
    fill(cli, div('row', v.state !== 'installed' && btn(L('Install the cns command'), 'terminal', async () => showCLI(await act('cli.install')), 'sm'),
      v.state === 'installed' && p('muted small sel', L('Installed: %@', v.path))),
      v.state === 'installed' && !v.onPath && line && [p('muted small', L('If the terminal does not find cns, add this line to %@ and open a new one:', '~/.profile')), h('pre.log', null, line)]);
  };
  act('cli.view').then(showCLI);
  const cliCard = card('terminal', L('Command line'), null, p('muted small', L('Speak from a terminal and from scripts with the cns command. It asks for your API key, or reads it from CNS_KEY.')),
    h('pre.log', null, 'cns say "Hello" --voice "<voice name>" -o hello.wav\ncns voices\ncns status'), cli);
  fill(root, head(L('API & Bridge'), L('Let other apps and scripts on this Mac use your voices.')), body, cliCard, card('history', L('Recent API jobs'), null, recent), bridgeCard());
  refresh();
  showRecent();
  on('api', root, refresh);
  on('job jobs', root, showRecent);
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
    fill(folders, rows.map(r => div('item', h('div.grow', null, h('b', null, L(r.title)), p('muted small ell sel', r.path), r.size != null && p('muted small', L('%@ size', gb(r.size))), r.id === 'cache' && p('muted small', L('This folder is shared with other programs. Remove models one by one on the Models page.'))), btn(L('Reveal'), 'folder', () => act('reveal', { path: r.path }), 'sm'),
      ['cache', 'engines'].includes(r.id) ? btn(L('Open Models'), 'package', () => nav('models'), 'sm') : r.id !== 'runtime' && btn(L('Delete'), 'trash-2', () => remove(r), 'sm bad'))));
  };
  const NOTE = { outputs: 'Delete all generated audio? It is moved to the Trash.', logs: 'Delete logs? Audio you generated is kept.', jobs: 'Delete job history? Audio you generated is kept.',
    api: 'Delete files received and produced by the local API? They are moved to the Trash.', bridge: 'Delete Bridge devices and their keys? They are moved to the Trash; devices must pair again.' };
  const remove = async r => {
    const text = r.id === 'outputs' ? L('Only the files the app made there are removed: recordings, subtitles and the Batch, Converted and Separated folders.') : NOTE[r.id] ? '' : L('The files will be moved to the Trash.');
    if (!await confirm(NOTE[r.id] ? L(NOTE[r.id]) : L('Delete “%@”?', L(r.title)), [text, r.path].filter(Boolean).join(' '), L('Move to Trash'), true)) return;
    await act('privacy.delete', { id: r.id });
    load();
  };
  const removeAll = async () => {
    const n = S.jobs.filter(active).length;
    const first = L('Delete all app data? These go to the Trash: voices and recordings, history and jobs, logs, engines, voice models and training, plugins, API and Bridge data. Generated audio in Music and the shared Hugging Face folder stay. You can undo this only by restoring from the Trash; once the Trash is emptied it is final.');
    if (!await confirm(L('Delete all app data…'), first + (n ? ' ' + L('Wait until the running tasks are finished, or stop them on the Jobs page.') : ''), L('Continue'), true)) return;
    if (!await confirm(L('Delete all app data…'), L('Last check: move everything to the Trash and quit the app now?'), L('Move to Trash and quit'), true)) return;
    try { await call('privacy.wipe'); toast(L('The app’s data is in the Trash. The app is closing.')); }
    catch (e) { toast(e.message, true); }
  };
  const off = badge(S.settings.offline ? L('Offline mode is on') : L('Offline mode is off'), S.settings.offline ? 'ok' : '');
  fill(root, head(L('Data & Privacy'), L('What stays on this Mac, what can go online, and where your files live.')),
    card('hard-drive', L('On this Mac'), null, p('muted', L('Voices, recordings, models and history stay on this Mac. Nothing is uploaded unless you use a feature marked Online.')), div('row', off, btn(L('Open Settings'), 'settings', () => nav('settings')))),
    card('globe', L('What goes online'), null, p('muted', L('Features that talk to other servers. Everything else works without a connection.')), online), card('folder', L('Where your files live'), null, folders, p('muted small', L("Moves the app's data folder to the Trash. Models in the shared Hugging Face folder and audio in your Music folder stay.")),
      div('row', btn(L('Delete all app data…'), 'trash-2', removeAll, 'bad'))),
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
      card('globe', L('Offline mode'), null, flag('offline', 'Offline mode', 'Nothing goes online: Edge TTS and downloads are refused, everything local keeps working.'),
        div('row', btn(L('Reset network permissions'), 'undo-2', async () => { await act('privacy.reset'); toast(L('Network permissions are reset.')); }, 'sm', L('Forget what you agreed to share. Each network feature asks again the next time you use it.')))),
      card('sliders-horizontal', L('Advanced generation') + ' · OmniVoice', btn(L('Restore defaults'), 'undo-2', async () => { await set(Object.fromEntries(['numStep', 'guidance', 'tShift', 'classTemp', 'posTemp', 'layerPenalty', 'normalizeText', 'adaptAccent', 'studioSound', 'seed', 'voxCfg', 'voxSteps', 'voxRetry'].map(k => [k, S.defaults[k]]))); refresh(); }, 'sm'),
        num('numStep', 'Decoding steps', 8, 64, 1, 'Higher is cleaner and more stable, but slower. 32 is standard.'), num('guidance', 'Text guidance strength', 0, 5, 0.1, 'Higher gives crisper diction, lower gives more natural intonation.'), num('tShift', 'Schedule shift (t_shift)', 0.05, 1, 0.05, 'Fine-tunes the noise schedule. Default is 0.1.'),
        num('classTemp', 'Token temperature', 0, 1.5, 0.05, '0 is deterministic. 0.3–0.7 adds more variety.'), num('posTemp', 'Position temperature', 0, 10, 0.5, 'Order in which tokens are revealed. Default is 5.'), num('layerPenalty', 'Codebook layer penalty', 0, 10, 0.5, 'Default is 5.'),
        flag('normalizeText', 'Read numbers as words (2025 → дві тисячі двадцять п’ять)'), flag('adaptAccent', 'Remove the sample’s accent when the text is in another language (learned once per voice, about a minute)'), flag('studioSound', 'Studio sound: clean samples, clear and bright speech'), seedField()),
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
      card('folder', L('App folder'), null, h('span.muted.sel', null, S.support), div('row', btn(L('Show in Finder'), 'external-link', () => act('reveal', { path: S.support })), btn(L('Data & Privacy'), 'hand', () => nav('privacy')), btn(L('Log'), 'list', () => nav('log'))))];
    },
  };
  const seedField = () => field(L('Seed'), h('input', { type: 'text', value: st.seed, style: 'width: 140px', onchange: e => set({ seed: Math.max(-1, parseInt(e.target.value) || (e.target.value === '0' ? 0 : -1)) }) }), L('-1 gives a different result each time. A number gives a repeatable result.'));
  const refresh = () => fill(body, draw[tab]());
  fill(root, head(L('Settings'), L('Language, appearance, generation, memory and the engine.')), div('row', seg([['general', L('General'), 'sliders-horizontal'], ['look', L('Appearance'), 'palette'], ['audio', L('Audio'), 'audio-lines'], ['storage', L('Storage'), 'hard-drive']], tab, t => { tab = t; refresh(); })), body);
  refresh();
  on('models', root, () => tab === 'storage' && refresh());
  return root;
}

/** What the app and the engine report while they work (the Mac app's Log window). */
export function log() {
  const root = div('page'), box = h('pre.log.live', { tabIndex: 0, 'aria-label': L('Log') });
  let lines = [], early = [], loaded = false;
  const draw = () => { box.textContent = lines.join('\n') || L('Nothing yet.'); };
  const add = line => {
    if (!loaded) return early.push(line);
    const atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 20;
    lines.push(line);
    if (lines.length > 1500) lines = lines.slice(-1200);
    draw();
    if (atEnd) box.scrollTop = box.scrollHeight;
  };
  on('log', root, add);
  act('log').then(got => {
    lines = got || [];
    loaded = true;
    lines.push(...early.filter(x => !lines.includes(x)));
    draw();
    box.scrollTop = box.scrollHeight;
  });
  const sep = S.windows ? '\\' : '/';
  fill(root, head(L('Log'), L('What the app and the engine report while they work.'), div('row', btn(L('Copy all'), 'copy', () => copyText(lines.join('\n'))), btn(L('Logs folder'), 'folder', () => act('reveal', { path: S.support + sep + 'logs' })))), card(null, null, null, box));
  return root;
}
