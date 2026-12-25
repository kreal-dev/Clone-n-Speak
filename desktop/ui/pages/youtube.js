// The "Import audio from YouTube" dialog: resolves with {path, title, seconds}, or null when closed.
import { L, S, act, btn, call, check, dialog, div, done, field, fill, h, p, progressLine, task } from '../core.js';

const MINUTES = 20;

/** Why this is not a link to one video, or null. */
function urlProblem(text) {
  const u = text.trim(), playlists = () => L('One video only. Playlists and channels are not supported.');
  if (!u) return L('Paste the link to one YouTube video.');
  if (u.length > 400) return L('This link is too long to be a YouTube video link.');
  let c;
  try { c = new URL(u); } catch { return L('Paste the link to one video (youtube.com/watch?v=…, /shorts/…).'); }
  const host = c.hostname, watch = ['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host);
  if (c.protocol !== 'https:' || (!watch && host !== 'youtu.be')) return L('Paste the link to one video (youtube.com/watch?v=…, /shorts/…).');
  const parts = c.pathname.split('/').filter(Boolean);
  let id;
  if (!watch) id = parts.length === 1 ? parts[0] : '';
  else if (parts.length === 2 && ['shorts', 'live', 'embed'].includes(parts[0])) id = parts[1];
  else if (c.pathname === '/watch') id = c.searchParams.getAll('v').length === 1 ? c.searchParams.get('v') : '';
  else return /^\/(playlist|@|channel|c\/|user\/)/.test(c.pathname) ? playlists() : L('Paste the link to one video (youtube.com/watch?v=…, /shorts/…).');
  if (!/^[\w-]{11}$/.test(id)) return c.searchParams.has('list') ? playlists() : L('The video ID in this link is missing or wrong. Copy the link again.');
  return null;
}

export function importYouTube() {
  let job = null, box, rights = false, agreed = false, busy = false, closed = false, touched = false;
  const url = h('input', { type: 'text', placeholder: L('https://www.youtube.com/watch?v=…'), 'aria-label': L('YouTube video link'), maxLength: 500 });
  const error = p('small err'), status = p('small muted'), prog = div('col');
  const refresh = () => {
    const why = urlProblem(url.value);
    error.textContent = touched && url.value.trim() && why ? why : '';
    url.disabled = busy;
    prog.querySelectorAll('input').forEach(x => { x.disabled = busy; });
    const go = box?.querySelector('button.cta');
    if (go) go.disabled = busy || !!why || !rights || !agreed;
  };
  url.addEventListener('input', () => { touched = url.value.length > 30; refresh(); });
  url.addEventListener('change', () => { touched = true; refresh(); });
  url.addEventListener('keydown', e => { if (e.key === 'Enter') { touched = true; refresh(); box.querySelector('button.cta').click(); } });
  const run = async () => {
    busy = true; status.textContent = ''; status.className = 'small muted'; refresh();
    let result = false;
    try {
      const id = await call('youtube.fetch', { url: url.value.trim(), consent: true, minutes: MINUTES });
      job = id;
      if (closed) act('jobs.stop', { id });
      fill(line, progressLine(() => S.jobs.find(j => j.id === id)));
      const j = await done(id);
      if (j.state === 'done') result = j.result;
      else { status.textContent = j.state === 'failed' ? L(j.error) : L('Nothing was downloaded.'); status.className = 'small ' + (j.state === 'failed' ? 'err' : 'muted'); }
    } catch (e) { status.textContent = e.message; status.className = 'small err'; }
    job = null; busy = false; fill(line); refresh();
    return result || false;
  };
  const line = div('col');
  const updater = div('row', btn(L('Update the downloader'), 'refresh-cw', async () => { if (await task('youtube.update', {}, id => fill(line, progressLine(() => S.jobs.find(j => j.id === id))))) { status.className = 'small ok'; status.textContent = L('The downloader is up to date.'); } fill(line); }, 'sm', L('YouTube changes often. If a video does not download, update this first.')));
  fill(prog, check(L('I own this recording or have the rights to use it'), false, v => { rights = v; refresh(); }),
    check(L('The speaker has agreed that their voice is used for this'), false, v => { agreed = v; refresh(); }));
  const result = dialog(L('Import audio from YouTube'), [p('muted', L('Downloads the sound of one video as a WAV file, for a voice sample or to convert.')),
    field(L('Video link'), url), error, p('muted small', L('One video only. Up to %ld minutes.', MINUTES)),
    field(L('Permission'), prog, L('Both are required.')), line, status, updater],
  [[L('Cancel'), null], [L('Download audio'), run, 'cta']]);
  box = document.body.lastElementChild;
  refresh();
  url.focus();
  return result.then(r => { closed = true; if (job) act('jobs.stop', { id: job }); return r || null; });
}
