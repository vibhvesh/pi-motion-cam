/* Pi Motion Cam web — repeated-action (cycle) estimation for "work activity" (pure logic, unit-tested in Node).
 * periodicity(series, dt): finds how regularly a signal repeats using autocorrelation after removing mean and linear trend.
 *   -> { period (s), rate (cycles/min), strength (0..1) } or null when it is not periodic enough.
 * Typical signals: motion energy inside the people's region, or a person's box height / centre going up and down
 * (digging, hammering, sweeping, lifting, milking...). */
'use strict';
const SWork = (() => {
  function resample(pts, dt) {       // pts [[t_ms, v]] -> uniform series every dt seconds (linear interpolation)
    if (pts.length < 2) return [];
    const out = [], t0 = pts[0][0], t1 = pts[pts.length - 1][0]; let j = 0;
    for (let t = t0; t <= t1; t += dt * 1000) {
      while (j < pts.length - 2 && pts[j + 1][0] < t) j++;
      const [a, va] = pts[j], [b, vb] = pts[j + 1], f = b === a ? 0 : Math.min(1, Math.max(0, (t - a) / (b - a))); out.push(va + (vb - va) * f);
    }
    return out;
  }
  function periodicity(series, dt = 0.1, o = {}) {
    const { minPeriod = 0.5, maxPeriod = 6, minStrength = 0.35 } = o, N = series.length;
    if (N < Math.ceil(2.2 * maxPeriod / dt) && N < 40) return null;
    // detrend: subtract the least-squares line
    let sx = 0, sy = 0, sxx = 0, sxy = 0; series.forEach((y, i) => { sx += i; sy += y; sxx += i * i; sxy += i * y; });
    const den = N * sxx - sx * sx || 1, b = (N * sxy - sx * sy) / den, a = (sy - b * sx) / N, x = series.map((y, i) => y - (a + b * i));
    const energy = x.reduce((s, v) => s + v * v, 0); if (energy < 1e-9) return null;
    const lo = Math.max(2, Math.floor(minPeriod / dt)), hi = Math.min(Math.floor(maxPeriod / dt), Math.floor(N / 2));
    const ac = new Array(hi + 2).fill(0);
    for (let l = 1; l <= hi + 1; l++) { let s = 0, e1 = 0, e2 = 0; for (let i = 0; i + l < N; i++) { s += x[i] * x[i + l]; e1 += x[i] ** 2; e2 += x[i + l] ** 2; } ac[l] = s / Math.sqrt(e1 * e2 + 1e-12); }
    const peaks = []; for (let l = lo; l <= hi; l++) if (ac[l] >= minStrength && ac[l] > ac[l - 1] && ac[l] >= ac[l + 1]) peaks.push(l);
    if (!peaks.length) return null;
    const sx_ = [...x].sort((p, q) => p - q), amp = sx_[Math.floor(0.95 * (N - 1))] - sx_[Math.floor(0.05 * (N - 1))];   // peak-to-peak size of the swing (same unit as the series)
    const top = Math.max(...peaks.map(l => ac[l])), l = peaks.find(p => ac[p] >= 0.6 * top);   // first strong peak = fundamental period (not a multiple)
    const d = ac[l - 1] - 2 * ac[l] + ac[l + 1], shift = d ? 0.5 * (ac[l - 1] - ac[l + 1]) / d : 0, period = (l + Math.max(-1, Math.min(1, shift))) * dt;
    return { period: +period.toFixed(2), rate: +(60 / period).toFixed(1), strength: +ac[l].toFixed(2), amp: +amp.toFixed(3) };
  }
  const api = { resample, periodicity };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
