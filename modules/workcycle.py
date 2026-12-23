"""Repeated-action estimate (mirror of docs/js/logic/workcycle.js): autocorrelation after removing each channel's mean and trend."""
import numpy as np


def periodicity(series, dt=0.1, min_period=0.4, max_period=5.0, min_strength=0.4, min_cycles=2.5):
    """series: numbers or equal-length vectors, one every dt seconds -> {period, rate (per minute), strength, cycles, rms} or None"""
    x = np.asarray(series, np.float64)
    if len(x) < 30:
        return None
    x = x.reshape(len(x), -1)
    N, C = x.shape
    t = np.arange(N) - (N - 1) / 2
    x = x - x.mean(0)
    x = x - t[:, None] * ((t @ x) / (t @ t))
    e = (x * x).sum(1)
    if e.sum() < 1e-9:
        return None
    lo, hi = max(2, int(min_period / dt)), min(int(max_period / dt), int(N / min_cycles))
    ac = np.zeros(hi + 2)
    for l in range(1, hi + 2):
        ac[l] = (x[:-l] * x[l:]).sum() / np.sqrt(e[:-l].sum() * e[l:].sum() + 1e-12)
    peaks = [l for l in range(lo, hi + 1) if ac[l] >= min_strength and ac[l] > ac[l - 1] and ac[l] >= ac[l + 1]]
    good = [p for p in peaks if ac[p] - ac[1:p].min() > 0.25]      # a real repeat first looks different, then the same again
    if not good:
        return None
    top = max(ac[p] for p in good)
    l = next(p for p in good if ac[p] >= 0.75 * top)               # first strong peak = one full cycle, not a multiple
    d = ac[l - 1] - 2 * ac[l] + ac[l + 1]
    period = (l + float(np.clip(0.5 * (ac[l - 1] - ac[l + 1]) / d if d else 0, -1, 1))) * dt
    return {"period": period, "rate": 60 / period, "strength": float(ac[l]), "cycles": N * dt / period, "rms": float(np.sqrt(e.sum() / N / C))}
