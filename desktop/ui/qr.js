// A small QR encoder (byte mode, error correction M, versions 1-10): enough for a web address. No DOM here.

// per version: error correction bytes per block, then the data bytes of every block
const BLOCKS = [[10, [16]], [16, [28]], [26, [44]], [18, [32, 32]], [24, [43, 43]], [16, [27, 27, 27, 27]], [18, [31, 31, 31, 31]],
  [22, [38, 38, 39, 39]], [22, [36, 36, 36, 37, 37]], [26, [43, 43, 43, 43, 44]]];
const ALIGN = [[], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50]];
const MASKS = [(r, c) => (r + c) % 2 === 0, r => r % 2 === 0, (r, c) => c % 3 === 0, (r, c) => (r + c) % 3 === 0,
  (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0, (r, c) => r * c % 2 + r * c % 3 === 0,
  (r, c) => (r * c % 2 + r * c % 3) % 2 === 0, (r, c) => ((r + c) % 2 + r * c % 3) % 2 === 0];

const EXP = [], LOG = [];
for (let i = 0, x = 1; i < 255; i++) { EXP[i] = EXP[i + 255] = x; LOG[x] = i; x <<= 1; if (x & 256) x ^= 0x11d; }
const mul = (a, b) => a && b ? EXP[LOG[a] + LOG[b]] : 0;

/** The Reed-Solomon remainder of one block. */
function correction(data, n) {
  let gen = [1];
  for (let i = 0; i < n; i++) gen = [...gen, 0].map((v, j) => v ^ mul(gen[j - 1] || 0, EXP[i]));
  const rem = new Array(n).fill(0);
  for (const byte of data) {
    const f = byte ^ rem.shift();
    rem.push(0);
    for (let j = 0; j < n; j++) rem[j] ^= mul(gen[j + 1], f);
  }
  return rem;
}

function codewords(bytes) {
  const v = BLOCKS.findIndex(([, sizes], i) => 4 + (i < 9 ? 8 : 16) + bytes.length * 8 <= sizes.reduce((a, b) => a + b) * 8) + 1;
  if (!v) throw new Error('too long for a QR code');
  const [ecc, sizes] = BLOCKS[v - 1], total = sizes.reduce((a, b) => a + b), bits = [];
  const put = (value, n) => { for (let i = n - 1; i >= 0; i--) bits.push(value >> i & 1); };
  put(4, 4);
  put(bytes.length, v < 10 ? 8 : 16);
  bytes.forEach(b => put(b, 8));
  put(0, Math.min(4, total * 8 - bits.length));
  while (bits.length % 8) bits.push(0);
  const data = [];
  for (let i = 0; i < bits.length; i += 8) data.push(parseInt(bits.slice(i, i + 8).join(''), 2));
  for (let i = 0; data.length < total; i++) data.push(i % 2 ? 0x11 : 0xec);
  const blocks = [];
  let at = 0;
  for (const n of sizes) blocks.push(data.slice(at, at += n));
  const checks = blocks.map(b => correction(b, ecc)), out = [];
  for (let i = 0; i < Math.max(...sizes); i++) blocks.forEach(b => i < b.length && out.push(b[i]));
  for (let i = 0; i < ecc; i++) checks.forEach(c => out.push(c[i]));
  return [v, out];
}

/** BCH check bits appended to `value`. */
function bch(value, poly, n) {
  let r = value << n;
  for (let i = 31; i >= n; i--) if (r >>> i & 1) r ^= poly << (i - n);
  return value << n | r;
}

function penalty(m) {
  const n = m.length;
  let score = 0, dark = 0;
  for (const lines of [m, m[0].map((_, c) => m.map(row => row[c]))]) {
    for (const line of lines) {
      for (let i = 1, run = 1; i <= n; i++) {
        if (i < n && line[i] === line[i - 1]) run++;
        else { if (run >= 5) score += run - 2; run = 1; }
      }
      const s = line.map(x => x ? 1 : 0).join('');
      for (let i = 0; i + 11 <= n; i++) { const w = s.substr(i, 11); if (w === '10111010000' || w === '00001011101') score += 40; }
    }
  }
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    if (m[r][c]) dark++;
    if (r && c && m[r][c] === m[r - 1][c] && m[r][c] === m[r][c - 1] && m[r][c] === m[r - 1][c - 1]) score += 3;
  }
  return score + Math.floor(Math.abs(dark * 100 / (n * n) - 50) / 5) * 10;
}

/** The code of `text` as rows of booleans (true is dark), without the quiet zone. */
export function qr(text) {
  const [v, words] = codewords([...new TextEncoder().encode(text)]), n = 17 + 4 * v;
  const m = Array.from({ length: n }, () => new Array(n).fill(false)), fixed = Array.from({ length: n }, () => new Array(n).fill(false));
  const put = (r, c, dark) => { m[r][c] = !!dark; fixed[r][c] = true; };
  for (let i = 0; i < n; i++) { put(6, i, i % 2 === 0); put(i, 6, i % 2 === 0); }
  for (const [r0, c0] of [[3, 3], [3, n - 4], [n - 4, 3]]) for (let r = -4; r <= 4; r++) for (let c = -4; c <= 4; c++) {
    const d = Math.max(Math.abs(r), Math.abs(c));
    if (r0 + r >= 0 && r0 + r < n && c0 + c >= 0 && c0 + c < n) put(r0 + r, c0 + c, d !== 2 && d !== 4);
  }
  const at = ALIGN[v - 1], end = at[at.length - 1];
  for (const r0 of at) for (const c0 of at) {
    if ((r0 === 6 && c0 === 6) || (r0 === 6 && c0 === end) || (r0 === end && c0 === 6)) continue;
    for (let r = -2; r <= 2; r++) for (let c = -2; c <= 2; c++) put(r0 + r, c0 + c, Math.max(Math.abs(r), Math.abs(c)) !== 1);
  }
  const format = mask => {
    const f = bch(mask, 0x537, 10) ^ 0x5412;   // level M is 00
    for (let i = 0; i < 15; i++) {
      const bit = f >> i & 1;
      put(i < 6 ? i : i < 8 ? i + 1 : n - 15 + i, 8, bit);
      put(8, i < 8 ? n - 1 - i : i === 8 ? 7 : 14 - i, bit);
    }
    put(n - 8, 8, true);
  };
  format(0);
  if (v >= 7) {
    const info = bch(v, 0x1f25, 12);
    for (let i = 0; i < 18; i++) { const a = n - 11 + i % 3, b = Math.floor(i / 3); put(b, a, info >> i & 1); put(a, b, info >> i & 1); }
  }
  let k = 0, up = true;
  for (let c = n - 1; c > 0; c -= 2, up = !up) {
    if (c === 6) c--;
    for (let i = 0; i < n; i++) {
      const r = up ? n - 1 - i : i;
      for (const x of [c, c - 1]) if (!fixed[r][x]) { m[r][x] = !!(words[k >> 3] >> (7 - (k & 7)) & 1); k++; }
    }
  }
  const flip = mask => { for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (!fixed[r][c] && MASKS[mask](r, c)) m[r][c] = !m[r][c]; };
  let best = 0, low = Infinity;
  for (let mask = 0; mask < 8; mask++) {
    flip(mask); format(mask);
    const score = penalty(m);
    if (score < low) { low = score; best = mask; }
    flip(mask);
  }
  flip(best); format(best);
  return m;
}
