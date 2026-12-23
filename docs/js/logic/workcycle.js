/* Pi Motion Cam web — repeated-action (cycle) estimation (pure logic, unit-tested in Node).
 * periodicity(series, dt): how regularly does a signal repeat? Autocorrelation after removing each channel's mean and linear trend.
 *   series: numbers, or equal-length vectors (e.g. small grey patches of the person, one every dt seconds): a movement is
 *   "the same" again only when the whole patch looks the same, so the full cycle is found, not its half.
 *   -> { period (s), rate (cycles/min), strength (0..1), cycles, rms } or null when it is not periodic enough. */
'use strict';
const SWork = (() => {
  function periodicity(series, dt = 0.1, o = {}) {
    const { minPeriod = 0.4, maxPeriod = 5, minStrength = 0.4, minCycles = 2.5 } = o, N = series.length;
    if (N < 30) return null;
    const vec = typeof series[0] === 'number' ? series.map(v => [v]) : series, C = vec[0].length, x = vec.map(() => new Float32Array(C));
    let sxx = 0; const mi = (N - 1) / 2; for (let i = 0; i < N; i++) sxx += (i - mi) ** 2;
    let energy = 0;
    for (let c = 0; c < C; c++) {   // detrend every channel with its least-squares line
      let m = 0, sxy = 0; for (let i = 0; i < N; i++) m += vec[i][c]; m /= N;
      for (let i = 0; i < N; i++) sxy += (i - mi) * (vec[i][c] - m);
      const b = sxy / sxx; for (let i = 0; i < N; i++) { const v = vec[i][c] - m - b * (i - mi); x[i][c] = v; energy += v * v; }
    }
    if (energy < 1e-9) return null;
    const e = x.map(v => v.reduce((s, q) => s + q * q, 0));
    const lo = Math.max(2, Math.floor(minPeriod / dt)), hi = Math.min(Math.floor(maxPeriod / dt), Math.floor(N / minCycles)), ac = new Array(hi + 2).fill(0);
    for (let l = 1; l <= hi + 1; l++) { let s = 0, a = 0, b = 0; for (let i = 0; i + l < N; i++) { const p = x[i], q = x[i + l]; for (let c = 0; c < C; c++) s += p[c] * q[c]; a += e[i]; b += e[i + l]; } ac[l] = s / Math.sqrt(a * b + 1e-12); }
    const peaks = []; for (let l = lo; l <= hi; l++) if (ac[l] >= minStrength && ac[l] > ac[l - 1] && ac[l] >= ac[l + 1]) peaks.push(l);
    // a real repeat first looks different, then the same again: require a dip before the peak (slow drift has none)
    const good = peaks.filter(p => ac[p] - Math.min(...ac.slice(1, p)) > 0.25); if (!good.length) return null;
    const top = Math.max(...good.map(l => ac[l])), l = good.find(p => ac[p] >= 0.75 * top);   // first strong peak = one full cycle, not a multiple
    const d = ac[l - 1] - 2 * ac[l] + ac[l + 1], shift = d ? 0.5 * (ac[l - 1] - ac[l + 1]) / d : 0, period = (l + Math.max(-1, Math.min(1, shift))) * dt;
    return { period: +period.toFixed(2), rate: +(60 / period).toFixed(1), strength: +ac[l].toFixed(2), cycles: +(N * dt / period).toFixed(1), rms: Math.sqrt(energy / N / C) };
  }
  const api = { periodicity };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
