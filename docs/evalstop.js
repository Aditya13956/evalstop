// Browser port of src/evalstop/core.py. tests/test_web.py checks that both give the same answers.
(function (root) {
  const BETS = Array.from({ length: 24 }, (_, i) => 0.01 * 95 ** (i / 23));

  class Bettor {
    constructor(m, size) {
      Object.assign(this, { m, size, logs: BETS.map(() => 0), seen: 0, total: 0, best: 0 });
    }
    add(x) {
      let m = this.m;
      if (this.size) m = (this.size * this.m - this.total) / (this.size - this.seen);
      this.seen++;
      this.total += x;
      if (this.size && this.total > this.size * (this.m + 1e-9)) this.best = Infinity;
      if (m <= 1e-12 || this.best === Infinity) return;
      const gain = x / m - 1;
      let top = -Infinity;
      for (let i = 0; i < BETS.length; i++) {
        this.logs[i] += Math.log1p(BETS[i] * gain);
        if (this.logs[i] > top) top = this.logs[i];
      }
      let sum = 0;
      for (const w of this.logs) sum += Math.exp(w - top);
      this.best = Math.max(this.best, top + Math.log(sum / BETS.length));
    }
  }

  class Gate {
    constructor({ margin = 0.05, alpha = 0.05, goal = "compare", size = 0 } = {}) {
      Object.assign(this, { margin, alpha, goal, size, bar: Math.log(2 / alpha), xs: [], sumA: 0, sumB: 0, verdict: "UNDECIDED" });
      const at = (d) => (1 + d) / 2;
      this.notWorse = new Bettor(at(-margin), size);
      this.better = new Bettor(at(0), size);
      this.worse = new Bettor(1 - at(goal === "no-regression" ? -margin : 0), size);
      this.notBetter = new Bettor(1 - at(margin), size);
    }
    add(a, b) {
      a = Number(a); b = Number(b);
      if (!(a >= 0 && a <= 1 && b >= 0 && b <= 1)) throw new Error("Scores must be between 0 and 1");
      const x = (1 + b - a) / 2;
      this.xs.push(x); this.sumA += a; this.sumB += b;
      this.notWorse.add(x); this.better.add(x);
      this.worse.add(1 - x); this.notBetter.add(1 - x);
      if (this.verdict === "UNDECIDED") this.verdict = this.decide();
      return this.verdict;
    }
    decide() {
      const won = (b) => b.best >= this.bar;
      if (won(this.better)) return "BETTER";
      if (won(this.worse)) return "WORSE";
      if (this.goal === "no-regression" && won(this.notWorse)) return "SAFE";
      if (this.goal === "compare" && won(this.notWorse) && won(this.notBetter)) return "SAME";
      if (this.goal === "improve" && won(this.notBetter)) return "NO_GAIN";
      return "UNDECIDED";
    }
    bound(xs) {
      let lo = 0, hi = 1;
      for (let k = 0; k < 14; k++) {
        const mid = (lo + hi) / 2, b = new Bettor(mid, this.size);
        for (const x of xs) { b.add(x); if (b.best >= this.bar) break; }
        if (b.best >= this.bar) lo = mid; else hi = mid;
      }
      return lo;
    }
    interval(n = this.xs.length) {
      const xs = this.xs.slice(0, n);
      if (this.size && n === this.size) { const d = (this.sumB - this.sumA) / n; return [d, d]; }
      return [2 * this.bound(xs) - 1, 1 - 2 * this.bound(xs.map((x) => 1 - x))];
    }
    result() {
      const n = this.xs.length, [low, high] = this.interval();
      return { verdict: this.verdict, used: n, mean_a: this.sumA / n, mean_b: this.sumB / n, difference: (this.sumB - this.sumA) / n, low, high };
    }
  }

  // Small seeded generator, so a run can be repeated.
  function random(seed) {
    return () => {
      seed = (seed + 0x6d2b79f5) | 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function shuffle(items, seed) {
    const r = random(seed), out = items.slice();
    for (let i = out.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [out[i], out[j]] = [out[j], out[i]]; }
    return out;
  }
  const WORDS = { pass: 1, passed: 1, true: 1, yes: 1, fail: 0, failed: 0, false: 0, no: 0 };
  const isList = (text) => !/^[\s\uFEFF]*[{[]/.test(text);
  // A plain list: one score per line, such as a column copied from a spreadsheet. Rows are matched by position,
  // so an empty row is an error: skipping it would pair every later score with the wrong example.
  function parseList(text, name) {
    const scores = new Map(), lines = text.replace(/^\uFEFF/, "").replace(/\s+$/, "").split(/\r?\n/);
    if (lines.length > 1 && /^"?(score|scores|result|results|current|new)"?$/i.test(lines[0].trim())) lines[0] = null;
    lines.forEach((line, i) => {
      if (line === null) return;
      const word = line.trim().toLowerCase(), where = `${name}, line ${i + 1}`;
      if (!word) throw new Error(`${where} is empty. Score a missing answer as 0 so the rows still match.`);
      const score = Object.hasOwn(WORDS, word) ? WORDS[word] : /^(\d+\.?\d*|\.\d+)$/.test(word) ? Number(word) : NaN;
      if (Number.isNaN(score)) throw new Error(`${where}: "${word.slice(0, 30)}" is not a score. Use one score per line: pass, fail, or a number from 0 to 1.`);
      if (score > 1) throw new Error(`${where}: ${word.slice(0, 30)} is above 1. Scores go from 0 to 1, so divide marks out of 100 by 100.`);
      scores.set(`row ${scores.size + 1}`, score);
    });
    if (!scores.size) throw new Error(`${name} is empty`);
    return scores;
  }
  function parse(text, name) {
    if (!text.trim()) throw new Error(`${name} is empty`);
    if (isList(text)) return parseList(text, name);
    const scores = new Map();
    text.replace(/^\uFEFF/, "").split(/\r?\n/).forEach((line, i) => {
      if (!line.trim()) return;
      let row;
      try { row = JSON.parse(line); } catch { throw new Error(`${name}, line ${i + 1}: not valid JSON`); }
      if (!row || !["string", "number"].includes(typeof row.id) || !["number", "boolean"].includes(typeof row.score)) throw new Error(`${name}, line ${i + 1}: needs "id" and a numeric "score"`);
      if (scores.has(String(row.id))) throw new Error(`${name}, line ${i + 1}: duplicate id ${row.id}`);
      if (!(Number(row.score) >= 0 && Number(row.score) <= 1)) throw new Error(`${name}, line ${i + 1}: score must be from 0 to 1`);
      scores.set(String(row.id), Number(row.score));
    });
    if (!scores.size) throw new Error(`${name} is empty`);
    return scores;
  }
  function pair(textA, textB) {
    const a = parse(textA, "Current version"), b = parse(textB, "New version");
    if (isList(textA) !== isList(textB)) throw new Error("Use the same format for both versions: two plain lists, or two files with ids.");
    if (isList(textA) && a.size !== b.size) throw new Error(`Current version has ${a.size} scores and new version has ${b.size}. Both need the same examples in the same order.`);
    const odd = [...a.keys()].find((k) => !b.has(k)) ?? [...b.keys()].find((k) => !a.has(k));
    if (odd !== undefined) throw new Error(`Both versions need the same ids. "${odd}" is in only one. Score failures as 0 instead of leaving them out.`);
    return [...a.keys()].sort().map((k) => [a.get(k), b.get(k)]);
  }
  root.evalstop = { Gate, random, shuffle, parse, pair };
})(typeof window === "undefined" ? module.exports : window);
