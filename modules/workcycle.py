"""Repeated-action (cycle) estimation (mirror of docs/js/workcycle.js): autocorrelation of a detrended signal."""
import numpy as np


def resample(pts, dt=0.1):
    """pts [(t_seconds, value)] -> uniform series every dt seconds."""
    if len(pts) < 2:
        return np.array([])
    t = np.array([p[0] for p in pts], float)
    v = np.array([p[1] for p in pts], float)
    return np.interp(np.arange(t[0], t[-1], dt), t, v)


def periodicity(series, dt=0.1, min_period=0.5, max_period=6.0, min_strength=0.35):
    """-> {period, rate (cycles/min), strength} or None when the signal is not periodic enough."""
    x = np.asarray(series, float)
    n = len(x)
    if n < 40:
        return None
    i = np.arange(n)
    x = x - np.polyval(np.polyfit(i, x, 1), i)
    if float(np.dot(x, x)) < 1e-9:
        return None
    lo, hi = max(2, int(min_period / dt)), min(int(max_period / dt), n // 2)
    ac = np.zeros(hi + 2)
    for l in range(1, hi + 2):
        a, b = x[:-l], x[l:]
        ac[l] = float(np.dot(a, b)) / np.sqrt(float(np.dot(a, a)) * float(np.dot(b, b)) + 1e-12)
    peaks = [l for l in range(lo, hi + 1) if ac[l] >= min_strength and ac[l] > ac[l - 1] and ac[l] >= ac[l + 1]]
    if not peaks:
        return None
    top = max(ac[l] for l in peaks)
    l = next(p for p in peaks if ac[p] >= 0.6 * top)
    d = ac[l - 1] - 2 * ac[l] + ac[l + 1]
    shift = 0.5 * (ac[l - 1] - ac[l + 1]) / d if d else 0.0
    period = (l + max(-1.0, min(1.0, shift))) * dt
    return {"period": round(period, 2), "rate": round(60.0 / period, 1), "strength": round(float(ac[l]), 2), "amp": round(float(np.percentile(x, 95) - np.percentile(x, 5)), 3)}
