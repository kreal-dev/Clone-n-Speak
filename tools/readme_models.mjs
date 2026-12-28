// The models of Sources/voice-models.json as a README section, every language list folded. Usage: node tools/readme_models.mjs [--check]
import { readFileSync, writeFileSync } from 'node:fs';
const root = new URL('..', import.meta.url).pathname, file = root + 'README.md';
const { models } = JSON.parse(readFileSync(root + 'Sources/voice-models.json', 'utf8'));
const ru = readFileSync(root + 'Resources/ru.lproj/Localizable.strings', 'utf8');
const T = s => { const m = ru.match(new RegExp('^"' + s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/"/g, '\\\\"') + '" = "(.*)";$', 'm')); if (!m) throw new Error('No Russian for: ' + s); return m[1]; };
const W = {
  en: { t: s => s, clone: 'copies a voice', emotion: 'emotions', design: 'voice from a description', head: 'Speech models',
    lead: 'Models are downloaded inside the app. Paste a text, and the app sees its language and offers the models that speak it. By default they go to the Hugging Face cache; any other folder will do, an external disk too.',
    cols: ['Model', 'What it does', 'Strong', 'Weak', 'Size', 'License', 'Memory'], langs: n => n + ' languages', more: n => 'and ' + n + ' more', gb: 'GB', systems: ['Mac', 'Windows and Linux'], on: 'Runs on', own: 'personal use only', none: 'not stated', yes: 'Checked by us', no: 'Not checked by us yet', how: 'Emotions' },
  ru: { t: T, clone: 'копирует голос', emotion: 'эмоции', design: 'голос по описанию', head: 'Модели речи',
    lead: 'Модели скачиваются в самой программе. Вставьте текст: программа увидит его язык и предложит модели, которые на нём говорят. По умолчанию они лежат в кэше Hugging Face; можно выбрать любую папку, и на внешнем диске тоже.',
    langs: n => n + ' ' + { one: 'язык', few: 'языка', many: 'языков' }[new Intl.PluralRules('ru').select(n)], more: n => 'и ещё ' + n, gb: 'ГБ', systems: ['Mac', 'Windows и Linux'], on: 'Работает на', own: 'только для себя', none: 'не указана', yes: 'Проверено нами', no: 'Ещё не проверено нами', how: 'Эмоции' },
};
const section = lang => {
  const w = W[lang], names = new Intl.DisplayNames([lang], { type: 'language' });
  const label = { size: lang === 'ru' ? 'Размер' : 'Size', memory: lang === 'ru' ? 'Память' : 'Memory', license: lang === 'ru' ? 'Лицензия' : 'License' };
  const one = m => {
    const does = m.does.map(d => w[d]).join(', '), total = m.languages.length + (m.moreLanguages || 0);
    const where = [m.mac && w.systems[0], m.pc && w.systems[1]].filter(Boolean).join(', ');
    const size = [...new Set([m.mac, m.pc].filter(Boolean).map(x => x.gb))].map(g => g.toLocaleString(lang)).join(' / ');
    const list = [...new Set(m.languages.map(c => names.of(c)))].sort((a, b) => a.localeCompare(b, lang)).join(', ');
    return `**${m.title}** · ${does} · ${m.checked ? w.yes : w.no}<br>\n${w.t(m.strong)} ${w.t(m.weak)}${m.emotion ? `<br>\n${w.how}: ${w.t(m.emotion)}` : ''}<br>\n`
      + `<sub>${label.size}: ${size} ${w.gb} · ${label.memory}: ${m.ram} ${w.gb} · ${label.license}: ${m.license === 'not stated' ? w.none : m.license}${m.commercial === false ? ', ' + w.own : ''} · ${w.on}: ${where}</sub>\n\n`
      + `<details><summary>${w.langs(total)}</summary>\n\n${list}${m.moreLanguages ? ' ' + w.more(m.moreLanguages) : ''}.\n\n</details>\n`;
  };
  return `${w.lead}\n\n${models.map(one).join('\n')}`;
};
let text = readFileSync(file, 'utf8');
const before = text;
for (const lang of ['en', 'ru']) {
  const a = `<!-- models:${lang} -->`, b = `<!-- /models:${lang} -->`;
  if (!text.includes(a)) {
    const at = lang === 'en' ? text.indexOf('## Read this in your language') : text.indexOf('### Приватность');
    text = text.slice(0, at) + `${lang === 'en' ? '##' : '###'} ${W[lang].head}\n\n${a}\n${b}\n\n` + text.slice(at);
  }
  text = text.slice(0, text.indexOf(a) + a.length) + '\n' + section(lang) + text.slice(text.indexOf(b));
}
if (process.argv.includes('--check')) { if (text !== before) { console.error('README is behind voice-models.json: node tools/readme_models.mjs'); process.exit(1); } }
else writeFileSync(file, text);
