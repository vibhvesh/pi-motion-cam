/* Pi Motion Cam web — crowd-count correction learning (pure logic, unit-tested in Node).
 * The detector under- or over-counts people. The user types the REAL number now and then ("Correct count"); each correction is a
 * sample {raw, actual}. From the recent samples (newer ones weigh more) we learn either
 *   a FACTOR  corrected = raw x f        (e.g. it sees 4 of 6 people -> f = 1.5)   or
 *   an OFFSET corrected = raw + o        (e.g. it always misses 2 people)
 * and keep whichever explains the samples better. Result is rounded and never negative. */
'use strict';
const SOcc = (() => {
  const MAX = 50, DECAY = 0.9;
  function fit(samples) {
    const s = (samples || []).filter(x => Number.isFinite(x.raw) && Number.isFinite(x.actual)).slice(-MAX), n = s.length;
    if (!n) return { mode: 'none', factor: 1, offset: 0, n: 0 };
    const w = s.map((_, i) => Math.pow(DECAY, n - 1 - i));
    let srr = 0, sra = 0, sw = 0, sd = 0;
    s.forEach((x, i) => { srr += w[i] * x.raw * x.raw; sra += w[i] * x.raw * x.actual; sw += w[i]; sd += w[i] * (x.actual - x.raw); });
    const factor = srr > 0 ? Math.min(4, Math.max(0.3, sra / srr)) : 1, offset = Math.min(20, Math.max(-20, sd / sw));
    let ef = 0, eo = 0; s.forEach((x, i) => { ef += w[i] * (x.actual - Math.round(factor * x.raw)) ** 2; eo += w[i] * (x.actual - Math.max(0, Math.round(x.raw + offset))) ** 2; });
    const allPos = s.every(x => x.raw > 0), mode = ef < eo || (ef === eo && allPos) ? 'factor' : 'offset';
    return { mode, factor: +factor.toFixed(3), offset: +offset.toFixed(2), n };
  }
  function apply(raw, model) {
    if (!model || model.mode === 'none') return raw;
    return Math.max(0, Math.round(model.mode === 'factor' ? raw * model.factor : raw + model.offset));
  }
  function describe(model) {
    if (!model || model.mode === 'none') return 'no corrections yet';
    return model.mode === 'factor' ? `learned ×${model.factor} from ${model.n} correction(s)` : `learned ${model.offset >= 0 ? '+' : ''}${model.offset} people from ${model.n} correction(s)`;
  }
  const api = { fit, apply, describe };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
