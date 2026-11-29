"""Small DSP toolkit for the Orchestra trailer sound design."""
import numpy as np
from scipy import signal

SR = 48000
rng = np.random.default_rng(7)


def reseed(seed):
    """Reset the shared noise generator so a render depends only on its own seed."""
    global rng
    rng = np.random.default_rng(seed)


def T(dur):
    return np.arange(int(dur * SR)) / SR


def note(name):
    names = {'C': 0, 'C#': 1, 'D': 2, 'D#': 3, 'E': 4, 'F': 5, 'F#': 6, 'G': 7,
             'G#': 8, 'A': 9, 'A#': 10, 'B': 11}
    n, o = name[:-1], int(name[-1])
    midi = 12 * (o + 1) + names[n]
    return 440.0 * 2 ** ((midi - 69) / 12)


def lp(x, fc, order=2):
    sos = signal.butter(order, min(fc, SR / 2 * 0.95), 'low', fs=SR, output='sos')
    return signal.sosfilt(sos, x, axis=0)


def hp(x, fc, order=2):
    sos = signal.butter(order, fc, 'high', fs=SR, output='sos')
    return signal.sosfilt(sos, x, axis=0)


def bp(x, lo, hi, order=2):
    sos = signal.butter(order, [lo, min(hi, SR / 2 * 0.95)], 'band', fs=SR, output='sos')
    return signal.sosfilt(sos, x, axis=0)


def noise(dur):
    return rng.standard_normal(int(dur * SR))


def norm(x, peak=1.0):
    m = np.max(np.abs(x))
    return x * (peak / m) if m > 0 else x


def att(x, a=0.002):
    """Short fade-in to avoid clicks."""
    n = min(len(x), int(a * SR))
    if n > 0:
        x[:n] *= np.linspace(0, 1, n)
    return x


def tail(x, r=0.01):
    n = min(len(x), int(r * SR))
    if n > 0:
        r = np.linspace(1, 0, n)
        x[-n:] *= r if x.ndim == 1 else r[:, None]
    return x


def osc(freq, dur, phase=0.0):
    """Sine with a constant or per-sample frequency array."""
    n = int(dur * SR)
    f = np.broadcast_to(np.asarray(freq, float), (n,)) if np.ndim(freq) == 0 else np.asarray(freq)[:n]
    return np.sin(2 * np.pi * np.cumsum(f) / SR + phase)


def pan(x, p):
    """Equal-power pan; p from -1 (left) to 1 (right), scalar or array."""
    p = np.clip(np.asarray(p, float), -1, 1)
    a = (p + 1) * np.pi / 4
    return np.stack([x * np.cos(a), x * np.sin(a)], axis=1)


def stereo(x):
    return pan(x, 0.0) if x.ndim == 1 else x


def spectral_whoosh(dur, centers, width_oct=0.9, seed=0):
    """Noise shaped by a moving spectral band (overlap-add)."""
    r = np.random.default_rng(seed)
    n = int(dur * SR)
    N, H = 2048, 512
    out = np.zeros(n + N)
    win = np.hanning(N)
    freqs = np.fft.rfftfreq(N, 1 / SR)
    lf = np.log2(np.maximum(freqs, 1))
    frames = range(0, n, H)
    for i, s in enumerate(frames):
        pos = s / max(n - 1, 1)
        c = np.interp(pos, np.linspace(0, 1, len(centers)), centers)
        shape = np.exp(-0.5 * ((lf - np.log2(c)) / width_oct) ** 2)
        spec = (r.standard_normal(len(freqs)) + 1j * r.standard_normal(len(freqs))) * shape
        out[s:s + N] += np.fft.irfft(spec, N) * win
    return out[:n]


def make_ir(dur=2.6, rt=2.2, bright=4500, seed=3):
    r = np.random.default_rng(seed)
    t = T(dur)
    decay = np.exp(-6.9 * t / rt)
    ir = np.stack([r.standard_normal(len(t)), r.standard_normal(len(t))], 1) * decay[:, None]
    ir = lp(ir, bright)
    ir[: int(0.012 * SR)] = 0  # pre-delay
    return ir / np.sqrt(np.sum(ir ** 2))


IR = make_ir()
IR_SHORT = make_ir(1.0, 0.8, 6000, seed=5)


def reverb(x, ir=IR):
    x = stereo(x)
    out = np.stack([signal.fftconvolve(x[:, 0], ir[:, 0]),
                    signal.fftconvolve(x[:, 1], ir[:, 1])], 1)
    return out


def place(bus, x, t, gain_db=0.0):
    x = stereo(x) * 10 ** (gain_db / 20)
    i = int(round(t * SR))
    if i >= len(bus):
        return
    j = min(len(bus), i + len(x))
    bus[i:j] += x[: j - i]


def smooth_noise(n, rate_hz, seed=0):
    """Slow random wander in [-1, 1]: random points every 1/rate s, linearly joined, then smoothed."""
    r = np.random.default_rng(seed)
    k = int(n / SR * rate_hz) + 3
    pts = r.uniform(-1, 1, k)
    x = np.interp(np.arange(n) / SR * rate_hz, np.arange(k), pts)
    return lp(x, max(rate_hz * 2, 0.5), 1)


def mod_delay(x, delay_s):
    """Variable delay line (chorus, wow, flutter). delay_s: per-sample array in seconds."""
    n = len(x)
    idx = np.arange(n) - delay_s * SR
    if x.ndim == 1:
        return np.interp(idx, np.arange(n), x, left=0.0)
    return np.stack([np.interp(idx, np.arange(n), x[:, c], left=0.0) for c in range(x.shape[1])], 1)


IR_LONG = make_ir(5.5, 4.8, 7000, seed=9)
